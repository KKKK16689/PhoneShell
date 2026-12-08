#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

. .venv/bin/activate
python -c "import PyInstaller" || {
    echo "缺少 PyInstaller，请先执行：pip install -e .[dev]"
    exit 1
}

pyinstaller \
    --noconfirm --clean --windowed \
    --name PhoneShell \
    --paths . \
    --add-data "assets:assets" \
    app/main.py

echo "完成：$(pwd)/dist/PhoneShell/PhoneShell"
