"""WallTime dashboard. The tray scheduler runs independently."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox

ROOT = Path(__file__).resolve().parent
TITLE = 'WallTime  |  Dashboard'


def running(name):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    get = kernel.OpenMutexW
    get.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    get.restype = wintypes.HANDLE
    handle = get(0x100000, False, 'Local\\WallTime.' + name)
    if handle:
        kernel.CloseHandle(wintypes.HANDLE(handle))
    return bool(handle)


def launch():
    if not running('Tray.2'):
        subprocess.Popen([str(Path(sys.executable).with_name('pythonw.exe')),
                          str(ROOT / 'run_daemon.pyw')], cwd=ROOT)


if __name__ == '__main__':
    try:
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        ctypes.set_last_error(0)
        lock = kernel.CreateMutexW(None, False, r'Local\WallTime.Dashboard')
        if not lock:
            raise ctypes.WinError()
        if ctypes.get_last_error() == 183:
            user = ctypes.windll.user32
            user.FindWindowW.restype = wintypes.HWND
            window = user.FindWindowW(None, TITLE)
            if window:
                user.ShowWindow(wintypes.HWND(window), 9)
                user.SetForegroundWindow(wintypes.HWND(window))
            sys.exit()
        from ui.app import Dashboard
        launch()
        root = tk.Tk()
        root.title(TITLE)
        app = Dashboard(root, lambda: running('Tray.2'), launch)
        root.mainloop()
    except Exception as exc:
        messagebox.showerror('WallTime', str(exc))
        raise
