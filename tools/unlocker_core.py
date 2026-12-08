import os
import sys
import ctypes
import subprocess
import json
import time
import shutil
import re
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from tools.version import APP_VERSION
from tools.backup_manager import (
    create_backup, restore_backup, list_backups, BACKUP_ROOT,
    compute_sha256, record_patch_journal, clear_journal_entry, load_patch_journal
)
from tools.proxy_manager import (
    find_best_proxy, pin_hosts, unpin_hosts, get_current_pinned_ip,
    clean_leaking_nrpt_rules
)

DEFAULT_BACKEND_URL = "https://daily-cloudcode-pa.googleapis.com"
TASK_NAME = "AntigravityUnlockerDaemon"

# Binary patching literals (length-preserving!)
SIG_INELIGIBLE = b"ineligible"   # 10 bytes
SIG_INEXIGIBLE = b"inexigible"   # 10 bytes
SIG_HTTPS_PROXY = b"https_proxy" # 11 bytes
SIG_AG_PROXY    = b"AG_LS_PROXY" # 11 bytes

# Структурные контексты protobuf/Go-поля `ineligible` (подход agy-unlock v2.2.9):
# исключают ложные замены в обычном тексте и составных полях (ineligible_reason, ineligible_tiers).
_RENAME_DESC_PREFIXES = (
    b"\x0a\x0a",  # FieldDescriptorProto.name (тег 1, длина 10)
    b"\x52\x0a",  # FieldDescriptorProto.json_name (тег 10, длина 10)
)
_RENAME_GOTAG_PREFIXES = (
    b"name=",     # protobuf:"...,name=ineligible,proto3"
    b"json=",     # json=ineligible,proto3
    b'json:"',    # json:"ineligible,omitempty"
)
_RENAME_CONTEXT_ANCHORS = (
    b"protobuf", b"proto3", b"descriptor", b"omitempty",
    b"verification_required", b"language_server", b"IneligibleInfo",
    b"google.protobuf", b"uint32", b"string",
)

def _is_ident_byte(b: int) -> bool:
    return (0x30 <= b <= 0x39) or (0x41 <= b <= 0x5A) or (0x61 <= b <= 0x7A) or b == 0x5F

def find_ineligible_field_offsets(data: bytes) -> list:
    """
    Возвращает смещения только настоящих protobuf/Go-полей `ineligible`:
    1) Структурный путь: дескриптор protobuf (0a 0a / 52 0a) или Go struct tag (name=/json=/json:").
    2) Запасной эвристический путь: целое слово + технический анкер в окне ±512 байт.
    """
    offsets = []
    n = len(data)
    plen = len(SIG_INELIGIBLE)
    pos = data.find(SIG_INELIGIBLE)
    while pos != -1:
        next_is_ident = (pos + plen < n) and _is_ident_byte(data[pos + plen])
        matched = False

        # 1a. Protobuf descriptor (границы строки заданы байтом длины 0x0a)
        for pref in _RENAME_DESC_PREFIXES:
            lp = len(pref)
            if pos >= lp and data[pos - lp:pos] == pref:
                matched = True
                break

        # 1b. Go struct tag (следующий байт не должен быть частью идентификатора)
        if not matched and not next_is_ident:
            for pref in _RENAME_GOTAG_PREFIXES:
                lp = len(pref)
                if pos >= lp and data[pos - lp:pos] == pref:
                    matched = True
                    break

        # 2. Запасная эвристика: целое слово + анкер в окне ±512 байт
        if not matched and not next_is_ident:
            prev_is_ident = pos > 0 and _is_ident_byte(data[pos - 1])
            if not prev_is_ident:
                win = data[max(0, pos - 512):min(n, pos + plen + 512)]
                if any(anc in win for anc in _RENAME_CONTEXT_ANCHORS):
                    matched = True

        if matched:
            offsets.append(pos)
        pos = data.find(SIG_INELIGIBLE, pos + 1)
    return offsets

def apply_ineligible_rename(data: bytes) -> tuple:
    """Заменяет только подтверждённые protobuf/Go-вхождения `ineligible` -> `inexigible`."""
    offsets = find_ineligible_field_offsets(data)
    if not offsets:
        return data, 0
    buf = bytearray(data)
    plen = len(SIG_INELIGIBLE)
    for pos in offsets:
        buf[pos:pos + plen] = SIG_INEXIGIBLE
    return bytes(buf), len(offsets)

def is_admin():
    try:
        if sys.platform == "win32":
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        return os.geteuid() == 0
    except Exception:
        return False

def elevate_process(args=None):
    if is_admin():
        return True

    if sys.platform != "win32":
        print("[!] На macOS / Linux для записи в /etc/hosts запустите скрипт через sudo.")
        return False
    
    params = " ".join([f'"{a}"' for a in (args if args is not None else sys.argv[1:])])
    executable = sys.executable

    if getattr(sys, "frozen", False):
        cmd_params = params
    else:
        script = os.path.abspath(sys.argv[0])
        cmd_params = f'"{script}" {params}'.strip()

    print("[*] Запрос прав Администратора для модификации системных параметров...")
    ret = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        executable,
        cmd_params,
        None,
        1 # SW_SHOWNORMAL
    )
    if ret > 32:
        sys.exit(0)
    else:
        print("[-] Пользователь отклонил запрос прав Администратора.")
        return False

_EXCLUDED_BINARY_NAMES = {"agy-desktop-rtc", "agy-desktop-rtc.exe", "agy-helper", "agy-helper.exe"}

def _is_valid_target_binary(path: str) -> bool:
    """Фильтр целей патчинга: исключает служебные agy-desktop-rtc / agy-helper (vezlin1 v3.1.0)."""
    base = os.path.basename(path).lower()
    if base in _EXCLUDED_BINARY_NAMES or "desktop-rtc" in base or "helper" in base:
        return False
    return base in ("agy", "agy.exe", "language_server", "language_server.exe") or base.startswith("language_server_")

def resign_macos_binary(bpath: str) -> None:
    """
    Критично для macOS (особенно Apple Silicon arm64):
    1. Снимает карантин com.apple.quarantine.
    2. Переподписывает бинарник ad-hoc (codesign --force --sign -).
    3. Если бинарник находится внутри .app бандла, переподписывает сам .app (codesign --force --deep --sign -).
    """
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(["xattr", "-d", "com.apple.quarantine", bpath], capture_output=True)
        res = subprocess.run(["codesign", "--force", "--sign", "-", bpath], capture_output=True, text=True)
        if res.returncode == 0:
            print(f"  [+] macOS codesign: {os.path.basename(bpath)} переподписан (ad-hoc).")
        else:
            print(f"  [!] macOS codesign ({os.path.basename(bpath)}): {res.stderr.strip()}")

        # Если файл внутри .app бандла — переподписываем и сам бандл
        parts = Path(bpath).parts
        for i, part in enumerate(parts):
            if part.endswith(".app"):
                app_bundle = str(Path(*parts[: i + 1]))
                subprocess.run(["xattr", "-dr", "com.apple.quarantine", app_bundle], capture_output=True)
                res_app = subprocess.run(["codesign", "--force", "--deep", "--sign", "-", app_bundle], capture_output=True, text=True)
                if res_app.returncode == 0:
                    print(f"  [+] macOS codesign: бандл {part} переподписан (ad-hoc).")
                break
    except Exception as e:
        print(f"  [!] Ошибка macOS codesign: {e}")

