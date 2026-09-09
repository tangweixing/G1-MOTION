# G1_joystick - 官方遥控器多策略控制器（独立项目，含 BGM 同步）

从 `unitree-app-templates/g1_mimic_demo` 剥离的独立项目：**一个二进制 + 一份配置**，
通过官方遥控器（无线遥控手柄）组合键选择并运行模仿学习策略，运行期间仅允许
**双击 Start** 打断；带 BGM 的策略音乐与动作同起同停。

## 遥控器按键绑定

| 按键 | 动作 | 策略来源 | 时长 | BGM |
| --- | --- | --- | --- | --- |
| `F1 + Y`（按住F1再按Y） | Box 拳击 | 原 `config.box.yaml`（video5） | 11s | - |
| `F1 + A` | Box1 拳击 | 原 `config.box1.yaml`（video12） | 11s | - |
| `F1 + X` | LeftPunch 左拳 | `policy/mimic/LeftPunch` | 5.4s | - |
| `F1 + B` | RightPunch 右拳 | `policy/mimic/RightPunch_fix` | 5.9s | - |
| `↑ + Y` | Video22 功夫 | 原 `config.video22_fix.yaml` | 67.9s | kungfu_video22_fix.mp3（先播4s） |
| `↑ + X` | Kungfu3 | `policy/mimic/Kungfu3_fix` | 92.8s | 男儿当自强-林子祥.mp3（前奏12.5s播完、开嗓起动作） |
| `↑ + B` | Video25 广播体操 | 原 `config.video25.yaml` | 91.6s | kungfu_video22_fix.mp3（先播4s，已换曲） |
| ~~`↑ + A`~~ | ~~Video21~~（已解绑，动作不稳定） | `policy/mimic/video21_fix` | 40.7s | - |
| `← + Y` | Bow 鞠躬 | 原 `config.bow.yaml` | 6.8s | - |
| `← + X` | Su | `policy/mimic/su` | 5.1s | SIUUU音效（与动作同起同停，源4.6s已补齐到5.07s） |
| `← + B` | Video28 | `policy/mimic/video28` | 20.1s | - |
| `F3 + ↑` | Gangnam | 原 `config.gangnam_style.yaml`（5.1~25.5s） | 20.4s | 江南Style.mp3（先播4s） |
| `F3 + ←` | Jixiewu1 机械舞1 | `policy/mimic/jixiewu1_fix` | 20.6s | HOZIN 机械舞曲（先播4s） |
| `F3 + →` | Jixiewu2 机械舞2 | `policy/mimic/jixiewu2_fix` | 12.4s | 嘻哈异想-霓虹迪斯科（先播4s） |
| `F3 + ↓` | Video27 | 原 `config.video27_fix.yaml` | 28.2s | Wanderlust.mp3（先播4s） |
| **双击 Start**（0.5s内连按两下） | **立即打断当前策略** -> Exit（音乐同步停止） | C++ 内置检查 | - | - |

> 注：遥控器第二个功能键(bit7) 在网页虚拟遥控器里叫 **F3**、SDK 里叫 **F2**，同一物理键。

按键绑定通过 `config/config.yaml` 中 `FSM.Passive.transitions` / `FSM.Exit.transitions`
的官方**遥控器 DSL** 配置（语法见 `include/unitree_joystick_dsl.hpp`），无需改代码即可调整。

## BGM 音乐同步机制

```
State_Mimic::enter() ──发布 "start:Gangnam"──> rt/g1joystick/event ──> music_helper.py 播放
State_Mimic::exit()  ──发布 "stop:..."     ──> rt/g1joystick/event ──> music_helper.py 停止
```

- 动作**正常播完（time_end）、双击 Start 打断、姿态保护退出**都必然经过 `exit()`，音乐必然同步停止
- 延迟：事件(毫秒级) + 喇叭播放链路 ≈ 0.2~0.5s，BGM 比动作起步略晚一点，伴舞场景可接受
- BGM 起始秒数在 `music/music_helper.py` 的 `MUSIC` 字典里配 `"start"`（如从副歌 1:15 开始填 75.0），改完需重新生成 `music/cache/*.wav`（有 ffmpeg 时 helper 会自动转）
- 带 `music_lead: 4.0` 的策略（Gangnam/Video22）BGM **先播 4 秒**再开始动作，延迟期间机器人仍由官方控制。音乐通过官方 audio 服务（喇叭 RPC）播放，推流逻辑参考 tang 的 play_audio.py（3 倍速灌缓冲 + drain）
- 注意：若控制进程被 `kill -9` 强杀（不会走 exit()），音乐无法同步停止，会自然播完为止

## 安全设计

策略运行期间（各 Mimic 状态），状态机**仅有以下四个出口**，其余任何按键一律无效：

1. **双击 Start** -> Exit（最高优先级，`State_Mimic.cpp` 中插在检查队列最前；进入策略时会清零历史计数，防止残留误触发）
2. 动作超时（`time_end`；Box≈8.1s / Box1≈10.3s / Bow=6.8s / Gangnam=20.4s / Video22=67.9s / Video25=91.6s）-> Exit
3. 姿态异常（roll > 0.8 rad）-> Passive（直接趴下保护）
4. DDS 断连（lowstate 超时）-> Passive

Exit 状态会根据 IMU 姿态决定切回官方**行走模式（WALKRUN）**还是**趴下（PASSIVE）**。

另外的多层保护（模板自带，与本项目无关地独立生效）：

- 官方遥控器 `L2+A`（阻尼）等安全组合键由官方运控直接处理；官方 FSM 被切走后，
  本程序每秒复查 FSM ID，会自动跟着退出用户控制。
