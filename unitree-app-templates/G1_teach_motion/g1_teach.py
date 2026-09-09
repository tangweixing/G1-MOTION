#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
G1 示教录制回放工具（不依赖手机 App，机器人正常模式下使用）

一条命令完成官方 App"动作录制/回放"的全部能力：
  record   被动录制：纯订阅 rt/lowstate，录 腰3+双臂14 共 17 关节（零风险，
           可用来翻录 App 正在播放的内置动作）
  teach    拖动示教：手臂零力矩，直接拖着机器人摆姿势，边拖边录（可教全新动作）
  play     回放：经 rt/arm_sdk 叠加关节目标，机器人保持正常模式、腿由官方算法
           管平衡，可边走边做动作；支持倍速/循环
  convert  转官方 motion.seq 格式（供 g1_dual_arm_example 低层回放用）

协议与官方 g1_arm7_sdk_dds_example.cpp 完全一致：
  - 话题 rt/arm_sdk / rt/lowstate，消息 unitree_hg LowCmd_ / LowState_
  - weight 编码在 motor_cmd[29].q，0~1 平滑接管/交还
  - 默认 kp=60 kd=1.5（官方值），控制 50Hz
  - 关节索引：腰[12yaw,13roll,14pitch] 左臂[15..21] 右臂[22..28]

用法示例（机器人上，无需 source ROS，用系统 python）:
  /usr/bin/python3 g1_teach.py teach  wave.csv            # 拖动示教
  /usr/bin/python3 g1_teach.py record wave.csv            # 翻录 App 内置动作
  /usr/bin/python3 g1_teach.py play   wave.csv --loop     # 循环回放
  /usr/bin/python3 g1_teach.py play   wave.csv --speed 0.5
  /usr/bin/python3 g1_teach.py convert wave.csv wave.seq --auto-trim 0.03 --smooth 25