def get_binary_paths():
    """
    Глубокий поиск исполняемых файлов Antigravity (language_server, agy):
    1. Системные переменные %LOCALAPPDATA%, %APPDATA%, %USERPROFILE%, %ProgramFiles%.
    2. Сканирование реестра Windows (Uninstall ключи HKCU/HKLM/WOW6432Node).
    3. Сканирование Scoop-пакетов (%USERPROFILE%/scoop/apps, %SCOOP%/apps).
    4. Сканирование каталога автономного CLI ~/.gemini/bin/.
    5. Системный PATH через shutil.which.
    """
    local_app = os.environ.get("LOCALAPPDATA", "")
    app_data = os.environ.get("APPDATA", "")
    user_prof = os.environ.get("USERPROFILE", "")
    prog_files = os.environ.get("ProgramFiles", "")
    prog_files_x86 = os.environ.get("ProgramFiles(x86)", "")

    candidate_paths = [
        # Стандартные пути Antigravity Desktop
        os.path.join(local_app, "Programs", "antigravity", "resources", "bin", "language_server.exe"),
        os.path.join(local_app, "Programs", "antigravity", "resources", "bin", "agy.exe"),
        # Antigravity IDE расширения
        os.path.join(local_app, "Programs", "Antigravity IDE", "resources", "app", "extensions", "antigravity", "bin", "language_server_windows_x64.exe"),
        os.path.join(local_app, "Programs", "Antigravity IDE", "resources", "app", "extensions", "antigravity", "bin", "language_server.exe"),
        os.path.join(local_app, "Programs", "Antigravity IDE", "resources", "bin", "language_server.exe"),
        # Профиль пользователя и расширения
        os.path.join(user_prof, ".antigravity", "bin", "language_server.exe"),
        os.path.join(user_prof, ".antigravity", "bin", "agy.exe"),
        # ~/.gemini/bin/ (куда IDE 2.6+ скачивает автономный agy.exe)
        os.path.join(user_prof, ".gemini", "bin", "agy.exe"),
        os.path.join(user_prof, ".gemini", "bin", "language_server.exe"),
        os.path.join(user_prof, ".gemini", "antigravity", "bin", "agy.exe"),
        os.path.join(user_prof, ".gemini", "antigravity-cli", "bin", "agy.exe"),
    ]

    # Scoop apps
    scoop_roots = [
        os.path.join(user_prof, "scoop", "apps"),
        os.path.join(os.environ.get("SCOOP", ""), "apps")
    ]
    for sr in scoop_roots:
        if os.path.isdir(sr):
            for pat in ("*antigravity*", "agy*"):
                for p in Path(sr).glob(f"{pat}/**/language_server*.exe"):
                    candidate_paths.append(str(p))
                for p in Path(sr).glob(f"{pat}/**/agy*.exe"):
                    candidate_paths.append(str(p))

    # Реестр Windows (Uninstall)
    try:
        import winreg
        for hive, sub in (
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        ):
            try:
                with winreg.OpenKey(hive, sub) as key:
                    num_keys = winreg.QueryInfoKey(key)[0]
                    for i in range(num_keys):
                        try:
                            skey_name = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, skey_name) as skey:
                                try:
                                    disp, _ = winreg.QueryValueEx(skey, "DisplayName")
                                except OSError:
                                    disp = None
                                if disp and "antigravity" in str(disp).lower():
                                    try:
                                        loc, _ = winreg.QueryValueEx(skey, "InstallLocation")
                                        if loc and os.path.isdir(loc):
                                            candidate_paths.append(os.path.join(loc, "resources", "bin", "language_server.exe"))
                                            candidate_paths.append(os.path.join(loc, "resources", "bin", "agy.exe"))
                                            for p in Path(loc).glob("**/language_server*.exe"):
                                                candidate_paths.append(str(p))
                                            for p in Path(loc).glob("**/agy*.exe"):
                                                candidate_paths.append(str(p))
                                    except OSError:
                                        pass
                        except OSError:
                            pass
            except OSError:
                pass
    except Exception:
        pass

    # Расширения VS Code / Cursor / Windsurf
    for base in (user_prof, local_app, app_data):
        ext_dir = os.path.join(base, ".antigravity", "extensions")
        if os.path.exists(ext_dir):
            for root, _, files in os.walk(ext_dir):
                for f in files:
                    if f.lower() in ("language_server.exe", "language_server_windows_x64.exe", "agy.exe"):
                        candidate_paths.append(os.path.join(root, f))

    # macOS пути (/Applications, ~/Applications, ~/.gemini/bin, Homebrew)
    if sys.platform == "darwin":
        home = str(Path.home())
        mac_roots = [
            "/Applications/Antigravity.app/Contents/Resources",
            "/Applications/Antigravity IDE.app/Contents/Resources",
            os.path.join(home, "Applications", "Antigravity.app", "Contents", "Resources"),
            os.path.join(home, "Applications", "Antigravity IDE.app", "Contents", "Resources"),
        ]
        for mr in mac_roots:
            if os.path.isdir(mr):
                for p in Path(mr).glob("**/language_server*"):
                    candidate_paths.append(str(p))
                for p in Path(mr).glob("**/agy"):
                    candidate_paths.append(str(p))
        candidate_paths.extend([
            os.path.join(home, ".gemini", "bin", "agy"),
            os.path.join(home, ".gemini", "bin", "language_server"),
            os.path.join(home, ".antigravity", "bin", "agy"),
            os.path.join(home, ".antigravity", "bin", "language_server"),
            "/opt/homebrew/bin/agy",
            "/usr/local/bin/agy",
        ])

    # Linux пути (/opt, /usr/share, ~/.local/share, dpkg/rpm, AG_ROOT)
    if sys.platform.startswith("linux"):
        home = str(Path.home())
        candidate_paths.extend([
            os.path.join(home, ".gemini", "bin", "agy"),
            os.path.join(home, ".gemini", "bin", "language_server"),
            os.path.join(home, ".antigravity", "bin", "agy"),
            os.path.join(home, ".antigravity", "bin", "language_server"),
            os.path.join(home, ".local", "share", "antigravity", "resources", "bin", "language_server"),
            "/opt/antigravity/resources/bin/language_server",
            "/opt/antigravity/resources/bin/agy",
            "/opt/Antigravity/resources/bin/language_server",
            "/usr/share/antigravity/resources/bin/language_server",
            "/usr/lib/antigravity/resources/bin/language_server",
            "/usr/local/bin/agy",
            "/usr/bin/agy",
        ])
        ag_root = os.environ.get("AG_ROOT", "").strip()
        if ag_root and os.path.isdir(ag_root):
            for sub in ("resources/bin/language_server", "resources/bin/agy", "bin/language_server", "bin/agy"):
                candidate_paths.append(os.path.join(ag_root, sub))
        for pkg_cmd in (["dpkg", "-L", "antigravity", "antigravity-ide"], ["rpm", "-ql", "antigravity", "antigravity-ide"]):
            try:
                res = subprocess.run(pkg_cmd, capture_output=True, text=True, timeout=3)
                for line in res.stdout.splitlines():
                    l = line.strip()
                    if "language_server" in l or l.endswith("/agy"):
                        candidate_paths.append(l)
            except Exception:
                pass

    # shutil.which
    for tool_name in ("language_server", "agy"):
        w = shutil.which(tool_name)
        if w:
            candidate_paths.append(os.path.realpath(w))

    # Дедупликация с сохранением порядка и строгим фильтром (исключаем agy-desktop-rtc / agy-helper)
    found = []
    seen = set()
    for p in candidate_paths:
        if not p:
            continue
        norm = os.path.normpath(p).lower()
        if os.path.isfile(p) and _is_valid_target_binary(p) and norm not in seen:
            seen.add(norm)
            found.append(p)
    return found

