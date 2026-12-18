import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

# Ensure tools directory in path
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from tools.version import APP_VERSION, APP_TITLE
from tools.unlocker_core import (
    is_admin, elevate_process, execute_unlock, execute_rollback,
    patch_binaries, unpatch_binaries, set_ipv4_priority,
    configure_ide_settings, configure_env_vars, get_binary_paths,
    clean_ide_cache, tune_tcp_stack, restore_tcp_stack, parse_tcp_global,
    install_task_daemon, uninstall_task_daemon, get_daemon_status, get_daemon_info,
    cleanup_orphaned_processes, inspect_binary_cached,
)
from tools.proxy_manager import (
    find_best_proxy, pin_hosts, unpin_hosts, get_current_pinned_ip,
    probe_single_host, PROXIES_POOL, watchdog_instance
)
from tools.backup_manager import create_backup, restore_backup, list_backups
from tools.diagnostics import (
    BINARY_STATUS_LABELS, detect_model_activity, detect_active_vpn,
    summarize_binary_patch_status,
)

# Палитры тем: Catppuccin Mocha (тёмная) и Catppuccin Latte (светлая)
THEMES = {
    "dark": {
        "BG_MAIN": "#1E1E2E",
        "BG_CARD": "#252538",
        "BG_CARD_BORDER": "#313244",
        "BG_CONSOLE": "#181825",
        "TEXT_MAIN": "#CDD6F4",
        "TEXT_MUTED": "#A6ADC8",
        "ACCENT_BLUE": "#89B4FA",
        "ACCENT_GREEN": "#A6E3A1",
        "ACCENT_RED": "#F38BA8",
        "ACCENT_YELLOW": "#F9E2AF",
        "ACCENT_PURPLE": "#CBA6F7",
    },
    "light": {
        "BG_MAIN": "#EFF1F5",
        "BG_CARD": "#FFFFFF",
        "BG_CARD_BORDER": "#CCD0DA",
        "BG_CONSOLE": "#E6E9EF",
        "TEXT_MAIN": "#4C4F69",
        "TEXT_MUTED": "#6C6F85",
        "ACCENT_BLUE": "#1E66F5",
        "ACCENT_GREEN": "#40A02B",
        "ACCENT_RED": "#D20F39",
        "ACCENT_YELLOW": "#DF8E1D",
        "ACCENT_PURPLE": "#8839EF",
    },
}

# Colors - Default Dark Theme (Catppuccin Mocha)
BG_MAIN = THEMES["dark"]["BG_MAIN"]
BG_CARD = THEMES["dark"]["BG_CARD"]
BG_CARD_BORDER = THEMES["dark"]["BG_CARD_BORDER"]
BG_CONSOLE = THEMES["dark"]["BG_CONSOLE"]
TEXT_MAIN = THEMES["dark"]["TEXT_MAIN"]
TEXT_MUTED = THEMES["dark"]["TEXT_MUTED"]
ACCENT_BLUE = THEMES["dark"]["ACCENT_BLUE"]
ACCENT_GREEN = THEMES["dark"]["ACCENT_GREEN"]
ACCENT_RED = THEMES["dark"]["ACCENT_RED"]
ACCENT_YELLOW = THEMES["dark"]["ACCENT_YELLOW"]
ACCENT_PURPLE = THEMES["dark"]["ACCENT_PURPLE"]

class ConsoleStreamRedirector:
    """Потокобезопасный перехватчик stdout/stderr для отображения всех print() в GUI-консоли."""
    def __init__(self, app, is_err=False):
        self.app = app
        self.is_err = is_err
        self._buf = ""

    def write(self, s):
        if not s:
            return 0
        self._buf += str(s)
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            text = line.rstrip("\r")
            if text:
                prefix = "[ERR] " if self.is_err and not text.startswith("[") else ""
                self.app.log(prefix + text)
        return len(s)

    def flush(self):
        if self._buf.strip():
            text = self._buf.rstrip("\r\n")
            self._buf = ""
            self.app.log(text)

    def isatty(self):
        return False


class AntigravityUnlockerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.theme_name = "dark"
        self.theme = THEMES["dark"]
        self._themed_containers = []
        self._themed_cards = []
        self._themed_muted_labels = []

        self.title(f"{APP_TITLE} — Полный обход ограничений Google AI")
        self.geometry("980x760")
        self.minsize(920, 660)
        self.configure(bg=self.theme["BG_MAIN"])
        self._vpn_split_paths = []

        # Style configuration
        self.setup_styles()
        
        # UI Elements
        self.create_header()
        self.create_vpn_banner()
        self.create_tabs()

        # Перенаправляем stdout/stderr в консоль GUI (критично для --windowed .exe!)
        self._orig_stdout = sys.stdout
        self._orig_stderr = sys.stderr
        sys.stdout = ConsoleStreamRedirector(self, is_err=False)
        sys.stderr = ConsoleStreamRedirector(self, is_err=True)

        # Start initial status check
        self.log(f"[*] Запуск интерфейса {APP_TITLE}...")
        self.check_admin_status()
        self.refresh_dashboard_async()

    def setup_styles(self):
        t = self.theme
        self.style = ttk.Style()
        self.style.theme_use("clam")

        self.style.configure("TFrame", background=t["BG_MAIN"])
        self.style.configure("Card.TFrame", background=t["BG_CARD"], relief="solid", borderwidth=1)
        self.style.configure("TLabel", background=t["BG_MAIN"], foreground=t["TEXT_MAIN"], font=("Segoe UI", 10))
        self.style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"), foreground=t["ACCENT_BLUE"])
        self.style.configure("TNotebook", background=t["BG_MAIN"], borderwidth=0)
        self.style.configure(
            "TNotebook.Tab",
            background=t["BG_CARD"],
            foreground=t["TEXT_MUTED"],
            padding=(14, 7),
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
        )
        self.style.map(
            "TNotebook.Tab",
            background=[("selected", t["ACCENT_BLUE"])],
            foreground=[("selected", "#11111B" if self.theme_name == "dark" else "#FFFFFF")],
        )

    def toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.theme = THEMES[self.theme_name]
        t = self.theme
        self.configure(bg=t["BG_MAIN"])
        self.setup_styles()

        for w in self._themed_containers:
            try:
                w.configure(bg=t["BG_MAIN"])
            except Exception:
                pass
        for c in self._themed_cards:
            try:
                c.configure(bg=t["BG_CARD"], highlightbackground=t["BG_CARD_BORDER"])
                for child in c.winfo_children():
                    child.configure(bg=t["BG_CARD"])
            except Exception:
                pass
        for lbl in self._themed_muted_labels:
            try:
                lbl.configure(fg=t["TEXT_MUTED"])
            except Exception:
                pass
        try:
            self.title_label.configure(bg=t["BG_MAIN"], fg=t["ACCENT_BLUE"])
            self.admin_badge.configure(bg=t["BG_MAIN"])
            self.console.configure(bg=t["BG_CONSOLE"], fg=t["TEXT_MAIN"], highlightbackground=t["BG_CARD_BORDER"])
            self.btn_theme.configure(
                text="🌙 Тёмная" if self.theme_name == "light" else "☀️ Светлая",
                bg=t["BG_CARD"],
                fg=t["TEXT_MAIN"],
            )
            self.btn_refresh.configure(
                bg=t["BG_CARD"],
                fg=t["ACCENT_BLUE"],
            )
        except Exception:
            pass
        self.log(f"[*] Тема интерфейса переключена: {'Светлая (Catppuccin Latte)' if self.theme_name == 'light' else 'Тёмная (Catppuccin Mocha)'}.")

    def create_tabs(self):
        t = self.theme
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=16, pady=(2, 10))

        self.tab_overview = tk.Frame(self.notebook, bg=t["BG_MAIN"])
        self.tab_tools = tk.Frame(self.notebook, bg=t["BG_MAIN"])
        self.tab_network = tk.Frame(self.notebook, bg=t["BG_MAIN"])
        self._themed_containers.extend([self.tab_overview, self.tab_tools, self.tab_network])

        self.notebook.add(self.tab_overview, text="📊 Обзор")
        self.notebook.add(self.tab_tools, text="🛠️ Инструменты")
        self.notebook.add(self.tab_network, text="🌐 Сеть и Бэкапы")

        self.create_dashboard(self.tab_overview)
        self.create_primary_actions(self.tab_overview)
        self.create_console(self.tab_overview)
        self.create_tools_tab(self.tab_tools)
        self.create_network_tab(self.tab_network)

    def log(self, text, color=None):
        if threading.current_thread() is not threading.main_thread():
            try:
                self.after(0, self.log, text, color)
            except Exception:
                pass
            return
        try:
            self.console.config(state="normal")
            ts = time.strftime("[%H:%M:%S] ")
            self.console.insert(tk.END, ts + str(text) + "\n")
            self.console.see(tk.END)
            self.console.config(state="disabled")
        except Exception:
            pass

    def check_admin_status(self):
        if is_admin():
            self.admin_badge.config(text="● Права Администратора: ДА", foreground=ACCENT_GREEN)
            self.btn_elevate.pack_forget()
            self.log("[+] Приложение запущено с правами Администратора.")
        else:
            self.admin_badge.config(text="● Права Администратора: НЕТ", foreground=ACCENT_RED)
            self.btn_elevate.pack(side="right", padx=(0, 10))
            self.log("[!] Внимание: Для изменения hosts, сетевых политик и TCP требуются права Администратора.")

    def request_elevation(self):
        self.log("[*] Запрос повышения привилегий через UAC...")
        elevate_process()

    def create_header(self):
        t = self.theme
        header_frame = tk.Frame(self, bg=t["BG_MAIN"], pady=8, padx=20)
        header_frame.pack(fill="x")
        self._themed_containers.append(header_frame)

        self.title_label = tk.Label(
            header_frame, 
            text=f"🚀 {APP_TITLE}", 
            font=("Segoe UI", 17, "bold"),
            bg=t["BG_MAIN"], 
            fg=t["ACCENT_BLUE"]
        )
        self.title_label.pack(side="left")

        self.btn_theme = tk.Button(
            header_frame,
            text="☀️ Светлая",
            command=self.toggle_theme,
            bg=t["BG_CARD"],
            fg=t["TEXT_MAIN"],
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2"
        )
        self.btn_theme.pack(side="right", padx=(6, 0))

        self.btn_refresh = tk.Button(
            header_frame,
            text="🔄 Обновить",
            command=lambda: self.refresh_dashboard_async(force=True),
            bg=t["BG_CARD"],
            fg=t["ACCENT_BLUE"],
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2"
        )
        self.btn_refresh.pack(side="right", padx=(10, 0))

        self.admin_badge = tk.Label(
            header_frame,
            text="● Проверка прав...",
            font=("Segoe UI", 10, "bold"),
            bg=t["BG_MAIN"],
            fg=t["ACCENT_YELLOW"]
        )
        self.admin_badge.pack(side="right")

        self.btn_elevate = tk.Button(
            header_frame,
            text="🛡️ Перезапуск от Администратора",
            command=self.request_elevation,
            bg=t["ACCENT_RED"],
            fg="#11111B",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=8,
            pady=2,
            cursor="hand2"
        )

    def create_vpn_banner(self):
        self.vpn_banner = tk.Frame(self, bg="#451A1A", padx=12, pady=6, highlightbackground=ACCENT_RED, highlightthickness=1)
        self.lbl_vpn_warn = tk.Label(
            self.vpn_banner,
            text="⚠️ Обнаружен активный VPN — добавьте бинарники в Split Tunneling",
            font=("Segoe UI", 9, "bold"),
            bg="#451A1A",
            fg=ACCENT_YELLOW
        )
        self.lbl_vpn_warn.pack(side="left")

        btn_copy_split = tk.Button(
            self.vpn_banner,
            text="📋 Скопировать пути для Split Tunneling",
            font=("Segoe UI", 8, "bold"),
            bg=ACCENT_YELLOW,
            fg="#11111B",
            relief="flat",
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.copy_vpn_split_paths
        )
        btn_copy_split.pack(side="right")

    def copy_vpn_split_paths(self):
        paths = self._vpn_split_paths or get_binary_paths()
        if not paths:
            self.log("[i] Пути для Split Tunneling не найдены.")
            return
        text = "\n".join(paths)
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        self.log(f"[+] Скопировано {len(paths)} путей в буфер обмена для Split Tunneling VPN.")

    def create_dashboard(self, parent=None):
        t = self.theme
        root = parent if parent is not None else self
        dash_frame = tk.Frame(root, bg=t["BG_MAIN"], padx=6, pady=6)
        dash_frame.pack(fill="x")
        self._themed_containers.append(dash_frame)

        for col in range(4):
            dash_frame.columnconfigure(col, weight=1)

        def _make_card(row, col, title, init_text, init_fg):
            c = tk.Frame(dash_frame, bg=t["BG_CARD"], padx=10, pady=8, highlightbackground=t["BG_CARD_BORDER"], highlightthickness=1)
            c.grid(row=row, column=col, padx=4, pady=3, sticky="nsew")
            self._themed_cards.append(c)
            lbl_t = tk.Label(c, text=title, font=("Segoe UI", 9), bg=t["BG_CARD"], fg=t["TEXT_MUTED"])
            lbl_t.pack(anchor="w")
            self._themed_muted_labels.append(lbl_t)
            lbl_v = tk.Label(c, text=init_text, font=("Segoe UI", 10, "bold"), bg=t["BG_CARD"], fg=init_fg)
            lbl_v.pack(anchor="w", pady=(2, 0))
            return lbl_v

        self.lbl_patch_status  = _make_card(0, 0, "Бинарный патч", "Проверка...", t["ACCENT_YELLOW"])
        self.lbl_hosts_status  = _make_card(0, 1, "Привязка Hosts", "Проверка...", t["ACCENT_YELLOW"])
        self.lbl_ping_status   = _make_card(0, 2, "Gemini API TLS/HTTP", "Тестирование...", t["ACCENT_YELLOW"])
        self.lbl_ipv4_status   = _make_card(0, 3, "Приоритет IPv4", "Активен", t["ACCENT_GREEN"])
        self.lbl_model_status  = _make_card(1, 0, "Статус модели (15 мин)", "Анализ логов...", t["ACCENT_YELLOW"])
        self.lbl_tcp_status    = _make_card(1, 1, "Сетевой стек TCP", "Проверка...", t["ACCENT_YELLOW"])
        self.lbl_daemon_status = _make_card(1, 2, "Автопатч (Daemon)", "Проверка...", t["ACCENT_YELLOW"])
        self.lbl_cache_status  = _make_card(1, 3, "Кэш V8 / Electron", "Готов к очистке", t["ACCENT_PURPLE"])

    def create_primary_actions(self, parent):
        t = self.theme
        btn_frame = tk.Frame(parent, bg=t["BG_MAIN"], padx=6, pady=6)
        btn_frame.pack(fill="x")
        self._themed_containers.append(btn_frame)

        btn_unlock = tk.Button(
            btn_frame,
            text="⚡ АКТИВИРОВАТЬ АНЛОК (Smart Hosts + AG_LS_PROXY + TCP + Кэш)",
            font=("Segoe UI", 11, "bold"),
            bg="#2E7D32",
            fg="white",
            activebackground="#388E3C",
            activeforeground="white",
            relief="flat",
            padx=15,
            pady=10,
            cursor="hand2",
            command=self.run_unlock_thread
        )
        btn_unlock.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_rollback = tk.Button(
            btn_frame,
            text="🔄 ПОЛНЫЙ ОТКАТ (Rollback)",
            font=("Segoe UI", 10, "bold"),
            bg="#C62828",
            fg="white",
            activebackground="#D32F2F",
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=10,
            cursor="hand2",
            command=self.run_rollback_thread
        )
        btn_rollback.pack(side="right", padx=(6, 0))

    def create_tools_tab(self, parent):
        t = self.theme
        grid = tk.Frame(parent, bg=t["BG_MAIN"], padx=10, pady=12)
        grid.pack(fill="both", expand=True)
        self._themed_containers.append(grid)

        for col in range(2):
            grid.columnconfigure(col, weight=1)

        def _tool_btn(row, col, text, desc, bg_hex, active_hex, cmd):
            card = tk.Frame(grid, bg=t["BG_CARD"], padx=14, pady=12, highlightbackground=t["BG_CARD_BORDER"], highlightthickness=1)
            card.grid(row=row, column=col, padx=6, pady=6, sticky="nsew")
            self._themed_cards.append(card)
            lbl = tk.Label(card, text=desc, font=("Segoe UI", 9), bg=t["BG_CARD"], fg=t["TEXT_MUTED"], justify="left", wraplength=390)
            lbl.pack(anchor="w", pady=(0, 8))
            self._themed_muted_labels.append(lbl)
            btn = tk.Button(
                card, text=text, font=("Segoe UI", 10, "bold"),
                bg=bg_hex, fg="white", activebackground=active_hex, activeforeground="white",
                relief="flat", padx=12, pady=6, cursor="hand2", command=cmd
            )
            btn.pack(anchor="w")
            return btn

        self.btn_daemon_toggle = _tool_btn(
            0, 0, "⏰ Автопатч при входе (15 мин)",
            "Фоновая задача Планировщика Windows с RunLevel Highest (автопатч после обновлений Google IDE/agy).",
            "#00695C", "#00897B", self.run_daemon_toggle_thread
        )
        self.btn_watchdog = _tool_btn(
            0, 1, "🐕 Watchdog: ВКЛЮЧЕН",
            "Фоновый мониторинг узла (HTTP+TLS) и авто-реакция на включение/выключение VPN с авто-переключением.",
            "#1B5E20", "#2E7D32", self.toggle_watchdog
        )
        self.btn_tcp = _tool_btn(
            1, 0, "⚡ Тюнинг TCP стека Windows",
            "Включает Window Auto-Tuning (normal), TCP Fast Open, RSS и PRR для стабильного gRPC-стриминга.",
            "#1565C0", "#1976D2", self.run_tcp_tune_thread
        )
        _tool_btn(
            1, 1, "🧹 Очистить кэш V8 / Electron",
            "Удаляет CachedData и Code Cache/js, чтобы IDE сразу подхватила изменения без старого байткода.",
            "#4527A0", "#5E35B1", self.run_clean_cache_thread
        )
        _tool_btn(
            2, 0, "🧽 Убрать зависшие процессы",
            "Безопасно завершает осиротевшие процессы Sidecar SDK / language_server без живого родителя.",
            "#004D40", "#00695C", self.run_cleanup_orphans_thread
        )
        _tool_btn(
            2, 1, "🔍 Полная диагностика",
            "8-этапная проверка hosts, NRPT, DNS, TLS/HTTP 443, бинарных патчей, живых логов, TCP и VPN.",
            "#37474F", "#455A64", self.run_diagnostics_thread
        )
        _tool_btn(
            3, 0, "⚡ Тест пула SNI-прокси",
            "Параллельный бенчмарк всех зарубежных узлов (TCP + TLS + HTTP non-5xx) с выбором самого быстрого.",
            "#283593", "#3949AB", self.run_find_proxy_thread
        )
        _tool_btn(
            3, 1, "🔑 Перезапустить от Администратора",
            "Повторный запуск приложения с повышенными привилегиями UAC для работы с hosts и Планировщиком.",
            "#4A148C", "#6A1B9A", lambda: elevate_process([])
        )

    def create_network_tab(self, parent):
        t = self.theme
        grid = tk.Frame(parent, bg=t["BG_MAIN"], padx=10, pady=12)
        grid.pack(fill="both", expand=True)
        self._themed_containers.append(grid)

        for col in range(2):
            grid.columnconfigure(col, weight=1)

        def _net_btn(row, col, text, desc, bg_hex, active_hex, cmd):
            card = tk.Frame(grid, bg=t["BG_CARD"], padx=14, pady=12, highlightbackground=t["BG_CARD_BORDER"], highlightthickness=1)
            card.grid(row=row, column=col, padx=6, pady=6, sticky="nsew")
            self._themed_cards.append(card)
            lbl = tk.Label(card, text=desc, font=("Segoe UI", 9), bg=t["BG_CARD"], fg=t["TEXT_MUTED"], justify="left", wraplength=390)
            lbl.pack(anchor="w", pady=(0, 8))
            self._themed_muted_labels.append(lbl)
            tk.Button(
                card, text=text, font=("Segoe UI", 10, "bold"),
                bg=bg_hex, fg="white", activebackground=active_hex, activeforeground="white",
                relief="flat", padx=12, pady=6, cursor="hand2", command=cmd
            ).pack(anchor="w")

        _net_btn(
            0, 0, "🛡️ Создать резервную копию",
            "Сохраняет hosts, настройки IDE, бинарники и SHA-256 манифест в папку backups/.",
            "#37474F", "#455A64", self.run_backup_thread
        )
        _net_btn(
            0, 1, "📁 История бэкапов и восстановление",
            "Просмотр всех сохранённых точек отката с защитой SHA-256 от перезаписи обновлённых бинарников Google.",
            "#37474F", "#455A64", self.show_backups_dialog
        )
        _net_btn(
            1, 0, "☁️ Настройка Cloudflare Worker L7",
            "Собственный L7 Relay для 100% обхода регионального гейта :loadCodeAssist на российских аккаунтах.",
            "#BF360C", "#D84315", self.show_worker_dialog
        )
        _net_btn(
            1, 1, "📋 Скопировать пути для Split Tunneling",
            "Копирует пути к language_server.exe, agy.exe и gravity-cli.exe для исключений вашего VPN-клиента.",
            "#6A1B9A", "#8E24AA", self.copy_vpn_split_paths
        )
        _net_btn(
            2, 0, "🚀 Публикация репозитория на GitHub",
            "Быстрая привязка удалённого репозитория и отправка ветки main на GitHub.",
            "#24292E", "#3F4448", self.show_github_dialog
        )

    def create_console(self, parent=None):
        t = self.theme
        root = parent if parent is not None else self
        console_frame = tk.Frame(root, bg=t["BG_MAIN"], padx=6, pady=4)
        console_frame.pack(fill="both", expand=True)
        self._themed_containers.append(console_frame)

        log_hdr = tk.Frame(console_frame, bg=t["BG_MAIN"])
        log_hdr.pack(fill="x", pady=(0, 2))
        self._themed_containers.append(log_hdr)

        lbl_log = tk.Label(
            log_hdr,
            text="Лог операций и системных событий:",
            font=("Segoe UI", 9, "bold"),
            bg=t["BG_MAIN"],
            fg=t["TEXT_MUTED"]
        )
        lbl_log.pack(side="left")
        self._themed_muted_labels.append(lbl_log)

        tk.Button(
            log_hdr,
            text="📋 Копировать лог",
            font=("Segoe UI", 8),
            bg="#313244",
            fg="white",
            activebackground="#45475A",
            activeforeground="white",
            relief="flat",
            padx=8,
            pady=1,
            cursor="hand2",
            command=self.copy_console_log
        ).pack(side="right")

        self.console = scrolledtext.ScrolledText(
            console_frame,
            bg=t["BG_CONSOLE"],
            fg=t["TEXT_MAIN"],
            font=("Consolas", 10),
            relief="flat",
            padx=10,
            pady=8,
            state="disabled",
            highlightbackground=BG_CARD_BORDER,
            highlightthickness=1
        )
        self.console.pack(fill="both", expand=True)

    def copy_console_log(self):
        try:
            content = self.console.get("1.0", tk.END).strip()
            self.clipboard_clear()
            self.clipboard_append(content)
            self.update()
            self.log("[+] Журнал операций скопирован в буфер обмена.")
        except Exception:
            pass

    def toggle_watchdog(self):
        if watchdog_instance.running:
            watchdog_instance.stop()
            self.btn_watchdog.config(text="🐕 Watchdog: ВЫКЛ", bg="#37474F")
        else:
            watchdog_instance.log_callback = lambda msg: self.log(msg)
            watchdog_instance.failover_callback = lambda new_ip: self.after(100, self._refresh_dashboard)
            watchdog_instance.start()
            self.btn_watchdog.config(text="🐕 Watchdog: ВКЛЮЧЕН", bg="#1B5E20")

    def show_worker_dialog(self):
        dialog = tk.Toplevel(self)
        dialog.title("Настройка Cloudflare Worker L7 Relay")
        dialog.geometry("680x420")
        dialog.configure(bg=BG_MAIN)
        dialog.transient(self)
        dialog.grab_set()

        tk.Label(
            dialog,
            text="☁️ Cloudflare Worker L7 Relay (Для 100% защиты русских аккаунтов)",
            font=("Segoe UI", 12, "bold"),
            bg=BG_MAIN,
            fg=ACCENT_BLUE
        ).pack(anchor="w", padx=15, pady=(15, 5))

        desc = (
            "Cloudflare Worker перехватывает эндпоинт :loadCodeAssist и подменяет ответ\n"
            "со статуса 'ineligible' на 'eligible' на лету, убирая геолокационные заголовки.\n\n"
            "Готовый скрипт воркера находится в файле: tools/cloudflare_worker.js"
        )
        tk.Label(dialog, text=desc, font=("Segoe UI", 9), bg=BG_MAIN, fg=TEXT_MUTED, justify="left").pack(anchor="w", padx=15, pady=5)

        f_url = tk.Frame(dialog, bg=BG_MAIN)
        f_url.pack(fill="x", padx=15, pady=10)

        tk.Label(f_url, text="URL вашего Worker:", font=("Segoe UI", 10, "bold"), bg=BG_MAIN, fg=TEXT_MAIN).pack(anchor="w")
        ent_url = tk.Entry(f_url, font=("Consolas", 10), bg=BG_CARD, fg=TEXT_MAIN, insertbackground=TEXT_MAIN)
        ent_url.pack(fill="x", pady=5)
        
        cur_url = os.environ.get("CLOUD_CODE_URL", "https://daily-cloudcode-pa.googleapis.com")
        ent_url.insert(0, cur_url)

        def apply_worker_url():
            url = ent_url.get().strip()
            if not url.startswith("http"):
                messagebox.showerror("Ошибка", "URL должен начинаться с https:// или http://")
                return
            configure_ide_settings(url)
            configure_env_vars(url)
            self.log(f"[+] Установлен кастомный CloudCode URL: {url}")
            messagebox.showinfo("Успех", f"URL бэкенда успешно обновлен на:\n{url}")
            dialog.destroy()

        def reset_worker_url():
            default_url = "https://daily-cloudcode-pa.googleapis.com"
            configure_ide_settings(default_url)
            configure_env_vars(default_url)
            self.log("[+] Сброшен CloudCode URL на дефолтный.")
            messagebox.showinfo("Сброс", "URL сброшен на стандартный (daily-cloudcode-pa.googleapis.com)")
            dialog.destroy()

        btn_f = tk.Frame(dialog, bg=BG_MAIN)
        btn_f.pack(fill="x", padx=15, pady=15)

        tk.Button(btn_f, text="💾 Применить Worker URL", bg="#2E7D32", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=5, command=apply_worker_url).pack(side="left")
        tk.Button(btn_f, text="🔄 Сброс на дефолт", bg="#C62828", fg="white", font=("Segoe UI", 9), relief="flat", padx=10, pady=5, command=reset_worker_url).pack(side="left", padx=10)
        tk.Button(btn_f, text="Закрыть", bg="#37474F", fg="white", font=("Segoe UI", 9), relief="flat", padx=10, pady=5, command=dialog.destroy).pack(side="right")

    def show_github_dialog(self):
        dialog = tk.Toplevel(self)
        dialog.title("Публикация на GitHub (Open Source)")
        dialog.geometry("680x420")
        dialog.configure(bg=BG_MAIN)
        dialog.transient(self)
        dialog.grab_set()

        tk.Label(
            dialog,
            text="🚀 Публикация Antigravity Unlocker на ваш GitHub",
            font=("Segoe UI", 12, "bold"),
            bg=BG_MAIN,
            fg=ACCENT_BLUE
        ).pack(anchor="w", padx=15, pady=(15, 5))

        desc = (
            "1. Создайте пустой публичный репозиторий на github.com/new (без README/.gitignore)\n"
            "2. Вставьте ссылку на ваш репозиторий ниже\n"
            "3. Нажмите кнопку «Опубликовать на GitHub» — программа сама отправит все файлы!"
        )
        tk.Label(dialog, text=desc, font=("Segoe UI", 9), bg=BG_MAIN, fg=TEXT_MUTED, justify="left").pack(anchor="w", padx=15, pady=5)

        f_url = tk.Frame(dialog, bg=BG_MAIN)
        f_url.pack(fill="x", padx=15, pady=10)

        tk.Label(f_url, text="Ссылка на ваш GitHub репозиторий (.git):", font=("Segoe UI", 10, "bold"), bg=BG_MAIN, fg=TEXT_MAIN).pack(anchor="w")
        ent_url = tk.Entry(f_url, font=("Consolas", 10), bg=BG_CARD, fg=TEXT_MAIN, insertbackground=TEXT_MAIN)
        ent_url.pack(fill="x", pady=5)
        ent_url.insert(0, "https://github.com/ВАШ_ЛОГИН/antigravity-unlocker.git")

        def do_publish():
            url = ent_url.get().strip()
            if not url.startswith("http") and not url.startswith("git@"):
                messagebox.showerror("Ошибка", "Ссылка должна начинаться с https:// или git@")
                return
            dialog.destroy()
            
            def _push_worker():
                self.log("\n" + "=" * 50)
                self.log(f"🚀 Публикация проекта на GitHub ({url})...")
                from tools.proc_utils import run_hidden
                run_hidden(["git", "remote", "remove", "origin"], capture_output=True)
                run_hidden(["git", "remote", "add", "origin", url], capture_output=True)
                res = run_hidden(["git", "push", "-u", "origin", "main"], capture_output=True, text=True)
                if res.returncode == 0:
                    self.log("🎉 [УСПЕХ] Проект успешно опубликован на GitHub!")
                    self.log(f"  Ссылка: {url.replace('.git', '')}")
                    self.after(100, lambda: messagebox.showinfo("Успех", f"Репозиторий успешно опубликован на GitHub!\n\n{url.replace('.git', '')}"))
                else:
                    self.log(f"[-] Ошибка отправки:\n{res.stderr}")
                    self.after(100, lambda: messagebox.showerror("Ошибка публикации", f"Не удалось отправить репозиторий:\n{res.stderr}"))
                self.log("=" * 50)

            threading.Thread(target=_push_worker, daemon=True).start()

        btn_f = tk.Frame(dialog, bg=BG_MAIN)
        btn_f.pack(fill="x", padx=15, pady=15)

        tk.Button(btn_f, text="🚀 Опубликовать на GitHub", bg="#2E7D32", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=5, command=do_publish).pack(side="left")
        tk.Button(btn_f, text="Закрыть", bg="#37474F", fg="white", font=("Segoe UI", 9), relief="flat", padx=10, pady=5, command=dialog.destroy).pack(side="right")

    def refresh_dashboard_async(self, force=False):
        threading.Thread(target=self._refresh_dashboard, args=(force,), daemon=True).start()

    def _refresh_dashboard(self, force_binary_recheck=False):
        # Все сетевые, файловые и системные проверки выполняются в фоновом потоке
        binary_status = summarize_binary_patch_status(
            inspect_binary_cached(path, force=force_binary_recheck)
            for path in get_binary_paths()
        )

        pinned_ip = get_current_pinned_ip()
        target_host = "cloudcode-pa.googleapis.com"
        probe_target_ip = pinned_ip or "94.130.180.225"
        ok_ping, lat, _ = probe_single_host(probe_target_ip, target_host, timeout=2.0)

        model_res = detect_model_activity()
        tcp = parse_tcp_global()
        autotuning = tcp.get("receive window auto-tuning level", "unknown")
        d_info = get_daemon_info()
        vpn_info = detect_active_vpn()

        # Все обновления виджетов Tkinter выполняются СТРОГО в главном UI-потоке
        def _apply_ui():
            t = self.theme
            binary_status_colors = {
                "read_error": "ACCENT_RED",
                "patched": "ACCENT_GREEN",
                "unpatched": "ACCENT_RED",
                "missing": "TEXT_MUTED",
            }
            self.lbl_patch_status.config(
                text=BINARY_STATUS_LABELS[binary_status],
                fg=t[binary_status_colors.get(binary_status, "ACCENT_YELLOW")],
            )

            if pinned_ip:
                self.lbl_hosts_status.config(text=f"АКТИВЕН ({pinned_ip})", fg=t["ACCENT_GREEN"])
            else:
                self.lbl_hosts_status.config(text="НЕ ПРИВЯЗАН", fg=t["TEXT_MUTED"])

            if ok_ping:
                self.lbl_ping_status.config(text=f"OK ({lat:.0f} ms)", fg=t["ACCENT_GREEN"])
            else:
                self.lbl_ping_status.config(text="ТАЙМАУТ / ОШИБКА", fg=t["ACCENT_RED"])

            m_status = model_res["status"]
            if m_status == "WORKING":
                self.lbl_model_status.config(text="ОТВЕЧАЕТ [OK]", fg=t["ACCENT_GREEN"])
            elif m_status == "RATE_LIMITED":
                self.lbl_model_status.config(text="ЛИМИТ [429]", fg=t["ACCENT_YELLOW"])
            elif m_status == "VERIFICATION_REQUIRED":
                self.lbl_model_status.config(text="ВЕРИФИКАЦИЯ", fg=t["ACCENT_YELLOW"])
            elif m_status == "SUBSCRIPTION_REQUIRED":
                self.lbl_model_status.config(text="НУЖНА ПОДПИСКА AI", fg=t["ACCENT_YELLOW"])
            elif m_status == "SAFETY_BLOCKED":
                self.lbl_model_status.config(text="ФИЛЬТР КОНТЕНТА [OK]", fg=t["ACCENT_YELLOW"])
            elif m_status == "LICENSE_REQUIRED":
                self.lbl_model_status.config(text="НЕТ ЛИЦЕНЗИИ", fg=t["ACCENT_RED"])
            elif m_status == "BLOCKED":
                bkind = model_res.get("block_kind")
                lbl = "ОТКАЗ ВХОДА [403]" if bkind == "SIGNIN_BLOCKED" else "ОТКАЗ РЕГИОНА [400]"
                self.lbl_model_status.config(text=lbl, fg=t["ACCENT_RED"])
            elif m_status == "NO_LOGS":
                self.lbl_model_status.config(text="НЕТ ЛОГОВ", fg=t["TEXT_MUTED"])
            else:
                self.lbl_model_status.config(text="НЕТ СВЕЖИХ СОБЫТИЙ", fg=t["TEXT_MUTED"])

            if autotuning == "normal":
                self.lbl_tcp_status.config(text="NORMAL (TFO/RSS) [OK]", fg=t["ACCENT_GREEN"])
            else:
                self.lbl_tcp_status.config(text=f"{autotuning.upper()}", fg=t["ACCENT_YELLOW"])

            if d_info.get("installed"):
                if d_info.get("elevation_error"):
                    self.lbl_daemon_status.config(text="ОШИБКА UAC [ПЕРЕУСТАНОВИТЕ]", fg=t["ACCENT_RED"])
                    self.btn_daemon_toggle.config(text="⏰ Починить автопатч", bg="#C62828")
                else:
                    self.lbl_daemon_status.config(text="АКТИВЕН [ВХОД + 15 МИН]", fg=t["ACCENT_GREEN"])
                    self.btn_daemon_toggle.config(text="⏰ Автопатч: ВКЛ", bg="#00695C")
            else:
                self.lbl_daemon_status.config(text="НЕ УСТАНОВЛЕН", fg=t["TEXT_MUTED"])
                self.btn_daemon_toggle.config(text="⏰ Автопатч: ВЫКЛ", bg="#37474F")

            self._vpn_split_paths = vpn_info.get("split_tunnel_paths", [])
            if vpn_info.get("active"):
                adapters_str = ", ".join(vpn_info.get("adapters", []))[:70]
                self.lbl_vpn_warn.config(text=f"⚠️ Активный VPN ({adapters_str}) — добавьте Antigravity в Split Tunneling")
                self.vpn_banner.pack(fill="x", padx=20, pady=(0, 4))
            else:
                self.vpn_banner.pack_forget()

        try:
            self.after(0, _apply_ui)
        except Exception:
            pass

    def run_cleanup_orphans_thread(self):
        def _task():
            self.log("[*] Поиск и уборка зависших (осиротевших) процессов Antigravity / Sidecar...")
            cleaned = cleanup_orphaned_processes()
            if cleaned:
                self.log(f"[+] Завершено осиротевших процессов: {len(cleaned)}")
            else:
                self.log("[i] Зависших осиротевших процессов не найдено.")
        threading.Thread(target=_task, daemon=True).start()

    def run_unlock_thread(self):
        if not is_admin():
            if messagebox.askyesno("Требуются права Администратора", "Для применения анлока требуются права Администратора.\n\nПерезапустить приложение с правами Администратора?"):
                elevate_process([])
            return
        threading.Thread(target=self._do_unlock, daemon=True).start()

    def _do_unlock(self):
        self.log("\n" + "="*50)
        self.log(f"🚀 ЗАПУСК ПОЛНОЙ АКТИВАЦИИ АНЛОКА {APP_VERSION}...")
        try:
            execute_unlock()
            self.after(100, lambda: messagebox.showinfo("Успех", "Разблокировка успешно применена!\n\nВсе компоненты пропатчены, V8 кэш очищен, TCP оптимизирован."))
        except Exception as e:
            self.log(f"[-] Ошибка во время выполнения: {e}")
            self.after(100, lambda: messagebox.showerror("Ошибка", f"Произошла ошибка: {e}"))
        finally:
            self._refresh_dashboard(force_binary_recheck=True)
            self.log("[+] Состояние дашборда перепроверено и обновлено.")

    def run_rollback_thread(self):
        if not is_admin():
            if messagebox.askyesno("Требуются права Администратора", "Для отката требуются права Администратора.\n\nПерезапустить с правами Администратора?"):
                elevate_process([])
            return

        if not messagebox.askyesno("Подтверждение отката", "Вы уверены, что хотите отменить все изменения и вернуть систему в исходное состояние?"):
            return

        threading.Thread(target=self._do_rollback, daemon=True).start()

    def _do_rollback(self):
        self.log("\n" + "="*50)
        self.log("🔄 ЗАПУСК ПОЛНОГО ОТКАТА...")
        try:
            watchdog_instance.stop()
            self.btn_watchdog.config(text="🐕 Watchdog: ВЫКЛ", bg="#37474F")
            execute_rollback()
            self.after(100, lambda: messagebox.showinfo("Откат завершен", "Система успешно возвращена в исходное состояние."))
        except Exception as e:
            self.log(f"[-] Ошибка отката: {e}")
            self.after(100, lambda: messagebox.showerror("Ошибка", f"Ошибка отката: {e}"))
        finally:
            self._refresh_dashboard(force_binary_recheck=True)
            self.log("[+] Состояние дашборда перепроверено и обновлено.")

    def run_tcp_tune_thread(self):
        if not is_admin():
            if messagebox.askyesno("Права Администратора", "Для настройки TCP требуются права Администратора.\nПерезапустить?"):
                elevate_process([])
            return

        def _worker():
            self.log("\n[*] Применение оптимизации сетевого стека Windows (TCP Window Auto-Tuning, Fast Open, RSS)...")
            tune_tcp_stack(True)
            self.log("[+] Сетевой стек TCP успешно оптимизирован.")
            self._refresh_dashboard()

        threading.Thread(target=_worker, daemon=True).start()

    def run_daemon_toggle_thread(self):
        if not is_admin():
            if messagebox.askyesno("Права Администратора", "Для управления Планировщиком задач требуются права Администратора.\nПерезапустить?"):
                elevate_process([])
            return

        def _worker():
            d_info = get_daemon_info()
            if d_info.get("installed") and not d_info.get("elevation_error"):
                self.log("\n[*] Удаление задачи автопатчера из Планировщика Windows...")
                uninstall_task_daemon()
            else:
                if d_info.get("elevation_error"):
                    self.log("\n[*] Обнаружена ошибка прав UAC (0x800702E4) у задачи. Переустанавливаем с RunLevel Highest...")
                else:
                    self.log("\n[*] Регистрация фонового автопатчера в Планировщике Windows (Вход + каждые 15 мин, RunLevel Highest)...")
                install_task_daemon()
            self._refresh_dashboard()

        threading.Thread(target=_worker, daemon=True).start()

    def run_clean_cache_thread(self):
        def _worker():
            self.log("\n[*] Очистка скомпилированного байткод-кэша V8 / Electron...")
            cnt = clean_ide_cache()
            self.log(f"[+] Очистка завершена ({cnt} каталогов).")
            self.lbl_cache_status.config(text="ОЧИЩЕН [OK]", fg=ACCENT_GREEN)

        threading.Thread(target=_worker, daemon=True).start()

    def run_backup_thread(self):
        threading.Thread(target=self._do_backup, daemon=True).start()

    def _do_backup(self):
        self.log("\n[+] Создание резервной копии...")
        bdir, _ = create_backup("manual")
        self.log(f"[+] Бэкап создан: {bdir}")
        self.after(100, lambda: messagebox.showinfo("Бэкап создан", f"Резервная копия успешно создана в:\n{bdir}"))

    def run_find_proxy_thread(self):
        threading.Thread(target=self._do_find_proxy, daemon=True).start()

    def _do_find_proxy(self):
        self.log("\n[+] Тестирование всех прокси серверов...")
        best_ip = find_best_proxy(verbose=True)
        self.log(f"[+] Самый быстрый прокси: {best_ip}")
        self._refresh_dashboard()

    def run_diagnostics_thread(self):
        threading.Thread(target=self._do_diagnostics, daemon=True).start()

    def _do_diagnostics(self):
        self.log("\n" + "="*50)
        self.log("🔍 ДИАГНОСТИКА СЕТИ, БИНАРНИКОВ И ЛОГОВ...")
        from tools.diagnostics import (
            check_hosts_pinning, check_nrpt_rules, check_dns_resolving,
            check_tls_connectivity, check_binary_patches,
            check_model_activity_report, check_system_services
        )
        
        old_stdout = sys.stdout
        class StdoutRedirector:
            def __init__(self, app):
                self.app = app
            def write(self, s):
                if s.strip():
                    self.app.log(s.strip())
            def flush(self):
                pass
        
        sys.stdout = StdoutRedirector(self)
        try:
            check_hosts_pinning()
            check_nrpt_rules()
            check_dns_resolving()
            check_tls_connectivity()
            check_binary_patches()
            check_model_activity_report()
            check_system_services()
        finally:
            sys.stdout = old_stdout
            self.log("="*50)

    def show_backups_dialog(self):
        backups = list_backups()
        dialog = tk.Toplevel(self)
        dialog.title("Управление резервными копиями (Бэкапы)")
        dialog.geometry("650x400")
        dialog.configure(bg=BG_MAIN)
        dialog.transient(self)
        dialog.grab_set()

        tk.Label(dialog, text="Список доступных резервных копий:", font=("Segoe UI", 11, "bold"), bg=BG_MAIN, fg=TEXT_MAIN).pack(anchor="w", padx=15, pady=10)

        tree_frame = tk.Frame(dialog, bg=BG_MAIN)
        tree_frame.pack(fill="both", expand=True, padx=15, pady=5)

        cols = ("name", "created", "files")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=8)
        tree.heading("name", text="Имя бэкапа")
        tree.heading("created", text="Дата создания")
        tree.heading("files", text="Файлов")
        tree.column("name", width=220)
        tree.column("created", width=180)
        tree.column("files", width=80)

        for name, bpath, manifest in backups:
            tree.insert("", "end", values=(name, manifest.get("created_at", "N/A"), len(manifest.get("files", {}))), tags=(bpath,))

        tree.pack(side="left", fill="both", expand=True)

        btn_box = tk.Frame(dialog, bg=BG_MAIN, pady=10)
        btn_box.pack(fill="x", padx=15)

        def restore_selected():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Внимание", "Выберите бэкап из списка!")
                return
            item = tree.item(sel[0])
            bpath = tree.item(sel[0], "tags")[0]
            if messagebox.askyesno("Восстановление", f"Восстановить файлы из бэкапа {item['values'][0]}?"):
                dialog.destroy()
                threading.Thread(target=lambda: (restore_backup(bpath), self._refresh_dashboard()), daemon=True).start()

        btn_restore = tk.Button(btn_box, text="🔄 Восстановить выбранный бэкап", bg="#2E7D32", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=5, command=restore_selected)
        btn_restore.pack(side="left")

        btn_close = tk.Button(btn_box, text="Закрыть", bg="#37474F", fg="white", font=("Segoe UI", 9), relief="flat", padx=10, pady=5, command=dialog.destroy)
        btn_close.pack(side="right")

if __name__ == "__main__":
    app = AntigravityUnlockerApp()
    app.mainloop()
