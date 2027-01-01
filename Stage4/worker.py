"""Run with python for diagnostics or pythonw for silent operation."""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys

from core.config import ConfigStore, create_default_config
from core.models import AppConfig
from core.scheduler import evaluate_schedule, create_manual_override
from system.wallpaper import apply_wallpaper, validate_image
from background.daemon import Controller


class LiveStore(ConfigStore):
    def load(self):
        # A temporary read error must never reset the user's configuration.
        cfg = AppConfig.from_dict(json.loads(self.path.read_text(encoding='utf-8-sig')))
        if not cfg.modes:
            raise ValueError('No modes configured')
        return cfg


def main(log: Path):
    parser = argparse.ArgumentParser()
    parser.add_argument(
    '--setup',
    nargs=2,
    metavar=('COLLEGE_IMAGE', 'HOME_IMAGE'),
    help='Set College and Home wallpaper image paths')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    from background import windows
    if not windows.claim():
        print('WallTime is already running. Quit from the tray before setup.')
        return
    store = LiveStore()
    cfg = store.load() if store.path.exists() else create_default_config()
    if args.setup:
        for key, name in zip(('college', 'home'), args.setup):
            image = Path(name).expanduser().resolve()
            result = validate_image(image)
            if not result.success:
                raise ValueError(result.error)
            cfg.get_mode(key).wallpaper_path = result.applied_path
        store.save(cfg)
        print('Saved', store.path)
    if args.setup or args.check:
        for mode in cfg.modes:
            print(mode.name, mode.start_time, mode.wallpaper_path)
        print('Schedule status:', evaluate_schedule(cfg).status)
        print('Startup registered:', windows.enabled())
        return
    if not store.path.exists():
        store.save(cfg)
    from background.tray import run
    logging.info('Started PID %s', __import__('os').getpid())
    run(Controller(store, evaluate_schedule, create_manual_override, apply_wallpaper, windows), log)
    logging.info('Stopped')


def start():
    log = ConfigStore().path.with_name('walltime.log')
    logging.basicConfig(handlers=[RotatingFileHandler(log, maxBytes=250000, backupCount=2,
                                                     encoding='utf-8')],
                        level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        main(log)
    except Exception:
        logging.exception('Launch failed')
        if sys.stderr is None:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f'Check {log}', 'WallTime', 16)
        raise

if __name__ == '__main__':
    start()