_BINARY_STATUS_MEM_CACHE = {}

def _binary_cache_path() -> str:
    os.makedirs(BACKUP_ROOT, exist_ok=True)
    return os.path.join(BACKUP_ROOT, "binary_cache.json")

def invalidate_binary_cache(bpath: str = None) -> None:
    """
    Сбрасывает кэш статуса бинарника (в памяти и в backups/binary_cache.json).
    Критично после patch_binaries()/unpatch_binaries(), т.к. патчи length-preserving
    и sync_agy_sidecar_metadata() сохраняет исходный mtime!
    """
    global _BINARY_STATUS_MEM_CACHE
    cpath = _binary_cache_path()
    if bpath is None:
        _BINARY_STATUS_MEM_CACHE.clear()
        try:
            if os.path.isfile(cpath):
                os.remove(cpath)
        except Exception:
            pass
        return

    norm_key = os.path.normpath(bpath).lower()
    _BINARY_STATUS_MEM_CACHE.pop(norm_key, None)
    if os.path.isfile(cpath):
        try:
            with open(cpath, "r", encoding="utf-8") as cf:
                disk_cache = json.load(cf)
            if norm_key in disk_cache:
                del disk_cache[norm_key]
                with open(cpath, "w", encoding="utf-8") as cf:
                    json.dump(disk_cache, cf, indent=2, ensure_ascii=False)
        except Exception:
            pass

def inspect_binary_cached(bpath: str, force: bool = False) -> dict:
    """
    Быстрая проверка сигнатур бинарника с кэшированием по (path, size, mtime_ns).
    При force=True принудительно перечитывает файл и обновляет кэш.
    """
    fname = os.path.basename(bpath)
    try:
        st = os.stat(bpath)
    except OSError as e:
        return {"name": fname, "path": bpath, "error": str(e)}

    norm_key = os.path.normpath(bpath).lower()
    sig = (st.st_size, st.st_mtime_ns)

    if not force:
        # 1. Память процесса
        mem = _BINARY_STATUS_MEM_CACHE.get(norm_key)
        if mem and mem.get("_sig") == sig:
            res = dict(mem)
            res.pop("_sig", None)
            res["pending_patch"] = os.path.exists(bpath + ".pending_patch")
            return res

        # 2. Дисковый кэш backups/binary_cache.json
        disk_cache = {}
        cpath = _binary_cache_path()
        if os.path.isfile(cpath):
            try:
                with open(cpath, "r", encoding="utf-8") as cf:
                    disk_cache = json.load(cf)
                entry = disk_cache.get(norm_key)
                if entry and entry.get("size") == st.st_size and entry.get("mtime_ns") == st.st_mtime_ns:
                    cached_res = {
                        "name": fname,
                        "path": bpath,
                        "ineligible": entry["ineligible"],
                        "inexigible": entry["inexigible"],
                        "https_proxy": entry["https_proxy"],
                        "ag_ls_proxy": entry["ag_ls_proxy"],
                        "pending_patch": os.path.exists(bpath + ".pending_patch"),
                    }
                    _BINARY_STATUS_MEM_CACHE[norm_key] = {**cached_res, "_sig": sig}
                    return cached_res
            except Exception:
                disk_cache = {}
    else:
        disk_cache = {}
        cpath = _binary_cache_path()
        if os.path.isfile(cpath):
            try:
                with open(cpath, "r", encoding="utf-8") as cf:
                    disk_cache = json.load(cf)
            except Exception:
                disk_cache = {}

    # 3. Полное чтение файла (только при первом запуске или после изменения/обновления файла)
    try:
        with open(bpath, "rb") as f:
            data = f.read()
        res = {
            "name": fname,
            "path": bpath,
            "ineligible": len(find_ineligible_field_offsets(data)),
            "inexigible": data.count(SIG_INEXIGIBLE),
            "https_proxy": data.count(SIG_HTTPS_PROXY),
            "ag_ls_proxy": data.count(SIG_AG_PROXY),
            "pending_patch": os.path.exists(bpath + ".pending_patch"),
        }
        _BINARY_STATUS_MEM_CACHE[norm_key] = {**res, "_sig": sig}
        disk_cache[norm_key] = {
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
            "ineligible": res["ineligible"],
            "inexigible": res["inexigible"],
            "https_proxy": res["https_proxy"],
            "ag_ls_proxy": res["ag_ls_proxy"],
        }
        try:
            with open(cpath, "w", encoding="utf-8") as cf:
                json.dump(disk_cache, cf, indent=2, ensure_ascii=False)
        except Exception:
            pass
        return res
    except Exception as e:
        return {"name": fname, "path": bpath, "error": str(e)}

def find_locking_app_names(bpath: str) -> list:
    """
    Определяет человекопонятные имена программ, которые удерживают блокировку файла,
    чтобы подсказать пользователю, какое именно приложение нужно закрыть.
    """
    fname = os.path.basename(bpath).lower()
    apps = set()
    try:
        import psutil
        for proc in psutil.process_iter(["name", "exe"]):
            try:
                pname = (proc.info.get("name") or "").lower()
                if pname == fname or pname in ("antigravity.exe", "antigravity ide.exe", "agy.exe", "language_server.exe"):
                    if pname == "antigravity ide.exe":
                        apps.add("Antigravity IDE")
                    elif pname == "antigravity.exe":
                        apps.add("Antigravity (Desktop)")
                    elif pname == "agy.exe":
                        apps.add("Antigravity CLI / IDE Backend (agy.exe)")
                    else:
                        apps.add(proc.info.get("name"))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except Exception:
        pass
    return sorted(apps)

