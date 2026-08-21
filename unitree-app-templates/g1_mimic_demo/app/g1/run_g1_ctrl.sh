#!/bin/bash
# 启动 g1_ctrl_box1 并按策略选择 config。
# 用法: ./run_g1_ctrl.sh [策略名]   (缺省=box)
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
STRATEGY="${1:-box}"
CFG_DIR="${SCRIPT_DIR}/app_out/config"
TPL="${CFG_DIR}/config.${STRATEGY}.yaml"

if [ ! -f "$TPL" ]; then
  echo "[run_g1_ctrl] 未知策略: ${STRATEGY}" >&2
  echo "[run_g1_ctrl] 可用: $(ls "${CFG_DIR}"/config.*.yaml 2>/dev/null | sed 's#.*/config\.##; s#\.yaml##' | grep -v ' copy' | tr '\n' ' ')" >&2
  exit 1
fi

cp -f "$TPL" "${CFG_DIR}/config.yaml"
cd "${SCRIPT_DIR}/app_out/bin"
taskset -c 4-7 ./g1_ctrl_box1
