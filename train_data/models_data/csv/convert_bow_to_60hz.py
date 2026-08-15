import csv
import math
import os

INPUT_CSV = os.path.join(os.path.dirname(__file__), "bow.csv")
OUTPUT_CSV = os.path.join(os.path.dirname(__file__), "bow_60hz.csv")
ORIGINAL_FPS = 30.0
TARGET_FPS = 60.0

original_data = []
with open(INPUT_CSV, 'r') as f:
    reader = csv.reader(f)
    for row in reader:
        if row:
            original_data.append([float(x) for x in row])

original_frames = len(original_data)
dof = len(original_data[0])
duration = original_frames / ORIGINAL_FPS
target_frames = int(math.ceil(duration * TARGET_FPS))

print(f"原始：{original_frames}帧 @ {ORIGINAL_FPS}Hz | 时长{duration:.4f}s | {dof}列")
print(f"目标：{target_frames}帧 @ {TARGET_FPS}Hz | 时长{target_frames / TARGET_FPS:.4f}s")

resampled_data = []
for i in range(target_frames):
    target_time = i / TARGET_FPS
    original_idx = target_time * ORIGINAL_FPS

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

with open(OUTPUT_CSV, 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerows(resampled_data)

print("=" * 30)
print(f"完成：{OUTPUT_CSV}")
print(f"帧数 {original_frames} -> {len(resampled_data)}，采样率 {ORIGINAL_FPS}Hz -> {TARGET_FPS}Hz")
