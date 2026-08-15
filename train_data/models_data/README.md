# G1 Mimic 策略部署工具集

面向 Unitree G1 + `g1_mimic_demo` 部署模板的策略上线工具。
覆盖从训练 checkpoint 到机器人运行的完整链路。

## 目录结构

```
models_data/
├── csv/                          # 动作 CSV（60Hz 采样）
│   ├── G1_gangnam_style_V01.bvh_60hz.csv   # 江南style 参考动作
│   ├── bow_60hz.csv                         # 鞠躬 参考动作
│   ├── bow.csv                              # 鞠躬原始 CSV（30Hz，未重采样）
│   ├── check_csv_hz.py                      # CSV 采样率/时长检查工具
│   ├── convert_bow_to_60hz.py               # 30Hz -> 60Hz 重采样
│   └── resample_csv.py
├── onnx/                         # 训练导出的 ONNX（原版，可能含烘焙动作）
│   └── policy_bow.onnx
├── MNN/                          # 部署用 MNN 模型
│   └── policy_bow.mnn
├── NPY/                          # 训练用 NPZ 动作库
├── video*.pkl                    # 原始动捕数据
├── export_bow_clean_onnx.py      # checkpoint -> 干净 MLP ONNX 导出脚本
└── ONNX_MNN_转换流程.md           # 完整流程文档（重点）
```

## 核心文档

**[`ONNX_MNN_转换流程.md`](./ONNX_MNN_转换流程.md)** -- 转换部署的完整 7 步流程：

1. 诊断现有 ONNX 是否兼容 runtime
2. 找到源 checkpoint（对比权重）
3. 重新导出干净 MLP ONNX
4. 验证 ONNX 输出一致
5. 转 MNN（fp32）
6. 部署到机器人
7. 跑起来验证

末尾附**常见坑总结表**、**环境速查表**、**文件位置参考**。

## 关键约束

`g1_mimic_demo` 的 `MNNRunner` runtime（`deploy_template/include/isaaclab/algorithms/algorithms.h`）对模型接口有硬性约束：

| 约束 | 要求 |
|---|---|
| 输入 | 只能 1 个：`obs [1, 154]` |
| 输出 | 只能 1 个：`actions [1, 29]` |
| obs 维度 | 154 = motion_command(58) + motion_anchor_ori_b(6) + base_ang_vel(3) + joint_pos_rel(29) + joint_vel_rel(29) + last_action(29) |

**❌ 不能直接用** `whole_body_tracking.export_motion_policy_as_onnx` 或 Teleopit `include_motion_labels=True` 导出的 ONNX--它们烘焙了动作库（`time_step` 输入 + 7 输出 + `GatherND` 算子），runtime 跑不了。

## 快速上手（加新动作）

假设训练好了一个新动作 `wave`，checkpoint 在 `/path/to/wave.pt`：

```bash
# 1. 导出干净 ONNX（env_isaaclab 环境）
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python \
  export_bow_clean_onnx.py \
  --checkpoint /path/to/wave.pt \
  --output /tmp/policy_wave_clean.onnx

# 2. 验证（与原 ONNX 对比，diff 应 < 1e-5）
#    详见流程文档第 4 步

# 3. 转 MNN（fp32，不要 --fp16）
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/mnnconvert -f ONNX \
  --modelFile /tmp/policy_wave_clean.onnx \
  --MNNModel /tmp/policy_wave.mnn

# 4. 检查 CSV 时长
python3 csv/check_csv_hz.py csv/wave_60hz.csv

# 5. 部署到机器人（同步 config/ 和 out/config/ 两个目录）
#    - 上传 policy_wave.mnn / .onnx 到 bow/exported/（或新建 wave/exported/）
#    - 上传 wave_60hz.csv 到 params/
#    - 拷 gangnam 的 deploy.yaml 到 wave/params/（29-DOF G1 接口契约通用）
#    - 改 config.yaml 的 FSM.Mimic 段指向 wave

# 6. 跑
ssh unitree@192.168.4.53
bash /home/unitree/huang/unitree-app-templates/g1_mimic_demo/deploy_template/run_g1_ctrl.sh
# 按 s 进 Mimic，按 q 退出
```

## deploy.yaml 复用原则

**gangnam 的 deploy.yaml 可以原样复用给任何同框架新动作**，因为里面是"机器人 + 训练框架"的接口契约：

| 字段 | 性质 | 能否复用 |
|---|---|---|
| `joint_ids_map`, `step_dt` | 机器人属性 | ✅ |
| `stiffness`, `damping` | 机器人 PD 增益 | ✅ |
| `default_joint_pos` | 机器人标称位姿 | ✅ |
| `actions.scale/offset` | 训练框架归一化 | ✅（同框架时） |
| `observations.*` | 观测空间结构 | ✅（同框架时） |

**每次只改 `config.yaml` 的 4 个值**：`motion_file`、`policy_dir`、`policy_file`、`time_start/time_end`。

**前提**：同机器人（G1 29-DOF）+ 同训练框架（`whole_body_tracking`）+ ONNX 干净导出。

## 环境依赖

| 环境 | 路径 | 用途 |
|---|---|---|
| `env_isaaclab` | `/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python` | onnx 加载、MNN 转换、torch checkpoint |
| `teleopit` | `/home/zhoulin/miniconda3/envs/teleopit/bin/python` | onnxruntime 推理验证 |

```bash
# 装过 MNN（在 env_isaaclab）
pip install MNN   # 提供 mnnconvert 命令
```

## 机器人访问

- 地址：`unitree@192.168.4.53`（密码 `123`）
- 部署模板：`/home/unitree/huang/unitree-app-templates/g1_mimic_demo/deploy_template/`
- runtime 读的是 `deploy_template/out/config/`（不是 `config/`）
- 启动脚本：`deploy_template/run_g1_ctrl.sh` -> `out/bin/g1_ctrl -n eth0`

## 相关代码位置（机器人侧）

- `deploy_template/include/isaaclab/algorithms/algorithms.h` -- `MNNRunner` 类
- `deploy_template/src/State_Mimic.cpp` -- Mimic 状态机、`motion_command` 观测构造
- `deploy_template/config/config.yaml` -- FSM + 各 policy 路径配置
- `deploy_template/config/policy/mimic/<name>/params/deploy.yaml` -- 单个策略的接口配置

## 已部署的动作

| 动作 | checkpoint | CSV 时长 | 状态 |
|---|---|---|---|
| gangnam_style | `whole_body_tracking/logs/rsl_rl/g1_flat/.../model_29999.pt` | 32.4s（部署取 5.1-25.5s） | ✅ 原版可用 |
| bow | `whole_body_tracking/logs/rsl_rl/temp/model_29500.pt` | 11.0s（取 0-10s） | ✅ 已重导出干净版 |

## 排错速查

| 症状 | 原因 | 解决 |
|---|---|---|
| runtime 抛 `Input name 'time_step' not found` | ONNX 用了 `include_motion_labels=True` | 走流程文档重导出 |
| 干净 ONNX vs 原 ONNX diff ~6 | 归一化用 `clamp(std, min=1e-2)` | 改 `std + 1e-2` |
| MNN vs ONNX diff ~2e-2 | 转换时加了 `--fp16` | 不加 `--fp16` |
| ONNX 加载报缺 `.data` 文件 | torch.onnx.export 权重外置 | `onnx.save_model(save_as_external_data=False)` |
| 改了 `config/` 不生效 | runtime 读 `out/config/` | 两个目录都同步 |
| 动作时长对不上 | CSV 帧率非 60Hz | 用 `check_csv_hz.py` 核对 |
