# G1 Mimic 策略 ONNX→MNN 正确转换流程

面向 `g1_mimic_demo` 部署模板（`/home/unitree/huang/unitree-app-templates/g1_mimic_demo`）。
runtime 是 `deploy_template/include/isaaclab/algorithms/algorithms.h` 里的 `MNNRunner`，它对 ONNX/MNN 模型有**严格的接口约束**（见下文）。本文档记录从训练 checkpoint 到可部署 MNN 的完整正确流程。

---

## 0. Runtime 的硬性约束（必须满足）

`MNNRunner` 加载模型后：

| 约束 | 说明 |
|---|---|
| **输入** | 只能从 `obs` map 喂数据。多输入模型（如带 `time_step`）会抛 `Input name 'time_step' not found in observations.` |
| **输出** | 只读第一个输出（`session_outputs.begin()->second`），其余被丢弃 |
| **obs 维度** | 必须是 `[1, 154]` = motion_command(58) + motion_anchor_ori_b(6) + base_ang_vel(3) + joint_pos_rel(29) + joint_vel_rel(29) + last_action(29) |
| **action 维度** | 必须是 `[1, 29]`（G1 29-DOF） |

**❌ 不能用的导出方式**：`whole_body_tracking` 的 `export_motion_policy_as_onnx` 或 Teleopit 的 `export_policy_to_onnx(include_motion_labels=True)`。这两个会把动作库烘焙进 ONNX，产生 `time_step` 输入 + 7 个输出，runtime 跑不了。

**✅ 正确导出方式**：纯 MLP，`obs[1,154] → actions[1,29]`，归一化可以烘焙在模型内部。

---

## 1. 诊断现有 ONNX 是否兼容

```bash
# 用 env_isaaclab 环境（有 onnx 包）
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python << 'EOF'
import onnx
m = onnx.load('/path/to/policy.onnx')
print('inputs:', [(i.name, [d.dim_value for d in i.type.tensor_type.shape.dim]) for i in m.graph.input])
print('outputs:', [(o.name, [d.dim_value for d in o.type.tensor_type.shape.dim]) for o in m.graph.output])
ops = {}
for n in m.graph.node: ops[n.op_type] = ops.get(n.op_type, 0) + 1
print('ops:', ops)
EOF
```

**合格标志**：
- inputs 只有 1 个：`obs [1, 154]`
- outputs 只有 1 个：`actions [1, 29]`
- ops 含 `Sub`, `Div`（内部归一化）+ `Gemm`, `Elu`（MLP）

**不合格标志**（需走下面的重导出流程）：
- inputs 有 `time_step` 或其他
- outputs 有 `joint_pos`/`body_pos_w` 等
- 有 `GatherND` 算子（动作库烘焙标志）

---

## 2. 找到源 checkpoint

训练 checkpoint 在 `/home/zhoulin/Huang/whole_body_tracking/logs/rsl_rl/` 下，文件名 `model_XXXX.pt`。

**如何确认哪个 ckpt 对应你的 ONNX**——对比权重：

```bash
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python << 'EOF'
import torch, onnx, numpy as np, glob, os

target_onnx = '/path/to/policy_bow.onnx'  # 改成你的 ONNX
m = onnx.load(target_onnx)
onnx_w = {t.name: np.frombuffer(t.raw_data, dtype=np.float32).reshape(t.dims)
          for t in m.graph.initializer if t.data_type == 1}

ckpt_dir = '/home/zhoulin/Huang/whole_body_tracking/logs/rsl_rl'
cands = glob.glob(f'{ckpt_dir}/**/*.pt', recursive=True)

best = None
for path in cands:
    ckpt = torch.load(path, map_location='cpu', weights_only=False)
    msd = ckpt.get('model_state_dict')
    if msd is None or 'actor.0.weight' not in msd: continue
    # compare actor weights
    diff = 0.0
    for layer in [0, 2, 4, 6]:
        d = np.abs(msd[f'actor.{layer}.weight'].numpy() - onnx_w[f'actor.{layer}.weight']).max()
        diff = max(diff, d)
    # compare obs normalizer mean
    norm = ckpt.get('obs_norm_state_dict', {})
    if '_mean' in norm and 'normalizer._mean' in onnx_w:
        diff = max(diff, np.abs(norm['_mean'].numpy() - onnx_w['normalizer._mean']).max())
    if best is None or diff < best[1]:
        best = (path, diff, ckpt.get('iter'))

if best:
    path, diff, it = best
    print(f'Best match: {path}')
    print(f'  iter={it}  max_weight_diff={diff:.2e}')
    print(f'  -> {"EXACT MATCH" if diff < 1e-5 else "NO MATCH (keep searching)"}')
EOF
```

