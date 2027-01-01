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
        if getattr(sys, 'frozen', False):
            subprocess.Popen([sys.executable, '--tray'], cwd=Path(sys.executable).parent)
        else:
            subprocess.Popen([str(Path(sys.executable).with_name('pythonw.exe')),
                              str(ROOT / 'worker.py')], cwd=ROOT)


def smoke():
    from background import tray, windows
    from ui.app import Dashboard
    from ui.clock import clock
    from core.config import create_default_config
    from core.scheduler import evaluate_schedule
    import worker
    import tempfile, os, logging
    from unittest.mock import patch
    # Run through worker initialization without touching the desktop or live config.
    with tempfile.TemporaryDirectory() as tmp:
        with patch.dict(os.environ, APPDATA=tmp, LOCALAPPDATA=tmp), \
             patch.object(sys, 'argv', [sys.executable]), \
             patch.object(windows, 'claim', return_value=True), \
             patch.object(tray, 'run') as handoff:
            try:
                worker.start()
                handoff.assert_called_once()
                controller, log = handoff.call_args.args
                if log != Path(tmp)/'WallTime'/'walltime.log':
                    raise RuntimeError('Worker log path check failed')
                if not controller.store.load().get_mode('college'):
                    raise RuntimeError('Worker configuration check failed')
            finally:
                logging.shutdown()
                for handler in logging.root.handlers[:]:
                    logging.root.removeHandler(handler)
    from PIL import ImageTk
    test = tk.Tk()
    test.withdraw()
    test.iconphoto(True, ImageTk.PhotoImage(clock(32)))
    test.update_idletasks()
    test.destroy()
    cfg = create_default_config()
    cfg.validate()
    if not evaluate_schedule(cfg).effective_mode or not windows.COMMAND.endswith(' --tray'):
        raise RuntimeError('Packaged scheduler or startup command failed')


if __name__ == '__main__':
    if sys.argv[1:] == ['--tray']:
        import worker
        sys.argv = sys.argv[:1]
        worker.start()
        sys.exit()
    if sys.argv[1:] == ['--self-test']:
        smoke()
        sys.exit()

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
        from core.config import ConfigStore, create_default_config
        store = ConfigStore()
        if not store.path.exists():
            store.save(create_default_config())
        launch()
        root = tk.Tk()
        root.title(TITLE)
        app = Dashboard(root, lambda: running('Tray.2'), launch)
        root.mainloop()
    except Exception as exc:
        messagebox.showerror('WallTime', str(exc))
        raise
