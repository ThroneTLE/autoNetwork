#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_NAME="SWUST移动校园网登录"
SERVICE_NAME="campus-net-auto-login"
SYSTEMD_USER_DIR="${HOME}/.config/systemd/user"
DATA_DIR="${XDG_DATA_HOME:-${HOME}/.local/share}/${APP_NAME}"
VENV_DIR="${SCRIPT_DIR}/.venv"
PYTHON_BIN="${VENV_DIR}/bin/python"
SYSTEMD_PYTHON_BIN=""
SYSTEMD_SCRIPT_PATH=""
SYSTEMD_DATA_DIR=""

systemd_quote() {
    local value="$1"
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    printf '"%s"' "${value}"
}

usage() {
    cat <<EOF
用法: ./install_ubuntu.sh [install|uninstall|status|run|gui]

  install    安装依赖、创建 venv，并启用 systemd 用户自启动
  uninstall  停用并删除 systemd 用户服务/定时器
  status     查看服务和定时器状态
  run        立即执行一次命令行登录
  gui        启动图形界面
EOF
}

install_apt_dependencies() {
    if ! command -v apt-get >/dev/null 2>&1; then
        echo "[提示] 未检测到 apt-get，跳过系统依赖安装。"
        return
    fi

    echo "[1/7] 安装 Ubuntu 系统依赖..."
    sudo apt-get update
    sudo apt-get install -y \
        python3 \
        python3-venv \
        python3-pip \
        python3-tk \
        libxcb-cursor0
}

install_python_dependencies() {
    echo "[2/7] 创建 Python 虚拟环境..."
    python3 -m venv "${VENV_DIR}"

    echo "[3/7] 安装 Python 依赖..."
    "${PYTHON_BIN}" -m pip install --upgrade pip
    "${PYTHON_BIN}" -m pip install -r "${SCRIPT_DIR}/requirements.txt"

    echo "[4/7] 安装 Playwright Chromium 系统依赖..."
    sudo "${PYTHON_BIN}" -m playwright install-deps chromium

    echo "[5/7] 安装 Playwright Chromium..."
    "${PYTHON_BIN}" -m playwright install chromium
}

ensure_config() {
    echo "[6/7] 准备配置目录..."
    mkdir -p "${DATA_DIR}"
    if [[ ! -f "${DATA_DIR}/config.template.json" ]]; then
        cp "${SCRIPT_DIR}/config.template.json" "${DATA_DIR}/config.template.json"
    fi
    if [[ ! -f "${DATA_DIR}/config.json" ]]; then
        cp "${DATA_DIR}/config.template.json" "${DATA_DIR}/config.json"
    fi
}

write_systemd_units() {
    echo "[7/7] 写入 systemd 用户服务..."
    mkdir -p "${SYSTEMD_USER_DIR}"
    SYSTEMD_PYTHON_BIN="$(systemd_quote "${PYTHON_BIN}")"
    SYSTEMD_SCRIPT_PATH="$(systemd_quote "${SCRIPT_DIR}/auto_login.py")"
    SYSTEMD_DATA_DIR="$(systemd_quote "${DATA_DIR}")"

    cat >"${SYSTEMD_USER_DIR}/${SERVICE_NAME}.service" <<EOF
[Unit]
Description=Campus network auto login
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory=$(systemd_quote "${SCRIPT_DIR}")
ExecStartPre=/bin/sleep 30
ExecStart=${SYSTEMD_PYTHON_BIN} ${SYSTEMD_SCRIPT_PATH} --data-dir ${SYSTEMD_DATA_DIR}
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
EOF

    cat >"${SYSTEMD_USER_DIR}/${SERVICE_NAME}.timer" <<EOF
[Unit]
Description=Run campus network auto login periodically

[Timer]
OnBootSec=45s
OnUnitActiveSec=5min
Unit=${SERVICE_NAME}.service
Persistent=true

[Install]
WantedBy=timers.target
EOF

    systemctl --user daemon-reload
    systemctl --user enable "${SERVICE_NAME}.service"
    systemctl --user enable --now "${SERVICE_NAME}.timer"
    systemctl --user start "${SERVICE_NAME}.service" || true
}

install() {
    install_apt_dependencies
    install_python_dependencies
    ensure_config
    write_systemd_units

    cat <<EOF

[完成] Ubuntu 安装完成。

下一步:
  1. 编辑配置: ${DATA_DIR}/config.json
  2. 填入 username/password，必要时调整 interface_hint
  3. 立即试运行: ./install_ubuntu.sh run
  4. 查看日志: journalctl --user -u ${SERVICE_NAME}.service -f

图形界面:
  ./install_ubuntu.sh gui

EOF
}

uninstall() {
    systemctl --user disable --now "${SERVICE_NAME}.timer" >/dev/null 2>&1 || true
    systemctl --user disable "${SERVICE_NAME}.service" >/dev/null 2>&1 || true
    rm -f "${SYSTEMD_USER_DIR}/${SERVICE_NAME}.service" "${SYSTEMD_USER_DIR}/${SERVICE_NAME}.timer"
    systemctl --user daemon-reload
    echo "[完成] 已删除 systemd 用户服务和定时器。配置与虚拟环境未删除。"
}

status() {
    systemctl --user status "${SERVICE_NAME}.service" --no-pager || true
    systemctl --user status "${SERVICE_NAME}.timer" --no-pager || true
}

run_once() {
    if [[ ! -x "${PYTHON_BIN}" ]]; then
        echo "[错误] 未找到虚拟环境，请先运行 ./install_ubuntu.sh install"
        exit 1
    fi
    "${PYTHON_BIN}" "${SCRIPT_DIR}/auto_login.py" --data-dir "${DATA_DIR}" "$@"
}

run_gui() {
    if [[ ! -x "${PYTHON_BIN}" ]]; then
        echo "[错误] 未找到虚拟环境，请先运行 ./install_ubuntu.sh install"
        exit 1
    fi
    "${PYTHON_BIN}" "${SCRIPT_DIR}/gui.py" --data-dir "${DATA_DIR}"
}

case "${1:-install}" in
    install)
        install
        ;;
    uninstall)
        uninstall
        ;;
    status)
        status
        ;;
    run)
        shift
        run_once "$@"
        ;;
    gui)
        run_gui
        ;;
    -h|--help|help)
        usage
        ;;
    *)
        usage
        exit 1
        ;;
esac
