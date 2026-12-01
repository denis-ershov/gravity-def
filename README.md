<div align="center">

# ⚡ Antigravity Unlocker 2.7.0

**Кросс-платформенный комплекс избирательной маршрутизации, нативного Rust-ядра и безопасного бинарного патчинга для работы Google Antigravity Desktop, IDE 2.6+, CLI (`agy`) и моделей Gemini в РФ без глобального VPN.**

[![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011%20(x64)-0078D6?logo=windows&logoColor=white)](https://github.com/denis-ershov/gravity-def/releases/latest)
[![macOS](https://img.shields.io/badge/macOS-Apple%20Silicon%20%26%20Intel-000000?logo=apple&logoColor=white)](https://github.com/denis-ershov/gravity-def/releases/latest)
[![Linux](https://img.shields.io/badge/Linux-x86__64%20%2F%20arm64-FCC624?logo=linux&logoColor=black)](https://github.com/denis-ershov/gravity-def/releases/latest)
[![Rust](https://img.shields.io/badge/Rust-1.75%2B-DEA584?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Python](https://img.shields.io/badge/Python-3.10%2B%20(Zero%20Deps)-blue?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<img src="docs/social_preview.png" alt="Antigravity Unlocker Banner" width="800" style="border-radius: 8px; margin: 20px 0;">

</div>

---

## 📦 Готовые сборки (GitHub Releases)

Скачайте готовую сборку со страницы **[Releases](https://github.com/denis-ershov/gravity-def/releases/latest)** — Python и Rust устанавливать не нужно:

| Платформа | Архив / Файл | Что внутри |
| :--- | :--- | :--- |
| **Windows 10/11 (x64)** | `AntigravityUnlocker.exe` / `AntigravityUnlocker-Windows-x64.zip` | Автономный GUI (Catppuccin, встроенный UAC) + Rust CLI `gravity-cli.exe` |
| **macOS Apple Silicon (M1–M4)** | `AntigravityUnlocker-macOS-arm64.zip` | Нативный бандл `AntigravityUnlocker.app` + `gravity-cli-macos-arm64` (ad-hoc `codesign`) |
| **macOS Intel (x86_64)** | `AntigravityUnlocker-macOS-x86_64.zip` | Нативный бандл `AntigravityUnlocker.app` + `gravity-cli-macos-x86_64` (ad-hoc `codesign`) |
| **Linux x86_64** | `gravity-cli-linux-x64.tar.gz` | Нативный Rust CLI (интерактивное меню, `systemd --user` / `crontab`, `dpkg`/`rpm` поиск) |
| **Linux ARM64** | `gravity-cli-linux-arm64.tar.gz` | Нативный Rust CLI для ARM64-серверов, Raspberry Pi и WSL ARM64 |

**Быстрая установка Linux CLI одной командой:**
```bash
curl -fsSL https://raw.githubusercontent.com/denis-ershov/gravity-def/main/scripts/install_linux.sh | bash
```

**Универсальный Docker / VPS режим (на хосте или внутри контейнера):**
```bash
# Автоматически находит agy во всех /var/lib/docker/volumes/*/_data/ и /data/bin/agy
# и патчит атомарно (без ETXTBSY и без остановки контейнера!):
gravity-cli patch

# Или с явным путём к любому бинарнику:
gravity-cli patch --binary /path/to/agy

# Генерация блока extra_hosts для docker-compose.yml (если сервер в РФ):
gravity-cli docker-hosts

# Автопатч каждые 15 минут (systemd --user / crontab):
gravity-cli daemon install
```

---

## 📌 Ключевые возможности (v2.5.0)

* 🚀 **Zero VPN (избирательный обход):** Прямой интернет для браузеров, Git, Steam, YouTube и рабочих сервисов. Через SNI-прокси идут **только** целевые модельные эндпоинты Google AI (включая `aicode.googleapis.com` и `cloudcode-pa.googleapis.com`).
* 🛡️ **Безопасность аутентификации:** Домены входа (`accounts.google.com`, `oauth2.googleapis.com`) **никогда не проксируются** — сквозной TLS 1.3 напрямую с Google, без MITM и без установки Root CA.
* 🧩 **Двухуровневый побайтовый патч (обратимый 1-в-1):**
  * `ineligible` → `inexigible` (10 байт) — обход клиентской проверки региона;
  * `https_proxy` → `AG_LS_PROXY` (11 байт) — изоляция проксирования Language Server без влияния на `git`, `npm`, `pip` и систему;
  * Автоматическая синхронизация `agy.version.json` (`mtimeMs` / `sha512`) для **Antigravity IDE 2.6+** (`~/.gemini/bin/agy.exe`);
  * Защита от служебных бинарников `agy-desktop-rtc` и `agy-helper` (Antigravity 2.35–2.36+).
* 🍏 **Полноценная поддержка macOS:**
  * Автопоиск `/Applications/Antigravity.app`, `Antigravity IDE.app`, `~/Applications/...`, `~/.gemini/bin/agy`, `/opt/homebrew/bin/agy`;
  * Автоматическое снятие карантина (`xattr -d com.apple.quarantine`) и ad-hoc переподпись (`codesign --force --deep --sign -`);
  * Хранение бэкапов строго вне `.app` бандла (`~/Library/Application Support/AntigravityUnlocker/backups`);
  * Сброс DNS-кэша macOS (`dscacheutil` + `mDNSResponder`) и фоновый автопатчер через **`launchd` LaunchAgent**.
* 🖥️ **Современный GUI с вкладками и темами:**
  * 3 чистые вкладки: **«📊 Обзор»**, **«🛠️ Инструменты»**, **«🌐 Сеть и Бэкапы»**;
  * Переключатель **🌙 Тёмная (Catppuccin Mocha) / ☀️ Светлая (Catppuccin Latte)** тема;
  * Потокобезопасная живая консоль логов с кнопкой **«📋 Копировать лог»**;
  * Кэширование статуса бинарников (`backups/binary_cache.json`) — дашборд обновляется за **<1 мс** без повторного чтения 400 МБ файлов.
* 📡 **Умный статус модели (окно свежести 15 минут):**
  * Учитывает только свежие события за последние 15 минут (старые ошибки из прошлых сессий не пугают красным);
  * Различает 6 состояний: `WORKING` (`ResponseID`), `RATE_LIMITED (429)`, `VERIFICATION_REQUIRED`, `LICENSE_REQUIRED`, `BLOCKED (400/403)` и `IDLE`.
* 🌐 **Многоступенчатая проверка прокси и VPN-Watchdog:**
  * Проверка `TCP → TLS → Сертификат → HTTP (не 5xx)` + авто-retry через 3 с + точные CIDR-фильтры прямых IP Google и FakeIP (`198.18/15`);
  * Детектор активного VPN с кнопкой **«📋 Скопировать пути для Split Tunneling»** и авто-сбросом DNS в `Watchdog` при включении/выключении VPN.
* ⏰ **Фоновый автопатчер (Daemon):**
  * Windows: Планировщик задач (`RunLevel Highest`, триггер **Вход + каждые 15 мин**), лог в `backups/daemon.log`;
  * macOS: `launchd` LaunchAgent (`RunAtLoad` + `StartInterval 900`).
* 🔄 **Транзакционный откат с SHA-256:**
  * Журнал `backups/journal.json` защищает от перезаписи обновлённого Google бинарника старым бэкапом;
  * Параллельный быстрый откат (`ThreadPoolExecutor`) + уборка зависших процессов Sidecar SDK.

---

## 📁 Структура проекта

```text
├── gui.py                             # Точка входа GUI (Tkinter Catppuccin)
├── AntigravityUnlocker.exe            # Готовый Windows GUI (v2.5.0, --onefile --uac-admin)
├── Запустить_Анлокер.bat              # 1-клик запуск GUI на Windows (с авто-UAC)
├── Запустить_Анлокер_macOS.command    # 1-клик запуск GUI/CLI на macOS из Finder
├── unlocker.ps1                       # PowerShell оркестратор для Windows
├── Собрать_Rust_Ядро.bat              # Сборка нативного Rust CLI на Windows
├── scripts/
│   └── build_macos_app.sh             # Сборка AntigravityUnlocker.app + gravity-cli на macOS
├── .github/workflows/
│   └── release.yml                    # CI-сборка релизов (Windows x64 + macOS arm64/x86_64)
├── crates/
│   └── gravity-cli/                   # Нативное Rust-ядро (Tokio, Memmap2, Clap, JSON)
├── mcp/
│   └── win_unlocker_mcp.py            # FastMCP-сервер для управления из AI-агентов
├── docs/
│   ├── SYSTEM_ARCHITECTURE.md         # Архитектурная спецификация 2.5.0
│   ├── CHANGELOG.md                   # Журнал всех релизов
│   ├── RESEARCH_REPORT.md             # Аудит сторонних решений
│   ├── CODE_MAP.md                    # Карта файлов
│   ├── FAQ.md                         # Частые вопросы
│   └── SECURITY.md                    # Политика безопасности
└── tools/
    ├── version.py                     # Единый источник версии (APP_VERSION = "2.5.0")
    ├── gui_app.py                     # Tabbed Catppuccin GUI (Dark/Light)
    ├── unlocker_core.py               # Кросс-платформенное ядро (Windows/macOS/Linux)
    ├── proxy_manager.py               # Пул SNI-прокси, HTTP+TLS пробы, CIDR, Watchdog
    ├── backup_manager.py              # Бэкапы и транзакционный SHA-256 журнал
    ├── diagnostics.py                 # 8-этапная диагностика, 15-мин статус модели, --json
    ├── unlocker.py                    # Python CLI
    ├── unlocker.sh                    # POSIX / Linux / macOS Bash-скрипт
    └── cloudflare_worker.js           # Cloudflare Worker L7 Relay (:loadCodeAssist)
```

---

## 🚀 Быстрый старт

### Windows
1. Скачайте **`AntigravityUnlocker.exe`** из [Releases](https://github.com/denis-ershov/gravity-def/releases/latest) (или дважды кликните по **`Запустить_Анлокер.bat`**).
2. Подтвердите запрос UAC и нажмите **«⚡ АКТИВИРОВАТЬ АНЛОК»**.
3. На вкладке **«🛠️ Инструменты»** включите **«⏰ Автопатч при входе (15 мин)»**, чтобы обновления Google IDE/agy перепатчивались автоматически.

### macOS (Apple Silicon & Intel)
1. **Через готовый релиз:** скачайте `AntigravityUnlocker-macOS-arm64.zip` (или `x86_64.zip`) из [Releases](https://github.com/denis-ershov/gravity-def/releases/latest) и запустите `AntigravityUnlocker.app`.
2. **Из исходников:** дважды кликните по **`Запустить_Анлокер_macOS.command`** в Finder (или запустите `./tools/unlocker.sh unlock`).
3. *Важно для macOS:* если система блокирует запись внутрь `.app`, откройте **Системные настройки → Конфиденциальность и безопасность → Управление приложениями** и включите доступ для Терминала.

### Консольные режимы (CLI / PowerShell / Rust)

```powershell
# PowerShell (Windows):
powershell -ExecutionPolicy Bypass -File .\unlocker.ps1 -Action Unlock
powershell -ExecutionPolicy Bypass -File .\unlocker.ps1 -Action Status
powershell -ExecutionPolicy Bypass -File .\unlocker.ps1 -Action Rollback

# Нативное Rust-ядро (Windows / macOS / Linux):
.\crates\gravity-cli\target\release\gravity-cli.exe status --json
.\crates\gravity-cli\target\release\gravity-cli.exe benchmark
.\crates\gravity-cli\target\release\gravity-cli.exe unlock

# Python CLI и JSON-диагностика:
python tools/unlocker.py --apply
python tools/diagnostics.py --json
python tools/unlocker.py --restore
```

---

## 🤖 Управление через AI-агентов (MCP Server)

В состав проекта входит сервер **Model Context Protocol (MCP)**: `mcp/win_unlocker_mcp.py`.

Доступные инструменты:
* `status` — полный JSON-статус (`hosts`, кэшированный статус бинарников, 15-минутный статус модели, TCP, VPN, демон, бэкапы);
* `unlock` / `rollback` — активация и параллельный откат;
* `benchmark_proxies` — подбор лучшего SNI-узла;
* `clean_cache` — очистка байткод-кэша V8;
* `cleanup_orphans` — безопасная уборка зависших процессов Sidecar / `language_server`;
* `tune_tcp` / `manage_daemon` / `list_system_backups`.

---

## 🛡️ Безопасность и приватность

1. **Никакой телеметрии и ключей:** 100% бесплатный открытый код без Telegram-ключей и скрытых запросов.
2. **Сквозной TLS:** Домены авторизации Google идут напрямую, а модельные запросы проксируются без MITM.
3. **Полная обратимость:** Любые изменения откатываются одной кнопкой с проверкой контрольных сумм SHA-256.

---

## 📄 Лицензия

Проект распространяется под свободной лицензией **[MIT](LICENSE)**.
