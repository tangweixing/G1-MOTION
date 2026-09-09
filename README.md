# G1-MOTION

**G1 机器人动作智能全流程：从视频到真机部署的完整开源工作流**

[**English**](README_en.md) | **中文**

---

## 1. 项目简介

G1-MOTION 是一个面向宇树 Unitree G1 机器人的「动作智能」全流程开源仓库，覆盖从一段人类动作视频到真机执行动作策略的完整链路：

```
视频 → 姿态提取(GVHMR) → 姿态重定向(GMR) → 数据转化(pkl→csv、30Hz→60Hz)
    → mimic 强化学习训练(IsaacLab/whole_body_tracking) → 导出(pt→onnx→mnn)
    → 仿真验证(IsaacSim / MuJoCo) → 真机部署(unitree-app-templates)
```

仓库集成了 7 个子项目，并附带全部训练/推理数据，是一份可直接复现、二次开发的完整工作流。

## 2. 目录结构与流水线

| 目录 | 阶段 | 说明 |
|---|---|---|
| `GVHMR/` | ① 视频姿态提取 | 世界坐标人体运动恢复（重力视角），输出 SMPL-X 姿态 |
| `GMR/` | ② 姿态映射重定位 | 通用运动重定向，把人体姿态映射到 G1 机器人 |
| `IsaacLab/` | ④ mimic 训练基座 | NVIDIA Isaac Lab 仿真框架（含 isaaclab_mimic） |
| `whole_body_tracking/` | ④ 训练任务 / ⑦ 仿真验证 | G1 全身动作跟踪 RL 任务（rsl_rl），含运动数据 artifacts |
| `rl_sar/` | ⑧ MuJoCo 仿真验证（运行已训练策略） | Unitree 的 Sim2Real 仿真验证与部署框架 |
| `CSVEditor/` | 动作精修 | G1 动作数据可视化与精修工具（MuJoCo 预览、曲线编辑、One Euro 全局稳定、全局时间拉伸） |
| `train_data/` | 数据 | 全部数据：csv / NPY / pt / onnx / MNN / pkl / 视频 |
| `unitree-app-templates/` | ③ 部署架构数据处理 / ⑨ 真机部署 | 适配宇树官方部署架构（g1_mimic_demo），全流程终点；另含 `G1_joystick` 遥控器多策略控制器与 `G1_teach_motion` 示教录制回放工具 |

## 3. 环境要求与搭建

以下操作除 ⑨ 真机部署外，均在 **5090 主机**（Ubuntu + NVIDIA GPU）上进行；⑨ 在**机器人二次开发版**上进行。

| 用途 | 推荐环境 | 说明 |
|---|---|---|
| GVHMR 姿态提取 | 参考 `GVHMR/docs/INSTALL.md` | Python + PyTorch + pytorch3d；模型权重见「5. 权重获取」 |
| GMR 重定向 | `GMR/requirements.txt` | 需 SMPL-X body models（见「5. 权重获取」） |
| IsaacLab / 训练 | conda 环境 `env_isaaclab` | `IsaacLab/` 内 `./isaaclab.sh -i` 安装扩展，配合 NVIDIA Isaac Sim |
| onnx 检查 / MNN 转换 | `env_isaaclab` | 含 `onnx`、`MNN`、`mnnconvert` |
| onnxruntime 验证 | conda 环境 `teleopit` | 含 `onnxruntime` |
| MuJoCo 仿真 | `rl_sar` 编译产物 | 见 `rl_sar/build.sh` |
| 部署架构数据处理 / ⑨ 真机部署 | 机器人二次开发版（ARM64 Ubuntu）+ Docker ARM64 构建器 | 见 `unitree-app-templates/g1_mimic_demo/README_zh.md`；`deploy_template` 内 `./install.sh` 编译，或用 `docker_build_arm64.sh` 交叉编译 |

> 各子项目均保留其原始 README / 安装文档，请以其为准。路径中的主机名、绝对路径需按你的环境修改。

## 4. G1 强化学习全流程

> 以下操作为推荐流程，路径均以本仓库为准，请按实际情况修改为对应路径。

### ① 视频提取姿态 — GVHMR

```bash
cd GVHMR
# 单视频（-s 表示静态相机，跳过视觉里程计）
python tools/demo/demo.py --video=<你的视频路径> 
# 或批量处理整个文件夹
python tools/demo/demo_folder.py -f <input_folder> -d <output_folder> 
```

输出为 SMPL-X 姿态结果（如 `outputs/demo/<video>/hmr4d_results.pt`），供下一步重定向使用。

### ② 姿态映射重定位 — GMR

```bash
cd GMR
python scripts/gvhmr_to_robot.py \
    --gvhmr_pred_file <上一步输出的 .pt> \
    --robot unitree_g1 \
    --save_path <robot_motion.pkl>
```