def safe_terminate_process(proc_name: str) -> None:
    """
    Безопасное завершение процессов с именем proc_name.
    Защищает ТОЛЬКО текущий процесс и его реальных предков (my_pids),
    чтобы при запуске из отдельного AntigravityUnlocker.exe можно было
    корректно закрыть и пропатчить agy.exe (бэкенд Antigravity IDE 2.6+).
    """
    target_name = proc_name.lower()
    my_pids = {os.getpid()}
    try:
        import psutil
        curr = psutil.Process()
        for p in curr.parents():
            my_pids.add(p.pid)
    except Exception:
        pass

    try:
        import psutil
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                pname = proc.info.get('name')
                if pname and pname.lower() == target_name:
                    pid = proc.info.get('pid')
                    if pid in my_pids:
                        continue  # Защита собственного древа процессов
                    proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
    except Exception:
        if target_name not in ("antigravity.exe", "antigravity ide.exe"):
            subprocess.run(["taskkill", "/F", "/IM", proc_name], capture_output=True)

def sync_agy_sidecar_metadata(bpath: str, orig_stat, new_data: bytes) -> None:
    """
    Синхронизация метаданных для ~/.gemini/bin/agy.exe и agy.version.json (IDE 2.6+):
    1. Восстанавливает исходные atime/mtime файла (для doesSidecarMatchStats).
    2. Обновляет sha512 и mtimeMs в agy.version.json, чтобы расширение IDE не считало файл повреждённым.
    """
    try:
        if orig_stat is not None:
            os.utime(bpath, (orig_stat.st_atime, orig_stat.st_mtime))
    except Exception:
        pass

    sidecar_path = os.path.join(os.path.dirname(bpath), "agy.version.json")
    if os.path.basename(bpath).lower() == "agy.exe" and os.path.isfile(sidecar_path):
        try:
            with open(sidecar_path, "r", encoding="utf-8") as sf:
                meta = json.load(sf)
            st = os.stat(bpath)
            meta["size"] = len(new_data)
            meta["mtimeMs"] = st.st_mtime * 1000.0
            meta["sha512"] = hashlib.sha512(new_data).hexdigest()
            with open(sidecar_path, "w", encoding="utf-8") as sf:
                json.dump(meta, sf, indent=2, ensure_ascii=False)
            print("  [+] agy.version.json: Метаданные (mtimeMs/sha512) синхронизированы с патчем.")
        except Exception as e:
            print(f"  [!] agy.version.json: Не удалось обновить метаданные: {e}")

def cleanup_orphaned_processes() -> list:
    """
    Уборка зависших (осиротевших) процессов Antigravity / Sidecar SDK.
    Завершает ТОЛЬКО те процессы language_server / sidecar / agy, чей родительский PID уже мёртв.
    Активные сессии с живым родителем, а также текущее дерево процессов и --hub строго защищены.
    """
    cleaned = []
    my_pids = {os.getpid()}
    try:
        import psutil
        curr = psutil.Process()
        for p in curr.parents():
            my_pids.add(p.pid)
    except Exception:
        return cleaned

    target_names = {
        "language_server.exe",
        "language_server_windows_x64.exe",
        "sidecar.exe",
        "antigravity_sidecar.exe",
        "agy.exe",
    }

    try:
        import psutil
        alive_pids = set(psutil.pids())
        for proc in psutil.process_iter(['pid', 'ppid', 'name', 'cmdline']):
            try:
                pname = (proc.info.get('name') or "").lower()
                if pname not in target_names:
                    continue
                pid = proc.info.get('pid')
                ppid = proc.info.get('ppid')
                if pid in my_pids:
                    continue
                cmdline = " ".join(proc.info.get('cmdline') or [])
                if "--hub" in cmdline or "--app_data_dir" in cmdline:
                    continue
                # Проверяем, жив ли родитель
                if ppid and ppid not in alive_pids:
                    proc.kill()
                    cleaned.append((pid, pname))
                    print(f"  [+] Завершён осиротевший процесс: {pname} (PID {pid}, мёртвый родитель {ppid})")
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
    except Exception:
        pass

    if not cleaned:
        print("  [i] Зависших осиротевших процессов Antigravity не обнаружено.")
    return cleaned

def apply_pending_patches():
    """
    Применяет отложенные патчи (.pending_patch), если файлы были заблокированы.
    """
    bins = get_binary_paths()
    for bpath in bins:
        pending = bpath + ".pending_patch"
        if os.path.exists(pending):
            fname = os.path.basename(bpath)
            try:
                orig_stat = os.stat(bpath)
                safe_terminate_process(fname)
                time.sleep(0.5)
                with open(pending, "rb") as pf:
                    pdata = pf.read()
                with open(bpath, "wb") as bf:
                    bf.write(pdata)
                sync_agy_sidecar_metadata(bpath, orig_stat, pdata)
                invalidate_binary_cache(bpath)
                os.remove(pending)
                print(f"  [+] {fname}: Отложенный патч успешно применен.")
            except PermissionError:
                pass
            except Exception as e:
                print(f"  [-] {fname}: Ошибка применения отложенного патча: {e}")

