import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock
from background.daemon import Controller


class TestController(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 18)
        self.mode = NS(name='Home', wallpaper_path='dummy-home.png')
        self.cfg = NS(get_mode=lambda key: self.mode, auto_switch_enabled=True,
                      paused_until=None, manual_override=None)
        self.store = Mock()
        self.store.load.return_value = self.cfg
        self.apply = Mock(return_value=NS(success=True))
        self.startup = Mock()
        self.decision = NS(should_auto_apply=True, effective_mode=self.mode,
                           slot_key='evening', next_switch_at=self.now + timedelta(hours=14))
        self.worker = Controller(self.store, lambda cfg, now: self.decision,
                                 lambda *args: 'marker', self.apply, self.startup)

    def tick(self, action=None):
        return self.worker.step(action, self.now)

    def test_same_slot(self):
        self.tick()
        self.tick()
        self.apply.assert_called_once()

    def test_wake_after_boundary(self):
        self.tick()
        self.now += timedelta(hours=15)
        self.decision.slot_key = 'morning'
        self.decision.effective_mode = NS(name='College', wallpaper_path='dummy-beach.jpg')
        self.tick()
        self.apply.assert_called_with('dummy-beach.jpg')

    def test_changed_image(self):
        self.tick()
        self.mode.wallpaper_path = 'other.png'
        self.tick()
        self.apply.assert_called_with('other.png')

    def test_pause_resume(self):
        self.decision.should_auto_apply = False
        self.decision.status = 'paused'
        self.decision.paused_until = self.now + timedelta(minutes=30)
        self.tick('pause')
        self.assertTrue(self.cfg.paused_until.endswith('18:30:00'))
        self.apply.assert_not_called()
        self.decision.should_auto_apply = True
        self.tick('resume')
        self.assertIsNone(self.cfg.paused_until)
        self.apply.assert_called_once()

    def test_manual(self):
        self.decision.should_auto_apply = False
        self.decision.status = 'manual_override'
        self.tick('home')
        self.tick()
        self.assertEqual(self.cfg.manual_override, 'marker')
        self.apply.assert_called_once()

    def test_disable(self):
        self.decision.should_auto_apply = False
        self.decision.status = 'disabled'
        self.tick('disable')
        self.assertFalse(self.cfg.auto_switch_enabled)
        self.store.save.assert_called_once()
        self.apply.assert_not_called()

    def test_retry_delay(self):
        self.apply.return_value = NS(success=False, error='missing')
        with self.assertRaises(ValueError):
            self.tick()
        self.tick()
        self.apply.assert_called_once()

    def test_startup_opt_in(self):
        self.tick()
        self.startup.toggle.assert_not_called()
        self.startup.toggle.return_value = True
        self.tick('startup')
        self.assertTrue(self.cfg.launch_on_startup)
