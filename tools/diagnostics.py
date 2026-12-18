import os
import sys
import socket
import subprocess
import ssl
import json
import re
import time
from collections.abc import Iterable
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from tools.version import APP_VERSION
from tools.proc_utils import run_hidden
from tools.unlocker_core import (
    get_binary_paths, get_daemon_status, get_daemon_info, parse_tcp_global,
    inspect_binary_cached,
)

TARGET_DOMAINS = [
    "cloudcode-pa.googleapis.com",
    "generativelanguage.googleapis.com",
    "daily-cloudcode-pa.googleapis.com",
    "aicode.googleapis.com",
    "cloudaicompanion.googleapis.com",
    "accounts.google.com",
    "oauth2.googleapis.com"
]

KNOWN_DIRECT_GOOGLE_PREFIXES = ("172.217.", "142.250.", "216.58.", "173.194.", "74.125.")

def check_hosts_pinning():
    print("=" * 60)
    print("[1] Проверка привязки хостов в файле hosts:")
    hosts_path = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "drivers", "etc", "hosts")
    found_pins = []
    if os.path.exists(hosts_path):
        try:
            with open(hosts_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
            for line in lines:
                line_str = line.strip()
                if line_str and not line_str.startswith("#"):
                    parts = line_str.split()
                    if len(parts) >= 2 and any(d in parts[1] for d in ("googleapis.com", "antigravity")):
                        found_pins.append((parts[0], parts[1]))
        except Exception as e:
            print(f"  [-] Ошибка чтения hosts: {e}")

    if found_pins:
        print(f"  [+] Обнаружено {len(found_pins)} активных привязок в hosts:")
        for ip, host in found_pins:
            print(f"      {ip:16} -> {host}")
    else:
        print("  [!] Внимание: Привязки в hosts отсутствуют! Используется системный DNS.")

def check_nrpt_rules():
    print("=" * 60)
    print("[2] Проверка таблицы правил NRPT (Windows Name Resolution Policy Table):")
    if sys.platform != "win32":
        print("  [i] Проверка NRPT доступна в Windows.")
        return

    cmd = ["powershell", "-NoProfile", "-Command", "Get-DnsClientNrptRule -ErrorAction Stop | Select-Object Namespace, NameServers, Comment | Format-Table -AutoSize"]
    try:
        res = run_hidden(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=5)
    except subprocess.TimeoutExpired:
        print("  [-] Проверка NRPT превысила лимит ожидания.")
        return
    except OSError:
        print("  [-] Не удалось запустить PowerShell для проверки NRPT.")
        return
    if res.returncode:
        print(f"  [-] PowerShell завершил проверку NRPT с кодом {res.returncode}.")
        return

    out = res.stdout.strip()
    if out:
        print(out)
        if "111.88.96.50" in out or "111.88.96.51" in out:
            print("  [!] ВНИМАНИЕ: Обнаружен сбойный DNS (111.88.96.50)! Возможна утечка в российский IP.")
        else:
            print("  [+] Активные правила NRPT зафиксированы.")
    else:
        print("  [i] Правила NRPT отсутствуют.")

def check_dns_resolving():
    print("=" * 60)
    print("[3] Проверка разрешения целевых доменов (Анализ IP-адресов):")
    leak_detected = False
    for domain in TARGET_DOMAINS:
        try:
            ips = socket.gethostbyname_ex(domain)[2]
            ip_str = ", ".join(ips)
            is_direct = any(any(ip.startswith(p) for p in KNOWN_DIRECT_GOOGLE_PREFIXES) for ip in ips)
            
            if is_direct and "accounts" not in domain and "oauth" not in domain:
                print(f"  [!] ОПАСНОСТЬ: {domain:35} -> {ip_str} (ПРЯМОЙ GOOGLE IP — БУДЕТ GEO-BLOCK!)")
                leak_detected = True
            else:
                print(f"  [+] {domain:35} -> {ip_str}")
        except Exception as e:
            print(f"  [-] {domain:35} -> ОШИБКА: {e}")
    
    if leak_detected:
        print("\n  [ВНИМАНИЕ] Обнаружена утечка прямых IP Google! Рекомендуется выполнить 'python tools/unlocker_core.py'.")

def check_tls_connectivity():
    print("=" * 60)
    print("[4] Проверка TCP и TLS 443 хэндшейка (Стриминг и API):")
    for domain in TARGET_DOMAINS[:4]:
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((domain, 443), timeout=3.0) as sock:
                with ctx.wrap_socket(sock, server_hostname=domain) as ssock:
                    cert = ssock.getpeercert()
                    issuer = dict(x[0] for x in cert.get('issuer', [])).get('commonName', 'Unknown')
                    print(f"  [+] TLS 443 OK: {domain:35} (Issuer: {issuer})")
        except socket.timeout:
            print(f"  [-] TLS 443 TIMEOUT: {domain:35} -> Таймаут сокета")
        except ConnectionResetError:
            print(f"  [-] TLS 443 RESET (10054): {domain:35} -> Соединение сброшено узлом")
        except Exception as e:
            print(f"  [-] TLS 443 FAIL: {domain:35} -> {e}")

    # Отдельная проверка DPI-блокировки по SNI для сайта и обновлений (не входят в hosts)
    for web_domain in ("antigravity.google", "antigravity-unleash.goog"):
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((web_domain, 443), timeout=2.5) as sock:
                with ctx.wrap_socket(sock, server_hostname=web_domain) as ssock:
                    print(f"  [+] Сайт/обновления напрямую OK: {web_domain}")
        except ssl.SSLEOFError:
            print(f"  [!] DPI/ТСПУ блокировка по SNI: {web_domain} (EOF при TLS-рукопожатии)")
            print("      Обычный hosts/SNI-прокси это не обойдёт — для сайта и автообновлений нужен zapret или VPN/VLESS.")
        except Exception as e:
            print(f"  [!] {web_domain}: недоступен напрямую ({type(e).__name__})")

BINARY_STATUS_LABELS = {
    "read_error": "ОШИБКА ЧТЕНИЯ",
    "patched": "ПРОПАТЧЕН [OK]",
    "partial": "ЧАСТИЧНЫЙ ПАТЧ",
    "unpatched": "ТРЕБУЕТСЯ ПАТЧ",
    "unknown": "НЕТ СИГНАТУР",
    "missing": "ФАЙЛЫ НЕ НАЙДЕНЫ",
    "mixed": "РАЗНЫЕ СТАТУСЫ",
}


def get_binary_patch_status(info: dict) -> str:
    if "error" in info:
        return "read_error"
    if info["ineligible"] > 0:
        return "partial" if info["inexigible"] > 0 else "unpatched"
    return "patched" if info["inexigible"] > 0 else "unknown"


def summarize_binary_patch_status(infos: Iterable[dict]) -> str:
    statuses = {get_binary_patch_status(info) for info in infos}
    if "read_error" in statuses:
        return "read_error"
    if len(statuses) > 1:
        return "mixed"
    return next(iter(statuses), "missing")


def check_binary_patches():
    print("=" * 60)
    print("[5] Проверка бинарных патчей (Обход блокировки и изоляция прокси):")
    bins = get_binary_paths()
    if not bins:
        print("  [-] Исполняемые файлы Antigravity не найдены.")
        return

    for bp in bins:
        info = inspect_binary_cached(bp)
        status = get_binary_patch_status(info)
        if status == "read_error":
            print(f"  File: {bp} -> {BINARY_STATUS_LABELS[status]} ({info['error']})")
            continue

        inel = info["ineligible"]
        inex = info["inexigible"]
        hproxy = info["https_proxy"]
        agproxy = info["ag_ls_proxy"]

        status_parts = [f"РЕГИОН: {BINARY_STATUS_LABELS[status]}"]

        if agproxy > 0:
            status_parts.append("ПРОКСИ: ИЗОЛИРОВАН (AG_LS_PROXY)")
        elif hproxy > 0:
            status_parts.append("ПРОКСИ: СТАНДАРТНЫЙ (https_proxy)")

        print(f"  File: {info['name']} ({bp})")
        print(f"    - 'ineligible' / 'inexigible': {inel} / {inex}")
        print(f"    - 'https_proxy' / 'AG_LS_PROXY': {hproxy} / {agproxy}")
        print(f"    -> СТАТУС: {' | '.join(status_parts)}")

def get_candidate_log_paths():
    """Поиск всех актуальных файлов логов Language Server, IDE и CLI."""
    logs = []
    appdata = os.environ.get("APPDATA", "")
    user_home = Path.home()

    # 1. Desktop LS log
    desktop_log = os.path.join(appdata, "Antigravity", "logs", "language_server.log")
    if os.path.isfile(desktop_log):
        logs.append(desktop_log)

    # 2. IDE сессионные логи (самая свежая папка)
    ide_logs_dir = os.path.join(appdata, "Antigravity", "logs")
    if os.path.isdir(ide_logs_dir):
        try:
            sessions = [d for d in os.listdir(ide_logs_dir) if os.path.isdir(os.path.join(ide_logs_dir, d))]
            sessions.sort()
            for s in reversed(sessions[-3:]):
                ls_main = os.path.join(ide_logs_dir, s, "ls-main.log")
                if os.path.isfile(ls_main) and ls_main not in logs:
                    logs.append(ls_main)
        except Exception:
            pass

    # 3. CLI / IDE 2.6+ логи в ~/.gemini/
    for sub in ("antigravity", "antigravity-cli"):
        cli_direct = user_home / ".gemini" / sub / "cli.log"
        if cli_direct.is_file() and str(cli_direct) not in logs:
            logs.append(str(cli_direct))
        cli_log_dir = user_home / ".gemini" / sub / "log"
        if cli_log_dir.is_dir():
            for p in sorted(cli_log_dir.glob("cli-*.log"), key=lambda x: x.stat().st_mtime, reverse=True)[:2]:
                if str(p) not in logs:
                    logs.append(str(p))

    # 4. macOS логи (~/Library/Application Support/Antigravity*)
    if sys.platform == "darwin":
        mac_sup = user_home / "Library" / "Application Support"
        for app_dir in ("Antigravity", "Antigravity IDE"):
            mac_ls = mac_sup / app_dir / "logs" / "language_server.log"
            if mac_ls.is_file() and str(mac_ls) not in logs:
                logs.append(str(mac_ls))

    # 5. Linux логи (~/.config/Antigravity*)
    if sys.platform.startswith("linux"):
        lin_cfg = user_home / ".config"
        for app_dir in ("Antigravity", "Antigravity IDE"):
            lin_ls = lin_cfg / app_dir / "logs" / "language_server.log"
            if lin_ls.is_file() and str(lin_ls) not in logs:
                logs.append(str(lin_ls))

    return logs

_LS_REFUSAL_RE = re.compile(
    r"user location is not supported|unsupported_location|location_not_eligible|reason=ineligible"
    r"|your current account is not eligible for gemini code assist for individuals"
    r"|not currently available in your location",
    re.I,
)
_LS_DETECTED_LOC_RE = re.compile(r'detected_location\\?":\s*\\?"([A-Z]{2})|Detected location:\s*([A-Z]{2})')

VPN_ADAPTER_KEYWORDS = (
    "wintun", "wireguard", "openvpn", "tap-windows", "tap-win",
    "amnezia", "sing-box", "singbox", "clash", "v2ray", "nekoray",
    "xray", "outline", "proton", "nordlynx", "mullvad", "warp",
    "tailscale", "zerotier", "vpn", "tun0", "utun", "nekobox"
)

def detect_active_vpn():
    """
    Детектор активного стороннего VPN (подход confeden v2.34.0).
    Проверяет поднятые сетевые интерфейсы Windows и формирует список путей для Split Tunneling.
    """
    adapters = []
    if sys.platform == "win32":
        try:
            ps = (
                "Get-NetAdapter -ErrorAction SilentlyContinue | "
                "Where-Object { $_.Status -eq 'Up' } | "
                "Select-Object Name, InterfaceDescription | ConvertTo-Json -Compress"
            )
            res = run_hidden(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=4
            )
            out = res.stdout.strip()
            if out:
                parsed = json.loads(out)
                if isinstance(parsed, dict):
                    parsed = [parsed]
                for item in parsed:
                    name = str(item.get("Name") or "")
                    desc = str(item.get("InterfaceDescription") or "")
                    combined = f"{name} {desc}".lower()
                    if any(k in combined for k in VPN_ADAPTER_KEYWORDS):
                        adapters.append(f"{name} ({desc})".strip())
        except Exception:
            pass
    elif sys.platform.startswith("linux"):
        try:
            net_dir = "/sys/class/net"
            if os.path.isdir(net_dir):
                for iface in sorted(os.listdir(net_dir)):
                    low = iface.lower()
                    if any(low.startswith(k) or k in low for k in ("tun", "tap", "wg", "tailscale", "warp", "singbox", "amnezia", "vpn")):
                        state_path = os.path.join(net_dir, iface, "operstate")
                        state = ""
                        if os.path.isfile(state_path):
                            with open(state_path, "r", encoding="utf-8", errors="ignore") as sf:
                                state = sf.read().strip().lower()
                        if state in ("up", "unknown", ""):
                            adapters.append(iface)
        except Exception:
            pass

    # Формируем список путей для исключений Split Tunneling
    split_paths = list(get_binary_paths())
    rust_cli = os.path.join(parent_dir, "crates", "gravity-cli", "target", "release", "gravity-cli.exe")
    if os.path.isfile(rust_cli):
        split_paths.append(rust_cli)

    return {
        "active": len(adapters) > 0,
        "adapters": adapters,
        "split_tunnel_paths": split_paths,
    }

FRESH_LOG_SECONDS = 15 * 60  # Окно свежести событий в логах: 15 минут (vezlin1 v3.0.0)
_GLOG_TS_RE = re.compile(r"(?:^|ERROR:\s*logging before google\.Init:\s*)[IWEF](\d{2})(\d{2})\s+(\d{2}):(\d{2}):(\d{2})")
_ISO_TS_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})")
_RATE_LIMIT_RE = re.compile(r"resource_exhausted|quota exceeded|rate.?limit|status.?code.?429|code 429", re.I)
_VERIFY_RE = re.compile(r"verificationRequired|verification_required|verify your account", re.I)
_SUBSCRIPTION_RE = re.compile(
    r"subscription.?required|google.?one|ai.?plus|ai.?pro|ai.?ultra|plan.?required"
    r"|not.?subscribed|paid.?tier.?required|free.?tier.?unavailable"
    r"|loadcodeassist response has no paid tier|plans of the unified session:\s*0 listed"
    r"|status.?code.?402|http\s*402|payment.?required",
    re.I,
)
_LICENSE_RE = re.compile(r"tosViolation|no_license|license_required|licenxe_required|#3501", re.I)
_SAFETY_RE = re.compile(
    r"blocked by content safety filters|flagged as potentially unsafe"
    r"|finish_reason_prohibited_content|finish_reason_generated_content_safety"
    r"|finish_reason_generated_content_prohibited|finish_reason_blocklist"
    r"|\"finishreason\":\s*\"(?:safety|prohibited_content|blocklist)\""
    r"|\"blockreason\":\s*\"(?:safety|prohibited_content)\"",
    re.I,
)

