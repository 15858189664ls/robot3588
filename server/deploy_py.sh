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
  # @brief  用 python3.8 注册 plns_cru.service 开机自启
###################################################################

set -e

ACTION="${1:-install}"

SERVICE_NAME="plns_cru"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET="/etc/systemd/system/${SERVICE_NAME}.service"
DEPLOY_DIR="$SCRIPT_DIR"
DEPLOY_USER="${PLNS_DEPLOY_USER:-nvidia}"
APP_PY="${DEPLOY_DIR}/PlnsCru.py"
PYTHON="${PLNS_PYTHON:-$(command -v python3.8 2>/dev/null || true)}"

RED='echo -en \033[1;31m'
GREEN='echo -en \033[1;32m'
YELLOW='echo -en \033[1;33m'
NORMAL='echo -en \033[0;39m'

info()  { $GREEN  && echo "$*" && $NORMAL; }
warn()  { $YELLOW && echo "$*" && $NORMAL; }
error() { $RED    && echo "$*" && $NORMAL; }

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

ensure_python_app() {
    if [ ! -f "$APP_PY" ]; then
        error "未找到入口: ${APP_PY}"
        exit 1
    fi
    if [ -z "$PYTHON" ] || [ ! -x "$PYTHON" ]; then
        error "未找到 python3.8，请安装或设置 PLNS_PYTHON"
        exit 1
    fi
}

write_service_file() {
    ensure_python_app
    if id "$DEPLOY_USER" >/dev/null 2>&1; then
        chown -R "${DEPLOY_USER}:${DEPLOY_USER}" "$DEPLOY_DIR" 2>/dev/null || true
    else
        warn "系统用户 ${DEPLOY_USER} 不存在，服务仍写入 User=${DEPLOY_USER}"
    fi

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
ExecStart=${PYTHON} ${APP_PY}
TimeoutStartSec=0
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

    info "已写入 $TARGET"
    info "  User=${DEPLOY_USER}"
    info "  WorkingDirectory=${DEPLOY_DIR}"
    info "  ExecStart=${PYTHON} ${APP_PY}"
}

cmd_install() {
    ensure_python_app
    systemctl stop "$SERVICE_NAME" 2>/dev/null || true
    write_service_file
    systemctl daemon-reload
    systemctl enable "$SERVICE_NAME"
    systemctl restart "$SERVICE_NAME"
    info "注册完成。开机将自动启动 ${SERVICE_NAME}"
    systemctl status "$SERVICE_NAME" --no-pager || true
}

cmd_uninstall() {
    systemctl stop "$SERVICE_NAME" 2>/dev/null || true
    systemctl disable "$SERVICE_NAME" 2>/dev/null || true
    rm -f "$TARGET"
    systemctl daemon-reload
    info "已卸载 ${SERVICE_NAME}"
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
        echo "  install   - 注册 plns_cru.service，开机执行 python3.8 PlnsCru.py"
        echo "  uninstall - 取消开机自启并删除服务"
        echo "  status    - 查看服务状态"
        exit 1
        ;;
esac
