import os
import sys
import stat
import socket
import ssl
import time
import ipaddress
import subprocess
import threading
import concurrent.futures
from tools.proc_utils import run_hidden

# Проверенный и актуальный пул стабильных зарубежных SNI-прокси (Pereval, MagicDNS, Hetzner, Comss)
# Исключены нестабильные и RU-релеи (111.88.96.50, 95.182.120.241, 45.155.204.190, 31.31.207.68)
PROXIES_POOL = [
    {"name": "pereval-node-eu-1",  "ip": "144.31.159.214",  "country": "EU"},
    {"name": "magicdns-node-de-1", "ip": "217.144.190.216", "country": "DE"},
    {"name": "magicdns-node-fi-1", "ip": "109.120.187.249", "country": "FI"},
    {"name": "hetzner-node-de-1",  "ip": "94.130.180.225",  "country": "DE"},
    {"name": "hetzner-node-de-2",  "ip": "148.251.10.155",  "country": "DE"},
    {"name": "hetzner-node-de-3",  "ip": "188.40.142.18",   "country": "DE"},
    {"name": "hetzner-node-de-4",  "ip": "136.243.104.148", "country": "DE"},
    {"name": "hetzner-node-de-5",  "ip": "168.119.141.192", "country": "DE"},
    {"name": "comss-node-nl-1",    "ip": "45.88.174.254",   "country": "NL"},
    {"name": "comss-node-nl-2",    "ip": "45.88.174.253",   "country": "NL"},
    {"name": "comss-node-nl-3",    "ip": "45.88.174.252",   "country": "NL"},
    {"name": "comss-node-nl-4",    "ip": "45.88.174.251",   "country": "NL"},
]

# Известные российские и проблемные релеи, вызывающие HTTP 400 / User location is not supported (vezlin1 v3.2.0)
KNOWN_RU_RELAY_IPS = frozenset({
    "31.31.207.68",
    "152.228.98.30",
    "193.233.112.67",
    "193.233.112.68",
    "193.233.112.88",
    "159.194.200.33",
})

SNI_HOSTS = [
    "cloudcode-pa.googleapis.com",
    "generativelanguage.googleapis.com",
    "daily-cloudcode-pa.googleapis.com",
    "aicode.googleapis.com",
]

# Точные CIDR-сети прямого Google Front End + FakeIP (подход vezlin1 v3.2.0 + Asalio123 v3.0.0)
DIRECT_GOOGLE_NETS = tuple(ipaddress.ip_network(cidr) for cidr in (
    "172.217.0.0/16",
    "142.250.0.0/15",
    "216.58.192.0/19",
    "173.194.0.0/16",
    "74.125.0.0/16",
    "64.233.160.0/19",
    "108.177.0.0/17",
    "209.85.128.0/17",
    "172.253.0.0/16",
    "192.178.0.0/15",
    "198.18.0.0/15",  # FakeIP диапазон VPN (Clash/Mihomo/sing-box)
    "240.0.0.0/4",    # Расширенный FakeIP диапазон TUN (vezlin1 v3.2.0)
))

def is_ru_relay_ip(ip: str) -> bool:
    """Проверяет, входит ли IP в список известных RU-релеев."""
    return str(ip).strip() in KNOWN_RU_RELAY_IPS

def is_direct_google_ip(ip: str) -> bool:
    """Проверяет, является ли IP прямым адресом Google, FakeIP или известным RU-релеем."""
    if is_ru_relay_ip(ip):
        return True
    try:
        addr = ipaddress.ip_address(ip)
        return any(addr in net for net in DIRECT_GOOGLE_NETS)
    except ValueError:
        return False

def flush_os_dns_cache() -> None:
    """Кросс-платформенная очистка системного DNS-кэша (Windows / macOS / Linux)."""
    try:
        if sys.platform == "win32":
            run_hidden(["ipconfig", "/flushdns"], capture_output=True)
        elif sys.platform == "darwin":
            run_hidden(["dscacheutil", "-flushcache"], capture_output=True)
            run_hidden(["killall", "-HUP", "mDNSResponder"], capture_output=True)
        else:
            run_hidden(["resolvectl", "flush-caches"], capture_output=True)
    except Exception:
        pass

