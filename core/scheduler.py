from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from core.models import (
    AppConfig,
    ManualOverride,
    ScheduleDecision,
    WallpaperMode,
    to_local_naive,
)


def build_slot_key(slot_start: datetime, mode_id: str) -> str:
    """Create a unique identifier for a specific scheduled occurrence."""
    return f"{slot_start.strftime('%Y-%m-%dT%H:%M')}|{mode_id}"


def _find_current_slot(
    enabled_modes: list[WallpaperMode],
    now: datetime,
) -> tuple[Optional[WallpaperMode], Optional[datetime]]:
    """
    Find the most recent scheduled mode whose start datetime is <= now.

    Carry-over design:
    WallTime treats the weekly schedule as a continuous cycle. When no mode is
    scheduled for the current calendar day (for example, Saturday or Sunday in
    a Monday-Friday schedule), or before the first scheduled slot of the day/week,
    this function looks back up to 7 days so the most recent previously scheduled
    mode remains active until the next scheduled mode begins.
    """
    best_mode: Optional[WallpaperMode] = None
    best_start: Optional[datetime] = None
    today = now.date()

    for days_back in range(0, 8):
        candidate_date = today - timedelta(days=days_back)
        weekday = candidate_date.weekday()

        for mode in enabled_modes:
            if weekday not in mode.days:
                continue
            candidate_dt = datetime.combine(candidate_date, mode.parsed_start_time())
            if candidate_dt <= now:
                if best_start is None or candidate_dt > best_start:
                    best_start = candidate_dt
                    best_mode = mode

        # Once a candidate is found on a day, any earlier day is strictly older
        if best_start is not None:
            break

    return best_mode, best_start


def _find_next_slot(
    enabled_modes: list[WallpaperMode],
    now: datetime,
) -> tuple[Optional[WallpaperMode], Optional[datetime]]:
    """Find the earliest upcoming scheduled mode whose start datetime is > now."""
    next_mode: Optional[WallpaperMode] = None
    next_start: Optional[datetime] = None
    today = now.date()

    for days_ahead in range(0, 8):
        candidate_date = today + timedelta(days=days_ahead)
        weekday = candidate_date.weekday()

        for mode in enabled_modes:
            if weekday not in mode.days:
                continue
            candidate_dt = datetime.combine(candidate_date, mode.parsed_start_time())
            if candidate_dt > now:
                if next_start is None or candidate_dt < next_start:
                    next_start = candidate_dt
                    next_mode = mode

        # Once an upcoming candidate is found on a day, later days cannot be earlier
        if next_start is not None:
            break

    return next_mode, next_start


