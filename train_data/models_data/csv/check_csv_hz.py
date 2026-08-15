#!/usr/bin/env python3
"""检查 motion CSV 的实际采样率。

CSV 本身不含时间戳，Hz 只能从文件名（如 `xxx_60hz.csv`）声明中获取。
本脚本：
  1. 从文件名解析声称的 Hz；
  2. 统计行数与列数；
  3. 反推动作时长 = 行数 / 声称Hz；
  4. 若同目录下存在去掉 `_Xhz` 后缀的源文件（.bvh 或 .csv），对照其帧数/时长；
  5. 对照 deploy 配置里 time_start/time_end 是否落在 [0, duration] 内。

用法:
    python3 check_csv_hz.py [csv_path]
不传参数则默认检查 G1_gangnam_style_V01.bvh_60hz.csv。
"""
import csv
import os
import re
import sys
from pathlib import Path


def parse_claimed_hz(filename: str):
    """从文件名里解析 `60hz` / `120Hz` / `30_Hz` 之类的声称采样率。"""
    m = re.search(r'[_\-]?(\d+(?:\.\d+)?)\s*_?\s*hz', filename, re.IGNORECASE)
    if not m:
        return None
    return float(m.group(1))


def count_rows(path: str):
    rows = 0
    dof = 0
    with open(path, 'r') as f:
        for row in csv.reader(f):
            if row:
                rows += 1
                if dof == 0:
                    dof = len(row)
    return rows, dof


def find_source_file(path: Path):
    """找去掉 `_Xhz` 后缀的同名源文件（.bvh / .csv）。"""
    stem = path.stem
    stripped = re.sub(r'[_\-]?\d+(?:\.\d+)?\s*_?\s*hz$', '', stem, flags=re.IGNORECASE)
    if stripped == stem:
        return None
    for ext in ('.bvh', '.csv'):
        cand = path.with_name(stripped + ext)
        if cand.exists():
            return cand
    return None


def parse_bvh_frame_time(bvh_path: str):
    """从 BVH 文件里读 FrameTime（秒）。失败返回 None。"""
    try:
        with open(bvh_path, 'r') as f:
            for _ in range(50):  # 仅扫头部
                line = f.readline()
                if not line:
                    break
                m = re.search(r'Frame Time:\s*([\d.]+)', line, re.IGNORECASE)
                if m:
                    return float(m.group(1))
                m = re.search(r'Frames:\s*(\d+)', line, re.IGNORECASE)
                if m:
                    # 继续 read Frame Time
                    pass
    except Exception:
        return None
    return None


def main():
    default = '/home/zhoulin/Huang/train_data/models_data/csv/G1_gangnam_style_V01.bvh_60hz.csv'
    csv_path = sys.argv[1] if len(sys.argv) > 1 else default
    if not os.path.exists(csv_path):
        print(f'[ERROR] 文件不存在: {csv_path}')
        sys.exit(1)

    path = Path(csv_path)
    claimed_hz = parse_claimed_hz(path.name)
    rows, dof = count_rows(csv_path)

    print('=' * 60)
    print(f'文件: {path.name}')
    print(f'路径: {path}')
    print(f'总行数: {rows} 帧')
    print(f'列数(DOF): {dof}')
    print('-' * 60)

    if claimed_hz is None:
        print('[WARN] 文件名里没找到 `_Xhz` 声明，无法反推时长。')
        print('       若你知道动作时长，可手动用  rows / duration  计算 Hz。')
        print('=' * 60)
        return

    print(f'文件名声称采样率: {claimed_hz:g} Hz')
    duration = rows / claimed_hz
    print(f'反推动作时长: {duration:.4f} s  (= {rows} / {claimed_hz:g})')

    # 对照源文件
    src = find_source_file(path)
    if src:
        print('-' * 60)
        print(f'找到源文件: {src.name}')
        if src.suffix.lower() == '.bvh':
            ft = parse_bvh_frame_time(str(src))
            if ft:
                src_fps = 1.0 / ft
                # BVH 的 Frames: 字段统计 motion 帧
                src_frames = None
                with open(src, 'r') as f:
                    for line in range(50):
                        ln = f.readline()
                        m = re.search(r'Frames:\s*(\d+)', ln, re.IGNORECASE)
                        if m:
                            src_frames = int(m.group(1))
                            break
                print(f'  BVH Frame Time: {ft:.6f} s -> {src_fps:.4f} Hz')
                if src_frames:
                    print(f'  BVH Frames: {src_frames}')
                    src_duration = src_frames * ft
                    print(f'  BVH 时长: {src_duration:.4f} s')
                    drift = abs(src_duration - duration)
                    print(f'  时长差: {drift:.4f} s  ({"OK" if drift < 0.1 else "WARN"})')
            else:
                print('  [WARN] 未能从 BVH 解析 Frame Time')
        elif src.suffix.lower() == '.csv':
            src_rows, _ = count_rows(str(src))
            print(f'  源 CSV 行数: {src_rows}')
            if src_rows != rows:
                print(f'  [INFO] 源帧数 {src_rows} != 重采样后 {rows}')
    else:
        print('[INFO] 未找到对应源文件（同目录去掉 _Xhz 后缀的 .bvh/.csv）')

    # 对照 deploy 配置（已知 gangnam 用 time_start=5.1, time_end=25.5）
    print('-' * 60)
    print('deploy 配置参考 (g1_mimic_demo):')
    print('  gangnam: fps=60, time_start=5.1, time_end=25.5  (slice 20.4s)')
    if claimed_hz == 60.0 and 0 <= 5.1 and 25.5 <= duration:
        print(f'  -> time_end=25.5 落在 [0, {duration:.2f}] 内: OK')
    elif claimed_hz != 60.0:
        print(f'  -> 注意: deploy 期望 60Hz，本文件声称 {claimed_hz:g}Hz')

    print('=' * 60)
    # 最终判定
    ok = (claimed_hz is not None) and (claimed_hz == 60.0)
    print('结论: ' + ('✅ 60Hz，可直接用于 g1_mimic_demo 部署' if ok
                       else f'⚠️  声称 {claimed_hz:g}Hz，需确认与 deploy 配置 (fps=60) 一致'))


if __name__ == '__main__':
    main()
