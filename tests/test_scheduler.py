from __future__ import annotations

import ctypes
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import system.wallpaper as wallpaper_mod
from core.config import ConfigStore, create_default_config
from core.models import ManualOverride, WallpaperMode
from core.scheduler import create_manual_override, evaluate_schedule
from system.wallpaper import (
    TRANSPARENCY_MATTE_RGB,
    _prepare_windows_safe_path,
    apply_wallpaper,
    get_current_wallpaper,
    validate_image,
)


class TestSchedulerEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.config = create_default_config()

    # --- Original Tests 1-6 (preserved) ---

    def test_college_mode_active_at_exact_start_and_midday(self) -> None:
        for dt in (datetime(2027, 1, 1, 8, 0, 0), datetime(2027, 1, 1, 13, 30, 0)):
            decision = evaluate_schedule(self.config, now=dt)
            self.assertEqual(decision.status, "active")
            self.assertTrue(decision.should_auto_apply)
            self.assertEqual(decision.effective_mode.id, "college")
            self.assertEqual(decision.next_mode.id, "home")
            self.assertEqual(decision.next_switch_at, datetime(2027, 1, 1, 17, 0, 0))

    def test_home_mode_active_at_evening_and_overnight_after_midnight(self) -> None:
        evening = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 17, 0, 0))
        self.assertEqual(evening.effective_mode.id, "home")
        self.assertEqual(evening.next_mode.id, "college")
        self.assertEqual(evening.next_switch_at, datetime(2027, 1, 2, 8, 0, 0))

        late_night = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 2, 15, 0))
        self.assertEqual(late_night.status, "active")
        self.assertTrue(late_night.should_auto_apply)
        self.assertEqual(late_night.effective_mode.id, "home")
        self.assertEqual(late_night.slot_start, datetime(2027, 1, 1, 17, 0, 0))
        self.assertEqual(late_night.next_mode.id, "college")
        self.assertEqual(late_night.next_switch_at, datetime(2027, 1, 2, 8, 0, 0))

        just_before = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 7, 59, 59))
        self.assertEqual(just_before.effective_mode.id, "home")

    def test_disable_automatic_switching_stops_auto_apply(self) -> None:
        self.config.auto_switch_enabled = False
        decision = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 10, 0, 0))
        self.assertEqual(decision.status, "disabled")
        self.assertFalse(decision.should_auto_apply)

    def test_temporary_pause_blocks_until_expiry_then_resumes(self) -> None:
        self.config.paused_until = datetime(2027, 1, 1, 12, 0, 0).isoformat()

        during_pause = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 11, 30, 0))
        self.assertEqual(during_pause.status, "paused")
        self.assertFalse(during_pause.should_auto_apply)

        after_pause = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 12, 0, 0))
        self.assertEqual(after_pause.status, "active")
        self.assertTrue(after_pause.should_auto_apply)
        self.assertEqual(after_pause.effective_mode.id, "college")

    def test_manual_override_is_respected_until_next_scheduled_boundary(self) -> None:
        override_time = datetime(2027, 1, 1, 14, 0, 0)
        self.config.manual_override = create_manual_override(
            self.config, mode_id="home", now=override_time
        )

        shortly_after = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 14, 0, 15))
        self.assertEqual(shortly_after.status, "manual_override")
        self.assertFalse(shortly_after.should_auto_apply)
        self.assertEqual(shortly_after.effective_mode.id, "home")
        self.assertEqual(shortly_after.scheduled_mode.id, "college")

        next_boundary = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 17, 0, 0))
        self.assertEqual(next_boundary.status, "active")
        self.assertTrue(next_boundary.should_auto_apply)
        self.assertEqual(next_boundary.effective_mode.id, "home")

    def test_future_scalability_three_modes_and_weekend_rule(self) -> None:
        self.config.modes = [
            WallpaperMode(id="morning", name="Morning", start_time="06:00", days=[0, 1, 2, 3, 4]),
            WallpaperMode(id="college", name="College", start_time="08:00", days=[0, 1, 2, 3, 4]),
            WallpaperMode(id="weekend", name="Weekend", start_time="09:00", days=[5, 6]),
        ]
        # 2027-01-02 is Saturday (weekday=5)
        sat_morning = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 10, 0, 0))
        self.assertEqual(sat_morning.effective_mode.id, "weekend")

    # --- Additional Scheduler Reliability Tests ---

    def test_weekday_only_modes_and_days_with_no_scheduled_mode(self) -> None:
        # Mon-Fri only: Saturday (2027-01-02) and Sunday (2027-01-03) have no modes
        self.config.modes = [
            WallpaperMode(id="college", name="College", start_time="08:00", days=[0, 1, 2, 3, 4]),
            WallpaperMode(id="home", name="Home", start_time="17:00", days=[0, 1, 2, 3, 4]),
        ]

        # Carry-over design: Saturday carries Friday's Home Mode; next switch is Monday 08:00
        sat = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 14, 0, 0))
        self.assertEqual(sat.effective_mode.id, "home")
        self.assertEqual(sat.slot_start, datetime(2027, 1, 1, 17, 0, 0))
        self.assertEqual(sat.next_mode.id, "college")
        self.assertEqual(sat.next_switch_at, datetime(2027, 1, 4, 8, 0, 0))

        # Sunday night still carries Friday's Home Mode
        sun = evaluate_schedule(self.config, now=datetime(2027, 1, 3, 23, 30, 0))
        self.assertEqual(sun.effective_mode.id, "home")
        self.assertEqual(sun.next_switch_at, datetime(2027, 1, 4, 8, 0, 0))

        # Single-day-per-week mode (Wednesdays only at 09:00; 2027-01-06 is Wednesday)
        self.config.modes = [
            WallpaperMode(id="wed", name="Wednesday Only", start_time="09:00", days=[2]),
        ]
        wed_before = evaluate_schedule(self.config, now=datetime(2027, 1, 6, 8, 59, 0))
        self.assertEqual(wed_before.effective_mode.id, "wed")
        self.assertEqual(wed_before.slot_start, datetime(2026, 12, 30, 9, 0, 0))
        self.assertEqual(wed_before.next_switch_at, datetime(2027, 1, 6, 9, 0, 0))

        wed_at = evaluate_schedule(self.config, now=datetime(2027, 1, 6, 9, 0, 0))
        self.assertEqual(wed_at.slot_start, datetime(2027, 1, 6, 9, 0, 0))
        self.assertEqual(wed_at.next_switch_at, datetime(2027, 1, 13, 9, 0, 0))

    def test_weekend_transitions_and_midnight_crossings(self) -> None:
        self.config.modes = [
            WallpaperMode(id="college", name="College", start_time="08:00", days=[0, 1, 2, 3, 4]),
            WallpaperMode(id="home", name="Home", start_time="17:00", days=[0, 1, 2, 3, 4]),
            WallpaperMode(id="weekend", name="Weekend", start_time="09:00", days=[5, 6]),
        ]

        # Crossing midnight Friday 23:59:59 -> Saturday 00:00:00 stays on Friday Home
        fri_late = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 23, 59, 59))
        sat_midnight = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 0, 0, 0))
        self.assertEqual(fri_late.effective_mode.id, "home")
        self.assertEqual(sat_midnight.effective_mode.id, "home")
        self.assertEqual(sat_midnight.next_mode.id, "weekend")
        self.assertEqual(sat_midnight.next_switch_at, datetime(2027, 1, 2, 9, 0, 0))

        # Saturday 09:00 transitions to Weekend Mode
        sat_start = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 9, 0, 0))
        self.assertEqual(sat_start.effective_mode.id, "weekend")

        # Crossing midnight Sunday -> Monday stays Weekend until Monday 08:00 College
        mon_early = evaluate_schedule(self.config, now=datetime(2027, 1, 4, 0, 15, 0))
        self.assertEqual(mon_early.effective_mode.id, "weekend")
        self.assertEqual(mon_early.slot_start, datetime(2027, 1, 3, 9, 0, 0))
        self.assertEqual(mon_early.next_mode.id, "college")
        self.assertEqual(mon_early.next_switch_at, datetime(2027, 1, 4, 8, 0, 0))

        mon_college = evaluate_schedule(self.config, now=datetime(2027, 1, 4, 8, 0, 0))
        self.assertEqual(mon_college.effective_mode.id, "college")

        # Explicit 00:00 midnight transition test
        self.config.modes = [
            WallpaperMode(id="night", name="Night", start_time="00:00"),
            WallpaperMode(id="day", name="Day", start_time="08:00"),
        ]
        before_mid = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 23, 59, 59))
        at_mid = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 0, 0, 0))
        self.assertEqual(before_mid.effective_mode.id, "day")
        self.assertEqual(at_mid.effective_mode.id, "night")
        self.assertEqual(at_mid.slot_start, datetime(2027, 1, 2, 0, 0, 0))

    def test_manual_override_rejects_nonexistent_and_disabled_modes(self) -> None:
        with self.assertRaises(ValueError):
            create_manual_override(self.config, mode_id="nonexistent")

        self.config.modes[1].enabled = False
        with self.assertRaises(ValueError):
            create_manual_override(self.config, mode_id="home")

        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(config_path=Path(tmp) / "config.json")

            self.config.manual_override = ManualOverride(
                mode_id="ghost_mode",
                suppressed_slot_key="2027-01-01T08:00|college",
            )
            with self.assertRaises(ValueError):
                store.save(self.config)

            self.config.manual_override = ManualOverride(
                mode_id="home",
                suppressed_slot_key="2027-01-01T08:00|college",
            )
            with self.assertRaises(ValueError):
                store.save(self.config)

            decision = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 10, 0, 0))
            self.assertEqual(decision.status, "active")
            self.assertEqual(decision.effective_mode.id, "college")

    def test_manual_override_before_first_slot_of_day_and_week_and_empty_key_rejected(self) -> None:
        # 1. Before first slot of the day (06:30 before 08:00 College Mode)
        early_day_override = create_manual_override(
            self.config, mode_id="college", now=datetime(2027, 1, 2, 6, 30, 0)
        )
        self.assertEqual(early_day_override.suppressed_slot_key, "2027-01-01T17:00|home")
        self.config.manual_override = early_day_override

        still_early = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 7, 45, 0))
        self.assertEqual(still_early.status, "manual_override")
        self.assertFalse(still_early.should_auto_apply)
        self.assertEqual(still_early.effective_mode.id, "college")

        at_first_slot = evaluate_schedule(self.config, now=datetime(2027, 1, 2, 8, 0, 0))
        self.assertEqual(at_first_slot.status, "active")
        self.assertTrue(at_first_slot.should_auto_apply)
        self.assertEqual(at_first_slot.effective_mode.id, "college")

        # 2. Before first slot of the week (Monday 07:00 on a Mon-Fri schedule; 2027-01-04 is Mon)
        self.config.modes = [
            WallpaperMode(id="college", name="College", start_time="08:00", days=[0, 1, 2, 3, 4]),
            WallpaperMode(id="home", name="Home", start_time="17:00", days=[0, 1, 2, 3, 4]),
        ]
        early_week_override = create_manual_override(
            self.config, mode_id="college", now=datetime(2027, 1, 4, 7, 0, 0)
        )
        self.assertEqual(early_week_override.suppressed_slot_key, "2027-01-01T17:00|home")
        self.config.manual_override = early_week_override

        mon_before = evaluate_schedule(self.config, now=datetime(2027, 1, 4, 7, 59, 59))
        self.assertEqual(mon_before.status, "manual_override")
        self.assertEqual(mon_before.effective_mode.id, "college")

        mon_at_start = evaluate_schedule(self.config, now=datetime(2027, 1, 4, 8, 0, 0))
        self.assertEqual(mon_at_start.status, "active")
        self.assertTrue(mon_at_start.should_auto_apply)

        # 3. Empty suppressed_slot_key is strictly rejected
        with self.assertRaises(ValueError):
            ManualOverride(mode_id="college", suppressed_slot_key="")

        # 4. Unresolvable schedule (mutated empty days) raises ValueError instead of empty key
        self.config.modes[0].days = []
        self.config.modes[1].days = []
        with self.assertRaises(ValueError):
            create_manual_override(self.config, mode_id="college", now=datetime(2027, 1, 4, 7, 0, 0))
        self.assertEqual(
            evaluate_schedule(self.config, now=datetime(2027, 1, 4, 7, 0, 0)).status,
            "no_modes",
        )

    def test_paused_until_handles_timezone_aware_and_naive_consistently(self) -> None:
        local_tz = datetime.now().astimezone().tzinfo
        local_pause_target = datetime(2027, 1, 1, 12, 0, 0, tzinfo=local_tz)
        utc_pause_iso = local_pause_target.astimezone(timezone.utc).isoformat()

        self.config.paused_until = utc_pause_iso
        before = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 11, 59, 0))
        after = evaluate_schedule(self.config, now=datetime(2027, 1, 1, 12, 0, 0))
        self.assertEqual(before.status, "paused")
        self.assertFalse(before.should_auto_apply)
        self.assertEqual(after.status, "active")
        self.assertTrue(after.should_auto_apply)

        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(config_path=Path(tmp) / "config.json")
            store.save(self.config)
            reloaded = store.load()
            self.assertEqual(reloaded.paused_until, "2027-01-01T12:00:00")

        self.config.paused_until = "2027-01-01T12:00:00"
        aware_now_before = datetime(2027, 1, 1, 11, 30, 0, tzinfo=local_tz).astimezone(timezone.utc)
        aware_now_after = datetime(2027, 1, 1, 12, 5, 0, tzinfo=local_tz).astimezone(timezone.utc)
        self.assertEqual(evaluate_schedule(self.config, now=aware_now_before).status, "paused")
        self.assertEqual(evaluate_schedule(self.config, now=aware_now_after).status, "active")


