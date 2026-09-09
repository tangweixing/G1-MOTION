#!/bin/bash
# ============================================================
# G1_joystick 开机自启动管理脚本（systemd: g1-joystick.service）
#
# 用法:
#   ./autostart.sh            # 安装并启用开机自启动（不会立刻启动）
#   ./autostart.sh start      # 立即启动（等同手动 ./run.sh）
#   ./autostart.sh stop       # 停止（g1_ctrl + 音乐进程一并结束）
#   ./autostart.sh restart    # 重启（改完 config.yaml 后用这个）
#   ./autostart.sh status     # 运行状态 + 最近日志
#   ./autostart.sh uninstall  # 取消自启动并卸载服务
#
# 日志: journalctl -u g1-joystick -f
# 注意: 与 g1_gesture_control.service（ROS2 手势控制）同为低层控制，
#       两者同时运行会冲突；需要手势控制时先 ./autostart.sh stop。
# ============================================================
set -e
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"   # 项目根目录
SERVICE=g1-joystick.service

need_root() {
  if [ "$(id -u)" != "0" ]; then
    exec sudo -S "$0" "$@"
  fi
}

case "${1:-install}" in
  install)
    need_root "$@"
    cp "$DIR/$SERVICE" /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable "$SERVICE"
    echo "✔ 已安装并启用开机自启动（本次未启动，重启后生效）"
    echo "  立即启动: ./autostart.sh start"
    ;;
  start)
    need_root "$@"
    systemctl start "$SERVICE"
    echo "✔ 已启动"
    ;;
  stop)
    need_root "$@"
    systemctl stop "$SERVICE"
    echo "✔ 已停止"
    ;;
  restart)
    need_root "$@"
    systemctl restart "$SERVICE"
    echo "✔ 已重启"
    ;;
  status)
    systemctl status "$SERVICE" --no-pager || true
    echo
    echo "---- 最近 50 行日志 (journalctl -u g1-joystick -f 跟踪) ----"
    journalctl -u "$SERVICE" -n 50 --no-pager || true
    ;;
  uninstall)
    need_root "$@"
    systemctl disable --now "$SERVICE" 2>/dev/null || true
    rm -f "/etc/systemd/system/$SERVICE"
    systemctl daemon-reload
    echo "✔ 已停止自启动并卸载服务"
    ;;
  *)
    echo "用法: $0 [install|start|stop|restart|status|uninstall]"
    exit 1
    ;;
esac