**预期结果**：找到某个 `model_XXXX.pt`，`max_weight_diff = 0.0`（actor 权重）+ `_mean diff = 0.0`。`_std` 可能有 1e-2 差异（烘焙时加了 epsilon，正常）。

---

## 3. 重新导出干净的 MLP ONNX

导出脚本：`/home/zhoulin/Huang/train_data/models_data/export_bow_clean_onnx.py`

**关键实现要点**（如果你想自己写）：
1. 构建 `nn.Module`：`Normalizer` 子模块（产生 `normalizer._mean` / `normalizer._std` 命名）+ `nn.Sequential` MLP
2. 归一化公式：`(obs - mean) / (std + 1e-2)` ← **必须是 `std + 1e-2`，不是 `clamp(std, min=1e-2)`**
3. MLP 结构：`154 → 512 → 256 → 128 → 29`，层间 `ELU` 激活
4. 导出后用 `onnx.save_model(..., save_as_external_data=False)` 重新存一次，避免权重外置成 `.onnx.data`

**运行**：

```bash
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python \
  /home/zhoulin/Huang/train_data/models_data/export_bow_clean_onnx.py \
  --checkpoint /home/zhoulin/Huang/whole_body_tracking/logs/rsl_rl/temp/model_29500.pt \
  --output /tmp/policy_clean.onnx
```

**预期输出**：
```
inputs:  [('obs', [1, 154])]
outputs: [('actions', [1, 29])]
nodes: 9, ops: {'Sub': 1, 'Div': 1, 'Gemm': 4, 'Elu': 3}
```

---

## 4. 验证干净 ONNX 与原 ONNX 输出一致

```bash
/home/zhoulin/miniconda3/envs/teleopit/bin/python << 'EOF'
import numpy as np, onnxruntime as ort
orig = ort.InferenceSession('/path/to/original_policy.onnx', providers=['CPUExecutionProvider'])
clean = ort.InferenceSession('/tmp/policy_clean.onnx', providers=['CPUExecutionProvider'])

np.random.seed(42)
max_diff = 0.0
for _ in range(5):
    obs = np.random.randn(1, 154).astype(np.float32)
    # 原 ONNX 若有 time_step 输入，喂 0
    orig_inputs = {'obs': obs}
    if len(orig.get_inputs()) > 1:
        orig_inputs['time_step'] = np.array([[0]], dtype=np.float32)
    a = orig.run(['actions'], orig_inputs)[0]
    b = clean.run(['actions'], {'obs': obs})[0]
    max_diff = max(max_diff, np.abs(a-b).max())
print(f'max diff: {max_diff:.2e}  -> {"IDENTICAL" if max_diff < 1e-5 else "MISMATCH"}')
EOF
```

**必须 diff < 1e-5 才算导出正确**。如果不一致，检查归一化公式（最常见错误：`clamp` vs `+1e-2`）。

---

## 5. 转 MNN（fp32，不要 fp16）

```bash
# MNN 转换器在 env_isaaclab env
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/mnnconvert -f ONNX \
  --modelFile /tmp/policy_clean.onnx \
  --MNNModel /tmp/policy_clean.mnn
# 注意：不要加 --fp16，否则精度损失 ~2e-2
```

**验证 MNN 与 ONNX 一致**：

```bash
# 步骤1: 保存 ONNX 参考输出
/home/zhoulin/miniconda3/envs/teleopit/bin/python << 'EOF'
import numpy as np, onnxruntime as ort
sess = ort.InferenceSession('/tmp/policy_clean.onnx', providers=['CPUExecutionProvider'])
np.random.seed(42)
ins = np.random.randn(5, 1, 154).astype(np.float32)
outs = np.array([sess.run(['actions'], {'obs': o})[0] for o in ins])
np.savez('/tmp/verify.npz', inputs=ins, outputs=outs)
EOF

# 步骤2: 用 MNN 跑同样输入，对比
/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python << 'EOF'
import MNN, numpy as np
data = np.load('/tmp/verify.npz')
interp = MNN.Interpreter('/tmp/policy_clean.mnn')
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
print(f'MNN vs ONNX max diff: {max_diff:.2e}  -> {"OK" if max_diff < 1e-4 else "MISMATCH"}')
EOF
```

**fp32 预期**：diff < 6e-6（浮点重排噪声）。**fp16 会到 ~2e-2，不能用**。

---

## 6. 部署到机器人

机器人：`unitree@192.168.4.53`（密码 `123`）

