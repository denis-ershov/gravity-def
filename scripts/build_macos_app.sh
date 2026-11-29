#!/usr/bin/env bash
# ==============================================================================
# Сборка нативного macOS-приложения AntigravityUnlocker.app + gravity-cli
# Запускать на macOS (Apple Silicon arm64 или Intel x86_64)
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

ARCH="$(uname -m)"
echo "============================================================"
echo "  Сборка Antigravity Unlocker 2.5.0 для macOS ($ARCH)"
echo "============================================================"

# 1. Сборка нативного Rust CLI (если установлен Cargo)
if command -v cargo >/dev/null 2>&1; then
    echo "[1/3] Компиляция Rust-ядра gravity-cli (release)..."
    (cd crates/gravity-cli && cargo build --release)
    mkdir -p dist/macos
    cp crates/gravity-cli/target/release/gravity-cli "dist/macos/gravity-cli-macos-${ARCH}"
    codesign --force --sign - "dist/macos/gravity-cli-macos-${ARCH}" 2>/dev/null || true
    echo "  [+] Rust CLI собран: dist/macos/gravity-cli-macos-${ARCH}"
else
    echo "[!] Cargo не найден — пропускаем сборку Rust CLI."
fi

# 2. Сборка GUI-приложения AntigravityUnlocker.app через PyInstaller
echo "[2/3] Сборка AntigravityUnlocker.app через PyInstaller..."
python3 -m pip install --quiet --upgrade pyinstaller psutil
python3 -m PyInstaller \
    --noconfirm --clean \
    --windowed \
    --name AntigravityUnlocker \
    --distpath dist/macos \
    --paths . \
    --hidden-import=psutil \
    --hidden-import=tools.version \
    --hidden-import=tools.gui_app \
    --hidden-import=tools.unlocker_core \
    --hidden-import=tools.proxy_manager \
    --hidden-import=tools.backup_manager \
    --hidden-import=tools.diagnostics \
    --hidden-import=tools.pin_hosts \
    --hidden-import=tools.github_publisher \
    gui.py

# 3. Снятие карантина и ad-hoc подпись бандла
echo "[3/3] Подпись AntigravityUnlocker.app (ad-hoc codesign)..."
xattr -dr com.apple.quarantine dist/macos/AntigravityUnlocker.app 2>/dev/null || true
codesign --force --deep --sign - dist/macos/AntigravityUnlocker.app

rm -rf build AntigravityUnlocker.spec
echo ""
echo "[+] Готово! Артефакты macOS:"
ls -lh dist/macos/
