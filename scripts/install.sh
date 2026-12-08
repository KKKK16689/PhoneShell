#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .[dev]

cat <<'EOF'
依赖已安装。
还需要系统工具：
  sudo apt install android-tools-adb scrcpy xdotool
Ubuntu 的 Wayland 会话需要让 Qt 走 XWayland：
  QT_QPA_PLATFORM=xcb python -m app.main
EOF
