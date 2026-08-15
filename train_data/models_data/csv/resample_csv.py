import csv
import math

# --------------- 配置项 ---------------
INPUT_CSV = "/home/zhoulin/Huang/rl_sar/policy/g1/my_custom_dance/motion.csv"
OUTPUT_CSV = "/home/zhoulin/Huang/rl_sar/policy/g1/my_custom_dance/motion.csv"
ORIGINAL_FPS = 30.71  # 原始CSV采样率
TARGET_FPS = 50.0      # rl_sar标准采样率
TARGET_DURATION = 11.0 # 目标时长（修改为11秒）
# ----------------------------------------------------

# 1. 读取原始CSV
original_data = []
with open(INPUT_CSV, 'r') as f:
    reader = csv.reader(f)
    for row in reader:
        if row:
            original_data.append([float(x) for x in row])

original_frames = len(original_data)
dof = len(original_data[0])

# 根据目标时长计算需要的帧数
target_frames = int(math.ceil(TARGET_DURATION * TARGET_FPS))

print(f"原始：{original_frames}帧 @ {ORIGINAL_FPS}Hz")
print(f"目标：{target_frames}帧 @ {TARGET_FPS}Hz | 时长{TARGET_DURATION}s")

# 2. 线性插值重采样
resampled_data = []
for i in range(target_frames):
    target_time = i / TARGET_FPS
    original_idx = target_time * ORIGINAL_FPS
    
    # 边界处理
    if original_idx >= original_frames - 1:
        resampled_data.append(original_data[-1])
        continue
    
    # 线性插值
    idx_low = int(math.floor(original_idx))
    idx_high = idx_low + 1
    alpha = original_idx - idx_low
    
    interpolated_row = []
    for j in range(dof):
        val_low = original_data[idx_low][j]
        val_high = original_data[idx_high][j]
        interpolated_row.append(val_low + alpha * (val_high - val_low))
    
    resampled_data.append(interpolated_row)

# 3. 保存覆盖
with open(OUTPUT_CSV, 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerows(resampled_data)

print("="*50)
print(f"✅ 重采样完成！已保存到：{OUTPUT_CSV}")
print(f"✅ 现在采样率50Hz，时长{TARGET_DURATION}秒，完美匹配rl_sar！")