> 注意：路径修改为对应的路径！`--robot` 可选列表见 `GMR/scripts/gvhmr_to_robot.py`。

### ③ 数据格式转化及处理（.pkl→.csv、csv 30Hz→60Hz）

这一步把 GMR 结果转成适配宇树官方部署架构的数据格式。

```bash
# pkl → csv（30Hz，专为 beyondmimic 生成）
cd GMR
python scripts/batch_gmr_pkl_to_csv.py --folder <GMR 输出 pkl 所在文件夹>

# csv 30Hz → 60Hz（部署运行时要求 60Hz）
cd train_data/models_data/csv
python resample_csv_generic.py <input_30hz.csv> <output_60hz.csv> --orig-hz 30 --target-hz 60
python check_csv_hz.py <output_60hz.csv>   # 校验帧率
```

> 注意：路径修改为对应的路径！`train_data/models_data/csv/` 中已附带各视频的 30Hz/60Hz 样例。

### ④ mimic 训练

#### 数据格式转化及处理（csv→npz）

```bash
# 需先启动 Isaac Sim / 在 IsaacLab 环境中运行
cd whole_body_tracking
python scripts/csv_to_npz.py \
    --input_file train_data/models_data/csv/<video>_60hz.csv \
    --input_fps 60 \
    --output_name train_data/models_data/NPY/<video>_60hz.npz \
    --output_fps 60
```

#### 执行训练（pt）

```bash
cd whole_body_tracking
python scripts/rsl_rl/train.py \
    --task=Tracking-Flat-G1-Wo-State-Estimation-v0 \
    --num_envs=4096 \
    --logger wandb \
    --log_project_name <你的 wandb 项目> \
    --wandb_path <你的 registry_name>
```

> 注意：如果这个 `--registry_name`（例如 `3035202256-asana/csv_to_npz/motion_video5:v0`）参数不知道可以询问 AI。
> 训练 checkpoint（`model_XXXX.pt`）会保存到 `whole_body_tracking/logs/rsl_rl/` 下，供下一步导出。

### ⑤ 数据格式转化及处理（pt→onnx）

用 `train_data/models_data/export_bow_clean_onnx.py` 将训练 checkpoint 导出为「干净」的 MLP ONNX：

```bash
# 在含 torch/onnx 的环境中（如 conda activate env_isaaclab），于仓库根目录执行
python train_data/models_data/export_bow_clean_onnx.py \
    --checkpoint whole_body_tracking/logs/rsl_rl/<run>/model_XXXX.pt \
    --output train_data/models_data/onnx/<video>_clean.onnx
```

> 注意：路径修改为对应的路径！

**预期看到：**

```
inputs:  [('obs', [1, 154])]
outputs: [('actions', [1, 29])]
nodes: 9, ops: {'Sub': 1, 'Div': 1, 'Gemm': 4, 'Elu': 3}
```

> 详细约束（为什么不能直接烘焙动作库、归一化公式等）见 `train_data/models_data/ONNX_MNN_转换流程.md`。

### ⑥ 数据格式转化及处理（onnx→mnn）+ 验证 MNN 与 ONNX 一致

```bash
# 在含 MNN/mnnconvert 的环境中（如 conda activate env_isaaclab），于仓库根目录执行
python train_data/models_data/onnx_to_mnn.py \
    train_data/models_data/onnx/<video>_clean.onnx \
    train_data/models_data/MNN/<video>_clean.mnn
```

**验证 MNN 与 ONNX 一致**（以下引用喂给 AI 验证）：

**3a. 保存 ONNX 参考输出**

```bash
/home/zhoulin/miniconda3/envs/teleopit/bin/python << 'EOF'
import numpy as np, onnxruntime as ort
sess = ort.InferenceSession('/tmp/video4_clean.onnx', providers=['CPUExecutionProvider'])
np.random.seed(42)
ins = np.random.randn(5, 1, 154).astype(np.float32)
outs = np.array([sess.run(['actions'], {'obs': o})[0] for o in ins])
np.savez('/tmp/verify_video4.npz', inputs=ins, outputs=outs)
print('ONNX reference saved')
EOF
```

**3b. MNN 跑同样输入，对比**

```bash
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python << 'EOF'
import MNN, numpy as np
data = np.load('/tmp/verify_video4.npz')
interp = MNN.Interpreter('/tmp/video4_clean.mnn')
sess = interp.createSession()
inp = interp.getSessionInput(sess)
out = interp.getSessionOutput(sess)
max_diff = 0.0
for i in range(len(data['inputs'])):
    obs = data['inputs'][i]
    t = MNN.Tensor((1,154), MNN.Halide_Type_Float, obs, MNN.Tensor_DimensionType_Caffe)
    inp.copyFrom(t)
    interp.runSession(sess)
    r = MNN.Tensor((1,29), MNN.Halide_Type_Float, np.zeros((1,29),dtype=np.float32), MNN.Tensor_DimensionType_Caffe)
    out.copyToHostTensor(r)
    max_diff = max(max_diff, np.abs(data['outputs'][i] - r.getNumpyData()).max())
print(f'MNN vs ONNX max diff: {max_diff:.2e} -> {"OK" if max_diff < 1e-4 else "MISMATCH"}')
EOF
```