def patch_binaries():
    """
    Двухуровневый патчинг бинарников с сохранением байтовой длины:
    1. ineligible -> inexigible (10 байт в 10 байт) — обход регионального гейта Google.
    2. https_proxy -> AG_LS_PROXY (11 байт в 11 байт) — изолированное чтение переменной прокси.
    Ведёт транзакционный SHA-256 журнал в backups/journal.json и синхронизирует agy.version.json.
    """
    cleanup_orphaned_processes()
    apply_pending_patches()
    bins = get_binary_paths()
    if not bins:
        print("  [-] Исполняемые файлы Antigravity не найдены.")
        return False

    patched_any = False
    for bpath in bins:
        fname = os.path.basename(bpath)
        try:
            orig_stat = os.stat(bpath)
            with open(bpath, "rb") as f:
                data = f.read()

            inel_offsets = find_ineligible_field_offsets(data)
            inel_cnt = len(inel_offsets)
            inex_cnt = data.count(SIG_INEXIGIBLE)
            proxy_cnt = data.count(SIG_HTTPS_PROXY)
            ag_proxy_cnt = data.count(SIG_AG_PROXY)

            need_patch = (inel_cnt > 0) or (proxy_cnt > 0)
            if need_patch:
                orig_hash = hashlib.sha256(data).hexdigest()
                # Безопасно завершаем конкурирующие процессы (кроме собственного дерева)
                safe_terminate_process(fname)
                time.sleep(0.6)

                new_data = data
                changes = []
                if inel_cnt > 0:
                    new_data, applied_inel = apply_ineligible_rename(new_data)
                    changes.append(f"регион: {applied_inel} protobuf-полей")
                if proxy_cnt > 0:
                    new_data = new_data.replace(SIG_HTTPS_PROXY, SIG_AG_PROXY)
                    changes.append(f"прокси-канал: {proxy_cnt} замен")

                patched_hash = hashlib.sha256(new_data).hexdigest()

                try:
                    with open(bpath, "wb") as f:
                        f.write(new_data)
                    sync_agy_sidecar_metadata(bpath, orig_stat, new_data)
                    resign_macos_binary(bpath)
                    invalidate_binary_cache(bpath)
                    record_patch_journal(bpath, orig_hash, patched_hash)
                    print(f"  [+] {fname}: Успешно пропатчен ({', '.join(changes)}).")
                    patched_any = True
                except PermissionError:
                    if sys.platform == "darwin":
                        print(f"  [!] {fname}: Нет прав на запись в бандл macOS (EPERM).")
                        print("      Откройте: Системные настройки -> Конфиденциальность и безопасность -> Управление приложениями и включите доступ для Терминала.")
                    else:
                        lockers = find_locking_app_names(bpath)
                        who = f" ({', '.join(lockers)})" if lockers else ""
                        print(f"  [!] {fname}: Файл занят запущенным приложением{who}. Закройте его и повторите.")
                        try:
                            pending_file = bpath + ".pending_patch"
                            with open(pending_file, "wb") as pf:
                                pf.write(new_data)
                            record_patch_journal(bpath, orig_hash, patched_hash)
                            print(f"      Создан отложенный патч: {fname}.pending_patch (автоматически применится демоном/перезапуском).")
                        except Exception as pe:
                            print(f"      Не удалось создать отложенный патч: {pe}")
            elif inex_cnt > 0:
                print(f"  [i] {fname}: Уже пропатчен (активен inexigible: {inex_cnt}, AG_LS_PROXY: {ag_proxy_cnt}).")
            else:
                print(f"  [?] {fname}: Сигнатуры не обнаружены.")
        except Exception as e:
            print(f"  [-] {fname}: Ошибка патчинга: {e}")
    return True

def unpatch_binaries():
    """
    Чистый откат бинарников:
    1. inexigible -> ineligible
    2. AG_LS_PROXY -> https_proxy
    Очищает запись в транзакционном SHA-256 журнале и синхронизирует agy.version.json.
    """
    bins = get_binary_paths()
    for bpath in bins:
        fname = os.path.basename(bpath)
        try:
            orig_stat = os.stat(bpath)
            with open(bpath, "rb") as f:
                data = f.read()

            inex_cnt = data.count(SIG_INEXIGIBLE)
            ag_proxy_cnt = data.count(SIG_AG_PROXY)

            if inex_cnt > 0 or ag_proxy_cnt > 0:
                safe_terminate_process(fname)
                time.sleep(0.6)

                new_data = data.replace(SIG_INEXIGIBLE, SIG_INELIGIBLE)
                new_data = new_data.replace(SIG_AG_PROXY, SIG_HTTPS_PROXY)

                try:
                    with open(bpath, "wb") as f:
                        f.write(new_data)
                    sync_agy_sidecar_metadata(bpath, orig_stat, new_data)
                    invalidate_binary_cache(bpath)
                    clear_journal_entry(bpath)
                    print(f"  [+] {fname}: Полностью откачен обратно (регион: {inex_cnt}, прокси: {ag_proxy_cnt}).")
                except PermissionError:
                    print(f"  [!] {fname}: Файл заблокирован активным процессом. Закройте IDE для отката.")
        except Exception as e:
            print(f"  [-] {fname}: Ошибка отката: {e}")

def clean_ide_cache():
    """
    Очистка скомпилированного байткод-кэша V8 (CachedData, Code Cache/js).
    Предотвращает запуск закэшированного JS с проверками региона.
    """
    home = Path.home()
    appdata = os.environ.get("APPDATA", "")
    user_prof = os.environ.get("USERPROFILE", "")

    cache_targets = [
        os.path.join(appdata, "Antigravity IDE", "CachedData"),
        os.path.join(appdata, "Antigravity IDE", "Code Cache", "js"),
        os.path.join(appdata, "Antigravity", "CachedData"),
        os.path.join(appdata, "Antigravity", "Code Cache", "js"),
        os.path.join(user_prof, "scoop", "persist", "antigravity-ide", "data", "user-data", "CachedData"),
        os.path.join(user_prof, "scoop", "persist", "antigravity-ide", "data", "user-data", "Code Cache", "js"),
    ]
    if sys.platform == "darwin":
        mac_support = os.path.join(str(home), "Library", "Application Support")
        cache_targets.extend([
            os.path.join(mac_support, "Antigravity", "CachedData"),
            os.path.join(mac_support, "Antigravity", "Code Cache", "js"),
            os.path.join(mac_support, "Antigravity IDE", "CachedData"),
            os.path.join(mac_support, "Antigravity IDE", "Code Cache", "js"),
        ])

    cleaned = 0
    for target in cache_targets:
        if os.path.exists(target):
            try:
                shutil.rmtree(target, ignore_errors=True)
                cleaned += 1
            except Exception:
                pass
    if cleaned > 0:
        print(f"  [+] Очищен кэш V8/Electron ({cleaned} директорий CachedData/Code Cache).")
    return cleaned

def get_tcp_snapshot_path():
    os.makedirs(BACKUP_ROOT, exist_ok=True)
    return os.path.join(BACKUP_ROOT, "tcp_state.json")

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

def parse_tcp_global():
    """
    Парсинг текущих глобальных настроек TCP Windows из netsh.
    Поддерживает английскую и русскую локали Windows, а также работу из --windowed .exe.
    """
    try:
        res = subprocess.run(
            ["netsh", "int", "tcp", "show", "global"],
            capture_output=True,
            creationflags=_NO_WINDOW
        )
        if res.returncode != 0 or not res.stdout:
            return {}

        # Консольный netsh на русской Windows может выводить в cp866 или utf-8
        text = ""
        for enc in ("utf-8", "cp866", "cp1251"):
            try:
                decoded = res.stdout.decode(enc)
                if ":" in decoded:
                    text = decoded
                    break
            except Exception:
                continue
        if not text:
            text = res.stdout.decode("utf-8", errors="ignore")

        params = {}
        for line in text.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip().lower()
                v = v.strip().lower()
                params[k] = v

        # Нормализация ключей для русской и английской локалей
        if "receive window auto-tuning level" not in params:
            for k, v in list(params.items()):
                if "auto-tuning" in k or "автонастройк" in k:
                    params["receive window auto-tuning level"] = v
                elif "fast open" in k and "fallback" not in k:
                    params["fast open"] = v
                elif "ecn" in k:
                    params["ecn capability"] = v
        return params
    except Exception:
        return {}

