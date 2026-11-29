#!/usr/bin/env bash
# ==============================================================================
# Antigravity Unlocker 2.5.0 — 1-Click macOS Launcher (Apple Silicon & Intel)
# Двойной клик в Finder запускает графический интерфейс с поддержкой:
# - Патча /Applications/Antigravity.app, Antigravity IDE.app, ~/.gemini/bin/agy
# - Автоматической ad-hoc переподписи (codesign) и снятия карантина (xattr)
# - Управления /etc/hosts и сброса DNS-кэша (dscacheutil + mDNSResponder)
# - Автопатчера через launchd LaunchAgent
# ==============================================================================
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

echo "============================================================"
echo "  Antigravity Unlocker 2.5.0 (macOS Edition)"
echo "============================================================"

# Поиск Python 3 (Homebrew Apple Silicon / Intel / системный)
PYTHON_BIN=""
for cand in /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3 "$(command -v python3 || true)"; do
    if [[ -n "$cand" && -x "$cand" ]]; then
        PYTHON_BIN="$cand"
        break
    fi
done

if [[ -z "$PYTHON_BIN" ]]; then
    echo "[-] Python 3 не найден. Установите через Homebrew: brew install python python-tk"
    read -r -p "Нажмите Enter для выхода..."
    exit 1
fi

echo "[*] Используется Python: $PYTHON_BIN ($("$PYTHON_BIN" --version 2>&1))"

# Проверяем наличие Tkinter
if "$PYTHON_BIN" -c "import tkinter" 2>/dev/null; then
    echo "[*] Запуск графического интерфейса (для /etc/hosts может потребоваться пароль sudo)..."
    sudo "$PYTHON_BIN" "$DIR/gui.py"
else
    echo "[!] Модуль tkinter не установлен (для GUI выполните: brew install python-tk)."
    echo "[*] Переключаемся на консольный режим (CLI)..."
    sudo "$PYTHON_BIN" "$DIR/tools/unlocker.py" --apply
    read -r -p "Нажмите Enter для выхода..."
fi
