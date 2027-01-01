"""Build into an isolated folder using the user's tested Stage 1 sources."""
from pathlib import Path
from datetime import datetime
import os
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent


def build():
    if sys.platform != 'win32':
        raise SystemExit('Build on Windows with the project virtual environment.')
    from main import running
    from background.windows import entry
    if running('Dashboard') or running('Tray.2'):
        raise SystemExit('Close the dashboard and select Quit WallTime from the tray first.')
    if entry():
        print('An existing startup entry will be left alone. Disable it in the old app before switching builds.')
    for name in ('core/config.py','core/models.py','core/scheduler.py','system/wallpaper.py',
                 'tests/test_scheduler.py','tests/test_stage2.py','tests/test_stage3.py'):
        if not (PROJECT/name).is_file():
            raise SystemExit(f'Missing {PROJECT/name}. Extract Stage4 directly inside WallTime.')
    with tempfile.TemporaryDirectory(dir=HERE, ignore_cleanup_errors=True) as temp:
        src = Path(temp)
        for package in ('core','system','tests','ui','background'):
            base = (HERE if package in ('ui','background') else PROJECT)/package
            (src/package).mkdir()
            for f in base.glob('*.py'):
                shutil.copy2(f,src/package/f.name)
        for name in ('main.py','worker.py','WallTime.ico','version.txt'):
            shutil.copy2(HERE/name,src/name)
        def run(*args):
            subprocess.run([sys.executable,*args],cwd=src,check=True)
        run('-m','unittest','discover','-s','tests','-v')
        run('-m','pip','install','pyinstaller>=6.11,<7')
        dest = HERE/'dist'
        if (dest/'WallTime').exists():
            dest = dest/datetime.now().strftime('build-%Y%m%d-%H%M%S-%f')
        dest.mkdir(parents=True,exist_ok=True)
        output = dest/'WallTime'
        print('Building directly into', output,flush=True)
        run('-m','PyInstaller','--distpath',str(dest),'--onedir','--windowed','--noupx','--name','WallTime',
            '--icon','WallTime.ico','--version-file','version.txt',
            '--hidden-import','pystray._win32','--copy-metadata','pystray',
            '--copy-metadata','Pillow','--copy-metadata','six','main.py')
        subprocess.run([output/'WallTime.exe','--self-test'],cwd=output,check=True,timeout=90)
    exe = output/'WallTime.exe'
    print('Build and startup checks passed. Open',exe,flush=True)
    script = """
$ErrorActionPreference='Stop'
$shell=New-Object -ComObject WScript.Shell
$desktop=[Environment]::GetFolderPath('Desktop')
$link=Join-Path $desktop 'WallTime 1.0 - Fixed.lnk'
if (Test-Path -LiteralPath $link) {
  $link=Join-Path $desktop ('WallTime 1.0 - Fixed '+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.lnk')
}
$shortcut=$shell.CreateShortcut($link)
$shortcut.TargetPath=$env:WALLTIME_TARGET
$shortcut.WorkingDirectory=Split-Path -Parent $env:WALLTIME_TARGET
$shortcut.IconLocation=$env:WALLTIME_TARGET+',0'
$shortcut.Save()
Write-Host "Created $link"
"""
    try:
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                       check=True,env=dict(os.environ,WALLTIME_TARGET=str(exe)))
    except (OSError,subprocess.CalledProcessError):
        print('Shortcut unavailable. Open the executable directly.')


if __name__ == '__main__':
    build()
