#!/usr/bin/env python3
"""ONNX -> MNN 转换封装（供 g1_mimic_demo 部署）。

用法:
    python3 onnx_to_mnn.py input.onnx output.mnn

说明:
    - 固定 fp32 转换，不使用 --fp16（fp16 会引入 ~2e-2 精度损失）
    - 需在含 MNN / mnnconvert 的环境中运行（如 env_isaaclab）
    - 详细约束见同目录 ONNX_MNN_转换流程.md
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_mnnconvert() -> str:
    exe = shutil.which("mnnconvert")
    if exe:
        return exe
    cand = os.path.join(os.path.dirname(sys.executable), "mnnconvert")
    if os.path.exists(cand):
        return cand
    sys.exit("[ERROR] 未找到 mnnconvert，请在含 MNN 的环境中运行（如 conda activate env_isaaclab）")


def main():
    parser = argparse.ArgumentParser(description="ONNX -> MNN 转换（fp32）")
    parser.add_argument("onnx", help="输入 ONNX 文件")
    parser.add_argument("mnn", help="输出 MNN 文件")
    args = parser.parse_args()

    if not Path(args.onnx).exists():
        sys.exit(f"[ERROR] 文件不存在: {args.onnx}")

    cmd = [find_mnnconvert(), "-f", "ONNX", "--modelFile", args.onnx, "--MNNModel", args.mnn]
    print("=" * 60)
    print(" ".join(cmd))
    print("=" * 60)
    subprocess.run(cmd, check=True)
    print(f"\n✅ 完成! 输出: {args.mnn}")
    print("=" * 60)


if __name__ == "__main__":
    main()
