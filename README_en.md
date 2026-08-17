# G1-MOTION

**Full-pipeline open-source workflow for G1 robot motion intelligence: from video to real-robot deployment**

[中文](README.md) | **English**

---

## 1. Introduction

G1-MOTION is an open-source repository covering the complete "motion intelligence" pipeline for the Unitree G1 humanoid robot — from a human action video to a deployable motion policy on the real robot:

```
Video → Pose extraction (GVHMR) → Retargeting (GMR) → Data conversion (pkl→csv, 30Hz→60Hz)
     → Mimic RL training (IsaacLab / whole_body_tracking) → Export (pt→onnx→mnn)
     → Simulation validation (IsaacSim / MuJoCo) → Real-robot deployment (unitree-app-templates)
```

It integrates 7 sub-projects plus all training/inference data, forming a reproducible, hackable end-to-end workflow.

## 2. Repository Structure & Pipeline

| Directory | Stage | Description |
|---|---|---|
| `GVHMR/` | ① Video pose extraction | World-grounded human motion recovery (gravity-view), outputs SMPL-X pose |
| `GMR/` | ② Motion retargeting | General motion retargeting, maps human pose onto the G1 robot |
| `IsaacLab/` | ④ Mimic training base | NVIDIA Isaac Lab framework (incl. isaaclab_mimic) |
| `whole_body_tracking/` | ④ Training task / ⑦ IsaacSim validation | G1 whole-body tracking RL task (rsl_rl), incl. motion artifacts |
| `rl_sar/` | ⑧ MuJoCo simulation (run trained policies) | Unitree Sim2Real simulation & deployment framework |
| `CSVEditor/` | Motion polishing | G1 motion data visualization & refinement tool (MuJoCo preview, curve editing) |
| `train_data/` | Data | All data: csv / NPY / pt / onnx / MNN / pkl / videos |
| `unitree-app-templates/` | ③ Data processing for deploy / ⑨ Real-robot deployment | Unitree official deployment architecture (`g1_mimic_demo`), the final stage of the pipeline |

## 3. Environment Requirements & Setup

The following operations - except ⑨ real-robot deployment - are performed on a **5090 host** (Ubuntu + NVIDIA GPU); step ⑨ runs on the **robot secondary-development edition**.

| Purpose | Recommended env | Notes |
|---|---|---|
| GVHMR pose extraction | see `GVHMR/docs/INSTALL.md` | Python + PyTorch + pytorch3d; weights see §5 |
| GMR retargeting | `GMR/requirements.txt` | requires SMPL-X body models (see §5) |
| IsaacLab / training | conda env `env_isaaclab` | install extensions via `./isaaclab.sh -i` inside `IsaacLab/`, requires NVIDIA Isaac Sim |
| onnx inspection / MNN conversion | `env_isaaclab` | includes `onnx`, `MNN`, `mnnconvert` |
| onnxruntime validation | conda env `teleopit` | includes `onnxruntime` |
| MuJoCo simulation | rl_sar build output | see `rl_sar/build.sh` |
| Data processing for deploy / ⑨ real-robot deployment | robot secondary-dev edition (ARM64 Ubuntu) + Docker ARM64 builder | see `unitree-app-templates/g1_mimic_demo/README_zh.md`; build with `./install.sh` inside `deploy_template`, or cross-compile via `docker_build_arm64.sh` |

> Each sub-project keeps its original README / install docs — follow those as authoritative. Paths on your host must be adjusted.

## 4. G1 Reinforcement Learning Full Workflow

> Recommended flow; paths below are repo-relative — adjust to your environment.

### ① Video Pose Extraction — GVHMR

```bash
cd GVHMR
# single video (-s: static camera, skip visual odometry)
python tools/demo/demo.py --video=<your_video_path> -s
# or process a whole folder
python tools/demo/demo_folder.py -f <input_folder> -d <output_folder> -s
```

Outputs SMPL-X pose results (e.g. `outputs/demo/<video>/hmr4d_results.pt`) for the next step.

### ② Motion Retargeting — GMR

```bash
cd GMR
python scripts/gvhmr_to_robot.py \
    --gvhmr_pred_file <the .pt from step ①> \
    --robot unitree_g1 \
    --save_path <robot_motion.pkl>
```

> Note: adjust paths to yours! `--robot` choices are listed in `GMR/scripts/gvhmr_to_robot.py`.

### ③ Data Conversion (.pkl→.csv, csv 30Hz→60Hz)

Converts GMR output into the data format expected by Unitree's official deployment architecture.

