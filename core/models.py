from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any, Optional

ALL_DAYS: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)  # 0=Monday .. 6=Sunday


def to_local_naive(dt: datetime) -> datetime:
    """
    Convert any datetime into a Windows-local timezone-naive datetime.
    - Naive datetimes are treated as already in local time.
    - Aware datetimes are converted to the system's local timezone and stripped of tzinfo.
    """
    if dt.tzinfo is not None and dt.utcoffset() is not None:
        return dt.astimezone().replace(tzinfo=None)
    return dt


def normalize_local_timestamp(value: str | datetime) -> str:
    """Parse an aware or naive ISO timestamp into a consistent local naive ISO string."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("Timestamp cannot be empty.")
        parsed = datetime.fromisoformat(text)
    else:
        raise ValueError("Timestamp must be an ISO string or datetime object.")

    return to_local_naive(parsed).isoformat(timespec="seconds")


def normalize_time_str(value: str) -> str:
    """Validate and normalize a 24-hour 'HH:MM' time string."""
    if not isinstance(value, str):
        raise ValueError("Time must be a string in 'HH:MM' format.")

    parts = value.strip().split(":")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise ValueError(f"Invalid time '{value}'. Expected 24-hour 'HH:MM' format.")

    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Time '{value}' is out of range (00:00 to 23:59).")

    return f"{hour:02d}:{minute:02d}"


def normalize_days(days: Any) -> list[int]:
    """
    Validate and normalize scheduled weekdays (0=Monday .. 6=Sunday).
    Rejects empty collections and any invalid weekday values instead of silently
    filtering them out; preserves valid weekdays in sorted order without duplicates.
    """
    if not isinstance(days, (list, tuple, set)):
        raise ValueError("days must be a non-empty list of weekday integers (0-6).")
    if len(days) == 0:
        raise ValueError("days cannot be empty; at least one weekday (0-6) is required.")

    for day in days:
        if not isinstance(day, int) or isinstance(day, bool) or not (0 <= day <= 6):
            raise ValueError(
                f"Invalid weekday value '{day}'. Expected integers from 0 (Monday) to 6 (Sunday)."
            )

    return sorted(set(days))


def parse_time_str(value: str) -> time:
    """Parse a validated 'HH:MM' string into a datetime.time object."""
    normalized = normalize_time_str(value)
    hour, minute = map(int, normalized.split(":"))
    return time(hour=hour, minute=minute)


def format_time_12h(value: str) -> str:
    """Format a 24-hour 'HH:MM' string into clean 12-hour text (e.g., '8:00 AM')."""
    parsed = parse_time_str(value)
    hour_12 = parsed.hour % 12 or 12
    meridiem = "AM" if parsed.hour < 12 else "PM"
    return f"{hour_12}:{parsed.minute:02d} {meridiem}"


@dataclass
class WallpaperMode:
    """
    Represents a single scheduled wallpaper mode (extensible to N modes).

    Schedule continuity design:
    `days` lists the weekdays (0=Monday .. 6=Sunday) when this mode triggers at
    `start_time`. On days with no scheduled mode, the most recent previously
    scheduled mode remains active until the next scheduled mode starts.
    """

    id: str
    name: str
    start_time: str  # 24-hour format, e.g. "08:00" or "17:00"
    wallpaper_path: str = ""
    enabled: bool = True
    days: list[int] = field(default_factory=lambda: list(ALL_DAYS))
    rotation_folder: str = ""  # Reserved for future random rotation support

    def __post_init__(self) -> None:
        self.id = str(self.id).strip()
        if not self.id:
            raise ValueError("WallpaperMode.id cannot be empty.")
        self.name = str(self.name).strip() or self.id.title()
        self.start_time = normalize_time_str(self.start_time)
        self.wallpaper_path = str(self.wallpaper_path).strip()
        self.enabled = bool(self.enabled)
        self.days = normalize_days(self.days)
        self.rotation_folder = str(self.rotation_folder).strip()

    def parsed_start_time(self) -> time:
        return parse_time_str(self.start_time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "start_time": self.start_time,
            "wallpaper_path": self.wallpaper_path,
            "enabled": self.enabled,
            "days": list(self.days),
            "rotation_folder": self.rotation_folder,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WallpaperMode:
        return cls(
            id=data["id"],
            name=data.get("name", data["id"]),
            start_time=data["start_time"],
            wallpaper_path=data.get("wallpaper_path", ""),
            enabled=data.get("enabled", True),
            days=data.get("days", list(ALL_DAYS)),
            rotation_folder=data.get("rotation_folder", ""),
        )


@dataclass
class ManualOverride:
    """
    Tracks a user's manual wallpaper selection so the scheduler does not revert it
    before the next scheduled boundary. `suppressed_slot_key` must never be empty.
    """

    mode_id: str
    suppressed_slot_key: str
    applied_at: str = ""  # Local naive ISO timestamp

    def __post_init__(self) -> None:
        self.mode_id = str(self.mode_id).strip()
        if not self.mode_id:
            raise ValueError("ManualOverride.mode_id cannot be empty.")
        self.suppressed_slot_key = str(self.suppressed_slot_key).strip()
        if not self.suppressed_slot_key:
            raise ValueError("ManualOverride.suppressed_slot_key cannot be empty.")
        self.applied_at = str(self.applied_at).strip()
        if self.applied_at:
            self.applied_at = normalize_local_timestamp(self.applied_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode_id": self.mode_id,
            "suppressed_slot_key": self.suppressed_slot_key,
            "applied_at": self.applied_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ManualOverride:
        return cls(
            mode_id=str(data["mode_id"]),
            suppressed_slot_key=str(data["suppressed_slot_key"]),
            applied_at=str(data.get("applied_at", "")),
        )


@dataclass
class AppConfig:
    """Persistent application configuration stored in config.json."""

    schema_version: int = 1
    auto_switch_enabled: bool = True
    paused_until: Optional[str] = None  # Local naive ISO timestamp when pause ends
    launch_on_startup: bool = False
    minimize_to_tray: bool = True
    manual_override: Optional[ManualOverride] = None
    modes: list[WallpaperMode] = field(default_factory=list)

    def get_mode(self, mode_id: str) -> Optional[WallpaperMode]:
        for mode in self.modes:
            if mode.id == mode_id:
                return mode
        return None

    def validate(self) -> None:
        """Ensure configuration integrity before saving or using."""
        seen_ids: set[str] = set()
        for mode in self.modes:
            mode.id = str(mode.id).strip()
            if not mode.id:
                raise ValueError("WallpaperMode.id cannot be empty.")
            if mode.id in seen_ids:
                raise ValueError(f"Duplicate mode id: '{mode.id}'.")
            seen_ids.add(mode.id)
            mode.start_time = normalize_time_str(mode.start_time)
            mode.days = normalize_days(mode.days)

        # Reject identical start times on overlapping weekdays among enabled modes
        enabled_modes = [m for m in self.modes if m.enabled]
        for idx, first in enumerate(enabled_modes):
            for second in enabled_modes[idx + 1 :]:
                overlapping_days = set(first.days).intersection(second.days)
                if overlapping_days and first.start_time == second.start_time:
                    raise ValueError(
                        f"'{first.name}' and '{second.name}' cannot share the same "
                        f"start time ({first.start_time}) on overlapping days."
                    )

        # Normalize paused_until into consistent local naive ISO format
        if self.paused_until is not None:
            self.paused_until = normalize_local_timestamp(self.paused_until)

        # Validate manual_override references an existing AND enabled mode with a non-empty slot key
        if self.manual_override is not None:
            self.manual_override.suppressed_slot_key = str(
                self.manual_override.suppressed_slot_key
            ).strip()
            if not self.manual_override.suppressed_slot_key:
                raise ValueError("Manual override must have a non-empty suppressed_slot_key.")

            override_mode = self.get_mode(self.manual_override.mode_id)
            if override_mode is None:
                raise ValueError(
                    f"Manual override references nonexistent mode "
                    f"'{self.manual_override.mode_id}'."
                )
            if not override_mode.enabled:
                raise ValueError(
                    f"Manual override references disabled mode "
                    f"'{self.manual_override.mode_id}'."
                )
            if self.manual_override.applied_at:
                self.manual_override.applied_at = normalize_local_timestamp(
                    self.manual_override.applied_at
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "auto_switch_enabled": self.auto_switch_enabled,
            "paused_until": self.paused_until,
            "launch_on_startup": self.launch_on_startup,
            "minimize_to_tray": self.minimize_to_tray,
            "manual_override": self.manual_override.to_dict() if self.manual_override else None,
            "modes": [mode.to_dict() for mode in self.modes],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        modes = [WallpaperMode.from_dict(item) for item in data.get("modes", [])]

        raw_override = data.get("manual_override")
        override = ManualOverride.from_dict(raw_override) if isinstance(raw_override, dict) else None

        raw_paused = data.get("paused_until")
        paused_until: Optional[str] = None
        if raw_paused is not None:
            paused_until = normalize_local_timestamp(str(raw_paused))

        config = cls(
            schema_version=int(data.get("schema_version", 1)),
            auto_switch_enabled=bool(data.get("auto_switch_enabled", True)),
            paused_until=paused_until,
            launch_on_startup=bool(data.get("launch_on_startup", False)),
            minimize_to_tray=bool(data.get("minimize_to_tray", True)),
            manual_override=override,
            modes=modes,
        )
        config.validate()
        return config


@dataclass(frozen=True)
class ScheduleDecision:
    """Output of the stateless schedule engine for a given moment in time."""

    status: str  # "active", "paused", "disabled", "manual_override", "no_modes"
    scheduled_mode: Optional[WallpaperMode]
    effective_mode: Optional[WallpaperMode]
    slot_key: Optional[str]
    slot_start: Optional[datetime]
    next_mode: Optional[WallpaperMode]
    next_switch_at: Optional[datetime]
    should_auto_apply: bool
    paused_until: Optional[datetime] = None


@dataclass(frozen=True)
class WallpaperResult:
    """Result of validating or applying a Windows desktop wallpaper."""

    success: bool
    applied_path: str = ""
    error: str = ""