PINNED_HOSTS = [
    "cloudcode-pa.googleapis.com",
    "daily-cloudcode-pa.googleapis.com",
    "generativelanguage.googleapis.com",
    "cloudaicompanion.googleapis.com",
    "alkalimakersuite-pa.googleapis.com",
    "aistudio.google.com",
    "aicode.googleapis.com"
]

if sys.platform == "win32":
    HOSTS_PATH = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "drivers", "etc", "hosts")
else:
    HOSTS_PATH = "/etc/hosts"
BEGIN_MARKER = "# === ANTIGRAVITY_UNLOCKER_PIN_START ==="
END_MARKER = "# === ANTIGRAVITY_UNLOCKER_PIN_END ==="

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

FAILURE_STAGE_ADVICE = {
    "TCP": "Нет TCP-подключения к узлу (порт 443). Проверьте интернет или отключите блокирующий фаервол/VPN.",
    "TLS": "Обрыв TLS-рукопожатия (RST/таймаут). Провайдер или VPN сбрасывает соединение — попробуйте другой узел.",
    "CERTIFICATE": "Сертификат Google не прошёл проверку (возможна MITM-подмена корпоративным прокси/антивирусом).",
    "HTTP_5XX": "Узел отвечает ошибкой HTTP 5xx (перегружен или отключён). Переключаемся на резервный узел.",
}

def probe_single_host(ip, host_name, timeout=2.5, check_http=True):
    """
    Многоступенчатая проверка узла: TCP -> TLS 443 -> Сертификат -> HTTP (не 5xx).
    Возвращает (ok, latency_ms, error_str).
    """
    t0 = time.time()
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((ip, 443), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host_name) as ssock:
                _ = ssock.getpeercert()
                if check_http:
                    req = f"HEAD / HTTP/1.1\r\nHost: {host_name}\r\nConnection: close\r\nUser-Agent: AntigravityUnlocker/2.4\r\n\r\n"
                    ssock.sendall(req.encode("ascii"))
                    ssock.settimeout(timeout)
                    resp = ssock.recv(256).decode("ascii", errors="ignore")
                    first_line = resp.splitlines()[0] if resp else ""
                    # 2xx / 3xx / 4xx (например 404 на корневом "/") означает, что Google Edge ответил живо!
                    # Только 502/503/504/500 означает поломку прокси-узла.
                    if first_line.startswith("HTTP/"):
                        parts = first_line.split()
                        if len(parts) >= 2 and parts[1].isdigit() and int(parts[1]) >= 500:
                            return False, 9999, f"HTTP_5XX: {first_line}"
                latency = (time.time() - t0) * 1000
                return True, latency, None
    except ssl.SSLCertVerificationError as e:
        return False, 9999, f"CERTIFICATE: {e}"
    except ssl.SSLError as e:
        return False, 9999, f"TLS: {e}"
    except socket.timeout:
        return False, 9999, "TCP: Timeout"
    except ConnectionResetError as e:
        return False, 9999, f"TLS: RST 10054 ({e})"
    except OSError as e:
        return False, 9999, f"TCP: {e}"
    except Exception as e:
        return False, 9999, f"TLS: {e}"

def probe_proxy_node(node, timeout=2.5):
    """Многопоточная проверка одного узла по всем ключевым доменам Antigravity."""
    ip = node["ip"]
    name = node["name"]
    results = {}
    total_latency = 0
    passed_count = 0
    errors = []

    for sni in SNI_HOSTS:
        ok, lat, err = probe_single_host(ip, sni, timeout=timeout)
        results[sni] = (ok, lat)
        if ok:
            passed_count += 1
            total_latency += lat
        elif err:
            errors.append(f"{sni}: {err}")

    avg_latency = (total_latency / passed_count) if passed_count > 0 else 9999
    is_full_pass = (passed_count == len(SNI_HOSTS))

    return {
        "name": name,
        "ip": ip,
        "country": node.get("country", "EU"),
        "passed_count": passed_count,
        "total_hosts": len(SNI_HOSTS),
        "avg_latency": avg_latency,
        "is_full_pass": is_full_pass,
        "details": results,
        "errors": errors
    }

