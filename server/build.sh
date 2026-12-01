#!/usr/bin/env bash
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
  # @brief  PyInstaller 打包 PlnsCru（不含前端静态资源）
###################################################################

set -euo pipefail

# 非交互 shell 常无 ~/.local/bin，pip --user 安装的 pyinstaller 会找不到
export PATH="${HOME}/.local/bin:${PATH:-}"

# PyInstaller 扫描依赖时会反复 import cryptography，抑制 Python 3.8 弃用警告
export PYTHONWARNINGS="${PYTHONWARNINGS:+$PYTHONWARNINGS,}ignore::DeprecationWarning,ignore:Python 3.8 is no longer supported:UserWarning"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

DEPLOY_USER="${PLNS_DEPLOY_USER:-nvidia}"

# 文件安装归部署用户所有；若当前为 root 则切换为 nvidia 再执行
ensure_deploy_user() {
    local sUser
    sUser="$(id -un)"
    if [ "$sUser" = "root" ] && [ "$sUser" != "$DEPLOY_USER" ]; then
        echo "以 ${DEPLOY_USER} 用户执行打包（避免 root 拥有 plns_cru/_internal）"
        exec sudo -u "$DEPLOY_USER" env \
            PLNS_CRU_SERVICE="${PLNS_CRU_SERVICE:-}" \
            PLNS_DEPLOY_USER="$DEPLOY_USER" \
            PATH="${PATH:-}" \
            HOME="$(eval echo "~${DEPLOY_USER}")" \
            "$0" "$@"
    fi
    if [ "$sUser" != "$DEPLOY_USER" ]; then
        echo "WARN: 当前用户 ${sUser}，建议使用 ${DEPLOY_USER} 执行 ./build.sh" >&2
    fi
}

ensure_deploy_user

# 调用 pyinstaller 或 python3 -m PyInstaller
run_pyinstaller() {
    if command -v pyinstaller >/dev/null 2>&1; then
        pyinstaller "$@"
    elif python3 -m PyInstaller --version >/dev/null 2>&1; then
        python3 -m PyInstaller "$@"
    else
        echo "ERROR: 未找到 pyinstaller，请执行: python3 -m pip install pyinstaller" >&2
        exit 1
    fi
}

PLNS_CRU_SERVICE="${PLNS_CRU_SERVICE:-plns_cru.service}"

# 打包前停止 systemd 服务（未安装则跳过）
stop_plns_cru_service() {
    if systemctl list-unit-files "${PLNS_CRU_SERVICE}" 2>/dev/null | grep -q "^${PLNS_CRU_SERVICE}"; then
        echo "stop ${PLNS_CRU_SERVICE}"
        sudo systemctl stop "${PLNS_CRU_SERVICE}" || true
    else
        echo "skip stop: ${PLNS_CRU_SERVICE} 未安装"
    fi
}

# 打包完成后重启 systemd 服务（未安装则跳过）
start_plns_cru_service() {
    if systemctl list-unit-files "${PLNS_CRU_SERVICE}" 2>/dev/null | grep -q "^${PLNS_CRU_SERVICE}"; then
        echo "start ${PLNS_CRU_SERVICE}"
        sudo systemctl start "${PLNS_CRU_SERVICE}"
        sudo systemctl status "${PLNS_CRU_SERVICE}" --no-pager || true
    else
        echo "skip start: ${PLNS_CRU_SERVICE} 未安装，可手动运行 ./plns_cru 或执行 ./deploy.sh"
    fi
}

# --- 主流程 ---
stop_plns_cru_service

# 清理旧产物与中间目录
echo "clean up"
rm -rf \
    "$SCRIPT_DIR/dist" "$SCRIPT_DIR/dist/plns_cru" \
    "$SCRIPT_DIR/build" "$SCRIPT_DIR/build/plns_cru" \
    "$SCRIPT_DIR/plns_cru" "$SCRIPT_DIR/PlnsCru" "$SCRIPT_DIR/_internal"

# PyInstaller 打包（输出到 dist/，避免与部署目录 Config.yaml 冲突）
echo "build plns_cru"
run_pyinstaller --noconfirm --clean --log-level ERROR \
    --distpath "$SCRIPT_DIR/dist" \
    --workpath "$SCRIPT_DIR/build" \
    PlnsCru.spec

DIST_APP="$SCRIPT_DIR/dist/plns_cru"

# 兜底：确保当前架构海康 SDK 进入 _internal（与 PlnsCru.spec datas 双保险）
install_hkptz_libs() {
    local sSub sSrc sDst
    case "$(uname -m)" in
        aarch64|arm64|armv7l|armv8|arm*) sSub="libArm" ;;
        *) sSub="lib" ;;
    esac
    sSrc="$SCRIPT_DIR/HKptz/$sSub"
    sDst="$DIST_APP/_internal/HKptz/$sSub"
    if [ ! -d "$sSrc" ]; then
        echo "WARN: 未找到 $sSrc，跳过海康 SDK 拷贝" >&2
        return 0
    fi
    mkdir -p "$DIST_APP/_internal/HKptz"
    rm -rf "$sDst"
    cp -a "$sSrc" "$sDst"
    echo "HKptz SDK: $sSrc -> $sDst"
}

install_hkptz_libs

# 安装到当前部署目录（归属 ${DEPLOY_USER}）
install -m 755 "$DIST_APP/plns_cru" "$SCRIPT_DIR/plns_cru"
rm -f "$SCRIPT_DIR/PlnsCru"
rm -rf "$SCRIPT_DIR/_internal"
cp -a "$DIST_APP/_internal" "$SCRIPT_DIR/_internal"
echo "build done"
echo "  后端: ${SCRIPT_DIR}/plns_cru + _internal/（不含 web_plns，前端请单独部署到 nginx）"

start_plns_cru_service
 