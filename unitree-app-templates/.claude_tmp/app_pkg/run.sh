#!/bin/bash
# ============================================================
# G1 mimic demo — 纯动作模式启动脚本 (平台容器内执行)
# 行为等价于板上: ./run_g1_ctrl.sh box1
#   -> 复制 config.box1.yaml 为 config.yaml
#   -> 启动 g1_ctrl_box1 (taskset 4-7, 容器内不可用则直接跑)
# ============================================================

# 尊重平台已注入的 DDS 配置;若未设置且板上惯例配置存在,则采用
if [ -z "${CYCLONEDDS_URI:-}" ] && [ -f /tmp/cyclonedds_unitree.xml ]; then
    export CYCLONEDDS_URI=file:///tmp/cyclonedds_unitree.xml
fi

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
CFG_DIR="${APP_DIR}/app_out/config"

# 1) 选择策略 box1 -> config.yaml
if [ ! -f "${CFG_DIR}/config.box1.yaml" ]; then
    echo "[run] 缺少 config.box1.yaml" >&2
    exit 1
fi
cp -f "${CFG_DIR}/config.box1.yaml" "${CFG_DIR}/config.yaml"

# 2) 启动 g1_ctrl_box1
cd "${APP_DIR}/app_out/bin"
if command -v taskset >/dev/null 2>&1; then
    exec taskset -c 4-7 ./g1_ctrl_box1
else
    exec ./g1_ctrl_box1
fi
