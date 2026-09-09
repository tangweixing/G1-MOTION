#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
G1 关节位置控制封装 —— 把 SDK 的 rt/arm_sdk 封装成课程用的简易 API

支持你课程伪代码的写法：
    from g1_joints import G1JointRobot
    robot = G1JointRobot()
    robot.set_joint_position({"waist_pitch": -0.35,
                              "right_shoulder_pitch": -0.6,
                              "right_elbow_pitch": 0.3})
    robot.sleep(1.5)
    robot.release()          # 交还控制权（必须调用，或用 with 语句）

可控制关节（正常模式，机器人可站立可行走）：
  腰:  waist_yaw / waist_roll / waist_pitch            (motor 12/13/14)
  左臂: left_shoulder_pitch/roll/yaw, left_elbow(_pitch),
        left_wrist_roll/pitch/yaw                      (motor 15..21)
  右臂: right_shoulder_pitch/roll/yaw, right_elbow(_pitch),
        right_wrist_roll/pitch/yaw                     (motor 22..28)

不可控制（腿部，正常模式下由官方算法管理，调用会报错并提示替代方案）：
  hip_pitch / knee_pitch / ankle 等 —— 需官方蹲站 FSM(706) 或低层调试模式

实现：50Hz 后台线程持续发布 rt/arm_sdk（unitree_hg LowCmd_），
weight 0->1 平滑接管，set_joint_position 内部从当前姿态插值到目标，
release() 时 weight 平滑降 0 交还。kp=60/kd=1.5 为官方默认值。
"""

import atexit
import threading
import time

# ---------------------------------------------------------------------------
# 关节名 -> motor index（与官方 g1_arm7_sdk_dds_example.cpp JointIndex 一致）
# ---------------------------------------------------------------------------
JOINT_MAP = {
    "waist_yaw": 12,
    "waist_roll": 13,
    "waist_pitch": 14,
    "left_shoulder_pitch": 15, "left_shoulder_roll": 16, "left_shoulder_yaw": 17,
    "left_elbow": 18, "left_elbow_pitch": 18,
    "left_wrist_roll": 19, "left_wrist_pitch": 20, "left_wrist_yaw": 21,
    "right_shoulder_pitch": 22, "right_shoulder_roll": 23, "right_shoulder_yaw": 24,
    "right_elbow": 25, "right_elbow_pitch": 25,
    "right_wrist_roll": 26, "right_wrist_pitch": 27, "right_wrist_yaw": 28,
}
WEIGHT_IDX = 29
DT = 0.02                                  # 50Hz 控制周期
LEG_HINT = ("腿部关节(hip/knee/ankle)正常模式下由官方运动算法管理，不能经 arm_sdk 控制。\n"
            "  替代方案：1) 蹲/站用官方 FSM 706（web_arm_control 的 /api/set_fsm）\n"
            "           2) 自定义腿部角度需进调试模式走 rt/lowcmd 低层控制")


def _resolve(joint):
    name = joint.strip().lower()
    if name not in JOINT_MAP:
        if any(k in name for k in ("hip", "knee", "ankle", "foot")):
            raise ValueError("不支持腿部关节 '%s'。\n%s" % (joint, LEG_HINT))
        raise ValueError("未知关节名 '%s'，可用: %s"
                         % (joint, ", ".join(sorted(JOINT_MAP))))
    return name, JOINT_MAP[name]


class G1JointRobot:
    """课程用简易关节控制接口（腰3 + 双臂14 关节）"""

    def __init__(self, netif=None, kp=60.0, kd=1.5, ramp=1.5):
        self.kp, self.kd = kp, kd
        self.ramp = ramp
        self._targets = {}                     # name -> (idx, 目标q)
        self._moving = None                    # (起止时间, {name:(q0,q1)})
        self._weight = 0.0
        self._released = False
        self._started = False

        from unitree_sdk2py.core.channel import (ChannelFactory,
                                                 ChannelPublisher,
                                                 ChannelSubscriber)
        from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowCmd_, LowState_, MotorCmd_

        self._q = {}                            # name -> 当前实测q
        self._lock = threading.Lock()

        ChannelFactory().Init(0, netif)

        def on_state(msg):
            ms = msg.motor_state if not callable(msg.motor_state) else msg.motor_state()
            if len(ms) > WEIGHT_IDX:
                with self._lock:
                    for name, idx in JOINT_MAP.items():
                        q = ms[idx].q
                        self._q[name] = q() if callable(q) else q

        self._sub = ChannelSubscriber("rt/lowstate", LowState_)
        self._sub.Init(on_state)

        self._pub = ChannelPublisher("rt/arm_sdk", LowCmd_)
        self._pub.Init()
        self._mc = [MotorCmd_(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0) for _ in range(35)]
        self._msg = LowCmd_(0, 0, self._mc, [0, 0, 0, 0], 0)

        # 等机器人上线
        t0 = time.monotonic()
        while not self._q and time.monotonic() - t0 < 10:
            time.sleep(0.1)
        if not self._q:
            raise RuntimeError("收不到 rt/lowstate（机器人没开机？多网口传 netif=）")

        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        atexit.register(self.release)
        print("[robot] 已连接，控制线程启动（Ctrl+C 安全停止）")

    # ------------------------------------------------------------------ API
    def set_joint_position(self, targets, dur=1.0):
        """多关节同时平滑移动到目标角度（弧度），dur 为过渡秒数"""
        if self._released:
            raise RuntimeError("已 release，不能继续控制")
        resolved = {}
        for joint, q in targets.items():
            name, idx = _resolve(joint)
            resolved[name] = (idx, float(q))

        with self._lock:
            for name, (idx, q) in resolved.items():
                q0 = self._q.get(name, 0.0)
                self._targets[name] = (idx, q)
                self._moving = self._moving or {}
                self._moving[name] = (q0, q, time.monotonic(),
                                      time.monotonic() + max(dur, 0.05))
        print("[robot] -> %s (过渡 %.1fs)" % (
            {k: round(v[1], 3) for k, v in resolved.items()}, dur))

    def sleep(self, seconds):
        """保持当前目标姿态等待（控制线程在后台持续保持）"""
        time.sleep(seconds)

    def release(self, stop=None):
        """平滑交还控制权（weight 降 0），之后机器人完全交回官方算法"""
        if self._released:
            return
        self._released = True
        t0 = time.monotonic()
        ramp = stop if stop is not None else self.ramp
        while time.monotonic() - t0 < ramp:
            self._w = 1.0 - (time.monotonic() - t0) / ramp
            time.sleep(DT)
        self._w = 0.0
        time.sleep(0.1)
        try:
            self._sub.Shutdown()
        except Exception:
            pass
        print("[robot] 已交还控制权（weight=0）")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.release()

    # -------------------------------------------------------------- 内部循环
    def _loop(self):
        """50Hz 发布线程：weight 平滑升 1；按插值/保持发布各关节目标"""
        t_start = time.monotonic()
        t_next = t_start
        while not self._released:
            now = time.monotonic()
            # weight: 前 ramp 秒从 0 -> 1
            w = min((now - t_start) / self.ramp, 1.0)
            self._w = w

            self._msg.motor_cmd[WEIGHT_IDX].q = w
            with self._lock:
                moving = self._moving or {}
                finished = []
                for name, (q0, q1, t0, t1) in moving.items():
                    a = min(max((now - t0) / (t1 - t0), 0.0), 1.0)
                    if now >= t1:
                        finished.append(name)
                        a = 1.0
                    idx, _ = self._targets[name]
                    self._msg.motor_cmd[idx].q = q0 + (q1 - q0) * a
                    self._msg.motor_cmd[idx].dq = 0.0
                    self._msg.motor_cmd[idx].tau = 0.0
                    self._msg.motor_cmd[idx].kp = self.kp
                    self._msg.motor_cmd[idx].kd = self.kd
                for name in finished:
                    moving.pop(name)
                self._moving = moving or None
                # 未在移动列表里的已设目标 -> 保持
                for name, (idx, q) in self._targets.items():
                    if name not in moving:
                        self._msg.motor_cmd[idx].q = q
                        self._msg.motor_cmd[idx].dq = 0.0
                        self._msg.motor_cmd[idx].tau = 0.0
                        self._msg.motor_cmd[idx].kp = self.kp
                        self._msg.motor_cmd[idx].kd = self.kd
            self._pub.Write(self._msg)
            t_next += DT
            d = t_next - time.monotonic()
            if d > 0:
                time.sleep(d)


# ---------------------------------------------------------------------------
# 直接运行 = 弯腰捡垃圾演示（课程示例）
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="G1 弯腰捡垃圾演示（腰+臂，正常模式）")
    p.add_argument("--netif", default=None)
    a = p.parse_args()

    with G1JointRobot(netif=a.netif) as robot:
        # 1. 弯腰（腰部前倾；屈髋屈膝需官方蹲站 FSM 或低层模式，此处用腰实现）
        robot.set_joint_position({"waist_pitch": -0.35}, dur=1.5)
        robot.sleep(2)          # 停留 2 秒，模拟拾取

        # 2. 回正（重要原则：动作必须有"回正"，恢复初始稳定状态）
        robot.set_joint_position({"waist_pitch": 0.0}, dur=1.5)
        robot.sleep(1.5)

        # 3. 先起身稳定，再动手臂：手臂前摆倒垃圾
        robot.set_joint_position({"right_shoulder_pitch": -0.4}, dur=1.0)
        robot.sleep(1)

        # 4. 完整版：肩肘联动
        robot.set_joint_position({"right_shoulder_pitch": -0.6,
                                  "right_elbow_pitch": 0.3}, dur=1.5)
        robot.sleep(1.5)

        # 5. 全部回正收尾
        robot.set_joint_position({"right_shoulder_pitch": 0.0,
                                  "right_elbow_pitch": 0.0}, dur=1.5)
        robot.sleep(1)
