#!/bin/bash
###################################################################
  #  _____   _   _____       ___   _____   _____   _____
  # |  _  \ | | /  ___|     /   | /  ___/ /  ___/ /  _  \
  # | |_| | | | | |        / /| | | |___  | |___  | | | |
  # |  ___/ | | | |       / / | | \___  \ \___  \ | | | |
  # | |     | | | |___   / /  | |  ___| |  ___| | | |_| |
  # |_|     |_| \_____| /_/   |_| /_____/ /_____/ \_____/
  #
  # Copyright (c) 2025 Picasso Robot Technology Co., Ltd.
  # All rights reserved.
  # @author shun
  # @brief  注册 / 卸载 plns_cru systemd 服务
###################################################################

set -e

ACTION="${1:-install}"

SERVICE_NAME="plns_cru"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET="/etc/systemd/system/${SERVICE_NAME}.service"
DEPLOY_DIR="$SCRIPT_DIR"
DEPLOY_USER="${PLNS_DEPLOY_USER:-nvidia}"
APP_BIN="${DEPLOY_DIR}/plns_cru"
PYTHON="${PLNS_PYTHON:-$(command -v python3.8 2>/dev/null || command -v python3)}"

# 终端彩色输出
RED='echo -en \033[1;31m'
GREEN='echo -en \033[1;32m'
YELLOW='echo -en \033[1;33m'
NORMAL='echo -en \033[0;39m'

info()  { $GREEN  && echo "$*" && $NORMAL; }
warn()  { $YELLOW && echo "$*" && $NORMAL; }
error() { $RED    && echo "$*" && $NORMAL; }

# install / uninstall 需要 root，非 root 时重新以 sudo 执行
run_as_root_if_needed() {
    case "$ACTION" in
        install|uninstall)
            if [ "$(id -u)" -ne 0 ]; then
                if ! command -v sudo >/dev/null 2>&1; then
                    error "需要 root 权限，请使用: sudo $0 $ACTION"
                    exit 1
                fi
                exec sudo "$0" "$ACTION"
            fi
            ;;
    esac
}

run_as_root_if_needed

# 确认 ./plns_cru 存在且可执行
ensure_app_executable() {
    if [ ! -f "$APP_BIN" ]; then
        error "未找到可执行文件: ${APP_BIN}"
        exit 1
    fi
    if [ ! -x "$APP_BIN" ]; then
        warn "App 缺少执行权限，正在 chmod +x"
        chmod +x "$APP_BIN"
    fi
    if [ ! -x "$APP_BIN" ]; then
        error "无法为 App 添加执行权限: ${APP_BIN}"
        exit 1
    fi
    EXEC_START="$APP_BIN"
}

# 结束 plns_cru / 旧版 PlnsCru、App 进程
stop_all_processes() {
    warn "停止进程..."
    pkill -f "${DEPLOY_DIR}/plns_cru" 2>/dev/null || true
    sleep 1
}

stop_legacy() {
    stop_all_processes
}

# 卸载时清理旧版 App 入口与可执行文件
remove_legacy_artifacts() {
    local sPath
    for sPath in \
        "${DEPLOY_DIR}/PlnsCru" \
        "${DEPLOY_DIR}/App" \
        "${DEPLOY_DIR}/App.py" \
        "${DEPLOY_DIR}/App.spec"
    do
        if [ -e "$sPath" ]; then
            rm -f "$sPath"
            warn "已删除旧版: ${sPath}"
        fi
    done
}

# 确保 plns_cru / _internal 归属部署用户（systemd 以 User=nvidia 运行）
ensure_deploy_ownership() {
    if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
        warn "系统用户 ${DEPLOY_USER} 不存在，跳过 chown"
        return
    fi
    for sPath in "$APP_BIN" "${DEPLOY_DIR}/_internal"; do
        if [ -e "$sPath" ]; then
            chown -R "${DEPLOY_USER}:${DEPLOY_USER}" "$sPath" 2>/dev/null || true
        fi
    done
}

# 写入 /etc/systemd/system/plns_cru.service
write_service_file() {
    ensure_app_executable
    ensure_deploy_ownership

    cat > "$TARGET" <<EOF
[Unit]
Description=PLNS-CRU
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${DEPLOY_USER}
Group=${DEPLOY_USER}
WorkingDirectory=${DEPLOY_DIR}
Environment=PLNS_PATH_BASE=${DEPLOY_DIR}
Environment=PLNS_PYTHON=${PYTHON}
ExecStartPre=/bin/sleep 20
ExecStart=${EXEC_START}
Restart=no
RestartSec=0
StandardOutput=null
StandardError=null

[Install]
WantedBy=multi-user.target
EOF

    info "已写入 $TARGET"
    info "  User=${DEPLOY_USER}"
    info "  WorkingDirectory=${DEPLOY_DIR}"
    info "  ExecStart=${EXEC_START}"
}

# 禁用桌面 PlnsCru.desktop 自启，避免与 systemd 重复启动
disable_desktop_autostart() {
    local desktop
    for desktop in \
        "/home/nvidia/.config/autostart/PlnsCru.desktop" \
        "${HOME}/.config/autostart/PlnsCru.desktop"
    do
        if [ -f "$desktop" ]; then
            mv "$desktop" "${desktop}.bak"
            warn "已禁用桌面自启: ${desktop}.bak"
        fi
    done
}

cmd_install() {
    ensure_app_executable
    ensure_deploy_ownership
    stop_legacy
    write_service_file
    systemctl daemon-reload
    systemctl enable "$SERVICE_NAME"
    systemctl restart "$SERVICE_NAME"
    disable_desktop_autostart
    info "注册完成。开机将自动启动 ${SERVICE_NAME}"
    info "请在 Config.yaml 中设置: WEB_SERVICE_NAME: \"${SERVICE_NAME}.service\""
    systemctl status "$SERVICE_NAME" --no-pager || true
}

cmd_uninstall() {
    systemctl stop "$SERVICE_NAME" 2>/dev/null || true
    systemctl disable "$SERVICE_NAME" 2>/dev/null || true
    rm -f "$TARGET"
    rm -f "/etc/systemd/system/plns-cru.service" 2>/dev/null || true
    stop_all_processes
    remove_legacy_artifacts
    systemctl daemon-reload
    info "已卸载 ${SERVICE_NAME}（含旧版 App）"
}

cmd_status() {
    systemctl is-enabled "$SERVICE_NAME" 2>/dev/null || echo "disabled / not installed"
    systemctl status "$SERVICE_NAME" --no-pager 2>/dev/null || warn "服务未安装或未运行"
}

case "$ACTION" in
    install)
        cmd_install
        ;;
    uninstall)
        cmd_uninstall
        ;;
    status)
        cmd_status
        ;;
    *)
        echo "用法: $0 [install|uninstall|status]"
        echo "  (无参数)  - 安装并注册开机自启（默认 install）"
        echo "  install   - 同上"
        echo "  uninstall - 取消开机自启、删除服务并清理旧版 App"
        echo "  status    - 查看服务状态"
        exit 1
        ;;
esac
