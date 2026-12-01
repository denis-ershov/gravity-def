#!/usr/bin/env bash
# ==============================================================================
# Antigravity Unlocker 2.6.0 — 1-Line Linux CLI Installer (x86_64 & ARM64)
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/denis-ershov/gravity-def/main/scripts/install_linux.sh | bash
# ==============================================================================
set -euo pipefail

REPO="denis-ershov/gravity-def"
INSTALL_DIR="${HOME}/.local/bin"
BIN_NAME="gravity-cli"

ARCH_RAW="$(uname -m)"
case "$ARCH_RAW" in
    x86_64|amd64)   ARCH="x64" ;;
    aarch64|arm64)  ARCH="arm64" ;;
    *)
        echo "[-] Неподдерживаемая архитектура: $ARCH_RAW (поддерживаются x86_64 и arm64)" >&2
        exit 1
        ;;
esac

echo "============================================================"
echo "  Установка Antigravity Unlocker CLI для Linux ($ARCH)"
echo "============================================================"

ARCHIVE="gravity-cli-linux-${ARCH}.tar.gz"
DOWNLOAD_URL="https://github.com/${REPO}/releases/latest/download/${ARCHIVE}"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "[*] Скачивание ${DOWNLOAD_URL}..."
curl -fL --progress-bar "$DOWNLOAD_URL" -o "${TMP_DIR}/${ARCHIVE}"

echo "[*] Распаковка..."
tar -xzf "${TMP_DIR}/${ARCHIVE}" -C "$TMP_DIR"

mkdir -p "$INSTALL_DIR"
mv "${TMP_DIR}/gravity-cli-linux-${ARCH}" "${INSTALL_DIR}/${BIN_NAME}"
chmod +x "${INSTALL_DIR}/${BIN_NAME}"

echo ""
echo "[+] Успешно установлено: ${INSTALL_DIR}/${BIN_NAME}"
"${INSTALL_DIR}/${BIN_NAME}" --version || true

if [[ ":$PATH:" != *":${INSTALL_DIR}:"* ]]; then
    echo ""
    echo "[!] Добавьте ${INSTALL_DIR} в PATH (например, в ~/.bashrc или ~/.zshrc):"
    echo "    export PATH=\"\$HOME/.local/bin:\$PATH\""
fi

echo ""
echo "Запуск интерактивного меню:  gravity-cli"
echo "Включить полный обход:       sudo gravity-cli unlock"
echo "Установить автопатчер:       gravity-cli daemon install"
echo "JSON-статус:                 gravity-cli status --json"