- 进入策略前会校验官方 FSM 切到用户控制模式（ID=1000）是否成功，失败立即回退。
- F1/F3 组合键采用「modifier 按住 + 触发键边沿」检测，避开官方舞蹈组合键
  （R1/R2/L1 系）与官方模式键（L2 系），不会冲突、不易误触。

## 目录结构

```
G1_joystick/
  main.cpp            # 入口（打印按键绑定）
  CMakeLists.txt      # 构建（unitree_sdk2 静态链接 + MNN）
  install.sh          # 编译并安装到 out/
  src/                # FSM 状态实现（State_Mimic.cpp 含双击Start打断 + 音乐事件发布）
  include/            # FSM/DDS wrapper/遥控器DSL 头文件
  config/
    config.yaml       # 多策略统一配置（含按键绑定 DSL）
    policy/mimic/     # box / box1 / bow / unistore(gangnam) / video22_fix
  music/              # BGM mp3 + cache/(预转换16k wav) + music_helper.py
  vendor/             # 自带 unitree_sdk2py + cyclonedds（部署机免 pip 安装）
  third_party/        # MNN 预编译库（aarch64/x64）
  out/                # 构建产物（bin/g1_ctrl + lib/ + config/），自包含可运行
  run.sh              # 启动脚本（同时拉起控制器和音乐伴随进程）
```

## 构建与运行

```bash
# 构建（G1 机器人本机 aarch64 直接编译；编译依赖机器人上已装的
#   libunitree_sdk2.a / boost / yaml-cpp / spdlog / fmt / eigen，见 CMakeLists.txt）
cd ~/huang/unitree-app-templates/G1_joystick
./install.sh                # 产物输出到 out/

# 运行（建议先确认机器人处于行走站立状态、遥控器已配对）
./run.sh                    # 控制器(前台的 g1_ctrl) + 音乐伴随进程(后台)
```

启动后程序进入 Passive 待机，此时用遥控器组合键触发策略即可。

## 开机自启动（systemd）

```bash
./autostart.sh            # 安装并启用开机自启动（2026-09-01 已装好）
./autostart.sh start      # 立即启动（等同 ./run.sh，由 systemd 托管）
./autostart.sh stop       # 停止（g1_ctrl + 音乐进程一并结束）
./autostart.sh restart    # 重启（改完 config.yaml 后用这个）
./autostart.sh status     # 状态 + 最近日志
./autostart.sh uninstall  # 取消自启动
journalctl -u g1-joystick -f   # 跟踪实时日志
```

- 开机后等 network-online + 15s（等官方运控/DDS 就绪）再拉起，进 Passive 待机
- 崩溃自动重启（on-failure，10s 间隔，2 分钟内最多 5 次防循环）
- **与 g1_gesture_control.service（ROS2 手势控制）同为低层控制，不能同时运行**：
  要用 gestures 时先 `./autostart.sh stop`；反之要让本服务接管时
  `sudo systemctl stop g1_gesture_control`

## 部署到其他 G1（EDU+ 29dof）

把整个 `G1_joystick` 目录拷过去直接 `./run.sh`，**无需在目标机安装任何东西**：

- 控制器：SDK 静态链接，libddsc/libMNN 已在 `out/lib`
- 音乐：python 依赖已打包在 `vendor/`（PYTHONPATH 自动生效），BGM 已预转换为
  `music/cache/*.wav`（不需要 ffmpeg）；要求目标机 python3.8（Ubuntu 20.04 出厂自带）
- 硬性条件：**29 自由度 G1**（23dof 会报 Unmatched robot type）+ 支持
  用户控制模式的新固件；音乐 RPC 走 eth0（机器人内网），无需改动

## 修改按键绑定 / 更换策略 / 换 BGM

- **改按键**：编辑 `config/config.yaml` 的 `transitions` 段，例如改成 `F2(2s) + X.on_pressed`（长按2秒），
  重启程序生效（无需编译）。DSL 支持 `+`（与）、`|`（或）、`!`（非）、`()`、
  `on_pressed/on_released`（边沿）、`LT(2s)`（长按）、摇杆轴（超阈值当按键）。
- **换策略**：把新策略的 csv/mnn/deploy.yaml 放到 `config/policy/mimic/<名字>/`，
  在 config.yaml 里加一段状态配置（照抄 Box 段，改路径），并在 `FSM._` 里注册
  `type: Mimic` 的新状态和 `transitions` 里加触发键。
- **双击 Start 的打断**是代码级实现（`src/State_Mimic.cpp` 构造函数，所有 Mimic 型
  状态共用），不受 config 控制。
- **换 BGM**：mp3 放进 `music/`，在 `music_helper.py` 的 `MUSIC` 字典加一项
  `"状态名": {"file": "xxx.mp3", "start": 0.0}`，删掉 `music/cache` 里对应 wav 让它重转。

## 注意事项

- 原 `g1_mimic_demo/app/g1/app_out/config/config.bow.yaml` 里写的
  `bow/exported/bow_clean.mnn` 在磁盘上并不存在（实际文件是 `policy_bow.mnn`），
  本项目的 Bow 配置已修正指向 `policy_bow.mnn`。原项目该问题未动。
- 遥控器数据来自 `rt/lowstate` 的 `wireless_remote` 字段（40 字节 REMOTE_DATA_RX），
  由官方系统转发，实体遥控器和 `g1_virtual_remote` 网页虚拟遥控器发布的按键都会
  到达这里（同时只能有一个遥控源在发布，否则会互相覆盖）。
- 本项目运行时会向 `rt/user_lowcmd` 发布指令，**不要与其他低层控制程序同时运行**。
- video22_fix 动作 67.9 秒较长，中途双击 Start 打断时音乐也会同步停止。