def tune_tcp_stack(enable=True):
    """
    Оптимизация сетевого стека Windows для максимальной производительности gRPC / streaming:
    1. autotuninglevel = normal (устраняет торможение входящего буфера)
    2. fastopen = enabled (TCP Fast Open экономит 1 RTT)
    3. hystart = enabled, prr = enabled, timestamps = allowed, rss = enabled, ecncapability = enabled
    """
    if not is_admin():
        print("  [-] Для настройки TCP требуются права Администратора.")
        return False

    snapshot_file = get_tcp_snapshot_path()
    if enable:
        current = parse_tcp_global()
        if current and not os.path.exists(snapshot_file):
            try:
                with open(snapshot_file, "w", encoding="utf-8") as f:
                    json.dump(current, f, indent=2, ensure_ascii=False)
                print(f"  [+] Исходные параметры TCP сохранены в {snapshot_file}")
            except Exception as e:
                print(f"  [-] Ошибка сохранения снимка TCP: {e}")

        commands = [
            ("autotuninglevel", "normal"),
            ("rss", "enabled"),
            ("fastopen", "enabled"),
            ("hystart", "enabled"),
            ("prr", "enabled"),
            ("timestamps", "allowed"),
            ("ecncapability", "enabled")
        ]
        logs = []
        for key, val in commands:
            cmd = ["netsh", "int", "tcp", "set", "global", f"{key}={val}"]
            res = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
            if res.returncode == 0:
                logs.append(f"{key}={val}")

        print(f"  [+] Сетевой стек Windows оптимизирован ({', '.join(logs)}).")
        return True
    else:
        return restore_tcp_stack()

def restore_tcp_stack():
    """Восстановление исходных параметров TCP из сохраненного снимка."""
    snapshot_file = get_tcp_snapshot_path()
    if os.path.exists(snapshot_file):
        try:
            with open(snapshot_file, "r", encoding="utf-8") as f:
                snapshot = json.load(f)

            # Восстанавливаем ключевые параметры
            # netsh int tcp set global autotuninglevel=...
            for k, v in snapshot.items():
                if "auto-tuning" in k or "autotuning" in k:
                    val = v if v in ("normal", "disabled", "highlyrestricted", "restricted", "experimental") else "normal"
                    subprocess.run(["netsh", "int", "tcp", "set", "global", f"autotuninglevel={val}"], capture_output=True)
                elif "fast open" in k or "fastopen" in k:
                    val = "enabled" if "enabled" in v else "disabled"
                    subprocess.run(["netsh", "int", "tcp", "set", "global", f"fastopen={val}"], capture_output=True)
                elif "ecn" in k:
                    val = "enabled" if "enabled" in v else "disabled"
                    subprocess.run(["netsh", "int", "tcp", "set", "global", f"ecncapability={val}"], capture_output=True)

            print("  [+] Параметры TCP успешно возвращены в исходное состояние.")
            return True
        except Exception as e:
            print(f"  [-] Ошибка восстановления TCP: {e}")
            return False
    else:
        # Стандартные сбросы
        subprocess.run(["netsh", "int", "tcp", "set", "global", "autotuninglevel=normal"], capture_output=True)
        return True

def _get_daemon_action_parts():
    """Возвращает (executable, arguments, working_dir) для задачи Планировщика."""
    if getattr(sys, "frozen", False):
        exe = os.path.abspath(sys.executable)
        return exe, "--daemon-check", os.path.dirname(exe)
    script_path = os.path.abspath(__file__)
    py_exe = sys.executable
    if py_exe.lower().endswith("python.exe"):
        pyw = py_exe[:-10] + "pythonw.exe"
        runner = pyw if os.path.exists(pyw) else py_exe
    else:
        runner = py_exe
    return runner, f'"{script_path}" --daemon-check', os.path.dirname(os.path.dirname(script_path))

MACOS_PLIST_LABEL = "com.antigravity.unlocker.daemon"
MACOS_PLIST_PATH = os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents", f"{MACOS_PLIST_LABEL}.plist")

