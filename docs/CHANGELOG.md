# 📝 Changelog (Журнал изменений)

Все значимые изменения проекта документируются в этом файле.

Формат основан на [Keep a Changelog](https://keepachangelog.com/ru/1.0.0/).

---

## [Без релиза] — 2026-12-12

- `tools/gui_app.py`, `tools/diagnostics.py` — GUI и подробный отчёт используют одну классификацию состояния бинарников. Отсутствие файлов, ошибка чтения, отсутствие сигнатур и частичное состояние отображаются отдельно. Сводка нескольких файлов показывает расхождение статусов или ошибку чтения.
- `tools/diagnostics.py` — проверка NRPT пропускается на других платформах. Таймаут, ошибка запуска PowerShell и ненулевой код выхода отображаются как сбой проверки.
- `docs/SYSTEM_ARCHITECTURE.md` — описан общий источник статуса GUI и консольного отчёта. Миграции не требуются.

## [2.9.1] — 2026-12-23

### 🍏 Разворачивание Homebrew / POSIX `#!`-обёрток для `agy` на macOS и Linux

#### 📋 Список изменённых файлов:
* `tools/unlocker_core.py` — Добавлена функция `unwrap_posix_exec_wrapper()`, автоматически разворачивающая Homebrew Cask / POSIX `#!`-скрипты (например `/opt/homebrew/bin/agy`) до реального исполняемого файла `agy`.
* `crates/gravity-cli/src/patcher.rs` — Добавлены `parse_posix_exec_wrapper()` и `unwrap_posix_exec_wrapper()` для macOS/Linux + юнит-тест `test_parse_homebrew_exec_wrapper`.
* `tools/version.py`, `crates/gravity-cli/Cargo.toml`, `AntigravityUnlocker.exe` — Обновлены до `2.9.1` и пересобраны.

---

## [2.9.0] — 2026-12-18

### 🔇 Полное устранение мелькающих окон PowerShell/CMD + гейт `license_required` (Antigravity 2.40)

#### 📋 Список изменённых и созданных файлов:
* `tools/proc_utils.py` (новый) — Единая кросс-платформенная обёртка `run_hidden()`, которая на Windows всегда передаёт `CREATE_NO_WINDOW` и `STARTUPINFO(STARTF_USESHOWWINDOW, SW_HIDE)`.
* `tools/diagnostics.py`, `tools/unlocker_core.py`, `tools/proxy_manager.py`, `tools/backup_manager.py`, `tools/pin_hosts.py`, `tools/gui_app.py` —
  - Все системные вызовы (`powershell`, `netsh`, `ipconfig`, `schtasks`, `taskkill`, `git`) переведены на `run_hidden()`. Полностью убраны всплывающие окна PowerShell при работе VPN Watchdog (каждые 20 сек), обновлении дашборда и фонового автопатчера.
* `tools/unlocker_core.py` & `crates/gravity-cli/src/patcher.rs` —
  - Добавлен второй length-preserving rename-гейт из `agy-unlock v2.4.7` для Antigravity 2.40: `license_required → licenxe_required` (16 байт) и `licenseRequired → licenxeRequired` (15 байт) с полным откатом и сохранением `LicenseRequiredInfo`.
* `tools/diagnostics.py` —
  - Добавлено распознавание `loadcodeassist response has no paid tier`, `plans of the unified session: 0 listed`, `HTTP 402` (`SUBSCRIPTION_REQUIRED`) и `licenxe_required` (подход `confeden v2.41.2` + `agy-unlock v2.4.7`).
* `tools/proxy_manager.py` —
  - Добавлено сохранение исходной кодировки системного файла `hosts` (`UTF-8`, `UTF-8-SIG`, `UTF-16-LE`, `UTF-16-BE`) при чтении и записи (подход `confeden v2.41`).
* `tools/version.py`, `crates/gravity-cli/Cargo.toml`, `AntigravityUnlocker.exe` — Обновлены до `2.9.0` и пересобраны.

---

## [2.8.1] — 2026-12-12

### 🚑 Хотфикс: восстановлен полный патчинг `ineligible -> inexigible` (как в 2.7.0)

#### 📋 Список изменённых файлов:
* `tools/unlocker_core.py` & `crates/gravity-cli/src/patcher.rs` —
  - Убран узкий структурный фильтр `find_ineligible_field_offsets()` (внесённый в `2.7.3`), который заменял только 3 из 29–30 вхождений `ineligible` и оставлял нетронутыми `ineligible_tiers`, `ineligibleTiers`, `ineligible_reason`, `ineligibleReason` и `account_ineligible`, из-за чего патчинг фактически не снимал геоблок без ассемблерных патчей.
  - Восстановлена полная length-preserving замена всех вхождений `ineligible -> inexigible` (как в стабильной `2.7.0`).
* `tools/version.py`, `crates/gravity-cli/Cargo.toml`, `AntigravityUnlocker.exe` — Обновлены до `2.8.1` и пересобраны.

---

## [2.8.0] — 2026-12-12

### 🌐 Новые узлы Pereval/MagicDNS, фильтр RU-релеев, Fake-IP 240/4, WSL/SSH и DPI-диагностика

#### 📋 Список изменённых файлов:
* `tools/proxy_manager.py` & `crates/gravity-cli/src/benchmark.rs` —
  - В пул прокси добавлены свежие европейские SNI-релеи из `vezlin1 v3.2.0`: **`pereval.top` (`144.31.159.214`)** и **`magicdns.ru` (`217.144.190.216` DE, `109.120.187.249` FI)**.
  - Добавлен чёрный список известных российских релеев `KNOWN_RU_RELAY_IPS` (`31.31.207.68`, `152.228.98.30`, `193.233.112.67/68/88`, `159.194.200.33`), чтобы они не вызывали `HTTP 400 / User location is not supported`.
  - В `DIRECT_GOOGLE_NETS` добавлен расширенный Fake-IP диапазон TUN `240.0.0.0/4` (в дополнение к `198.18.0.0/15`).
* `tools/diagnostics.py` —
  - Исправлен парсер glog-меток времени в логах Antigravity 2.39/2.40 + CLI 1.5.28/1.5.30: поддерживаются строки с префиксом `ERROR: logging before google.Init:`.
  - В `_LICENSE_RE` добавлено распознавание серверной ошибки лицензии `#3501`.
  - В `check_tls_connectivity()` добавлена явная проверка DPI/ТСПУ-блокировки по SNI для `antigravity.google` и `antigravity-unleash.goog` с понятной рекомендацией (`zapret` или VPN/VLESS).
* `crates/gravity-cli/src/patcher.rs` —
  - Добавлено автообнаружение серверных установок **WSL Remote** и **Remote-SSH** на Linux (`~/.antigravity-server`, `~/.antigravity-server-insiders`, `~/.vscode-server/extensions`, `~/.vscode-server-insiders/extensions`).
* `tools/version.py`, `crates/gravity-cli/Cargo.toml`, `AntigravityUnlocker.exe` — Обновлены до `2.8.0` и пересобраны.

---

## [2.7.3] — 2026-12-08

### 🔧 Починка автообновлений Antigravity, структурный rename-фильтр и детекция контент-фильтра Google

#### 📋 Список изменённых файлов:
* `tools/proxy_manager.py`, `tools/pin_hosts.py`, `tools/diagnostics.py`, `tools/test_proxies.py`, `crates/gravity-cli/src/hosts.rs` —
  - Удалены `antigravity-unleash.goog` и `jetski-webchannel.googleapis.com` из `PINNED_HOSTS`, `SNI_HOSTS`, `TARGET_DOMAINS` и `PINNED_DOMAINS`.
  - Обоснование: оба домена не поддерживаются SNI-нодами (`antigravity-unleash.goog` → `SSLEOFError`, `jetski-webchannel.googleapis.com` → `TimeoutError`), из-за чего их привязка в `hosts` ломала проверку обновлений и feature flags внутри Antigravity.
* `tools/unlocker_core.py` & `crates/gravity-cli/src/patcher.rs` —
  - Добавлен структурно-контекстный фильтр `find_ineligible_field_offsets()` (подход `agy-unlock v2.2.9`): замена `ineligible -> inexigible` применяется только к настоящим protobuf/Go-полям (теги дескриптора `\x0a\x0a` / `\x52\x0a`, Go struct tags `name=` / `json=` / `json:"` и запасная эвристика ±512 байт), не затрагивая обычный текст и составные идентификаторы (`ineligible_reason`, `ineligible_tiers`).
* `tools/diagnostics.py` & `tools/gui_app.py` —
  - Добавлена детекция `SAFETY_BLOCKED` (`FINISH_REASON_PROHIBITED_CONTENT`, `blocked by content safety filters` и др., подход `confeden v2.38.0.4`), чтобы контент-фильтр Google не выглядел как поломка обхода.
  - Расширен паттерн региональных отказов для личных аккаунтов (`your current account is not eligible for gemini code assist for individuals`, `not currently available in your location`).
  - В дашборде GUI проверка патча теперь учитывает остаточные непропатченные `ineligible` поля.
* `tools/version.py`, `crates/gravity-cli/Cargo.toml`, `AntigravityUnlocker.exe` — Обновлены до `2.7.3` и пересобраны.

---

## [2.7.2] — 2026-12-07

### 🔄 Автоматическое обновление и перепроверка дашборда после патча / отката

#### 📋 Список изменённых файлов:
* `tools/unlocker_core.py` —
  - Добавлена функция `invalidate_binary_cache(bpath=None)` для сброса кэша в памяти и `backups/binary_cache.json` после `patch_binaries()`, `unpatch_binaries()` и `apply_pending_patches()`. Исправлен баг, при котором из-за сохранения исходного `mtime` (`sync_agy_sidecar_metadata`) и одинаковой длины бинарного патча кэш возвращал устаревший статус до патча.
  - В `inspect_binary_cached(bpath, force=False)` добавлен флаг `force=True` для принудительной перепроверки бинарника с диска.
* `tools/gui_app.py` —
  - `_refresh_dashboard(force_binary_recheck=False)` переведён в потокобезопасный режим: сетевые проверки, чтение бинарников и диагностика выполняются в фоновом потоке, а все обновления виджетов Tkinter маршалируются в главный UI-поток через `self.after(0, _apply_ui)`.
  - После завершения патча (`_do_unlock`) и отката (`_do_rollback`) выполняется принудительная перепроверка (`force_binary_recheck=True`) всех карточек дашборда.
  - В шапку окна добавлена кнопка **«🔄 Обновить»** для ручной перепроверки состояния в любой момент.
* `AntigravityUnlocker.exe` — Пересобран с учётом исправлений.

---

## [2.7.1] — 2026-12-07

### 🩺 Детекция статуса подписки Google AI и анти-спам фоновых журналов

#### 📋 Список изменённых файлов:
* `tools/diagnostics.py` & `tools/gui_app.py` — В `detect_model_activity()` добавлен статус `SUBSCRIPTION_REQUIRED` (ограничение входа для бесплатного аккаунта без подписки Google AI Plus/Pro/Ultra, с подсказкой проверить `one.google.com`) и отображение `НУЖНА ПОДПИСКА AI` в GUI.
* `tools/proxy_manager.py` — В `ProxyWatchdog` добавлена дедупликация повторяющихся одинаковых ошибок (`_log_error_dedup` / `_reset_error_dedup`).
* `tools/unlocker_core.py` — В `_daemon_log()` добавлены защита от подряд идущих дублей и авто-ротация `backups/daemon.log` при >512 КБ.
* `AntigravityUnlocker.exe` — Пересобран с учётом изменений.

---

## [2.7.0] — 2026-12-01

### 🐳 Универсальная поддержка Docker / VPS в `gravity-cli`

#### 📋 Список изменённых файлов:
* `crates/gravity-cli/src/patcher.rs` —
  - Добавлено автообнаружение бинарников `agy` / `language_server` во всех Docker volumes на хосте (`/var/lib/docker/volumes/*/_data/{bin/agy,.gemini/bin/agy,...}`) и в стандартных путях внутри контейнеров (`/data/bin/agy`, `/app/bin/agy`).
  - Добавлен атомарный патч `atomic_replace_file()` (`tmp` + `rename` с сохранением прав): на Linux/macOS патчит запущенные бинарники внутри работающих Docker-контейнеров **без ошибки `ETXTBSY` (Text file busy) и без `docker stop`**.
  - Поддержка явных путей через глобальный флаг `--binary <path>` (можно указывать несколько раз) и переменную `AG_BINARY`.
* `crates/gravity-cli/src/main.rs` — Добавлена команда `gravity-cli docker-hosts [--ip <IP>]` для генерации готового `extra_hosts:` блока для `docker-compose.yml` + пункт в интерактивном меню.
* `crates/gravity-cli/src/daemon.rs` — При установке Linux-демона (`systemd --user` / `crontab`) сохраняются заданные `AG_ROOT` и `AG_BINARY`.
* `tools/version.py`, `crates/gravity-cli/Cargo.toml`, `README.md`, `AntigravityUnlocker.exe` — Синхронизированы до `2.7.0`.

---

## [2.6.0] — 2026-12-01

### 🐧 Полноценный нативный Linux CLI (`gravity-cli` x64/ARM64), интерактивное меню и 5-платформенный CI

#### 📋 Список изменённых и созданных файлов:
* `crates/gravity-cli/src/daemon.rs` — Кросс-платформенный менеджер фонового автопатчера: на Linux регистрирует `systemd --user` unit + timer (`gravity-unlocker.timer`, Вход + каждые 15 мин) с автоматическим fallback на пользовательский `crontab` для WSL 2 / Docker / non-systemd; на macOS `launchd`; на Windows `schtasks /rl HIGHEST`.
* `crates/gravity-cli/src/vpn.rs` — Кросс-платформенный детектор VPN: на Linux читает `/sys/class/net/` без внешних утилит (`tun*`, `wg*`, `tailscale*`, `warp*`, `singbox*`), на macOS `ifconfig`, на Windows `Get-NetAdapter`.
* `crates/gravity-cli/src/patcher.rs` — Расширенный поиск на Linux через `dpkg -L`, `rpm -ql`, `/opt`, `/usr/share`, `/usr/lib`, `~/.local/share`, `~/.gemini/bin/agy` и `AG_ROOT` + модульные тесты `cargo test`.
* `crates/gravity-cli/src/hosts.rs` — Кросс-платформенная очистка DNS-кэша (`resolvectl flush-caches` / `nscd -i hosts` на Linux, `dscacheutil` на macOS, `ipconfig /flushdns` на Windows).
* `crates/gravity-cli/src/main.rs` — Интерактивное терминальное меню (при запуске без аргументов в TTY), подкоманда `daemon <install|remove|status>`, JSON-статус с полями `os` и `daemon_installed`, версия `2.6.0`.
* `tools/unlocker_core.py` & `tools/diagnostics.py` — Добавлены Linux-обнаружение (`dpkg`/`rpm`/`AG_ROOT`), чтение `~/.config/Antigravity*/logs/` и Linux VPN-детектор через `/sys/class/net/`.
* `scripts/install_linux.sh` — 1-строчный установщик Linux CLI (`curl -fsSL ... | bash`) с автоопределением `x86_64` / `aarch64`.
* `.github/workflows/release.yml` — Добавлены нативные Linux-сборки (`ubuntu-24.04` x64 + `ubuntu-24.04-arm` arm64) с прогоном `cargo test`, обновлены GitHub Actions (`checkout@v5`, `setup-python@v6`, `upload/download-artifact@v5`) для устранения предупреждения Node.js 20.
* `tools/version.py`, `crates/gravity-cli/Cargo.toml`, `README.md`, `docs/SYSTEM_ARCHITECTURE.md`, `AntigravityUnlocker.exe` — Синхронизированы на `2.6.0`.

---

## [2.5.0] — 2026-11-29

### 🍏 Полноценная поддержка macOS (Apple Silicon & Intel) и улучшения по аудиту 4 референсов

#### 📋 Список изменённых и созданных файлов:
* `research/antigravity-unlocker/` — Добавлен 4-й референс (`Asalio123/antigravity-unlocker v3.0.0`, Go), обновлены `vezlin1 v3.1.0`, `confeden v2.36.0.4`, `agy-unlock` (`bdefb23`).
* `tools/version.py` — Версия синхронизирована до `2.5.0`.
* `tools/unlocker_core.py` —
  - Полноценная поддержка **macOS (`darwin`)**: поиск `/Applications/Antigravity.app`, `Antigravity IDE.app`, `~/Applications/...`, `~/.gemini/bin/agy`, `/opt/homebrew/bin/agy`.
  - Автоматическая ad-hoc переподпись `resign_macos_binary()` (`xattr -d com.apple.quarantine` + `codesign --force --sign -` + переподпись `.app` бандла) и подсказка про *App Management* при `EPERM`.
  - Строгий фильтр `_is_valid_target_binary()` — исключены служебные `agy-desktop-rtc` и `agy-helper` (фикс из `vezlin1 v3.1.0` для Antigravity 2.35–2.36+).
  - Поддержка macOS `launchd` LaunchAgent (`~/Library/LaunchAgents/com.antigravity.unlocker.daemon.plist`, Вход + каждые 15 мин).
  - Очистка V8-кэша macOS (`~/Library/Application Support/Antigravity*/CachedData`).
* `tools/backup_manager.py` — На macOS бэкапы хранятся строго в `~/Library/Application Support/AntigravityUnlocker/backups` (никогда внутри `.app` бандла, чтобы не нарушать подпись).
* `tools/proxy_manager.py` — Кросс-платформенный `HOSTS_PATH` (`/etc/hosts` на macOS/Linux), `flush_os_dns_cache()` (`dscacheutil -flushcache` + `killall -HUP mDNSResponder`), безопасная запись `hosts` со снятием Read-Only атрибута, расширенные точные CIDR-блоки Google Front End + FakeIP (`198.18.0.0/15`).
* `tools/diagnostics.py` — Добавлен поиск macOS логов `~/Library/Application Support/Antigravity*/logs/language_server.log`.
* `crates/gravity-cli/` — Версия `2.5.0`, кросс-платформенный поиск бинарников (Windows/macOS/Linux), фильтр `desktop-rtc`/`helper`, автоматический `codesign` на macOS и очистка кэша macOS/Linux.
* `Запустить_Анлокер_macOS.command` — 1-клик лаунчер GUI/CLI для macOS из Finder.
* `scripts/build_macos_app.sh` — Локальный сборщик нативного `AntigravityUnlocker.app` + `gravity-cli` на macOS.
* `.github/workflows/build-macos.yml` — Автоматическая CI-сборка `AntigravityUnlocker-macOS-arm64.zip` и `x86_64.zip` в GitHub Actions.

---

## [2.4.0] — 2026-11-25

### ✨ Крупное обновление архитектуры и UX (по итогам аудита `vezlin1 v3.0.0` и `confeden v2.35.0`)

#### 📋 Список изменённых файлов:
* `tools/version.py` — Версия поднята до `2.4.0`.
* `tools/unlocker_core.py` —
  - Внедрён кэш проверки бинарников `inspect_binary_cached()` по `(path, size, mtime_ns)` в памяти и `backups/binary_cache.json` — обновление дашборда за **<5 мс** без повторного чтения 400 МБ файлов.
  - Добавлена `find_locking_app_names()`: при блокировке файла патчер называет конкретные программы (`Antigravity IDE`, `Antigravity (Desktop)`), а не сухую ошибку `PermissionError`.
* `tools/diagnostics.py` —
  - Внедрено **окно свежести 15 минут** (`FRESH_LOG_SECONDS = 900`) в `detect_model_activity()`: старые ошибки из прошлых сессий больше не подсвечивают статус красным.
  - Разделено 6 точных состояний модели: `WORKING`, `RATE_LIMITED` (429), `VERIFICATION_REQUIRED`, `LICENSE_REQUIRED`, `BLOCKED` (400/403), `IDLE`.
* `tools/proxy_manager.py` —
  - Многоступенчатая проверка прокси `TCP -> TLS -> Сертификат -> HTTP (non-5xx)` с классификацией `FailureStage` и советом пользователю + авто-retry через 3 секунды при сбое.
  - `ProxyWatchdog` теперь автоматически отслеживает включение/выключение VPN, сбрасывает DNS-кэш и перепроверяет рабочий узел.
* `tools/gui_app.py` —
  - Полный рефакторинг интерфейса на 3 чистые вкладки (`📊 Обзор`, `🛠️ Инструменты`, `🌐 Сеть и Бэкапы`) — ни одной обрезанной кнопки и максимум читаемости.
  - Добавлен переключатель **☀️ Светлая (Catppuccin Latte) / 🌙 Тёмная (Catppuccin Mocha)** тема в шапке окна.
  - Использование `inspect_binary_cached()` и отображение всех 6 статусов модели.
* `mcp/win_unlocker_mcp.py`, `crates/gravity-cli/`, `unlocker.ps1`, `tools/unlocker.sh`, `Запустить_Анлокер.bat`, `README.md`, `docs/SYSTEM_ARCHITECTURE.md` — Синхронизированы на `2.4.0`, пересобраны `AntigravityUnlocker.exe` и `gravity-cli.exe`.

---

## [2.3.0] — 2026-11-25

### 🐛 Исправление логов GUI, демона автопатча, TCP-парсера и синхронизация версий

#### 📋 Список изменённых и созданных файлов:
* `tools/version.py` — Создан единый источник правды для версии приложения (`APP_VERSION = "2.3.0"`, `APP_TITLE`).
* `tools/gui_app.py` —
  - Добавлен потокобезопасный перехватчик `ConsoleStreamRedirector` (`sys.stdout`/`sys.stderr` → `self.console`) и перевод `self.log()` в главный UI-поток через `self.after(0, ...)`. Исправлена пустая консоль при запуске патча из `--windowed` `.exe`.
  - Добавлена кнопка **«📋 Копировать лог»** в шапке консоли.
  - Исправлена обрезка кнопки **«🚀 GitHub»** в 3-м ряду (окно `980x760`, компактные подписи кнопок).
  - Карточка демона теперь диагностирует ошибку `0x800702E4` (`ОШИБКА UAC [ПЕРЕУСТАНОВИТЕ]`) и чинит задачу одним кликом.
* `tools/unlocker_core.py` —
  - Исправлен демон автопатча `install_task_daemon()`: регистрация через `Register-ScheduledTask` с **`-RunLevel Highest`** (устраняет `0x800702E4` для `AntigravityUnlocker.exe` с `--uac-admin`) и двумя триггерами (**Вход в систему + каждые 15 минут**).
  - Добавлено логирование фоновой работы демона в `backups/daemon.log` и функция `get_daemon_info()`.
  - Исправлен `parse_tcp_global()` (устранено `UNKNOWN` в `--windowed` `.exe`: добавлен `CREATE_NO_WINDOW`, декодирование `utf-8`/`cp866`/`cp1251` и поддержка русской/английской локалей Windows).
* `tools/diagnostics.py`, `tools/unlocker.py`, `mcp/win_unlocker_mcp.py`, `crates/gravity-cli/Cargo.toml`, `crates/gravity-cli/src/main.rs`, `unlocker.ps1`, `tools/unlocker.sh`, `Запустить_Анлокер.bat`, `README.md`, `docs/SYSTEM_ARCHITECTURE.md` — Все версии синхронизированы до `2.3.0`.
* `AntigravityUnlocker.exe` и `crates/gravity-cli/target/release/gravity-cli.exe` — Пересобраны в версии `2.3.0`.

#### 💡 Обоснование изменений:
* В `--windowed` сборке `sys.stdout` не был привязан к Tkinter-виджету, из-за чего весь вывод `execute_unlock()` терялся.
* Задача Планировщика `AntigravityUnlockerDaemon` ранее создавалась без `/rl HIGHEST` и падала при каждом запуске с кодом `-2147024156` (`0x800702E4: ERROR_ELEVATION_REQUIRED`).

---

## [2.2.1] — 2026-11-23

### 🔧 Исправление анлока для Antigravity IDE 2.6+ (`~/.gemini/bin/agy.exe` и `agy.version.json`)

#### 📋 Список изменённых файлов:
* `tools/unlocker_core.py` — Исправлена функция `safe_terminate_process()` (убран безусловный пропуск `--hub`, защищается только реальное дерево предков `my_pids`, чтобы автономный `AntigravityUnlocker.exe` мог закрыть и пропатчить `agy.exe`). Добавлена `sync_agy_sidecar_metadata()`, сохраняющая исходный `mtime` и обновляющая `mtimeMs`/`sha512` в `agy.version.json` (для прохождения `doesSidecarMatchStats` в `extensions/agy/vscode/extension.js`).
* `tools/diagnostics.py` — В `get_candidate_log_paths()` добавлен прямой путь `~/.gemini/antigravity/cli.log`, а в `_LS_REFUSAL_RE` добавлен паттерн `reason=ineligible` (для диагностики отказа `get_auth_status valid=false` в IDE).
* `AntigravityUnlocker.exe` — Пересобран автономный GUI-бинарник с исправлением.

#### 💡 Обоснование изменений:
* Начиная с обновления Antigravity IDE от 17 ноября, расширение `extensions/agy` скачивает автономный бэкенд `v1.5.15` в `~/.gemini/bin/agy.exe` и проверяет `mtimeMs`/`sha512` через `agy.version.json`. Из-за старого фильтра `--hub` файл `agy.exe` не закрывался и оставался непропатченным (`reason=ineligible`).

---

## [2.2.0] — 2026-11-23

### 🛡️ Обновление по результатам аудита референсов (confeden v2.32.2.1–v2.34.0, agy-unlock v2.2.5, vezlin1 v2.5.0)

#### 📋 Список изменённых файлов:
* `tools/backup_manager.py` — Внедрён транзакционный журнал патчей `backups/journal.json` с поточным расчётом SHA-256 (`compute_sha256`, `record_patch_journal`, `load_patch_journal`, `clear_journal_entry`). При `restore_backup()` добавлена защита от перезаписи обновлённого Google бинарника старым бэкапом.
* `tools/unlocker_core.py` — Добавлены:
  - `cleanup_orphaned_processes()`: безопасная уборка зависших (осиротевших) процессов Antigravity / Sidecar SDK с мёртвым родительским PID без затрагивания активного дерева и `--hub`.
  - `reopen_ide_interactive()`: безопасный перезапуск IDE из фоновой Session 0 через одноразовую интерактивную задачу `schtasks /it`.
  - Параллельный быстрый откат `execute_rollback()` через `ThreadPoolExecutor` (включая снятие задачи автопатчера).
  - Фиксация SHA-256 транзакций в `patch_binaries()` / `unpatch_binaries()`.
* `tools/diagnostics.py` — Добавлены:
  - Детектор активного VPN (`detect_active_vpn`) со списком путей для исключений Split Tunneling.
  - Расширенный парсер логов `detect_model_activity()` с разделением `403 UNSUPPORTED_LOCATION` (авторизация `onboardUser` / `FetchConfig`) и `400 FAILED_PRECONDITION`, извлечением `detected_location` и дедупликацией `API Error: {Reason:UNSUPPORTED_LOCATION}`.
  - Экспорт структурированного JSON-отчёта (`--json`, `collect_diagnostics_report()`).
* `tools/proxy_manager.py` — В `SNI_HOSTS` добавлен `aicode.googleapis.com`, добавлена проверка `is_direct_google_ip()` против `passthrough`-утечек.
* `tools/gui_app.py` — Обновлён интерфейс до версии 2.2: добавлен динамический VPN-баннер с кнопкой «📋 Скопировать пути для Split Tunneling» и кнопка «🧽 Убрать зависшие процессы».
* `crates/gravity-cli/Cargo.toml` и `crates/gravity-cli/src/main.rs` — Обновлено нативное Rust-ядро до `2.2.0`: добавлены `status --json`, детектор активных VPN-адаптеров и проверка `passthrough_warning`.
* `mcp/win_unlocker_mcp.py` — В `status()` добавлены данные детектора VPN и версия `2.2.0`, добавлен новый MCP-инструмент `cleanup_orphans()`.
* `docs/SYSTEM_ARCHITECTURE.md` — Обновлена архитектурная документация.

#### 💡 Обоснование изменений:
* Предотвращена блокировка патчинга зависшими процессами Sidecar SDK после закрытия IDE.
* Исключён риск повреждения обновлённой IDE старым бэкапом при откате (SHA-256 журнал).
* Ускорен полный откат системы за счёт параллельного выполнения независимых шагов.
* Пользователи с активным VPN сразу видят предупреждение и в 1 клик копируют пути для Split Tunneling.
* Диагностика точно отличает блокировку входа (403) от блокировки модели (400) и умеет отдавать JSON для AI-агентов.

#### 🔄 Сведения о совместимости, миграциях и откате:
* Breaking changes отсутствуют, 100% обратная совместимость.
* Журнал `backups/journal.json` создаётся автоматически при первом патчинге и не требует миграции.

---

## [2.1.0] — 2026-11-17

### ⚡ Комплексный релиз Antigravity Unlocker 2.1: Rust Core, Safe Process Protection, TCP Tuning, V8 Cleaner & Multi-Orchestrator

#### 📋 Список изменённых и созданных файлов:
* `crates/gravity-cli/` — Создано нативное Rust 1.75+ ядро (`Cargo.toml`, `src/main.rs`, `src/patcher.rs`, `src/hosts.rs`, `src/benchmark.rs`, `src/cache.rs`, `src/tcp_tune.rs`) с нулевыми внешними зависимостями рантайма, асинхронным Tokio бенчмаркингом и in-place memory-mapped патчингом.
* `tools/unlocker_core.py` — Реализована интеллектуальная защита процессов `safe_terminate_process` (исключающая случайное завершение текущего IDE/Hub агента), отложенное применение патчей `.pending_patch`, расширенный поиск бинарников через реестр и Scoop, TCP тюнинг и интеграция Планировщика задач.
* `tools/unlocker.py` — Полный рефакторинг в современный CLI-адаптер поверх `unlocker_core.py` с устранением устаревших вызовов NRPT.
* `tools/gui_app.py` — Добавлена кнопка мгновенного перезапуска от Администратора (`🛡️ Перезапуск от Администратора`), обновлены 8 карточек мониторинга (включая TCP-стек, V8 кэш и статус фонового демона).
* `tools/diagnostics.py` — Добавлен сканер живых логов `detect_model_activity`, проверка TCP Auto-Tuning, домен `aicode.googleapis.com` включен во все тесты.
* `tools/proxy_manager.py` & `tools/pin_hosts.py` — Добавлен критический домен `aicode.googleapis.com` для полного устранения утечек локации RU в ответах `FetchConfig`.
* `unlocker.ps1` — Создан native PowerShell-скрипт в соответствии со стандартами `powershell-windows` (ASCII-маркеры, строгая типизация, UAC само-элевация).
* `tools/unlocker.sh` — Создан кросс-платформенный POSIX / Linux / macOS шелл-скрипт (`set -euo pipefail`).
* `Запустить_Анлокер.bat` — Добавлен автоматический запрос повышенных привилегий Администратора (UAC RunAs).
* `Собрать_Rust_Ядро.bat` — 1-click скрипт компиляции Rust-бинарника `gravity-cli.exe`.
* `docs/SYSTEM_ARCHITECTURE.md` — Создана полная архитектурная спецификация системы 2.1.
* `docs/CODE_MAP.md` — Актуализирована структура модулей и функций.
* `docs/RESEARCH_REPORT.md` — Аналитический отчет аудита сторонних решений.

#### 💡 Обоснование изменений:
* Устранена ключевая причина ошибки 403 Forbidden ("User location is not supported") на российских аккаунтах Google: добавлен домен `aicode.googleapis.com` в таблицу hosts-pinning.
* Предотвращен риск самоликвидации активной сессии IDE при вызове патчера за счет умного анализа PID и параметров командной строки (`--hub`, `--app_data_dir`).
* Реализован механизм `.pending_patch`, позволяющий безопасно обновлять бинарники даже в процессе работы IDE.
* Создано сверхбыстрое Rust-ядро (время параллельного бенчмаркинга пула прокси <50 мс, время применения mmap-патча <1 мс).
* Обеспечена автоматическая синхронизация при обновлениях Antigravity через системный Планировщик задач Windows (`schtasks`).

#### 🔄 Сведения о совместимости, миграциях и откате:
* Обратная совместимость: 100% сохранена. Все изменения в `hosts`, сетевом стеке TCP и бинарниках полностью откатываются одной командой (`unlocker.py --restore`, `unlocker.ps1 -Action Rollback` или кнопкой "Откатить все" в GUI).
* Исходные настройки TCP сохраняются в `backups/tcp_state.json`.

---

## [2.1.0-alpha] — 2026-11-17

### 🔬 Исследование и сравнительный анализ ведущих сторонних аналогов

#### 📋 Список изменённых и созданных файлов:
* `docs/RESEARCH_REPORT.md` — Создан подробный аналитический отчет с детальным разбором архитектуры, сравнительной таблицей и планом переноса лучших практик из `vezlin1/antigravity-bypass-russia`, `confeden/Antigravity` и `trustybird/agy-unlock`.
* `.gitignore` — В исключения добавлена папка `research/` со склонированными репозиториями.
* `docs/CHANGELOG.md` — Зафиксированы результаты аудита и дорожная карта инженерных улучшений.

#### 💡 Обоснование изменений:
* Проведен глубокий технический аудит трех ключевых открытых решений на Rust и Python.
* Выделены ключевые инженерные преимущества для заимствования:
  1. Патч переменной окружения `https_proxy` -> `AG_LS_PROXY` (11 байт в 11 байт) для изоляции проксирования `language_server` без поломки глобальной сети.
  2. Глубокий алгоритм обнаружения установленных копий IDE через реестр Windows (`Uninstall\...\InstallLocation`), Scoop (`scoop/apps`) и `~/.gemini/bin`.
  3. Очистка кэшей V8 (`CachedData`, `Code Cache/js`) после патчинга `main.js`.
  4. Анализ живых ответов модели через логи (`...streamGenerateContent... ResponseID:...`) для отображения честного статуса работоспособности.
  5. Оптимизация сетевого стека TCP Windows (`autotuninglevel=normal`, `fastopen=enabled`).
  6. Фоновый автопатчер при входе в систему через Планировщик Windows (`schtasks`).

#### 🔄 Сведения о совместимости и откат:
* Никаких breaking changes в текущий рантайм `gravity-def` не вносилось.
* Склонированные репозитории размещены в изолированной папке `research/` и исключены из Git.

---

## [2.0.0] — 2026-10-28

### 🔍 Реверс-инжиниринг и распаковка исходного проекта из `AntigravityUnlocker.exe`

#### 📋 Список восстановленных и созданных файлов:
* `gui.py` — Восстановлена основная точка входа графического интерфейса (извлечена из `gui.pyc` с воссозданием запуска `AntigravityUnlockerApp`).
* `Запустить_Анлокер.bat` — Windows-батник для быстрого запуска GUI с кодировкой UTF-8.
* `Опубликовать_на_GitHub.bat` — Батник запуска скрипта публикации на GitHub (`tools/github_publisher.py`).
* `PROJECT_RULES.md` — Извлечена подробная база знаний проекта, архитектура маршрутизации, спецификация доменов и правила бинарного патчинга.
* `README.md` — Создана полная документация на русском языке с описанием архитектуры, возможностей, способов запуска и MCP-интеграции.
* `LICENSE` — Добавлена стандартная лицензия MIT.
* `.gitignore` — Настроены правила исключения скомпилированных артефактов Python, дампов бэкапов и временных файлов распаковщика.
* `docs/ARCHITECTURE.md` — Архитектурная документация сетевой изоляции и уровней маршрутизации.
* `docs/CODE_MAP.md` — Полная карта файлов и аудит безопасности компонентов.
* `docs/CONTRIBUTING.md` — Руководство контрибьютора.
* `docs/FAQ.md` — Ответы на частые вопросы пользователей.
* `docs/SECURITY.md` — Политика безопасности.
* `docs/social_preview.png` — Восстановленный баннер превью проекта.
* `docs/CHANGELOG.md` — Данный журнал изменений.
* `tools/gui_app.py` — Исходный код Catppuccin Mocha графического интерфейса (Tkinter).
* `tools/unlocker_core.py` — Исходный код ядра модификаций (hosts-pinning, бинарный патчинг, настройки IDE).
* `tools/proxy_manager.py` — Менеджер пула европейских SNI-прокси и фоновый сервис Watchdog.
* `tools/pin_hosts.py` — Модуль атомарного управления блоком hosts.
* `tools/backup_manager.py` — Менеджер резервных копий с SHA-256 контрольными суммами.
* `tools/diagnostics.py` — Утилита комплексной сетевой диагностики.
* `tools/unlocker.py` — Консольная утилита разблокировки (CLI).
* `tools/test_proxies.py` — Скрипт тестирования задержки и сертификатов узлов пула.
* `tools/test_http_proxy.py` — Скрипт проверки HTTP-прокси.
* `tools/cloudflare_worker.js` — Исходный код Cloudflare Worker L7 для обхода блокировки российских Google-аккаунтов.
* `tools/generate_social_preview.py` — Генератор графического баннера превью.
* `mcp/win_unlocker_mcp.py` — FastMCP-сервер для программного управления анлокером из AI-агентов.

#### 💡 Обоснование изменений:
* Исходный исполняемый файл `AntigravityUnlocker.exe` (14.4 МБ) представлял собой PyInstaller CArchive-бандл (Python 3.14).
* В рамках реверс-инжиниринга проведена идентификация заголовков PE32+, обнаружена структура PyInstaller MEI cookie, извлечены модули CArchive и распакованы все встроенные исходные файлы `.py`, `.js`, `.md` и графические ассеты.
* Структура проекта полностью развернута в корне рабочей области `e:\DEV\Project\gravity-def` в исходном виде, готовом к запуску, модификации и развитию без бинарных блобов.

#### 🔄 Сведения о совместимости и откат:
* Исходный файл `AntigravityUnlocker.exe` сохранен без изменений.
* Проект полностью автономен и не требует сторонних зависимостей из `pip` для базовой работы (Zero Dependencies).
* Действия для отката: при необходимости удалить сгенерированные файлы или переключить ветку Git.