def find_best_proxy(verbose=True, timeout=2.0, allow_retry=True):
    """
    Сканирование всего пула (TCP -> TLS -> Сертификат -> HTTP non-5xx) и выбор лучшего узла.
    При временном сбое всех узлов выполняет вторую попытку через 3 секунды (подход vezlin1 v3.0.0).
    """
    if verbose:
        print("[+] Сканирование пула зарубежных SNI-прокси серверов (TCP + TLS + HTTP)...")

    def _scan_once():
        res_list = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(PROXIES_POOL)) as executor:
            futures = [executor.submit(probe_proxy_node, p, timeout) for p in PROXIES_POOL]
            for f in concurrent.futures.as_completed(futures):
                res_list.append(f.result())
        res_list.sort(key=lambda x: (-x["passed_count"], x["avg_latency"]))
        return res_list

    results = _scan_once()
    if results[0]["passed_count"] == 0 and allow_retry:
        if verbose:
            print("  [!] Ни один узел не ответил с первой попытки. Повторная проверка через 3 сек...")
        time.sleep(3.0)
        results = _scan_once()

    if verbose:
        for r in results:
            status = "100% OK" if r["is_full_pass"] else f"{r['passed_count']}/{r['total_hosts']} OK"
            lat_str = f"{r['avg_latency']:.0f} ms" if r["passed_count"] > 0 else "OFFLINE"
            print(f"  * [{status:7}] {r['name']:20} [{r['country']}] ({r['ip']:15}) -> {lat_str}")

    best = results[0]
    if best["passed_count"] > 0:
        if verbose:
            print(f"[+] Выбран лучший рабочий узел: {best['name']} ({best['ip']}) — {best['avg_latency']:.0f} ms")
        return best["ip"]

    # Классификация причины обрыва с советом пользователю
    if verbose:
        all_errs = [e for r in results for e in r.get("errors", [])]
        stage = "TCP"
        for s in ("HTTP_5XX", "CERTIFICATE", "TLS", "TCP"):
            if any(s in e for e in all_errs):
                stage = s
                break
        print(f"  [-] Все узлы недоступны (этап: {stage}). Совет: {FAILURE_STAGE_ADVICE.get(stage, '')}")
    return PROXIES_POOL[0]["ip"]

