import csv

# --------------- 改成你的CSV路径 ---------------
CSV_PATH = "/home/zhoulin/Huang/train_data/models_data/csv/G1_gangnam_style_V01.bvh_60hz.csv"
# 你的动作原始总时长（秒）
MOTION_DURATION = 11.0
# -----------------------------------------------

# 1. 数总行数
total_frames = 0
with open(CSV_PATH, 'r') as f:
    reader = csv.reader(f)
    for row in reader:
        if row:  # 跳过空行
            total_frames += 1
            dof = len(row)

# 2. 计算采样率
fps = total_frames / MOTION_DURATION

print("="*50)
print(f"✅ CSV总行数：{total_frames} 帧")
print(f"✅ 关节数：{dof} 个")
print(f"✅ 动作总时长：{MOTION_DURATION} 秒")
print(f"✅ CSV采样率：{fps:.2f} Hz")
print(f"✅ rl_sar标准采样率：50.00 Hz")
print("="*50)

if abs(fps - 50.0) < 0.1:
    print("🎉 完美匹配！直接用就行！")
else:
    print("⚠️  采样率不匹配，建议重采样到50Hz")
