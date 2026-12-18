"""
Кросс-платформенный запуск подпроцессов без мелькающих консольных окон на Windows.
Гарантирует передачу CREATE_NO_WINDOW и STARTF_USESHOWWINDOW / SW_HIDE для любых
вызовов powershell, cmd, netsh, ipconfig, schtasks, taskkill и git.
"""
import subprocess
import sys


def hidden_subprocess_kwargs() -> dict:
    """Возвращает kwargs для subprocess.run / Popen, скрывающие консольное окно на Windows."""
    if sys.platform != "win32":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = subprocess.SW_HIDE
    return {
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        "startupinfo": si,
    }


def run_hidden(cmd, **kwargs):
    """Обёртка над subprocess.run, полностью скрывающая окна PowerShell/CMD на Windows."""
    merged = hidden_subprocess_kwargs()
    merged.update(kwargs)
    return subprocess.run(cmd, **merged)
