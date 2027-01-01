from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.models import ALL_DAYS, AppConfig, WallpaperMode

DEFAULT_COLLEGE_TIME = "08:00"
DEFAULT_HOME_TIME = "17:00"


def get_app_data_dir() -> Path:
    """Return the persistent user config directory (%APPDATA%\\WallTime on Windows)."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    path = base / "WallTime"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_cache_dir() -> Path:
    """Return the local cache directory (%LOCALAPPDATA%\\WallTime\\cache on Windows)."""
    local_appdata = os.environ.get("LOCALAPPDATA")
    base = Path(local_appdata) if local_appdata else Path.home()
    path = base / "WallTime" / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_default_config() -> AppConfig:
    """Build the default two-mode WallTime configuration."""
    return AppConfig(
        schema_version=1,
        auto_switch_enabled=True,
        paused_until=None,
        launch_on_startup=False,
        minimize_to_tray=True,
        manual_override=None,
        modes=[
            WallpaperMode(
                id="college",
                name="College Mode",
                start_time=DEFAULT_COLLEGE_TIME,
                wallpaper_path="",
                enabled=True,
                days=list(ALL_DAYS),
            ),
            WallpaperMode(
                id="home",
                name="Home Mode",
                start_time=DEFAULT_HOME_TIME,
                wallpaper_path="",
                enabled=True,
                days=list(ALL_DAYS),
            ),
        ],
    )


class ConfigStore:
    """Handles atomic loading, saving, and change-detection for config.json."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.path: Path = Path(config_path) if config_path else (get_app_data_dir() / "config.json")

    def load(self) -> AppConfig:
        """Load config from disk, creating defaults if missing or backing up if corrupted."""
        if not self.path.exists():
            default_config = create_default_config()
            self.save(default_config)
            return default_config

        try:
            raw_text = self.path.read_text(encoding="utf-8")
            raw_data = json.loads(raw_text)
            if not isinstance(raw_data, dict):
                raise ValueError("Top-level config JSON must be an object.")
            config = AppConfig.from_dict(raw_data)
            if not config.modes:
                raise ValueError("Config contains no wallpaper modes.")
            return config
        except (OSError, json.JSONDecodeError, KeyError, ValueError, TypeError):
            self._backup_corrupted_file()
            default_config = create_default_config()
            self.save(default_config)
            return default_config

    def save(self, config: AppConfig) -> None:
        """
        Atomically write validated config to disk.
        Guarantees temporary files are cleaned up if writing, fsync, or replacing fails.
        """
        config.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)

        payload = json.dumps(config.to_dict(), indent=2, ensure_ascii=False)
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                tmp_path = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())

            # File handle is closed before os.replace (required on Windows)
            os.replace(tmp_path, self.path)
            tmp_path = None
        except Exception:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise

    def reset_schedule_defaults(self, config: AppConfig) -> AppConfig:
        """Restore default College (08:00) and Home (17:00) times while keeping image paths."""
        existing_paths = {mode.id: mode.wallpaper_path for mode in config.modes}
        defaults = create_default_config()
        for mode in defaults.modes:
            if mode.id in existing_paths:
                mode.wallpaper_path = existing_paths[mode.id]

        config.modes = defaults.modes
        config.auto_switch_enabled = True
        config.paused_until = None
        config.manual_override = None
        self.save(config)
        return config

    def get_fingerprint(self) -> tuple[int, int]:
        """Return (mtime_ns, file_size) for cheap polling of config modifications."""
        try:
            stat = self.path.stat()
            return (stat.st_mtime_ns, stat.st_size)
        except OSError:
            return (0, 0)

    def _backup_corrupted_file(self) -> None:
        """Preserve unreadable config files before regenerating defaults."""
        if not self.path.exists():
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.path.with_name(f"config.corrupt.{stamp}.bak")
        try:
            shutil.copy2(self.path, backup_path)
        except OSError:
            pass