"""

import argparse
import csv
import os
import sys
import time

# ---------------------------------------------------------------------------
# 常量（与官方 g1_arm7_sdk_dds_example.cpp 的 JointIndex 枚举一致）
# ---------------------------------------------------------------------------
WAIST = [12, 13, 14]                      # 腰 yaw / roll / pitch
ARM_FIRST, ARM_LAST = 15, 28              # 左臂 15..21，右臂 22..28
ARM_N = ARM_LAST - ARM_FIRST + 1
ARM_IDX = list(range(ARM_FIRST, ARM_LAST + 1))
CTRL_IDX = WAIST + ARM_IDX                # 共 17 关节
WEIGHT_IDX = 29                           # kNotUsedJoint，官方用它传 weight
DT = 0.02                                 # 50Hz，官方 arm_sdk 控制周期

log = lambda s: print(s, flush=True)


def field(obj, name):
    """兼容不同版本 IDL：字段既可能是方法也可能是属性"""
    v = getattr(obj, name)
    return v() if callable(v) else v


# ---------------------------------------------------------------------------
# DDS 公共封装
# ---------------------------------------------------------------------------
def init_dds(netif):
    from unitree_sdk2py.core.channel import ChannelFactory
    ChannelFactory().Init(0, netif)


def make_sub():
    from unitree_sdk2py.core.channel import ChannelSubscriber
    from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_
    return ChannelSubscriber("rt/lowstate", LowState_)


def make_pub():
    from unitree_sdk2py.core.channel import ChannelPublisher
    from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowCmd_
    pub = ChannelPublisher("rt/arm_sdk", LowCmd_)
    pub.Init()
    return pub


def make_msg():
    from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowCmd_, MotorCmd_
    mc = [MotorCmd_(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0) for _ in range(35)]
    return LowCmd_(0, 0, mc, [0, 0, 0, 0], 0)


class LowStateWatcher:
    """订阅 lowstate，缓存 17 关节当前角度"""

    def __init__(self, joints):
        self.joints = joints
        self.q = None

    def attach(self):
        sub = make_sub()
        sub.Init(self._cb)
        return sub

    def _cb(self, msg):
        ms = field(msg, "motor_state")
        if len(ms) > WEIGHT_IDX:
            self.q = [field(ms[i], "q") for i in self.joints]


def wait_state(watcher, timeout=10):
    t0 = time.monotonic()
    while watcher.q is None and time.monotonic() - t0 < timeout:
        time.sleep(0.1)
    if watcher.q is None:
        log("!! 收不到 lowstate（机器人没开机？多网口时加 --netif <网卡名>）")
        sys.exit(1)
    return watcher.q


# ---------------------------------------------------------------------------
# 录制（record：纯监听 / teach：零力矩拖动示教）
# ---------------------------------------------------------------------------
class Recorder:
    def __init__(self):
        self.rows = []
        self.t0 = None

    def make_cb(self, joints):
        def cb(msg):
            ms = field(msg, "motor_state")
            if len(ms) <= ARM_LAST:
                return
            t = time.monotonic()
            if self.t0 is None:
                self.t0 = t
                log(">> 收到第一帧数据，录制中...")
            self.rows.append([t - self.t0] +
                             [field(ms[i], "q") for i in joints])
        return cb

    def save(self, path, joints):
        out_dir = os.path.dirname(os.path.abspath(path))
        if out_dir and not os.path.isdir(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t"] + ["q%d" % i for i in joints])
            w.writerows(self.rows)
        log("-" * 60)
        log("保存 %d 帧 -> %s" % (len(self.rows), path))
        if len(self.rows) > 1:
            dur = self.rows[-1][0] - self.rows[0][0]
            hz = len(self.rows) / dur if dur > 0 else 0
            log("时长 %.2fs  平均频率 %.1f Hz" % (dur, hz))
            for j in range(len(joints)):
                col = [r[j + 1] for r in self.rows]
                log("  q%-2d  min=%7.3f  max=%7.3f"
                    % (joints[j], min(col), max(col)))
            if hz < 300:
                log("!! 频率偏低，考虑 --netif 指定有线网卡")
        log("-" * 60)


def ramp_weight(pub, msg, w_from, w_to, seconds, joints, kp, kd, hold_q):
    """weight 从 w_from 平滑变到 w_to，期间 joints 按 hold_q 保持（或零力矩 kp=0）"""
    n = max(int(seconds / DT), 1)
    for i in range(n + 1):
        w = w_from + (w_to - w_from) * i / n
        msg.motor_cmd[WEIGHT_IDX].q = w
        for k, idx in enumerate(joints):
            c = msg.motor_cmd[idx]
            c.q = hold_q[k] if hold_q else 0.0
            c.dq = 0.0
            c.tau = 0.0
            c.kp = kp
            c.kd = kd
        pub.Write(msg)
        time.sleep(DT)


def run_record(args, teach):
    init_dds(args.netif)
    rec = Recorder()
    sub = make_sub()
    sub.Init(rec.make_cb(CTRL_IDX))

    log("订阅 rt/lowstate 中...（10 秒内无数据请检查网口/机器人状态）")
    t0 = time.monotonic()
    while not rec.rows and time.monotonic() - t0 < 10:
        time.sleep(0.1)
    if not rec.rows:
        log("!! 没收到任何数据")
        sys.exit(1)

    pub = msg = None
    try:
        if teach:
            # 进入零力矩示教：weight 平滑升到 1，手臂 kp/kd/tau 全 0（可自由拖动）
            # 腰部默认不释放（由官方算法继续控腰保持站立），--free-waist 才一起释放
            joints = CTRL_IDX if args.free_waist else ARM_IDX
            pub = make_pub()
            msg = make_msg()
            log("[1/3] 平滑接管（%.1fs），手臂即将进入零力矩..." % args.ramp)
            ramp_weight(pub, msg, 0.0, 1.0, args.ramp, joints, 0.0, 0.0, None)
            log("[2/3] 示教中：直接拖动机器人手臂摆动作%s (Ctrl+C 结束)"
                % ("（腰已释放，注意扶稳上身）" if args.free_waist else ""))
        else:
            log("[2/3] 录制中：现在用 App 触发要翻录的动作 (Ctrl+C 结束)")

        end = time.monotonic() + args.duration if args.duration > 0 else None
        n_last = 0
        while True:
            time.sleep(1.0)
            if args.preview and len(rec.rows) != n_last:
                log("  %5d 帧 | q15..q18: %s"
                    % (len(rec.rows), ["%.3f" % v for v in rec.rows[-1][4:8]]))
                n_last = len(rec.rows)
            if end and time.monotonic() >= end:
                break
    except KeyboardInterrupt:
        pass
    finally:
        if pub is not None:
            log("[3/3] 交还控制权（weight 平滑降 0）...")
            try:
                ramp_weight(pub, msg, 1.0, 0.0, args.stop, ARM_IDX, 0.0, 0.0, None)
            except Exception:
                pass
        try:
            sub.Shutdown()
        except Exception:
            pass

    rec.save(args.output, CTRL_IDX)


# ---------------------------------------------------------------------------
# 回放（play）
# ---------------------------------------------------------------------------
def load_traj(path):
    """返回 (帧率, 帧列表, 是否含腰)。支持本工具的 CSV 和官方 .seq"""
    if path.endswith(".seq"):
        import yaml
        with open(path) as f:
            m = yaml.safe_load(f)
        for comp in m["components"]:
            if comp.get("content") == "JointDisplacement":
                return comp["frame_rate"], comp["frames"], False
        raise SystemExit("!! .seq 里没找到 JointDisplacement 段")
    if path.endswith(".csv"):
        with open(path) as f:
            reader = csv.reader(f)
            header = next(reader)
            cols = [i for i, h in enumerate(header) if h.startswith("q")]
            rows = [[float(r[i]) for i in cols] for r in reader if r]
        if not rows:
            raise SystemExit("!! CSV 为空")
        has_waist = len(cols) == len(CTRL_IDX)
        return 500, rows, has_waist      # 录制器固定 500Hz
    raise SystemExit("!! 只支持 .seq / .csv（收到 %s）" % path)


def run_play(args):
    src_rate, frames, has_waist = load_traj(args.traj)
    n_frames = len(frames)
    n_j = len(frames[0])
    joints = CTRL_IDX if has_waist else ARM_IDX
    dur = n_frames / src_rate / args.speed
    log("轨迹: %d 帧 @ %dHz, %d 关节%s, 倍速 %.2f => %.1fs"
        % (n_frames, src_rate, n_j,
           "（含腰3）" if has_waist else "（仅臂14）", args.speed, dur))

    init_dds(args.netif)
    watcher = LowStateWatcher(CTRL_IDX)
    sub = watcher.attach()
    cur = wait_state(watcher)
    pub = make_pub()
    msg = make_msg()
    log("当前姿态: %s" % ["%.2f" % v for v in cur[:6]])

    last_targets = [0.0] * n_j
    stop_flag = {"stop": False}

    def tick(weight, targets):
        msg.motor_cmd[WEIGHT_IDX].q = weight
        for k in range(n_j):
            c = msg.motor_cmd[joints[k]]
            c.q = targets[k]
            c.dq = 0.0
            c.tau = 0.0
            c.kp = args.kp
            c.kd = args.kd
        pub.Write(msg)

    def run_phase(weight, n_steps, get_targets, label):
        t_next = time.monotonic()
        for i in range(n_steps):
            tg = get_targets(i)
            last_targets[:] = tg
            tick(weight, tg)
            if i % 25 == 0:
                log("  [%s] %3d%%" % (label, 100 * i // max(n_steps, 1)))
            t_next += DT
            d = t_next - time.monotonic()
            if d > 0:
                time.sleep(d)
            if stop_flag["stop"]:
                raise KeyboardInterrupt

    try:
        step_ratio = src_rate * DT / args.speed   # 每控制步推进的源帧数
        n_play = max(int((n_frames / src_rate / args.speed) / DT), 1)
        first = True
        while True:
            blend_steps = int(args.init / DT) if (first and args.init > 0) else 0
            base = [cur[CTRL_IDX.index(j)] if j in CTRL_IDX else 0.0 for j in joints]

            def targets(i, _blend=blend_steps, _base=base):
                f = [float(v) for v in frames[min(int(i * step_ratio), n_frames - 1)]]
                if i < _blend:
                    a = (i + 1) / _blend
                    return [_base[k] + (f[k] - _base[k]) * a for k in range(n_j)]
                return f

            log("[%s] 播放中 ..." % ("1/2" if first else "循环"))
            run_phase(1.0, n_play, targets, "播放")
            first = False
            if not args.loop:
                break
            log("  (循环)")
    except KeyboardInterrupt:
        log("\n停止，交还控制权 ...")
    finally:
        n_stop = max(int(args.stop / DT), 1)
        try:
            for i in range(n_stop):
                tick(1.0 - (i + 1) / n_stop, last_targets)
                time.sleep(DT)
            tick(0.0, last_targets)
        except Exception:
            pass
        log("[2/2] 已交还控制权（weight=0），机器人恢复正常模式控制。")
        try:
            sub.Shutdown()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 转换（convert：CSV -> 官方 motion.seq，供 g1_dual_arm_example 低层回放）
# ---------------------------------------------------------------------------
def run_convert(args):
    import numpy as np
    import yaml

    data = np.genfromtxt(args.input, delimiter=",", names=True)
    t = data["t"].astype(float)
    q = np.stack([data["q%d" % (ARM_FIRST + j)] for j in range(ARM_N)], axis=1)
    order = np.argsort(t)
    t, q = t[order], q[order]
    log("读入 %d 帧, 时长 %.2fs" % (len(t), t[-1] - t[0]))

    if args.arm == "left":
        q[:, 7:14] = q[0, 7:14]
        log("单臂模式: 只动左臂，右臂冻结在起始姿态")
    elif args.arm == "right":
        q[:, 0:7] = q[0, 0:7]
        log("单臂模式: 只动右臂，左臂冻结在起始姿态")

    if args.auto_trim > 0:
        base = q[0]
        moving = np.max(np.abs(q - base), axis=1) > args.auto_trim
        idx = np.nonzero(moving)[0]
        if len(idx) < 10:
            log("!! 自动掐头去尾没检测到明显动作（阈值 %.3f rad），保留全段" % args.auto_trim)
        else:
            i0, i1 = idx[0], idx[-1]
            log("auto-trim: %.2fs -> %.2fs (动作 %d 帧)" % (t[i0], t[i1], i1 - i0 + 1))
            t, q = t[i0:i1 + 1], q[i0:i1 + 1]
    if args.trim_start > 0 or args.trim_end > 0:
        m0, m1 = t[0] + args.trim_start, t[-1] - args.trim_end
        if m1 <= m0:
            raise SystemExit("!! 剪辑参数把整段剪没了")
        t, q = t[t >= m0], q[t >= m0]
        t, q = t[t <= m1], q[t <= m1]
        log("手动剪辑后 %.2fs -> %.2fs" % (t[0], t[-1]))

    ts = np.arange(t[0], t[-1], 1.0 / args.rate)
    arr = np.stack([np.interp(ts, t, q[:, j]) for j in range(ARM_N)], axis=1)

    if args.smooth > 1:
        kernel = np.ones(args.smooth) / args.smooth
        pad = args.smooth // 2
        padded = np.pad(arr, ((pad, pad), (0, 0)), mode="edge")
        arr = np.stack([np.convolve(padded[:, j], kernel, mode="valid")
                        for j in range(ARM_N)], axis=1)
        log("平滑: %d 帧滑动平均" % args.smooth)

    if args.blend > 0:
        nb = int(args.blend * args.rate)
        ramp = np.linspace(0.0, 1.0, nb)[:, None]
        arr = np.vstack([arr[0][None, :] * ramp, arr])
        log("插入 %.2fs 零位过渡 (%d 帧)" % (args.blend, nb))

    frames = [[round(float(v), 6) for v in row] for row in arr]
    seq = {
        "type": "CompositeSeq", "content": "BodyMotion", "format_version": 4,
        "frame_rate": args.rate, "num_frames": len(frames),
        "components": [
            {"type": "MultiSE3Seq", "content": "LinkPosition",
             "frame_rate": args.rate, "num_frames": 1, "num_parts": 1,
             "SE3Format": "XYZQWQXQYQZ", "frames": [[[0, 0, 0, 1, 0, 0, 0]]]},
            {"type": "MultiValueSeq", "content": "JointDisplacement",
             "frame_rate": args.rate, "num_frames": len(frames),
             "num_parts": ARM_N, "frames": frames},
            {"type": "Vector3Seq", "content": "ZMP",
             "frame_rate": args.rate, "num_frames": 1, "frames": [[0, 0, 0]]},
        ],
    }
    with open(args.output, "w") as f:
        yaml.dump(seq, f, default_flow_style=True, width=1000)

    amp = arr.max(axis=0) - arr.min(axis=0)
    log("-" * 60)
    log("输出: %s  (%d 帧 @ %dHz = %.2fs, %.1f KB)"
        % (args.output, len(frames), args.rate,
           len(frames) / args.rate, os.path.getsize(args.output) / 1024))
    log("各关节幅度(rad): " + " ".join("%.2f" % a for a in amp))
    log("-" * 60)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(
        description="G1 示教录制回放工具（record/teach/play/convert）",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_netif(sp):
        sp.add_argument("--netif", default=None, help="DDS 网卡名（多网口时指定）")

    pr = sub.add_parser("record", help="被动录制（纯监听，可翻录 App 内置动作）")
    pr.add_argument("output", help="输出 CSV 路径")
    pr.add_argument("--duration", type=float, default=0, help="录制秒数，0=Ctrl+C 手动停")
    pr.add_argument("--preview", action="store_true", help="每秒打印一次当前关节角")
    add_netif(pr)

    pt = sub.add_parser("teach", help="零力矩拖动示教（边拖边录）")
    pt.add_argument("output", help="输出 CSV 路径")
    pt.add_argument("--duration", type=float, default=0, help="示教秒数，0=Ctrl+C 手动停")
    pt.add_argument("--ramp", type=float, default=2.0, help="接管过渡秒数（默认2）")
    pt.add_argument("--stop", type=float, default=2.0, help="交还过渡秒数（默认2）")
    pt.add_argument("--free-waist", action="store_true",
                    help="腰部 3 关节也一起释放（默认只释放双臂；释放后注意扶稳上身）")
    pt.add_argument("--preview", action="store_true")
    add_netif(pt)

    pp = sub.add_parser("play", help="回放 CSV/.seq（正常模式，可边走边动）")
    pp.add_argument("traj", help=".seq 或 .csv 轨迹文件")
    pp.add_argument("--loop", action="store_true", help="循环播放（Ctrl+C 停止）")
    pp.add_argument("--speed", type=float, default=1.0, help="倍速（0.5=慢放，默认1）")
    pp.add_argument("--init", type=float, default=1.0,
                    help="开头从当前姿态融入轨迹的秒数（0=瞬间开始，默认1）")
    pp.add_argument("--stop", type=float, default=2.0, help="交还过渡秒数（默认2）")
    pp.add_argument("--kp", type=float, default=60.0, help="位置刚度（官方默认60）")
    pp.add_argument("--kd", type=float, default=1.5, help="位置阻尼（官方默认1.5）")
    add_netif(pp)

    pc = sub.add_parser("convert", help="CSV -> 官方 motion.seq（g1_dual_arm_example 用）")
    pc.add_argument("input", help="录制 CSV")
    pc.add_argument("output", help="输出 .seq 文件")
    pc.add_argument("--trim-start", type=float, default=0.0)
    pc.add_argument("--trim-end", type=float, default=0.0)
    pc.add_argument("--auto-trim", type=float, default=0.0, metavar="THRESH",
                    help="自动掐头去尾：任一臂关节偏离初始姿态超过该弧度算动作起点")
    pc.add_argument("--smooth", type=int, default=0, help="N 帧滑动平均去抖")
    pc.add_argument("--blend", type=float, default=0.5, help="开头零位过渡秒数（默认0.5）")
    pc.add_argument("--arm", choices=["left", "right", "both"], default="both")
    pc.add_argument("--rate", type=int, default=500)

    args = p.parse_args()
    if args.cmd == "record":
        run_record(args, teach=False)
    elif args.cmd == "teach":
        run_record(args, teach=True)
    elif args.cmd == "play":
        run_play(args)
    elif args.cmd == "convert":
        run_convert(args)


if __name__ == "__main__":
    main()
