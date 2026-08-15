#!/usr/bin/env python3
"""把 whole_body_tracking 的 checkpoint 重新导出为干净的 MLP ONNX。

输出: obs[1,154] -> actions[1,29]
- 内部含 obs 归一化 (Sub mean, Div std)
- 不烘焙 motion 数据
- 不需要 time_step 输入
- 与 g1_mimic_demo 的 MNNRunner runtime 兼容
"""
import argparse
import os
import sys

import numpy as np
import torch
import torch.nn as nn


class _Normalizer(nn.Module):
    """Submodule so ONNX initializer names are `normalizer._mean` / `normalizer._std`.

    The original bow ONNX used `add = std + 1e-2` as the divisor (empirical
    normalization with epsilon). We replicate that exactly.
    """
    def __init__(self, mean: torch.Tensor, std: torch.Tensor):
        super().__init__()
        self.register_buffer("_mean", mean.clone())
        self.register_buffer("_std", (std + 1e-2).clone())  # matches original `add`

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return (x - self._mean) / self._std


class CleanMimicMLP(nn.Module):
    """MLP policy with internal obs normalization, matching whole_body_tracking arch."""

    def __init__(self, mean: torch.Tensor, std: torch.Tensor, weights: dict):
        super().__init__()
        # submodule `normalizer` -> ONNX initializers `normalizer._mean`, `normalizer._std`
        self.normalizer = _Normalizer(mean, std)

        # MLP: 154 -> 512 -> 256 -> 128 -> 29, Elu activations
        self.actor = nn.Sequential(
            nn.Linear(154, 512), nn.ELU(),
            nn.Linear(512, 256), nn.ELU(),
            nn.Linear(256, 128), nn.ELU(),
            nn.Linear(128, 29),
        )
        # load weights
        with torch.no_grad():
            self.actor[0].weight.copy_(weights["actor.0.weight"])
            self.actor[0].bias.copy_(weights["actor.0.bias"])
            self.actor[2].weight.copy_(weights["actor.2.weight"])
            self.actor[2].bias.copy_(weights["actor.2.bias"])
            self.actor[4].weight.copy_(weights["actor.4.weight"])
            self.actor[4].bias.copy_(weights["actor.4.bias"])
            self.actor[6].weight.copy_(weights["actor.6.weight"])
            self.actor[6].bias.copy_(weights["actor.6.bias"])

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        # Match the bow ONNX graph:
        #   sub = obs - normalizer._mean
        #   div = sub / normalizer._std   (original ONNX named std as `add`)
        #   actions = MLP(div)
        return self.actor(self.normalizer(obs))


def export(ckpt_path: str, out_path: str, opset: int = 18):
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    msd = ckpt["model_state_dict"]
    norm = ckpt["obs_norm_state_dict"]

    mean = norm["_mean"].float()
    std = norm["_std"].float()
    print(f"  obs_normalizer._mean: {tuple(mean.shape)}  range [{mean.min():.3f}, {mean.max():.3f}]")
    print(f"  obs_normalizer._std:  {tuple(std.shape)}  range [{std.min():.4f}, {std.max():.4f}]")
    print(f"  actor.0.weight: {tuple(msd['actor.0.weight'].shape)}")
    print(f"  actor.6.weight: {tuple(msd['actor.6.weight'].shape)}  (output)")

    model = CleanMimicMLP(mean, std, msd)
    model.eval()

    dummy_obs = torch.zeros(1, 154)
    torch.onnx.export(
        model,
        dummy_obs,
        out_path,
        export_params=True,
        opset_version=opset,
        do_constant_folding=True,
        input_names=["obs"],
        output_names=["actions"],
        dynamic_axes={},
    )

    # Re-save as self-contained (torch.onnx.export may use external data for
    # large initializers, producing a tiny .onnx + .onnx.data pair). Embed all
    # weights into a single file so it loads anywhere without companion files.
    import onnx
    m = onnx.load(out_path, load_external_data=True)
    onnx.save_model(m, out_path, save_as_external_data=False)
    print(f"\n[OK] exported -> {out_path} (self-contained)")

    # verify with onnx
    import onnx
    m = onnx.load(out_path)
    print(f"  ir_version={m.ir_version}, opsets={[(o.domain or 'ai.onnx', o.version) for o in m.opset_import]}")
    print(f"  inputs:  {[(i.name, [d.dim_value or d.dim_param for d in i.type.tensor_type.shape.dim]) for i in m.graph.input]}")
    print(f"  outputs: {[(o.name, [d.dim_value or d.dim_param for d in o.type.tensor_type.shape.dim]) for o in m.graph.output]}")
    ops = {}
    for n in m.graph.node:
        ops[n.op_type] = ops.get(n.op_type, 0) + 1
    print(f"  nodes: {len(m.graph.node)}, ops: {ops}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", default="/home/zhoulin/Huang/whole_body_tracking/logs/rsl_rl/temp/model_29500.pt")
    ap.add_argument("--output", default="/tmp/policy_bow_clean.onnx")
    ap.add_argument("--opset", type=int, default=18)
    a = ap.parse_args()
    if not os.path.exists(a.checkpoint):
        print(f"[ERROR] checkpoint not found: {a.checkpoint}", file=sys.stderr)
        sys.exit(1)
    print(f"Loading checkpoint: {a.checkpoint}")
    export(a.checkpoint, a.output, a.opset)


if __name__ == "__main__":
    main()