```bash
# pkl → csv (30Hz, for beyondmimic)
cd GMR
python scripts/batch_gmr_pkl_to_csv.py --folder <folder containing GMR output pkl>

# csv 30Hz → 60Hz (deployment runtime requires 60Hz)
cd train_data/models_data/csv
python resample_csv_generic.py <input_30hz.csv> <output_60hz.csv> --orig-hz 30 --target-hz 60
python check_csv_hz.py <output_60hz.csv>   # verify fps
```

> Note: adjust paths to yours! `train_data/models_data/csv/` ships 30Hz/60Hz samples for every video.

### ④ Mimic Training

#### Data conversion (csv→npz)

```bash
# requires Isaac Sim running / run inside the IsaacLab env
cd whole_body_tracking
python scripts/csv_to_npz.py \
    --input_file train_data/models_data/csv/<video>_60hz.csv \
    --input_fps 60 \
    --output_name train_data/models_data/NPY/<video>_60hz.npz \
    --output_fps 60
```

#### Training (pt)

```bash
cd whole_body_tracking
python scripts/rsl_rl/train.py \
    --task=Tracking-Flat-G1-Wo-State-Estimation-v0 \
    --num_envs=4096 \
    --logger wandb \
    --log_project_name <your wandb project> \
    --wandb_path <your registry_name>
```

> Note: if you don't know the `--registry_name` argument (e.g. `3035202256-asana/csv_to_npz/motion_video5:v0`), ask an AI.
> Checkpoints (`model_XXXX.pt`) are saved under `whole_body_tracking/logs/rsl_rl/` for the next step.

### ⑤ Data Conversion (pt→onnx)

Export a "clean" MLP ONNX from a checkpoint using `train_data/models_data/export_bow_clean_onnx.py`:

```bash
# run from the repo root, inside an env with torch/onnx (e.g. conda activate env_isaaclab)
python train_data/models_data/export_bow_clean_onnx.py \
    --checkpoint whole_body_tracking/logs/rsl_rl/<run>/model_XXXX.pt \
    --output train_data/models_data/onnx/<video>_clean.onnx
```

> Note: adjust paths to yours!

**Expected output:**

```
inputs:  [('obs', [1, 154])]
outputs: [('actions', [1, 29])]
nodes: 9, ops: {'Sub': 1, 'Div': 1, 'Gemm': 4, 'Elu': 3}
```

> Detailed constraints (why the action library must not be baked in, normalization formula, etc.) are in `train_data/models_data/ONNX_MNN_转换流程.md` (Chinese).

### ⑥ Data Conversion (onnx→mnn) + MNN/ONNX Consistency Check

```bash
# run from the repo root, inside an env with MNN/mnnconvert (e.g. conda activate env_isaaclab)
python train_data/models_data/onnx_to_mnn.py \
    train_data/models_data/onnx/<video>_clean.onnx \
    train_data/models_data/MNN/<video>_clean.mnn
```

**Verify MNN matches ONNX:**

**3a. Save ONNX reference outputs**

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

**3b. Run the same inputs on MNN and compare**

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

> Note: do NOT add `--fp16` during conversion (it introduces ~2e-2 error). Full procedure and pitfalls: `train_data/models_data/ONNX_MNN_转换流程.md`.

### ⑦ Simulation Validation — IsaacSim

```bash
cp train_data/models_data/NPY/<video>_60hz.npz whole_body_tracking/artifacts/<video>_60hz.npz
cd whole_body_tracking
python scripts/rsl_rl/play.py \
    --task=Tracking-Flat-G1-Wo-State-Estimation-v0 \
    --num_envs=2 \
    --wandb_path=<your wandb run path> \
    --motion_file artifacts/<video>_60hz.npz
```

> Note: adjust paths to yours! `whole_body_tracking/artifacts/` ships `motion.npz` for every video.

### ⑧ Simulation Validation — MuJoCo

Add a simulation policy for your video under `rl_sar/policy/g1` (reference existing policies, e.g. `whole_body_tracking/1307/`):

```bash
cd rl_sar/policy/g1
# e.g. add a policy for video16:
#   onnx: train_data/models_data/onnx/video16_clean.onnx
#   csv:  train_data/models_data/csv/video16_60hz.csv
# Reference existing implementations; document which keyboard key runs the policy
```

> Note: reference the existing policies under `rl_sar/policy/g1/`; the control key is documented in the corresponding policy README/notes.

### ⑨ G1 Deployment Full Workflow

The following steps are performed on the **robot (secondary-development edition)**.

**Deployment project directories**

```bash
cd unitree-app-templates/g1_mimic_demo/deploy_template/config/policy/mimic
# create your own policy folder following the unistore structure:
mkdir -p box/exported box/params
```

**Move the validated files into place**

```bash
# e.g. into your policy folder:
#   box/exported/policy.mnn, policy.onnx
#   box/params/<motion>.csv, deploy.yaml
# deploy.yaml can be adapted from unistore's params/deploy.yaml
```