def _extract_line_timestamp(line: str, fallback_ts: float) -> float:
    """Извлекает unix-время из строки glog (I1125 10:12:33) или ISO-формата."""
    from datetime import datetime
    now = datetime.now()
    m = _GLOG_TS_RE.search(line)
    if m:
        try:
            mo, dy, hh, mm, ss = map(int, m.groups())
            dt = datetime(now.year, mo, dy, hh, mm, ss)
            return dt.timestamp()
        except Exception:
            pass
    m2 = _ISO_TS_RE.search(line)
    if m2:
        try:
            yr, mo, dy, hh, mm, ss = map(int, m2.groups())
            return datetime(yr, mo, dy, hh, mm, ss).timestamp()
        except Exception:
            pass
    return fallback_ts

def detect_model_activity():
    """
    Умный анализ живых логов (подход vezlin1 v3.0.0 + agy-unlock b1c0d70):
    1. Учитывает ТОЛЬКО свежие события за последние 15 минут (старые ошибки из прошлых сессий не пугают красным).
    2. Различает 6 состояний: WORKING, REGION_BLOCKED, VERIFICATION_REQUIRED, LICENSE_REQUIRED, RATE_LIMITED (429), IDLE.
    3. Исключает дублирующие строки API Error: {Reason:UNSUPPORTED_LOCATION}.
    """
    logs = get_candidate_log_paths()
    if not logs:
        return {
            "status": "NO_LOGS",
            "block_kind": None,
            "message": "Логи не найдены (запустите Antigravity и сделайте запрос)",
            "details": None,
            "detected_location": None,
            "refusal_count": 0,
        }

    now_ts = time.time()
    cutoff_ts = now_ts - FRESH_LOG_SECONDS

    latest_event = None  # (ts, state, block_kind, line)
    detected_loc = None
    refusal_count = 0

    for log_path in logs:
        try:
            file_mtime = os.path.getmtime(log_path)
            if file_mtime < cutoff_ts:
                continue  # Пропускаем устаревшие логи старше 15 минут

            with open(log_path, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 256 * 1024))
                raw_bytes = f.read()
            text = raw_bytes.decode("utf-8", errors="ignore")

            for line in text.splitlines():
                ev_ts = _extract_line_timestamp(line, file_mtime)
                if ev_ts < cutoff_ts:
                    continue

                if "streamGenerateContent" in line and "ResponseID:" in line:
                    if not latest_event or ev_ts >= latest_event[0]:
                        latest_event = (ev_ts, "WORKING", None, line.strip())
                    continue

                low = line.lower()
                if "api error:" in low and "unsupported_location" in low:
                    continue

                if _RATE_LIMIT_RE.search(line):
                    if not latest_event or ev_ts >= latest_event[0]:
                        latest_event = (ev_ts, "RATE_LIMITED", "RATE_LIMITED", line.strip())
                    continue

                if _VERIFY_RE.search(line):
                    if not latest_event or ev_ts >= latest_event[0]:
                        latest_event = (ev_ts, "VERIFICATION_REQUIRED", "VERIFICATION", line.strip())
                    continue

                if _SUBSCRIPTION_RE.search(line):
                    if not latest_event or ev_ts >= latest_event[0]:
                        latest_event = (ev_ts, "SUBSCRIPTION_REQUIRED", "SUBSCRIPTION", line.strip())
                    continue

                if _LICENSE_RE.search(line):
                    if not latest_event or ev_ts >= latest_event[0]:
                        latest_event = (ev_ts, "LICENSE_REQUIRED", "LICENSE", line.strip())
                    continue

                if _SAFETY_RE.search(line):
                    if not latest_event or ev_ts >= latest_event[0]:
                        latest_event = (ev_ts, "SAFETY_BLOCKED", "SAFETY", line.strip())
                    continue

                refused = bool(_LS_REFUSAL_RE.search(line))
                denied_403 = ("PERMISSION_DENIED" in line and "403" in line) or ("403 Forbidden" in line and "aicode" in low)
                if not (refused or denied_403):
                    continue

                refusal_count += 1
                m_loc = _LS_DETECTED_LOC_RE.search(line)
                if m_loc:
                    detected_loc = m_loc.group(1) or m_loc.group(2)

                bkind = "SIGNIN_BLOCKED" if ("unsupported_location" in low or denied_403 or "reason=ineligible" in low) else "MODEL_BLOCKED"
                if not latest_event or ev_ts >= latest_event[0]:
                    latest_event = (ev_ts, "BLOCKED", bkind, line.strip())
        except Exception:
            pass

    if not latest_event:
        return {
            "status": "IDLE",
            "block_kind": None,
            "message": "Нет свежих событий за последние 15 мин (ошибок геоблокировки нет)",
            "details": None,
            "detected_location": detected_loc,
            "refusal_count": 0,
        }

    _, state, bkind, line_txt = latest_event
    loc_suffix = f" [Регион: {detected_loc}]" if detected_loc else ""

    if state == "WORKING":
        return {
            "status": "WORKING",
            "block_kind": None,
            "message": "Работает. Модель успешно ответила (streamGenerateContent OK)",
            "details": line_txt,
            "detected_location": detected_loc,
            "refusal_count": refusal_count,
        }
    elif state == "RATE_LIMITED":
        return {
            "status": "RATE_LIMITED",
            "block_kind": "RATE_LIMITED",
            "message": "Исчерпан лимит запросов Google (429 Rate Limit — обход работает штатно)",
            "details": line_txt,
            "detected_location": detected_loc,
            "refusal_count": refusal_count,
        }
    elif state == "VERIFICATION_REQUIRED":
        return {
            "status": "VERIFICATION_REQUIRED",
            "block_kind": "VERIFICATION",
            "message": "Требуется верификация Google-аккаунта (verificationRequired)",
            "details": line_txt,
            "detected_location": detected_loc,
            "refusal_count": refusal_count,
        }
    elif state == "SUBSCRIPTION_REQUIRED":
        return {
            "status": "SUBSCRIPTION_REQUIRED",
            "block_kind": "SUBSCRIPTION",
            "message": "Ограничение для бесплатного аккаунта: требуется подписка Google AI Plus/Pro/Ultra (one.google.com)",
            "details": line_txt,
            "detected_location": detected_loc,
            "refusal_count": refusal_count,
        }
    elif state == "SAFETY_BLOCKED":
        return {
            "status": "SAFETY_BLOCKED",
            "block_kind": "SAFETY",
            "message": "Ответ заблокирован контент-фильтром безопасности Google (обход работает штатно)",
            "details": line_txt,
            "detected_location": detected_loc,
            "refusal_count": refusal_count,
        }
    elif state == "LICENSE_REQUIRED":
        return {
            "status": "LICENSE_REQUIRED",
            "block_kind": "LICENSE",
            "message": "Нет активной лицензии/доступа на аккаунте (tosViolation / License)",
            "details": line_txt,
            "detected_location": detected_loc,
            "refusal_count": refusal_count,
        }
    else:
        if bkind == "SIGNIN_BLOCKED":
            msg = f"Отказ авторизации 403 / ineligible{loc_suffix} (onboardUser / FetchConfig)"
        else:
            msg = f"Отказ сервера по геолокации 400 FAILED_PRECONDITION{loc_suffix}"
        return {
            "status": "BLOCKED",
            "block_kind": bkind,
            "message": msg,
            "details": line_txt,
            "detected_location": detected_loc,
            "refusal_count": refusal_count,
        }

