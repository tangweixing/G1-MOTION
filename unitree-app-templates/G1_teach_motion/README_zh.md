# G1 示教录制回放工具

不依赖手机 App 的 G1 动作**录制 + 示教 + 回放**工具。实现机制与官方完全同源：
录制 = 采 `rt/lowstate`（500Hz，与官方同一数据源）；回放 = 发 `rt/arm_sdk`
（官方 arm action server 用的同一条混控通道，kp=60/kd=1.5 官方默认值）。

机器人保持**正常模式**（ai_sport 管腿部与平衡），工具只叠加腰 3 + 双臂 14
共 17 个关节的目标，**可边走边做动作**。无需 source 任何 ROS 环境。

## 环境要求

- 机器人上系统 python3（`/usr/bin/python3`）+ `unitree_sdk2py` + `cyclonedds`
- `convert` 子命令额外需要 `numpy`、`pyyaml`

## 快速开始

```bash
cd G1_teach_motion

# 1. 拖动示教：手臂自动进入零力矩，直接拖着机器人摆动作，Ctrl+C 结束
/usr/bin/python3 g1_teach.py teach wave.csv

# 2. 回放（默认播一遍；--loop 循环；--speed 0.5 慢放）
/usr/bin/python3 g1_teach.py play wave.csv --loop

# 3. 翻录 App 内置动作：先起录制，再用手机 App 触发动作，结束 Ctrl+C
/usr/bin/python3 g1_teach.py record builtin_wave.csv
```

多网口机器加 `--netif eth0` 指定网卡。

## 四个子命令

| 命令 | 作用 | 关键参数 |
|---|---|---|
| `teach` | **零力矩拖动示教**：weight 平滑升到 1、手臂 kp/kd/tau 置 0，拖着摆姿势边拖边录 | `--free-waist`（腰 3 关节一起释放）、`--duration`、`--ramp` |
| `record` | **被动录制**：纯订阅不发送，零风险；用来翻录 App 正在播放的内置动作 | `--duration`、`--preview` |
| `play` | **回放**：经 rt/arm_sdk 叠加关节目标，开头 1s 从当前姿态平滑融入，结束 weight 平滑降 0 交还 | `--loop`、`--speed`、`--kp/--kd`、`--init/--stop` |
| `convert` | CSV -> 官方 `motion.seq` 格式（给 `g1_dual_arm_example` 低层回放用） | `--auto-trim/--smooth/--blend/--arm` |

## 录制格式

CSV 列：`t, q12, q13, q14, q15 ... q28`
（腰 yaw/roll/pitch + 左臂 7 + 右臂 7，共 17 关节，t 单位秒）

- 关节索引（motor_state 下标）：
  - `12/13/14` 腰 yaw / roll / pitch
  - `15..21` 左臂 [肩pitch, 肩roll, 肩yaw, 肘, 腕roll, 腕pitch, 腕yaw]
  - `22..28` 右臂同结构
- 旧版 14 列（仅臂）CSV 也能直接 `play`，此时不控腰

## 与官方 App 录制的对应关系

| 环节 | 官方 App | 本工具 |
|---|---|---|
| 示教 | App 里进示教模式拖手臂 | `teach`（零力矩同一机制） |
| 采样 | arm service 内部采关节角 | `rt/lowstate` 500Hz 同一数据源 |
| 回放 | arm service 经 rt/arm_sdk 下发 | `play` 经 rt/arm_sdk 下发，同 kp/kd |
| 动作库 | 存进机器人，App/ExecuteAction(name) 可调 | 独立 CSV/.seq 文件，不进官方动作库 |

动作还原度与官方一致；区别仅在于动作文件不注册进机器人官方动作库
（如需 App 可见，需另行逆向机器人端存储格式）。

## 安全注意

1. `teach` 期间手臂**完全无力**，开始前手臂别悬在桌沿等会摔落的位置
2. `teach --free-waist` 会连腰一起释放，上身会软，**必须有人扶着上身**，不建议初学者用
3. `play` 前先小幅度验证关节方向（`--speed 0.5` 慢放一遍），周围留空、有人准备急停
4. 所有模式 Ctrl+C 都会平滑交还控制权（weight 降 0）
5. G1 23-DoF 机型腕部 pitch/yaw（q20/q21/q27/q28）无效，录出来是空值属正常
6. 回放含腰部轨迹时机器人在行走中腰部动作可能与步态叠加，建议站定演示

## 典型课程场景

- **示教编程课**：学生 `teach` 录自己设计的动作 -> `play --speed 0.5` 慢放观察 -> 调 `--kp` 感受刚度
- **舞蹈编排**：多段 `teach` 录制 -> `convert --smooth` 去抖拼接 -> `play --loop` 循环演出
- **翻录官方动作**：`record` 翻录内置动作 -> 变速/镜像/二次编排后回放