def evaluate_schedule(
    config: AppConfig,
    now: Optional[datetime] = None,
) -> ScheduleDecision:
    """
    Determine which wallpaper mode should be active at `now` (Windows local time).

    Behaviour notes:
    - Both `now` and `config.paused_until` are normalized to local naive datetimes
      to avoid aware-vs-naive comparison errors.
    - Carry-over continuity: if no mode is scheduled for the current day, the
      previous scheduled mode remains active until the next scheduled mode starts.

    Precedence:
    1. No resolvable scheduled modes -> status="no_modes", should_auto_apply=False
    2. Automatic switching disabled -> status="disabled", should_auto_apply=False
    3. Temporary pause still active -> status="paused", should_auto_apply=False
    4. Active valid manual override for current slot -> status="manual_override", should_auto_apply=False
    5. Normal scheduled automation -> status="active", should_auto_apply=True
    """
    current_time = to_local_naive(now) if now is not None else datetime.now()
    enabled_modes = [mode for mode in config.modes if mode.enabled]

    if not enabled_modes:
        return ScheduleDecision(
            status="no_modes",
            scheduled_mode=None,
            effective_mode=None,
            slot_key=None,
            slot_start=None,
            next_mode=None,
            next_switch_at=None,
            should_auto_apply=False,
        )

    scheduled_mode, slot_start = _find_current_slot(enabled_modes, current_time)
    next_mode, next_switch_at = _find_next_slot(enabled_modes, current_time)

    if scheduled_mode is None or slot_start is None:
        return ScheduleDecision(
            status="no_modes",
            scheduled_mode=None,
            effective_mode=None,
            slot_key=None,
            slot_start=None,
            next_mode=next_mode,
            next_switch_at=next_switch_at,
            should_auto_apply=False,
        )

    slot_key = build_slot_key(slot_start, scheduled_mode.id)

    # Only allow an existing AND enabled mode with a matching non-empty slot key to override
    override_mode: Optional[WallpaperMode] = None
    if (
        config.manual_override is not None
        and config.manual_override.suppressed_slot_key
        and config.manual_override.suppressed_slot_key == slot_key
    ):
        candidate = config.get_mode(config.manual_override.mode_id)
        if candidate is not None and candidate.enabled:
            override_mode = candidate

    effective_mode = override_mode if override_mode is not None else scheduled_mode

    # 1. Persistent Disabled state
    if not config.auto_switch_enabled:
        return ScheduleDecision(
            status="disabled",
            scheduled_mode=scheduled_mode,
            effective_mode=effective_mode,
            slot_key=slot_key,
            slot_start=slot_start,
            next_mode=next_mode,
            next_switch_at=next_switch_at,
            should_auto_apply=False,
        )

    # 2. Temporary Pause state (handles both aware and naive ISO timestamps safely)
    if config.paused_until:
        try:
            pause_end = to_local_naive(datetime.fromisoformat(config.paused_until))
            if current_time < pause_end:
                return ScheduleDecision(
                    status="paused",
                    scheduled_mode=scheduled_mode,
                    effective_mode=effective_mode,
                    slot_key=slot_key,
                    slot_start=slot_start,
                    next_mode=next_mode,
                    next_switch_at=next_switch_at,
                    should_auto_apply=False,
                    paused_until=pause_end,
                )
        except ValueError:
            pass

    # 3. Manual Override active for the current time slot
    if override_mode is not None:
        return ScheduleDecision(
            status="manual_override",
            scheduled_mode=scheduled_mode,
            effective_mode=override_mode,
            slot_key=slot_key,
            slot_start=slot_start,
            next_mode=next_mode,
            next_switch_at=next_switch_at,
            should_auto_apply=False,
        )

    # 4. Active Automatic Scheduling
    return ScheduleDecision(
        status="active",
        scheduled_mode=scheduled_mode,
        effective_mode=scheduled_mode,
        slot_key=slot_key,
        slot_start=slot_start,
        next_mode=next_mode,
        next_switch_at=next_switch_at,
        should_auto_apply=True,
    )


def create_manual_override(
    config: AppConfig,
    mode_id: str,
    now: Optional[datetime] = None,
) -> ManualOverride:
    """
    Build a validated ManualOverride anchored to the currently active scheduled slot.

    Expected behaviour before the first slot of the day or week:
    Because the schedule is a continuous weekly cycle, calling this before today's
    first slot (e.g., 06:30 before 08:00) or before Monday's first weekday slot
    anchors the override to the active carry-over slot (previous day's or week's
    most recent scheduled slot). The manual override remains respected until that
    upcoming first slot starts, at which point it expires automatically.

    Raises ValueError if the mode does not exist, is disabled, or if no active
    scheduled slot can be resolved (never creates an empty suppressed_slot_key).
    """
    target_mode = config.get_mode(mode_id)
    if target_mode is None:
        raise ValueError(f"Cannot create manual override: mode '{mode_id}' does not exist.")
    if not target_mode.enabled:
        raise ValueError(f"Cannot create manual override: mode '{mode_id}' is disabled.")

    current_time = to_local_naive(now) if now is not None else datetime.now()
    enabled_modes = [mode for mode in config.modes if mode.enabled]
    scheduled_mode, slot_start = _find_current_slot(enabled_modes, current_time)

    if scheduled_mode is None or slot_start is None:
        raise ValueError(
            "Cannot create manual override: no active scheduled slot could be resolved."
        )

    slot_key = build_slot_key(slot_start, scheduled_mode.id)
    return ManualOverride(
        mode_id=target_mode.id,
        suppressed_slot_key=slot_key,
        applied_at=current_time.isoformat(timespec="seconds"),
    )