class TestConfigStoreAndImageValidation(unittest.TestCase):
    # --- Original Tests 7-9 (preserved) ---

    def test_atomic_save_load_and_corrupted_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "config.json"
            store = ConfigStore(config_path=config_file)

            cfg = store.load()
            cfg.modes[0].start_time = "09:15"
            cfg.modes[0].wallpaper_path = r"C:\Wallpapers\college.jpg"
            store.save(cfg)

            reloaded = store.load()
            self.assertEqual(reloaded.modes[0].start_time, "09:15")
            self.assertEqual(reloaded.modes[0].wallpaper_path, r"C:\Wallpapers\college.jpg")

            reset_cfg = store.reset_schedule_defaults(reloaded)
            self.assertEqual(reset_cfg.modes[0].start_time, "08:00")
            self.assertEqual(reset_cfg.modes[0].wallpaper_path, r"C:\Wallpapers\college.jpg")

            config_file.write_text("{broken json!!!", encoding="utf-8")
            recovered = store.load()
            self.assertEqual(len(recovered.modes), 2)
            backups = list(Path(tmp).glob("config.corrupt.*.bak"))
            self.assertEqual(len(backups), 1)

    def test_duplicate_times_rejected(self) -> None:
        cfg = create_default_config()
        cfg.modes[1].start_time = "08:00"
        with self.assertRaises(ValueError):
            cfg.validate()

    def test_missing_and_invalid_image_handling_plus_webp_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            missing = validate_image(tmp_dir / "does_not_exist.jpg")
            self.assertFalse(missing.success)

            fake_jpg = tmp_dir / "fake.jpg"
            fake_jpg.write_text("not an image", encoding="utf-8")
            invalid = validate_image(fake_jpg)
            self.assertFalse(invalid.success)

            webp_path = tmp_dir / "sample.webp"
            Image.new("RGB", (64, 64), color=(140, 127, 166)).save(webp_path, format="WEBP")
            valid_webp = validate_image(webp_path)
            self.assertTrue(valid_webp.success)

            safe_path = _prepare_windows_safe_path(webp_path, cache_dir=tmp_dir / "cache")
            self.assertEqual(safe_path.suffix.lower(), ".png")
            self.assertTrue(safe_path.exists())

    # --- Additional Config & Wallpaper Reliability Tests ---

    def test_atomic_save_cleans_up_temp_file_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            config_file = tmp_dir / "config.json"
            store = ConfigStore(config_path=config_file)

            original = store.load()
            original.modes[0].start_time = "08:30"
            store.save(original)

            original.modes[0].start_time = "09:45"
            with patch("core.config.os.replace", side_effect=OSError("Simulated file lock")):
                with self.assertRaises(OSError):
                    store.save(original)

            leftover_tmps = list(tmp_dir.glob("*.tmp"))
            self.assertEqual(leftover_tmps, [])
            self.assertEqual(store.load().modes[0].start_time, "08:30")

    def test_rgba_and_palette_transparency_flattened_to_rgb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cache_dir = tmp_dir / "cache"

            rgba_path = tmp_dir / "transparent.png"
            rgba_img = Image.new("RGBA", (16, 16), color=(255, 0, 0, 0))
            rgba_img.putpixel((1, 1), (255, 0, 0, 255))
            rgba_img.save(rgba_path, format="PNG")

            safe_rgba = _prepare_windows_safe_path(rgba_path, cache_dir=cache_dir)
            self.assertNotEqual(safe_rgba, rgba_path.resolve())
            with Image.open(safe_rgba) as flattened:
                self.assertEqual(flattened.mode, "RGB")
                self.assertEqual(flattened.getpixel((0, 0)), TRANSPARENCY_MATTE_RGB)
                self.assertEqual(flattened.getpixel((1, 1)), (255, 0, 0))

            pal_path = tmp_dir / "palette_transparent.png"
            pal_img = Image.new("P", (16, 16), color=0)
            pal_img.putpalette([0, 0, 0, 200, 100, 50] + [0] * (256 * 3 - 6))
            pal_img.putpixel((1, 1), 1)
            pal_img.save(pal_path, format="PNG", transparency=0)

            safe_pal = _prepare_windows_safe_path(pal_path, cache_dir=cache_dir)
            with Image.open(safe_pal) as flattened_pal:
                self.assertEqual(flattened_pal.mode, "RGB")
                self.assertEqual(flattened_pal.getpixel((0, 0)), TRANSPARENCY_MATTE_RGB)
                self.assertEqual(flattened_pal.getpixel((1, 1)), (200, 100, 50))

    def test_image_validation_handles_decompression_bomb_oversized_and_corrupted_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            empty_path = tmp_dir / "empty.png"
            empty_path.write_bytes(b"")
            self.assertFalse(validate_image(empty_path).success)

            valid_png = tmp_dir / "valid.png"
            Image.new("RGB", (64, 64), color=(100, 120, 140)).save(valid_png, format="PNG")
            truncated_png = tmp_dir / "truncated.png"
            raw_bytes = valid_png.read_bytes()
            truncated_png.write_bytes(raw_bytes[: len(raw_bytes) // 2])
            self.assertFalse(validate_image(truncated_png).success)

            with patch.object(wallpaper_mod, "MAX_IMAGE_PIXELS", 1000):
                res_px = validate_image(valid_png)
                self.assertFalse(res_px.success)
                self.assertIn("pixel safety limit", res_px.error)

            with patch.object(wallpaper_mod, "MAX_IMAGE_DIMENSION", 32):
                res_dim = validate_image(valid_png)
                self.assertFalse(res_dim.success)
                self.assertIn("maximum supported", res_dim.error)

            warn_png = tmp_dir / "warn.png"
            Image.new("RGB", (12, 12), color=(50, 60, 70)).save(warn_png, format="PNG")
            with patch.object(Image, "MAX_IMAGE_PIXELS", 100):
                res_warn = validate_image(warn_png)
                self.assertFalse(res_warn.success)
                self.assertIn("decompression safety limits", res_warn.error)

            err_png = tmp_dir / "err.png"
            Image.new("RGB", (20, 20), color=(50, 60, 70)).save(err_png, format="PNG")
            with patch.object(Image, "MAX_IMAGE_PIXELS", 100):
                res_err = validate_image(err_png)
                self.assertFalse(res_err.success)
                self.assertIn("decompression safety limits", res_err.error)

    def test_prepare_windows_safe_path_direct_handles_corrupted_and_decompression_bombs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cache_dir = tmp_dir / "cache"

            valid_png = tmp_dir / "valid.png"
            Image.new("RGB", (64, 64), color=(100, 120, 140)).save(valid_png, format="PNG")
            truncated_png = tmp_dir / "truncated.png"
            raw_bytes = valid_png.read_bytes()
            truncated_png.write_bytes(raw_bytes[: len(raw_bytes) // 2])
            with self.assertRaises(ValueError):
                _prepare_windows_safe_path(truncated_png, cache_dir=cache_dir)

            fake_img = tmp_dir / "not_an_image.png"
            fake_img.write_text("corrupted payload", encoding="utf-8")
            with self.assertRaises(ValueError):
                _prepare_windows_safe_path(fake_img, cache_dir=cache_dir)

            warn_png = tmp_dir / "warn_direct.png"
            Image.new("RGB", (12, 12), color=(50, 60, 70)).save(warn_png, format="PNG")
            with patch.object(Image, "MAX_IMAGE_PIXELS", 100):
                with self.assertRaises(ValueError) as ctx_warn:
                    _prepare_windows_safe_path(warn_png, cache_dir=cache_dir)
                self.assertIn("decompression safety limits", str(ctx_warn.exception))

            err_png = tmp_dir / "err_direct.png"
            Image.new("RGB", (20, 20), color=(50, 60, 70)).save(err_png, format="PNG")
            with patch.object(Image, "MAX_IMAGE_PIXELS", 100):
                with self.assertRaises(ValueError) as ctx_err:
                    _prepare_windows_safe_path(err_png, cache_dir=cache_dir)
                self.assertIn("decompression safety limits", str(ctx_err.exception))

    def test_ctypes_system_parameters_info_uses_lpvoid_casts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "wall.png"
            Image.new("RGB", (32, 32), color=(180, 170, 160)).save(img_path, format="PNG")

            captured_calls: list[tuple[int, int, object, int, str]] = []

            class FakeUser32:
                def SystemParametersInfoW(
                    self, action: int, ui_param: int, pv_param: object, win_ini: int
                ) -> int:
                    assert isinstance(pv_param, ctypes.c_void_p), (
                        f"Expected ctypes.c_void_p, got {type(pv_param)}"
                    )
                    if action == wallpaper_mod.SPI_SETDESKWALLPAPER:
                        text = ctypes.wstring_at(pv_param.value)
                        captured_calls.append((action, ui_param, pv_param, win_ini, text))
                        return 1
                    if action == wallpaper_mod.SPI_GETDESKWALLPAPER:
                        sample = str(img_path.resolve())
                        ctypes.memmove(
                            pv_param.value,
                            ctypes.create_unicode_buffer(sample),
                            (len(sample) + 1) * ctypes.sizeof(ctypes.c_wchar),
                        )
                        captured_calls.append((action, ui_param, pv_param, win_ini, sample))
                        return 1
                    return 0

            with (
                patch.object(wallpaper_mod.sys, "platform", "win32"),
                patch.object(wallpaper_mod, "_get_user32", return_value=FakeUser32()),
            ):
                set_result = apply_wallpaper(img_path)
                self.assertTrue(set_result.success)
                self.assertEqual(captured_calls[0][4], str(img_path.resolve()))

                current = get_current_wallpaper()
                self.assertEqual(current, str(img_path.resolve()))

    def test_wallpaper_mode_days_validation(self) -> None:
        # Empty days list must raise ValueError (not fall back to ALL_DAYS)
        with self.assertRaises(ValueError):
            WallpaperMode(id="empty", name="Empty", start_time="08:00", days=[])

        # Out-of-range weekday must raise ValueError
        with self.assertRaises(ValueError):
            WallpaperMode(id="out_of_range", name="Out of Range", start_time="08:00", days=[7])

        # Negative, mixed invalid, and bool values must raise ValueError (not silently filtered)
        with self.assertRaises(ValueError):
            WallpaperMode(id="negative", name="Negative", start_time="08:00", days=[-1])
        with self.assertRaises(ValueError):
            WallpaperMode(id="mixed", name="Mixed", start_time="08:00", days=[0, 1, 7])
        with self.assertRaises(ValueError):
            WallpaperMode(id="bool_day", name="Bool", start_time="08:00", days=[True])

        # Valid weekdays are preserved, sorted, and deduplicated
        mode = WallpaperMode(id="dedup", name="Dedup", start_time="08:00", days=[4, 0, 2, 0, 4])
        self.assertEqual(mode.days, [0, 2, 4])


if __name__ == "__main__":
    unittest.main()