需要同步到**两个目录**（`config/` 是源，`out/config/` 是 runtime 实际读的）：

```bash
python3 << 'EOF'
import paramiko
ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('192.168.4.53', username='unitree', password='123', timeout=10)
sftp = ssh.open_sftp()
base = '/home/unitree/huang/unitree-app-templates/g1_mimic_demo'

for sub in ['config', 'out/config']:
    remote_mnn  = f'{base}/deploy_template/{sub}/policy/mimic/<policy_name>/exported/policy.mnn'
    remote_onnx = f'{base}/deploy_template/{sub}/policy/mimic/<policy_name>/exported/policy.onnx'
    sftp.put('/tmp/policy_clean.mnn',  remote_mnn)
    sftp.put('/tmp/policy_clean.onnx', remote_onnx)
    print(f'[OK] {remote_mnn}')
    print(f'[OK] {remote_onnx}')

sftp.close(); ssh.close()
EOF
```

**deploy.yaml**（`<policy_name>/params/deploy.yaml`）从 gangnam_style 拷即可，29-DOF G1 的观测/动作结构一致：
- `joint_ids_map`: 29 个
- `stiffness`/`damping`/`default_joint_pos`: 各 29 个
- `actions.JointPositionAction.scale/offset`: 各 29 个
- `observations`: motion_command(58) + motion_anchor_ori_b(6) + base_ang_vel(3) + joint_pos_rel(29) + joint_vel_rel(29) + last_action(29) = **154**

**主 `config.yaml`**（`deploy_template/{config,out/config}/config.yaml`）的 `FSM.Mimic` 段：
```yaml
Mimic:
  fps: 60
  motion_file: config/policy/mimic/<policy_name>/params/<motion>.csv
  policy_dir: config/policy/mimic/<policy_name>/
  policy_file: config/policy/mimic/<policy_name>/exported/policy.mnn
  time_start: 0.0
  time_end: <duration>  # = CSV行数 / 60
```

---

## 7. 跑起来验证

```bash
ssh unitree@192.168.4.53
bash /home/unitree/huang/unitree-app-templates/g1_mimic_demo/deploy_template/run_g1_ctrl.sh
# FSM 进 Passive，按 s 进 Mimic 跑策略，按 q 退出
```

---

## 常见坑总结

| 坑 | 症状 | 解决 |
|---|---|---|
| 用了 `include_motion_labels=True` 导出 | ONNX 有 `time_step` 输入 + 7 输出 | 用本文档流程重导出 |
| 归一化用 `clamp(std, min=1e-2)` | 干净 ONNX 与原 ONNX 输出 diff ~6 | 改成 `std + 1e-2` |
| MNN 转 fp16 | MNN vs ONNX diff ~2e-2 | 不加 `--fp16` |
| torch.onnx.export 权重外置 | ONNX 文件只有 14KB，加载报缺 `.data` | `onnx.save_model(..., save_as_external_data=False)` |
| 只更新 `config/` 忘了 `out/config/` | runtime 读的是 `out/`，改了不生效 | 两个目录都要同步 |
| `app/g1/app_out/` 没更新 | 通过 UniStore 跑还是旧策略 | 若用 UniStore，也同步 `app/g1/app_out/config/` |

---

## 环境速查

| 用途 | 环境 | 路径 |
|---|---|---|
| 加载/检查 ONNX、MNN 转换 | `env_isaaclab` | `/home/zhoulin/miniconda3/envs/env_isaaclab/bin/python` |
| onnxruntime 推理验证 | `teleopit` | `/home/zhoulin/miniconda3/envs/teleopit/bin/python` |
| 加载 torch checkpoint | 两者皆可（都装了 torch） | - |
| MNN 转换器命令行 | `env_isaaclab` | `/home/zhoulin/miniconda3/envs/env_isaaclab/bin/mnnconvert` |

---

## 文件位置参考

- 导出脚本：`/home/zhoulin/Huang/train_data/models_data/export_bow_clean_onnx.py`
- CSV Hz 检查脚本：`/home/zhoulin/Huang/train_data/models_data/csv/check_csv_hz.py`
- 训练 checkpoint：`/home/zhoulin/Huang/whole_body_tracking/logs/rsl_rl/`
- 部署模板：`/home/unitree@192.168.4.53:/home/unitree/huang/unitree-app-templates/g1_mimic_demo/deploy_template/`
- runtime 源码（MNNRunner）：`deploy_template/include/isaaclab/algorithms/algorithms.h`
- FSM 状态机（State_Mimic）：`deploy_template/src/State_Mimic.cpp`