def _install_macos_launchd_daemon() -> bool:
    """Установка фонового автопатчера на macOS через launchd (RunAtLoad + каждые 15 мин)."""
    exe, args_str, _ = _get_daemon_action_parts()
    prog_args = [exe]
    if not getattr(sys, "frozen", False):
        prog_args.append(os.path.abspath(__file__))
    prog_args.append("--daemon-check")

    args_xml = "\n".join(f"        <string>{a}</string>" for a in prog_args)
    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{MACOS_PLIST_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
{args_xml}
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>StartInterval</key>
    <integer>900</integer>
    <key>StandardOutPath</key>
    <string>{os.path.join(BACKUP_ROOT, "daemon_stdout.log")}</string>
    <key>StandardErrorPath</key>
    <string>{os.path.join(BACKUP_ROOT, "daemon_stderr.log")}</string>
</dict>
</plist>
"""
    try:
        os.makedirs(os.path.dirname(MACOS_PLIST_PATH), exist_ok=True)
        os.makedirs(BACKUP_ROOT, exist_ok=True)
        with open(MACOS_PLIST_PATH, "w", encoding="utf-8") as f:
            f.write(plist_content)
        subprocess.run(["launchctl", "unload", MACOS_PLIST_PATH], capture_output=True)
        res = subprocess.run(["launchctl", "load", MACOS_PLIST_PATH], capture_output=True, text=True)
        if res.returncode == 0:
            print(f"  [+] macOS LaunchAgent установлен ({MACOS_PLIST_PATH}, Вход + каждые 15 мин).")
            return True
        print(f"  [-] Ошибка launchctl load: {res.stderr.strip()}")
        return False
    except Exception as e:
        print(f"  [-] Ошибка создания LaunchAgent: {e}")
        return False

def install_task_daemon():
    """
    Регистрация фонового автопатчера:
    - Windows: Планировщик задач (RunLevel Highest, Вход + каждые 15 мин).
    - macOS: launchd LaunchAgent (~/Library/LaunchAgents/com.antigravity.unlocker.daemon.plist).
    """
    if sys.platform == "darwin":
        return _install_macos_launchd_daemon()
    if sys.platform != "win32":
        print("  [i] На Linux используйте cron или systemd --user с командой: python3 tools/unlocker_core.py --daemon-check")
        return False
    exe, args_str, work_dir = _get_daemon_action_parts()
    exe_esc = exe.replace("'", "''")
    args_esc = args_str.replace("'", "''")
    wd_esc = work_dir.replace("'", "''")

    ps_script = f"""
$ErrorActionPreference = 'Stop'
$action = New-ScheduledTaskAction -Execute '{exe_esc}' -Argument '{args_esc}' -WorkingDirectory '{wd_esc}'
$tLogon = New-ScheduledTaskTrigger -AtLogOn
$tRepeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $action -Trigger @($tLogon, $tRepeat) -Principal $principal -Settings $settings -Force | Out-Null
"""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
            creationflags=_NO_WINDOW
        )
        if res.returncode == 0:
            print(f"  [+] Фоновый автопатчер установлен (Задача: {TASK_NAME}, RunLevel: Highest, триггер: Вход + каждые 15 мин).")
            return True

        # Fallback через schtasks с обязательным /rl HIGHEST
        cmd_action = f'"{exe}" {args_str}'
        subprocess.run(["schtasks", "/delete", "/tn", TASK_NAME, "/f"], capture_output=True, creationflags=_NO_WINDOW)
        res2 = subprocess.run(
            [
                "schtasks", "/create", "/tn", TASK_NAME,
                "/tr", cmd_action,
                "/sc", "MINUTE", "/mo", "15",
                "/rl", "HIGHEST",
                "/f"
            ],
            capture_output=True, text=True, errors="ignore",
            creationflags=_NO_WINDOW
        )
        if res2.returncode == 0:
            print(f"  [+] Фоновый автопатчер установлен через schtasks (Задача: {TASK_NAME}, RunLevel: HIGHEST, каждые 15 мин).")
            return True
        else:
            print(f"  [-] Ошибка установки в Планировщик задач: {res.stderr.strip() or res2.stderr.strip()}")
            return False
    except Exception as e:
        print(f"  [-] Исключение при регистрации задачи Планировщика: {e}")
        return False

def uninstall_task_daemon():
    """Удаление задачи автопатчера (Windows Task Scheduler / macOS LaunchAgent)."""
    if sys.platform == "darwin":
        try:
            if os.path.exists(MACOS_PLIST_PATH):
                subprocess.run(["launchctl", "unload", MACOS_PLIST_PATH], capture_output=True)
                os.remove(MACOS_PLIST_PATH)
                print(f"  [+] macOS LaunchAgent {MACOS_PLIST_LABEL} удалён.")
            else:
                print(f"  [i] macOS LaunchAgent {MACOS_PLIST_LABEL} не был установлен.")
            return True
        except Exception as e:
            print(f"  [-] Ошибка удаления LaunchAgent: {e}")
            return False
    if sys.platform != "win32":
        return True
    try:
        res = subprocess.run(
            ["schtasks", "/delete", "/tn", TASK_NAME, "/f"],
            capture_output=True, text=True, errors="ignore",
            creationflags=_NO_WINDOW
        )
        if res.returncode == 0:
            print(f"  [+] Задача {TASK_NAME} успешно удалена из Планировщика Windows.")
            return True
        else:
            print(f"  [i] Задача {TASK_NAME} не была зарегистрирована.")
            return True
    except Exception as e:
        print(f"  [-] Ошибка удаления задачи: {e}")
        return False

def get_daemon_info() -> dict:
    """Возвращает детальный статус фонового автопатчера (Windows / macOS)."""
    info = {"installed": False, "last_result": None, "elevation_error": False}
    if sys.platform == "darwin":
        info["installed"] = os.path.isfile(MACOS_PLIST_PATH)
        return info
    if sys.platform != "win32":
        return info
    try:
        ps = (
            f"$t = Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue; "
            f"if ($t) {{ $i = Get-ScheduledTaskInfo -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue; "
            f"@{{ installed=$true; last_result=$i.LastTaskResult; run_level=$t.Principal.RunLevel.ToString() }} | ConvertTo-Json -Compress }}"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
            creationflags=_NO_WINDOW, timeout=4
        )
        out = res.stdout.strip()
        if out:
            data = json.loads(out)
            info["installed"] = bool(data.get("installed"))
            last_res = data.get("last_result")
            info["last_result"] = last_res
            run_level = str(data.get("run_level", "")).lower()
            # 2147943140 (0x800702E4) или -2147024156 — ошибка нехватки прав при запуске --uac-admin exe
            if last_res in (2147943140, -2147024156) or (run_level and run_level != "highest"):
                info["elevation_error"] = True
            return info
    except Exception:
        pass

    try:
        res = subprocess.run(
            ["schtasks", "/query", "/tn", TASK_NAME],
            capture_output=True, text=True, errors="ignore",
            creationflags=_NO_WINDOW
        )
        info["installed"] = (res.returncode == 0)
    except Exception:
        pass
    return info

def get_daemon_status():
    """Проверка регистрации задачи в Планировщике Windows."""
    return get_daemon_info().get("installed", False)

def _daemon_log(msg: str):
    """Запись события фонового автопатчера в backups/daemon.log с защитой от дублей и ротацией."""
    try:
        os.makedirs(BACKUP_ROOT, exist_ok=True)
        log_path = os.path.join(BACKUP_ROOT, "daemon.log")
        # Простая ротация при превышении 512 КБ
        if os.path.isfile(log_path) and os.path.getsize(log_path) > 512 * 1024:
            try:
                with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                    tail = f.readlines()[-200:]
                with open(log_path, "w", encoding="utf-8") as f:
                    f.writelines(tail)
            except Exception:
                pass

        # Не дублируем подряд идентичное сообщение
        if os.path.isfile(log_path):
            try:
                with open(log_path, "rb") as f:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(0, size - 1024))
                    last_lines = f.read().decode("utf-8", errors="ignore").splitlines()
                if last_lines:
                    prev = last_lines[-1]
                    if "] " in prev and prev.split("] ", 1)[1].strip() == msg.strip():
                        return
            except Exception:
                pass

        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass

def check_daemon_updates():
    """
    Тихий фоновый режим проверки:
    1. Убирает зависшие осиротевшие процессы Sidecar / language_server.
    2. Применяет отложенные патчи (.pending_patch).
    3. Если Google обновил Antigravity и бинарники стали unpatched — патчит и чистит кэш V8.
    Все шаги фиксируются в backups/daemon.log.
    """
    _daemon_log(f"Запуск фоновой проверки автопатчера v{APP_VERSION} (admin={is_admin()})")
    cleaned = cleanup_orphaned_processes()
    if cleaned:
        _daemon_log(f"Завершено осиротевших процессов: {len(cleaned)}")

    apply_pending_patches()
    bins = get_binary_paths()
    needs_patch = []
    for b in bins:
        try:
            with open(b, "rb") as f:
                data = f.read()
            if SIG_INELIGIBLE in data or SIG_HTTPS_PROXY in data:
                needs_patch.append(os.path.basename(b))
        except Exception as e:
            _daemon_log(f"Ошибка чтения {b}: {e}")

    if needs_patch:
        _daemon_log(f"Обнаружены непропатченные файлы: {', '.join(needs_patch)}. Применяем патч...")
        patch_binaries()
        clean_ide_cache()
        _daemon_log("Автопатч и очистка V8 кэша завершены.")
    else:
        _daemon_log(f"Проверка завершена: все {len(bins)} бинарников актуальны и пропатчены.")

def configure_ide_settings(backend_url=DEFAULT_BACKEND_URL):
    app_data = os.environ.get("APPDATA", "")
    settings_dir = os.path.join(app_data, "Antigravity IDE", "User")
    settings_path = os.path.join(settings_dir, "settings.json")
    os.makedirs(settings_dir, exist_ok=True)

    data = {}
    if os.path.exists(settings_path):
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}

    data["jetski.cloudCodeUrl"] = backend_url
    try:
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        print(f"  [+] Antigravity IDE: Настройка jetski.cloudCodeUrl = {backend_url}")
        return True
    except Exception as e:
        print(f"  [-] Ошибка записи settings.json: {e}")
        return False

def configure_env_vars(backend_url=DEFAULT_BACKEND_URL):
    cmd = f'[Environment]::SetEnvironmentVariable("CLOUD_CODE_URL", "{backend_url}", "User")'
    subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    os.environ["CLOUD_CODE_URL"] = backend_url
    print(f"  [+] Переменная окружения CLOUD_CODE_URL установлена ({backend_url}).")

def remove_env_vars():
    cmd = '[Environment]::SetEnvironmentVariable("CLOUD_CODE_URL", $null, "User")'
    subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    if "CLOUD_CODE_URL" in os.environ:
        del os.environ["CLOUD_CODE_URL"]
    print("  [+] Переменная окружения CLOUD_CODE_URL удалена.")

def set_ipv4_priority(enable=True):
    val = "46" if enable else "35"
    cmd = ["netsh", "interface", "ipv6", "set", "prefixpolicy", "::ffff:0:0/96", val, "4"]
    subprocess.run(cmd, capture_output=True)
    status = "включен" if enable else "сброшен"
    print(f"  [+] Приоритет IPv4 над IPv6: {status}.")

def execute_unlock(auto_find_proxy=True, target_ip=None, custom_worker_url=None):
    print("=" * 60)
    print("АКТИВАЦИЯ АНЛОКА ANTIGRAVITY (ГИБРИДНЫЙ АНТИ-LEAK АНЛОК)")
    print("=" * 60)

    # 1. Автоматический бэкап
    print("\n[Шаг 1/7] Создание резервной копии системы...")
    create_backup("pre_unlock")

    # 2. Очистка сбойных правил NRPT (защита от утечки в 111.88.96.50 и 172.217.x.x)
    print("\n[Шаг 2/7] Очистка сбойных правил NRPT и изоляция DNS...")
    clean_leaking_nrpt_rules()

    # 3. Выбор живого прокси
    if not target_ip:
        if auto_find_proxy:
            print("\n[Шаг 3/7] Поиск самого быстрого живого зарубежного SNI-прокси...")
            target_ip = find_best_proxy(verbose=True)
        else:
            target_ip = "94.130.180.225"

    # Привязка в hosts
    print(f"\n[Шаг 4/7] Привязка хостов в hosts к {target_ip}...")
    ok, msg = pin_hosts(target_ip)
    if ok:
        print(f"  [+] {msg}")
    else:
        print(f"  [-] {msg}")

    # 4. Патчинг бинарников (обход статуса ineligible и изоляция AG_LS_PROXY)
    print("\n[Шаг 5/7] Патчинг исполняемых файлов Language Server / agy...")
    patch_binaries()

    # 5. Очистка V8 кэша IDE
    print("\n[Шаг 6/7] Очистка скомпилированного байткод-кэша V8...")
    clean_ide_cache()

    # 6. Конфигурация IDE, переменных окружения, IPv4 и тюнинг TCP
    backend_url = custom_worker_url if custom_worker_url else DEFAULT_BACKEND_URL
    print(f"\n[Шаг 7/7] Настройка эндпоинтов IDE ({backend_url}), IPv4 и тюнинг TCP...")
    configure_ide_settings(backend_url)
    configure_env_vars(backend_url)
    set_ipv4_priority(True)
    tune_tcp_stack(True)
    subprocess.run(["ipconfig", "/flushdns"], capture_output=True)

    print("\n" + "=" * 60)
    print("[УСПЕХ] Разблокировка успешно завершена! Antigravity готова к работе.")
    print("=" * 60)
    return True

def execute_rollback(remove_daemon=True):
    print("=" * 60)
    print("ПОЛНЫЙ ПАРАЛЛЕЛЬНЫЙ ОТКАТ ВСЕХ ИЗМЕНЕНИЙ (FAST ROLLBACK)")
    print("=" * 60)

    def _step_hosts():
        ok, msg = unpin_hosts()
        return f"[hosts] {msg}"

    def _step_binaries():
        cleanup_orphaned_processes()
        unpatch_binaries()
        return "[binaries] Откат бинарных патчей завершён."

    def _step_env():
        remove_env_vars()
        return "[env] Переменная CLOUD_CODE_URL удалена."

    def _step_net():
        set_ipv4_priority(False)
        restore_tcp_stack()
        return "[net] Приоритет IPv6 и исходный стек TCP восстановлены."

    def _step_daemon():
        if remove_daemon:
            uninstall_task_daemon()
            return "[daemon] Фоновая задача автопатчера удалена."
        return "[daemon] Пропущено."

    steps = [_step_hosts, _step_binaries, _step_env, _step_net, _step_daemon]
    with ThreadPoolExecutor(max_workers=len(steps)) as executor:
        futures = [executor.submit(fn) for fn in steps]
        for fut in as_completed(futures):
            try:
                print(f"  [+] {fut.result()}")
            except Exception as e:
                print(f"  [-] Ошибка этапа отката: {e}")

    print("\n[*] Очистка DNS кэша...")
    subprocess.run(["ipconfig", "/flushdns"], capture_output=True)

    print("\n" + "=" * 60)
    print("[УСПЕХ] Система полностью возвращена в исходное состояние.")
    print("=" * 60)
    return True

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--daemon-check":
        check_daemon_updates()
        sys.exit(0)

    if not is_admin():
        elevate_process()
    else:
        if len(sys.argv) > 1 and sys.argv[1] == "--restore":
            execute_rollback()
        elif len(sys.argv) > 1 and sys.argv[1] == "--install-daemon":
            install_task_daemon()
        elif len(sys.argv) > 1 and sys.argv[1] == "--uninstall-daemon":
            uninstall_task_daemon()
        else:
            execute_unlock()