def check_vpn_report():
    print("=" * 60)
    print("[8] Проверка стороннего VPN (рекомендации Split Tunneling):")
    vpn = detect_active_vpn()
    if vpn["active"]:
        print(f"  [!] ОБНАРУЖЕН АКТИВНЫЙ VPN: {', '.join(vpn['adapters'])}")
        print("      Если трафик Antigravity идёт через VPN-туннель, возможны задержки или 403.")
        if vpn["split_tunnel_paths"]:
            print("      Добавьте эти пути в исключения (Split Tunneling) вашего VPN:")
            for p in vpn["split_tunnel_paths"]:
                print(f"        - {p}")
    else:
        print("  [+] Сторонние активные VPN-адаптеры не обнаружены (прямой канал).")

def collect_diagnostics_report():
    """Сбор структурированного JSON-отчёта для автоматизации и MCP-сервера."""
    from tools.proxy_manager import get_current_pinned_ip
    bins_info = [inspect_binary_cached(bp) for bp in get_binary_paths()]

    tcp = parse_tcp_global()
    d_info = get_daemon_info()
    return {
        "version": APP_VERSION,
        "hosts_pinned_ip": get_current_pinned_ip(),
        "binaries": bins_info,
        "model_activity": detect_model_activity(),
        "vpn": detect_active_vpn(),
        "tcp": {
            "autotuning": tcp.get("receive window auto-tuning level", "unknown"),
            "fastopen": tcp.get("fast open", "unknown"),
            "ecn": tcp.get("ecn capability", "unknown"),
        },
        "daemon_active": d_info.get("installed", False),
        "daemon_elevation_error": d_info.get("elevation_error", False),
    }

