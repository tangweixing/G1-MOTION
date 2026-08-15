#!/usr/bin/env python3
"""通用 CSV 重采样工具 (用于 g1_mimic_demo)

用法:
    python3 resample_csv_generic.py input.csv output.csv --orig-hz 30 --target-hz 60
"""
import csv
import math
import argparse
import sys
from pathlib import Path


def resample_csv(input_path: str, output_path: str, orig_hz: float, target_hz: float):
    """重采样 CSV 文件"""
    # 读取原始 CSV
    original_data = []
    with open(input_path, 'r') as f:
        reader = csv.reader(f)
        for row in reader:
            if row:
                original_data.append([float(x) for x in row])

    original_frames = len(original_data)
    dof = len(original_data[0]) if original_frames > 0 else 0
    duration = original_frames / orig_hz
    target_frames = int(math.ceil(duration * target_hz))

    print('=' * 60)
    print(f"输入: {Path(input_path).name}")
    print(f"  原始: {original_frames} 帧 @ {orig_hz:g} Hz | 时长 {duration:.4f} s | {dof} 列")
    print(f"  目标: {target_frames} 帧 @ {target_hz:g} Hz | 时长 {target_frames / target_hz:.4f} s")
    print('=' * 60)

    # 线性插值重采样
    resampled_data = []
    for i in range(target_frames):
        target_time = i / target_hz
        original_idx = target_time * orig_hz

        if original_idx >= original_frames - 1:
            resampled_data.append(original_data[-1])
            continue

        idx_low = int(math.floor(original_idx))
        idx_high = idx_low + 1
        alpha = original_idx - idx_low

        interpolated_row = []
        for j in range(dof):
            val_low = original_data[idx_low][j]
            val_high = original_data[idx_high][j]
            interpolated_row.append(val_low + alpha * (val_high - val_low))

        resampled_data.append(interpolated_row)

    # 保存
    with open(output_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerows(resampled_data)

    print(f"\n✅ 完成!")
    print(f"   输出: {output_path}")
    print(f"   帧数: {original_frames} -> {len(resampled_data)}")
    print(f"   采样率: {orig_hz:g} Hz -> {target_hz:g} Hz")
    print('=' * 60)


def main():
    parser = argparse.ArgumentParser(description='通用 CSV 重采样工具')
    parser.add_argument('input', help='输入 CSV 文件')
    parser.add_argument('output', help='输出 CSV 文件')
    parser.add_argument('--orig-hz', type=float, required=True, help='原始采样率 (Hz)')
    parser.add_argument('--target-hz', type=float, default=60.0, help='目标采样率 (Hz)，默认 60')

    args = parser.parse_args()

    if not Path(args.input).exists():
        print(f"[ERROR] 文件不存在: {args.input}", file=sys.stderr)
        sys.exit(1)

    resample_csv(args.input, args.output, args.orig_hz, args.target_hz)


if __name__ == '__main__':
    main()
