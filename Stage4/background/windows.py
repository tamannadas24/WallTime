import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
import winreg


def claim():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    ctypes.set_last_error(0)
    handle = create(None, False, r'Local\WallTime.Tray.2')
    error = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(error)
    # Windows releases this handle when the process exits.
    return error != 183


KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
ROOT = winreg.HKEY_CURRENT_USER
SCRIPT = Path(__file__).resolve().parents[1] / 'run_daemon.pyw'
PYTHON = Path(sys.executable).with_name('pythonw.exe')
if getattr(sys, 'frozen', False):
    PYTHON = Path(sys.executable)
    COMMAND = f'"{PYTHON}" --tray'
else:
    SCRIPT = SCRIPT.with_name('worker.py')
    COMMAND = f'"{PYTHON}" "{SCRIPT}"'


def entry():
    try:
        with winreg.OpenKey(ROOT, KEY) as key:
            return winreg.QueryValueEx(key, 'WallTime')[0]
    except FileNotFoundError:
        return None


def enabled():
    return entry() == COMMAND


def toggle():
    current = entry()
    if current not in (None, COMMAND):
        raise RuntimeError('A different WallTime startup entry already exists.')
    with winreg.CreateKeyEx(ROOT, KEY, 0, winreg.KEY_SET_VALUE) as key:
        if current:
            winreg.DeleteValue(key, 'WallTime')
            return False
        if not PYTHON.is_file() or len(COMMAND) >= 260:
            raise RuntimeError('Check the application location and path length.')
        winreg.SetValueEx(key, 'WallTime', 0, winreg.REG_SZ, COMMAND)
        return True