> 注意：转换不要加 `--fp16`（会引入 ~2e-2 精度损失）。完整流程与常见坑见 `train_data/models_data/ONNX_MNN_转换流程.md`。

### ⑦ 仿真验证 — IsaacSim

```bash
cp train_data/models_data/NPY/<video>_60hz.npz whole_body_tracking/artifacts/<video>_60hz.npz
cd whole_body_tracking
python scripts/rsl_rl/play.py \
    --task=Tracking-Flat-G1-Wo-State-Estimation-v0 \
    --num_envs=2 \
    --wandb_path=<你的 wandb 运行路径> \
    --motion_file artifacts/<video>_60hz.npz
```

> 注意：路径修改为对应的路径！`whole_body_tracking/artifacts/` 已附带各视频的 `motion.npz`。

### ⑧ 仿真验证 — MuJoCo

在 `rl_sar/policy/g1` 下添加对应视频的仿真策略（参考已有策略，如 `whole_body_tracking/1307/`）：

```bash
cd rl_sar/policy/g1
# 例如为 video16 添加策略：
#   onnx: train_data/models_data/onnx/video16_clean.onnx
#   csv:  train_data/models_data/csv/video16_60hz.csv
# 配置参考已有实现，并在策略内告知你用来执行策略的键盘按键
```

> 注意：配置请参考 `rl_sar/policy/g1/` 中已有策略实现；键盘控制按键见对应策略的 README/说明。

### ⑨ G1 部署动作策略全流程

以下操作均在**机器人二次开发版**上进行。

**部署项目目录**

```bash
cd unitree-app-templates/g1_mimic_demo/deploy_template/config/policy/mimic
# 按 unistore 的目录结构创建自己的动作策略文件夹（box）：
mkdir -p box/exported box/params
```

**将训练验证好的文件移动到对应位置**

```bash
# 放入自己的策略文件夹，例如：
#   box/exported/policy.mnn, policy.onnx
#   box/params/<motion>.csv, deploy.yaml
# deploy.yaml 可以参考 unistore 的 params/deploy.yaml 修改
```

**修改 `deploy_template/config/config.yaml` 指定自己的动作策略**

```yaml
FSM:
  Mimic:
    fps: 60
    motion_file: config/policy/mimic/box/params/<motion>.csv
    policy_dir: config/policy/mimic/box/
    policy_file: config/policy/mimic/box/exported/policy.mnn
    time_start: 0.0
    time_end: <CSV 行数 / 60>
```

**执行编译**

```bash
cd unitree-app-templates/g1_mimic_demo/deploy_template
./install.sh
```

**执行策略**

```bash
cd unitree-app-templates/g1_mimic_demo/deploy_template
./run_g1_ctrl.sh
```

> `deploy_template/config/policy/mimic/` 下已附带多个已训练验证的动作策略（box / bow / LeftPunch / RightPunch_fix / Kungfu3_fix / jixiewu1_fix / jixiewu2_fix / su / video9~28_fix 等），换策略只需按上面的方式修改 `config.yaml` 中 `FSM.Mimic` 的三个路径和 `time_end`。

### ⑨+ 进阶部署工具

- **遥控器多策略控制器 — `unitree-app-templates/G1_joystick/`**：从 g1_mimic_demo 剥离的独立项目，「一个二进制 + 一份配置」，通过官方遥控器组合键（如 `F1+Y` 拳击、`↑+X` 功夫）选择并运行 16 个 mimic 策略，支持 BGM 与动作同起同停、双击 Start 立即打断、姿态/DDS 断连多重保护、systemd 开机自启动。自带 MNN/SDK 运行时，整个目录拷到 29-DoF G1 上直接 `./run.sh` 即可。详见 [G1_joystick/README.md](unitree-app-templates/G1_joystick/README.md)。
- **示教录制回放工具 — `unitree-app-templates/G1_teach_motion/`**：不依赖手机 App 的 G1 动作录制/示教/回放工具。录制采 `rt/lowstate`（500Hz）、回放走 `rt/arm_sdk`（与官方同源），`teach` 零力矩拖动示教、`record` 翻录 App 内置动作、`play` 回放（支持 `--loop` / `--speed` 变速）、`convert` 转官方 `motion.seq` 格式。详见 [G1_teach_motion/README_zh.md](unitree-app-templates/G1_teach_motion/README_zh.md)。

## 5. 大文件 / 许可资产获取说明