def clean_leaking_nrpt_rules():
    """
    Удаление опасных правил NRPT (только для Windows).
    """
    if sys.platform != "win32":
        return True
    ps_cmd = """
    Get-DnsClientNrptRule -ErrorAction SilentlyContinue | 
        Where-Object { 
            $_.Comment -like '*AG_UNLOCKER*' -or 
            $_.NameServers -contains '111.88.96.50' -or 
            $_.NameServers -contains '111.88.96.51' -or
            $_.NameServers -contains '83.220.169.155'
        } | 
        Remove-DnsClientNrptRule -Force -ErrorAction SilentlyContinue;
    Clear-DnsClientCache;
    """
    try:
        res = run_hidden(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
        return res.returncode == 0
    except Exception:
        return False

def _detect_hosts_encoding(raw: bytes) -> str:
    """Определяет исходную кодировку файла hosts (подход confeden v2.41), чтобы не портить UTF-16/BOM."""
    if raw.startswith(b"\xff\xfe"):
        return "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return "utf-16-be"
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    return "utf-8"

def _read_hosts_preserving_encoding():
    """Читает hosts и возвращает (text, encoding)."""
    with open(HOSTS_PATH, "rb") as f:
        raw = f.read()
    enc = _detect_hosts_encoding(raw)
    try:
        text = raw.decode(enc)
    except UnicodeDecodeError:
        enc = "utf-8"
        text = raw.decode("utf-8", errors="ignore")
    return text, enc

def _write_hosts_safe(new_content: str, encoding: str = "utf-8") -> None:
    """Атомарная запись hosts с сохранением исходной кодировки и временным снятием Read-Only."""
    was_readonly = False
    if os.path.exists(HOSTS_PATH):
        try:
            mode = os.stat(HOSTS_PATH).st_mode
            if not (mode & stat.S_IWRITE):
                was_readonly = True
                os.chmod(HOSTS_PATH, mode | stat.S_IWRITE)
        except Exception:
            pass
    try:
        if encoding == "utf-16-le":
            payload = b"\xff\xfe" + new_content.encode("utf-16-le")
        elif encoding == "utf-16-be":
            payload = b"\xfe\xff" + new_content.encode("utf-16-be")
        else:
            payload = new_content.encode(encoding)
        with open(HOSTS_PATH, "wb") as f:
            f.write(payload)
    finally:
        if was_readonly:
            try:
                mode = os.stat(HOSTS_PATH).st_mode
                os.chmod(HOSTS_PATH, mode & ~stat.S_IWRITE)
            except Exception:
                pass

def pin_hosts(ip="94.130.180.225"):
    """Закрепление хостов Antigravity/Gemini в системном файле hosts."""
    try:
        content, orig_enc = _read_hosts_preserving_encoding()
    except Exception as e:
        return False, f"Ошибка чтения hosts: {e}"

    lines = []
    inside = False
    for line in content.splitlines():
        if BEGIN_MARKER in line:
            inside = True
            continue
        if END_MARKER in line:
            inside = False
            continue
        if not inside:
            lines.append(line)

    lines.append("")
    lines.append(BEGIN_MARKER)
    for host in PINNED_HOSTS:
        lines.append(f"{ip:16} {host}")
    lines.append(END_MARKER)
    lines.append("")

    new_content = "\n".join(lines)
    try:
        _write_hosts_safe(new_content, encoding=orig_enc)
        clean_leaking_nrpt_rules()
        flush_os_dns_cache()
        return True, f"Хосты успешно привязаны к {ip} (DNS кэш очищен)"
    except PermissionError:
        hint = "sudo" if sys.platform != "win32" else "права Администратора"
        return False, f"Отказано в доступе (требуются {hint} для записи в {HOSTS_PATH})"
    except Exception as e:
        return False, f"Ошибка записи hosts: {e}"

def unpin_hosts():
    """Удаление привязок из hosts и возврат к штатному состоянию."""
    try:
        content, orig_enc = _read_hosts_preserving_encoding()
    except Exception as e:
        return False, f"Ошибка чтения hosts: {e}"

    lines = []
    inside = False
    for line in content.splitlines():
        if BEGIN_MARKER in line:
            inside = True
            continue
        if END_MARKER in line:
            inside = False
            continue
        if not inside:
            lines.append(line)

    new_content = "\n".join(lines)
    try:
        _write_hosts_safe(new_content, encoding=orig_enc)
        clean_leaking_nrpt_rules()
        flush_os_dns_cache()
        return True, "Привязки успешно удалены из hosts"
    except PermissionError:
        return False, "Отказано в доступе (требуются права Администратора)"
    except Exception as e:
        return False, f"Ошибка записи hosts: {e}"

def get_current_pinned_ip():
    """Получение текущего активного IP, прописанного в блоке hosts."""
    if not os.path.exists(HOSTS_PATH):
        return None
    try:
        with open(HOSTS_PATH, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        inside = False
        for line in content.splitlines():
            if BEGIN_MARKER in line:
                inside = True
                continue
            if END_MARKER in line:
                break
            if inside and line.strip() and not line.strip().startswith("#"):
                parts = line.split()
                if len(parts) >= 2:
                    return parts[0]
    except Exception:
        pass
    return None

class ProxyWatchdog:
    """
    Фоновый страж (Watchdog) для автоматического мониторинга здоровья активного прокси
    и мгновенного переключения (Failover) при сбоях (таймаут, RST 10054).
    """
    def __init__(self, check_interval=20, log_callback=None, failover_callback=None):
        self.check_interval = check_interval
        self.log_callback = log_callback
        self.failover_callback = failover_callback
        self.running = False
        self.thread = None
        self.consecutive_failures = 0
        self._last_vpn_state = None
        self._last_error_key = None
        self._suppressed_errors = 0

    def _log_error_dedup(self, key: str, message: str):
        """Подавляет повторяющиеся одинаковые ошибки в фоновом журнале (подход confeden v2.38.0.1)."""
        if key == self._last_error_key:
            self._suppressed_errors += 1
            return
        if self._suppressed_errors > 0:
            self.log(f"[i] (подавлено {self._suppressed_errors} повторяющихся ошибок)")
            self._suppressed_errors = 0
        self._last_error_key = key
        self.log(message)

    def _reset_error_dedup(self):
        if self._suppressed_errors > 0:
            self.log(f"[i] Связь восстановлена (подавлено {self._suppressed_errors} повторяющихся ошибок).")
        self._last_error_key = None
        self._suppressed_errors = 0

    def _check_vpn_transition(self):
        """Отслеживает включение/выключение VPN и сбрасывает DNS-кэш при смене маршрута."""
        try:
            from tools.diagnostics import detect_active_vpn
            vpn = detect_active_vpn()
            active = bool(vpn.get("active"))
            if self._last_vpn_state is None:
                self._last_vpn_state = active
                return False
            if active != self._last_vpn_state:
                self._last_vpn_state = active
                state_str = "ВКЛЮЧЁН" if active else "ВЫКЛЮЧЕН"
                self.log(f"[*] Обнаружено изменение состояния VPN ({state_str}). Сброс DNS-кэша и перепроверка маршрута...")
                flush_os_dns_cache()
                return True
        except Exception:
            pass
        return False

    def log(self, message):
        if self.log_callback:
            self.log_callback(message)
        else:
            print(f"[Watchdog] {message}")

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
        self.log("Служба активного мониторинга (Auto-Failover + VPN Watchdog) запущена.")

    def stop(self):
        self.running = False
        self.log("Служба мониторинга остановлена.")

    def _run_loop(self):
        while self.running:
            vpn_changed = self._check_vpn_transition()
            current_ip = get_current_pinned_ip()
            if current_ip:
                # Проверяем ключевой стриминговый хост (TCP + TLS + HTTP)
                ok, lat, err = probe_single_host(current_ip, "cloudcode-pa.googleapis.com", timeout=2.5)
                if not ok:
                    time.sleep(1.5)
                    ok, lat, err = probe_single_host(current_ip, "cloudcode-pa.googleapis.com", timeout=2.5)

                if ok:
                    self._reset_error_dedup()
                    if vpn_changed:
                        self.log(f"[+] После смены VPN узел {current_ip} доступен ({lat:.0f} ms).")
                    self.consecutive_failures = 0
                else:
                    self.consecutive_failures += 1
                    self._log_error_dedup(
                        f"{current_ip}:{err}",
                        f"[!] Сбой текущего узла {current_ip} ({err}). Неудач подряд: {self.consecutive_failures}"
                    )

                    if self.consecutive_failures >= 2 or vpn_changed:
                        self.log("[*] Инициирован авто-переход (Failover) на резервный живой узел...")
                        new_ip = find_best_proxy(verbose=False, timeout=2.0)
                        if new_ip and new_ip != current_ip:
                            pin_ok, msg = pin_hosts(new_ip)
                            if pin_ok:
                                self.log(f"[+] [FAILOVER УСПЕШЕН] Хосты переключены на {new_ip}!")
                                self.consecutive_failures = 0
                                if self.failover_callback:
                                    self.failover_callback(new_ip)
                            else:
                                self.log(f"[-] Ошибка переключения hosts: {msg}")
            
            # Спим интервал частями для быстрого реагирования на stop()
            for _ in range(int(self.check_interval * 2)):
                if not self.running:
                    break
                time.sleep(0.5)

# Глобальный инстанс Watchdog
watchdog_instance = ProxyWatchdog()

if __name__ == "__main__":
    best_ip = find_best_proxy(verbose=True)
    print(f"\nТекущий закрепленный IP в hosts: {get_current_pinned_ip()}")

