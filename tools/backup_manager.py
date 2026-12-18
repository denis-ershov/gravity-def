import os
import sys
import shutil
import json
import time
import hashlib
from tools.proc_utils import run_hidden
import subprocess
from datetime import datetime

if sys.platform == "darwin":
    # На macOS бэкапы хранятся строго в ~/Library/Application Support (никогда внутри .app бандла!)
    BACKUP_ROOT = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "AntigravityUnlocker", "backups")
    HOSTS_PATH = "/etc/hosts"
elif sys.platform == "win32":
    if getattr(sys, "frozen", False):
        _APP_ROOT = os.path.dirname(os.path.abspath(sys.executable))
    else:
        _APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BACKUP_ROOT = os.path.join(_APP_ROOT, "backups")
    HOSTS_PATH = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "drivers", "etc", "hosts")
else:
    if getattr(sys, "frozen", False):
        _APP_ROOT = os.path.dirname(os.path.abspath(sys.executable))
    else:
        _APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BACKUP_ROOT = os.path.join(_APP_ROOT, "backups")
    HOSTS_PATH = "/etc/hosts"

JOURNAL_PATH = os.path.join(BACKUP_ROOT, "journal.json")

def compute_sha256(filepath: str) -> str:
    """Поточный расчёт SHA-256 контрольной суммы файла."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def load_patch_journal() -> dict:
    """Загрузка транзакционного журнала патчей (SHA-256 оригиналов и пропатченных версий)."""
    if not os.path.exists(JOURNAL_PATH):
        return {}
    try:
        with open(JOURNAL_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def record_patch_journal(file_path: str, orig_sha256: str, patched_sha256: str) -> None:
    """Фиксация транзакции патчинга в journal.json."""
    os.makedirs(BACKUP_ROOT, exist_ok=True)
    journal = load_patch_journal()
    norm_key = os.path.normpath(file_path).lower()
    journal[norm_key] = {
        "path": file_path,
        "orig_sha256": orig_sha256,
        "patched_sha256": patched_sha256,
        "updated_at": datetime.now().isoformat(),
    }
    try:
        with open(JOURNAL_PATH, "w", encoding="utf-8") as f:
            json.dump(journal, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[-] Ошибка записи journal.json: {e}")

def clear_journal_entry(file_path: str) -> None:
    """Удаление записи из транзакционного журнала после чистого отката."""
    journal = load_patch_journal()
    norm_key = os.path.normpath(file_path).lower()
    if norm_key in journal:
        del journal[norm_key]
        try:
            with open(JOURNAL_PATH, "w", encoding="utf-8") as f:
                json.dump(journal, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

def get_target_files():
    local_app = os.environ.get("LOCALAPPDATA", "")
    app_data = os.environ.get("APPDATA", "")
    user_home = os.path.expanduser("~")
    
    files = {
        "hosts": HOSTS_PATH,
        "ide_settings": os.path.join(app_data, "Antigravity IDE", "User", "settings.json"),
        "language_server_desktop": os.path.join(local_app, "Programs", "antigravity", "resources", "bin", "language_server.exe"),
        "language_server_ide": os.path.join(local_app, "Programs", "Antigravity IDE", "resources", "app", "extensions", "antigravity", "bin", "language_server_windows_x64.exe"),
        "desktop_agy": os.path.join(local_app, "Programs", "antigravity", "resources", "bin", "agy.exe"),
        "gemini_agy": os.path.join(user_home, ".gemini", "bin", "agy.exe"),
    }
    return files

def create_backup(label="auto"):
    os.makedirs(BACKUP_ROOT, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(BACKUP_ROOT, f"backup_{ts}_{label}")
    os.makedirs(backup_dir, exist_ok=True)

    manifest = {
        "timestamp": ts,
        "label": label,
        "created_at": datetime.now().isoformat(),
        "files": {},
        "nrpt_rules": []
    }

    files = get_target_files()
    for key, path in files.items():
        if os.path.exists(path):
            dest_name = f"{key}_{os.path.basename(path)}"
            dest_path = os.path.join(backup_dir, dest_name)
            try:
                shutil.copy2(path, dest_path)
                manifest["files"][key] = {
                    "original_path": path,
                    "backup_file": dest_name,
                    "size": os.path.getsize(path),
                    "sha256": compute_sha256(path),
                }
            except Exception as e:
                print(f"[-] Ошибка бэкапа {key} ({path}): {e}")

    # Бэкап правил NRPT
    try:
        cmd = ["powershell", "-NoProfile", "-Command", "Get-DnsClientNrptRule -ErrorAction SilentlyContinue | Select-Object Namespace, NameServers, Comment | ConvertTo-Json -Depth 3"]
        res = run_hidden(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if res.returncode == 0 and res.stdout.strip():
            manifest["nrpt_rules"] = json.loads(res.stdout)
    except Exception as e:
        print(f"[-] Ошибка экспорта NRPT: {e}")

    manifest_path = os.path.join(backup_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print(f"[+] Бэкап успешно создан: {backup_dir}")
    return backup_dir, manifest

def list_backups():
    os.makedirs(BACKUP_ROOT, exist_ok=True)
    backups = []
    for item in sorted(os.listdir(BACKUP_ROOT), reverse=True):
        bpath = os.path.join(BACKUP_ROOT, item)
        mpath = os.path.join(bpath, "manifest.json")
        if os.path.isdir(bpath) and os.path.exists(mpath):
            try:
                with open(mpath, "r", encoding="utf-8") as f:
                    manifest = json.load(f)
                    backups.append((item, bpath, manifest))
            except Exception:
                pass
    return backups

def restore_backup(backup_path=None):
    if not backup_path:
        backups = list_backups()
        if not backups:
            print("[-] Доступных резервных копий не найдено.")
            return False
        backup_path = backups[0][1] # Берем самый свежий

    manifest_path = os.path.join(backup_path, "manifest.json")
    if not os.path.exists(manifest_path):
        print(f"[-] Файл манифеста не найден в {backup_path}")
        return False

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    print(f"[+] Восстановление из бэкапа: {manifest.get('created_at', backup_path)}")
    restored_count = 0

    # Закрываем процессы перед восстановлением файлов
    run_hidden(["taskkill", "/F", "/IM", "language_server.exe"], capture_output=True)
    run_hidden(["taskkill", "/F", "/IM", "language_server_windows_x64.exe"], capture_output=True)
    time.sleep(0.5)

    journal = load_patch_journal()

    for key, info in manifest.get("files", {}).items():
        orig_path = info["original_path"]
        bak_file = os.path.join(backup_path, info["backup_file"])
        if os.path.exists(bak_file):
            try:
                # Защита от даунгрейда: если это бинарный .exe и Google его обновил, не перезаписываем старым бэкапом
                if orig_path.lower().endswith(".exe") and os.path.exists(orig_path):
                    norm_key = os.path.normpath(orig_path).lower()
                    j_entry = journal.get(norm_key)
                    if j_entry:
                        cur_hash = compute_sha256(orig_path)
                        if cur_hash not in (j_entry.get("patched_sha256"), j_entry.get("orig_sha256")):
                            print(f"  [!] Пропуск {os.path.basename(orig_path)}: файл был обновлён Google (SHA-256 не совпадает с журналом). Используйте in-place unpatch.")
                            continue

                os.makedirs(os.path.dirname(orig_path), exist_ok=True)
                shutil.copy2(bak_file, orig_path)
                print(f"  [+] Восстановлен: {orig_path}")
                restored_count += 1
            except Exception as e:
                print(f"  [-] Ошибка восстановления {orig_path}: {e}")

    # Очистка DNS кэша
    run_hidden(["ipconfig", "/flushdns"], capture_output=True)
    print(f"[+] Восстановлено файлов: {restored_count}")
    return True

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--restore":
        restore_backup()
    elif len(sys.argv) > 1 and sys.argv[1] == "--list":
        bks = list_backups()
        print(f"Найдено бэкапов: {len(bks)}")
        for name, path, mf in bks:
            print(f" - {name} ({mf.get('created_at')})")
    else:
        create_backup("manual")