以下文件因体积大或受许可协议保护，**未随仓库分发**，使用对应阶段前请先获取：

| 位置 | 内容 | 获取方式 |
|---|---|---|
| `GVHMR/inputs/` | 预训练权重（gvhmr/hmr2/vitpose/yolo）、SMPL/SMPL-X body models、数据集 | 见 `GVHMR/inputs/README.md`；SMPL 系模型需在 [SMPL](https://smpl.is.tue.mpg.de/) / [SMPL-X](https://smpl-x.is.tue.mpg.de/) 官网注册下载 |
| `GMR/assets/body_models/` | SMPL-X body models（约 2GB） | 见 `GMR/assets/body_models/README.md` |
| `IsaacLab/` | `lightwheel_bedroom` 场景 `Bed002.usd`（122MB，超出 GitHub 单文件限制） | 从 [NVIDIA Isaac Lab 官方仓库](https://github.com/isaac-sim/IsaacLab) 获取 |
| `rl_sar/` | libtorch 等推理运行时、构建产物 | 按 `rl_sar/build.sh` 自行编译获取 |
| `whole_body_tracking/logs/` `wandb/` | 训练日志、wandb 运行数据（未分发） | 重新训练生成 |

> 各子项目均保留其原始 LICENSE / README。模型权重下载后按原目录结构放入对应文件夹即可。

## 6. 许可证

- 本仓库顶层（整合、文档、CSVEditor）采用 **MIT License**，见 `LICENSE`。
- 各子项目保留其各自原始许可证：
  - `GMR/` — MIT
  - `whole_body_tracking/` — MIT（Isaac Lab）
  - `rl_sar/` — Apache-2.0
  - `IsaacLab/` — BSD-3-Clause（另含 `LICENSE-mimic`）
  - `unitree-app-templates/` — BSD-3-Clause
  - `GVHMR/` — 浙江大学 3D 视觉组保留版权（自定义协议，见 `GVHMR/LICENSE`）
- `train_data/` 为训练/推理数据，随仓库以原样提供。

## 7. 致谢

本仓库整合了以下优秀开源项目，感谢各项目开发者：

- [GVHMR: World-Grounded Human Motion Recovery](https://zju3dv.github.io/gvhmr)（Zhejiang University）
- [General Motion Retargeting (GMR)](https://github.com/YanjieZe/general_motion_retargeting)
- [NVIDIA Isaac Lab](https://github.com/isaac-sim/IsaacLab)
- [rl_sar: Unitree Sim-to-Real RL](https://github.com/unitreerobotics/rl_sar)
- [Unitree app templates](https://github.com/unitreerobotics/unitree-app-templates)
- [CSVEditor（G1 Pro Editor）](CSVEditor/README.md) - 本仓库内置的 G1 动作数据可视化与精修工具（含 MuJoCo 预览、One Euro 全局稳定、全局时间拉伸等一键处理）

另含两个本仓库自主开发的部署侧工具：

- [G1_joystick](unitree-app-templates/G1_joystick/README.md) — 官方遥控器多策略控制器（组合键切换策略 + BGM 同步 + 安全打断）
- [G1_teach_motion](unitree-app-templates/G1_teach_motion/README_zh.md) — G1 拖动示教 / 录制 / 回放工具（无需手机 App）

同时感谢本仓库各环节依赖、使用的开源技术与数据：

- 仿真与训练：[MuJoCo](https://mujoco.org)、[PyTorch](https://pytorch.org)、[pytorch3d](https://github.com/facebookresearch/pytorch3d)、[rsl_rl](https://github.com/leggedrobotics/rsl_rl)、[Weights & Biases](https://wandb.ai)、[DPVO](https://github.com/princeton-vl/DPVO)
- 人体模型与动作数据：[SMPL-X](https://smpl-x.is.tue.mpg.de/) / [SMPL](https://smpl.is.tue.mpg.de/)、[AMASS](https://amass.is.tue.mpg.de/)、[LAFAN1](https://github.com/ubisoft/ubisoft-laforge-animation-dataset)
- 模型部署：[ONNX](https://onnx.ai) / [ONNX Runtime](https://onnxruntime.ai/)、[MNN](https://github.com/alibaba/MNN)
- 桌面工具：[PyQt5](https://www.riverbankcomputing.com/software/pyqt/)、[pyqtgraph](https://www.pyqtgraph.org/)、[librosa](https://librosa.org/)

## 8. 免责声明

> **⚠️ 警告**：本仓库涉及 Unitree G1 真机动作策略部署，属于高风险操作。
>
> **对于使用本仓库提供的任何策略、代码或数据所导致的机器硬件损坏或其他损失，本仓库概不负责。**
>
> **请务必在仿真验证（IsaacSim / MuJoCo）完成、且各项配置确认正确的情况下，再进行实机部署！**