**Point `deploy_template/config/config.yaml` at your policy**

```yaml
FSM:
  Mimic:
    fps: 60
    motion_file: config/policy/mimic/box/params/<motion>.csv
    policy_dir: config/policy/mimic/box/
    policy_file: config/policy/mimic/box/exported/policy.mnn
    time_start: 0.0
    time_end: <CSV rows / 60>
```

**Build**

```bash
cd unitree-app-templates/g1_mimic_demo/deploy_template
./install.sh
```

**Run**

```bash
cd unitree-app-templates/g1_mimic_demo/deploy_template
./run_g1_ctrl.sh
```

## 5. Obtaining Large / Licensed Assets

The following files are **not distributed** in this repo because they are large or license-protected. Obtain them before using the corresponding stage:

| Location | Content | How to obtain |
|---|---|---|
| `GVHMR/inputs/` | Pretrained weights (gvhmr/hmr2/vitpose/yolo), SMPL/SMPL-X body models, datasets | see `GVHMR/inputs/README.md`; SMPL-family models require registration at [SMPL](https://smpl.is.tue.mpg.de/) / [SMPL-X](https://smpl-x.is.tue.mpg.de/) |
| `GMR/assets/body_models/` | SMPL-X body models (~2GB) | see `GMR/assets/body_models/README.md` |
| `IsaacLab/` | `lightwheel_bedroom` scene `Bed002.usd` (122MB, exceeds GitHub file limit) | from the [NVIDIA Isaac Lab repo](https://github.com/isaac-sim/IsaacLab) |
| `rl_sar/` | inference runtime (libtorch), build outputs | build yourself via `rl_sar/build.sh` |
| `whole_body_tracking/logs/` `wandb/` | training logs, wandb runs (not distributed) | regenerate by training |

> Each sub-project retains its original LICENSE / README. Put downloaded weights back into the original directory structure.

## 6. License

- The top-level of this repo (integration, docs, CSVEditor) is under the **MIT License** — see `LICENSE`.
- Each sub-project retains its own original license:
  - `GMR/` — MIT
  - `whole_body_tracking/` — MIT (Isaac Lab)
  - `rl_sar/` — Apache-2.0
  - `IsaacLab/` — BSD-3-Clause (plus `LICENSE-mimic`)
  - `unitree-app-templates/` — BSD-3-Clause
  - `GVHMR/` — Zhejiang University 3D Vision Group copyright reserved (custom license, see `GVHMR/LICENSE`)
- `train_data/` is training/inference data, provided as-is.

## 7. Acknowledgements

This repository integrates the following excellent open-source projects — many thanks to their developers:

- [GVHMR: World-Grounded Human Motion Recovery](https://zju3dv.github.io/gvhmr) (Zhejiang University)
- [General Motion Retargeting (GMR)](https://github.com/YanjieZe/general_motion_retargeting)
- [NVIDIA Isaac Lab](https://github.com/isaac-sim/IsaacLab)
- [rl_sar: Unitree Sim-to-Real RL](https://github.com/unitreerobotics/rl_sar)
- [Unitree app templates](https://github.com/unitreerobotics/unitree-app-templates)
- [CSVEditor (G1 Pro Editor)](CSVEditor/README.md) - the built-in G1 motion data visualization & refinement tool

Thanks also to the open-source technologies and data used across this workflow:

- Simulation & training: [MuJoCo](https://mujoco.org), [PyTorch](https://pytorch.org), [pytorch3d](https://github.com/facebookresearch/pytorch3d), [rsl_rl](https://github.com/leggedrobotics/rsl_rl), [Weights & Biases](https://wandb.ai), [DPVO](https://github.com/princeton-vl/DPVO)
- Body models & motion data: [SMPL-X](https://smpl-x.is.tue.mpg.de/) / [SMPL](https://smpl.is.tue.mpg.de/), [AMASS](https://amass.is.tue.mpg.de/), [LAFAN1](https://github.com/ubisoft/ubisoft-laforge-animation-dataset)
- Model deployment: [ONNX](https://onnx.ai) / [ONNX Runtime](https://onnxruntime.ai/), [MNN](https://github.com/alibaba/MNN)
- Desktop tooling: [PyQt5](https://www.riverbankcomputing.com/software/pyqt/), [pyqtgraph](https://www.pyqtgraph.org/), [librosa](https://librosa.org/)

## 8. Disclaimer

> **⚠️ WARNING**: This repository involves deploying motion policies on the real Unitree G1 robot, which is a high-risk operation.
>
> **We assume NO liability for any robot hardware damage or other losses caused by using any policy, code, or data provided in this repository.**
>
> **Always complete simulation validation (IsaacSim / MuJoCo) and verify that every configuration is correct BEFORE deploying on the real robot!**
