#!/bin/bash
# ============================================================
# test_action.sh - 选择 mimic 策略并前台启动 g1_ctrl_box1 (手动触发)
#
# 用法:
#   ./test_action.sh              # 交互式菜单选择
#   ./test_action.sh box          # 直接指定策略名
#   ./test_action.sh -l           # 只列出可用策略
#
# 启动后 g1_ctrl_box1 在前台运行 (终端即 stdin):
#   输入 s 回车  -> 触发 Mimic 动作
#   Ctrl+C       -> 退出
# ============================================================
set -uo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
CFG_DIR="${SCRIPT_DIR}/app_out/config"
BIN_DIR="${SCRIPT_DIR}/app_out/bin"
BIN="g1_ctrl_box1"

mapfile -t STRATEGIES < <(ls "${CFG_DIR}"/config.*.yaml 2>/dev/null \
    | sed 's#.*/config\.##; s#\.yaml$##' | grep -v ' copy' | sort -u)

if [ ${#STRATEGIES[@]} -eq 0 ]; then
    echo "[test_action] 未找到任何 config.*.yaml 模板于 ${CFG_DIR}" >&2
    exit 1
fi

list_strategies() {
    echo "可用策略:"
    local i=1
    for s in "${STRATEGIES[@]}"; do
        local mf te
        mf=$(awk '/motion_file:/{print $2; exit}' "${CFG_DIR}/config.${s}.yaml" 2>/dev/null)
        te=$(awk '/time_end:/{print $2; exit}' "${CFG_DIR}/config.${s}.yaml" 2>/dev/null)
        printf "  [%d] %-16s (motion=%s, time_end=%ss)\n" "$i" "$s" "${mf##*/}" "$te"
        i=$((i+1))
    done
}

if [ "${1:-}" = "-l" ] || [ "${1:-}" = "--list" ]; then
    list_strategies
    exit 0
fi

STRATEGY=""
if [ $# -ge 1 ]; then
    STRATEGY="$1"
else
    echo "========================================"
    echo " G1 mimic 动作测试  (run g1_ctrl_box1)"
    echo "========================================"
    list_strategies
    echo
    read -p "选择编号或策略名 [1]: " choice
    choice="${choice:-1}"
    if [[ "$choice" =~ ^[0-9]+$ ]]; then
        STRATEGY="${STRATEGIES[$((choice-1))]:-}"
    else
        STRATEGY="$choice"
    fi
fi

TPL="${CFG_DIR}/config.${STRATEGY}.yaml"
if [ ! -f "$TPL" ]; then
    echo "[test_action] 未知策略: ${STRATEGY}" >&2
    echo "[test_action] 可用: ${STRATEGIES[*]}" >&2
    exit 1
fi

if pgrep -f g1_ctrl_box >/dev/null 2>&1; then
    echo "[test_action] 检测到已有 g1_ctrl_box 在运行，先清理..." >&2
    pkill -f g1_ctrl_box 2>/dev/null
    sleep 1
fi

echo "[test_action] 使用策略: ${STRATEGY}"
echo "[test_action] cp config.${STRATEGY}.yaml -> config.yaml"
cp -f "$TPL" "${CFG_DIR}/config.yaml"

cd "$BIN_DIR" || exit 1
echo "----------------------------------------"
echo " 启动 ${BIN} (taskset -c 4-7), 前台运行"
echo "  输入 s 回车 -> 触发 Mimic"
echo "  Ctrl+C      -> 退出"
echo "========================================"

# 前台运行: 终端即 stdin, 用户直接敲 s 回车即可触发
exec taskset -c 4-7 ./${BIN}