def check_model_activity_report():
    print("=" * 60)
    print("[6] Анализ живых логов Language Server (Детектор ответов модели):")
    res = detect_model_activity()
    status = res["status"]
    msg = res["message"]
    if status == "WORKING":
        print(f"  [+] СТАТУС: {msg}")
    elif status == "BLOCKED":
        print(f"  [!] СТАТУС: {msg}")
        if res.get("details"):
            print(f"      Детали: {res['details'][:140]}")
    else:
        print(f"  [i] СТАТУС: {msg}")

def check_system_services():
    print("=" * 60)
    print("[7] Сетевой стек TCP и фоновый автопатчер:")
    tcp = parse_tcp_global()
    autotuning = tcp.get("receive window auto-tuning level", "unknown")
    fastopen = tcp.get("fast open", "unknown")
    ecn = tcp.get("ecn capability", "unknown")
    print(f"  - TCP Auto-Tuning Level:  {autotuning} {'[OK]' if autotuning == 'normal' else '[SUBOPTIMAL]'}")
    print(f"  - TCP Fast Open:          {fastopen}")
    print(f"  - ECN Capability:         {ecn}")

    daemon_active = get_daemon_status()
    print(f"  - Автопатчер в Планировщике (Daemon): {'АКТИВЕН [OK]' if daemon_active else 'НЕ УСТАНОВЛЕН'}")

if __name__ == "__main__":
    if "--json" in sys.argv:
        print(json.dumps(collect_diagnostics_report(), indent=2, ensure_ascii=False))
        sys.exit(0)

    print(f"Комплексная диагностика Antigravity Unlocker {APP_VERSION}...")
    check_hosts_pinning()
    check_nrpt_rules()
    check_dns_resolving()
    check_tls_connectivity()
    check_binary_patches()
    check_model_activity_report()
    check_system_services()
    check_vpn_report()
    print("=" * 60)
