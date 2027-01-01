"""One worker owns all wallpaper changes and tray edits."""
from datetime import datetime, timedelta
import logging
from pathlib import Path
from queue import Empty
import time


class Controller:
    def __init__(self, store, evaluate, override, apply, startup):
        self.store, self.evaluate, self.override = store, evaluate, override
        self.apply, self.startup = apply, startup
        self.last = self.failed = None
        self.retry = 0

    def step(self, action=None, now=None):
        now = now or datetime.now()
        cfg = self.store.load()
        manual = action in ('home', 'college')
        if manual:
            marker = self.override(cfg, action, now)
            self.change(cfg.get_mode(action))
            cfg.manual_override = marker
        elif action == 'pause':
            if not cfg.auto_switch_enabled:
                return 'Disabled | Resume to enable'
            cfg.paused_until = (now + timedelta(minutes=30)).isoformat(timespec='seconds')
        elif action == 'disable':
            cfg.auto_switch_enabled = False
            cfg.paused_until = None
        elif action == 'resume':
            cfg.auto_switch_enabled = True
            cfg.manual_override = cfg.paused_until = None
            self.last = self.failed = None
        elif action == 'startup':
            cfg.launch_on_startup = self.startup.toggle()
        if action:
            self.store.save(cfg)

        decision = self.evaluate(cfg, now)
        if not decision.should_auto_apply:
            self.last = self.failed = None
            if decision.status == 'manual_override':
                return 'Manual | ' + decision.effective_mode.name
            if decision.status == 'paused':
                return 'Paused until ' + decision.paused_until.strftime('%H:%M')
            return decision.status.replace('_', ' ').title()

        mode = decision.effective_mode
        if not mode.wallpaper_path:
            self.last = None
            return 'Choose a picture in the dashboard'
        try:
            stat = Path(mode.wallpaper_path).stat()
            version = stat.st_mtime_ns, stat.st_size
        except OSError:
            version = None
        key = decision.slot_key, mode.wallpaper_path, version
        if key != self.last:
            if self.failed == key and time.monotonic() < self.retry:
                return 'Image error | Retrying shortly'
            self.last = None
            try:
                self.change(mode)
            except Exception:
                self.failed, self.retry = key, time.monotonic() + 60
                raise
            self.last, self.failed = key, None
        return mode.name + ' | Next ' + decision.next_switch_at.strftime('%H:%M')

    def change(self, mode):
        result = self.apply(mode.wallpaper_path)
        if not result.success:
            raise ValueError(result.error)

    def run(self, commands, show):
        previous = None
        while True:
            try:
                action = commands.get(timeout=0 if previous is None else 2)
            except Empty:
                action = None
            if action == 'quit':
                return
            try:
                from background.bridge import poll
                status = self.step(action) if action else poll(self)
            except Exception:
                logging.exception('WallTime action failed: %s', action)
                status = 'Error | Open log'
            if previous != status or action:
                show(status)
            previous = status
