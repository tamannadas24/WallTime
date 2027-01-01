from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
import json
import time
from background.bridge import poll, publish


class TestDashboard(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.worker = Mock()
        self.worker.store.path = self.folder / 'config.json'
        self.worker.step.return_value = 'active'
        self.cfg = self.worker.store.load.return_value
        self.modes = {key: SimpleNamespace(start_time='') for key in ('college','home')}
        self.cfg.get_mode.side_effect = self.modes.get

    def send(self, action, age=0):
        publish(self.folder/'dashboard-request.json',
                dict(action=action, id='abc', time=time.time()-age, college='09:00', home='17:30'))
        return poll(self.worker)

    def test_edit(self):
        self.send('times')
        self.assertEqual(self.modes['college'].start_time,'09:00')
        self.assertEqual(self.modes['home'].start_time,'17:30')
        self.assertIsNone(self.cfg.manual_override)
        self.worker.store.save.assert_called_once_with(self.cfg)

    def test_validation(self):
        self.cfg.validate.side_effect = ValueError('Duplicate times')
        with self.assertRaises(ValueError):
            self.send('times')
        self.worker.store.save.assert_not_called()
        self.assertIn('Duplicate',json.loads((self.folder/'dashboard-reply.json').read_text())['error'])

    def test_expired_action(self):
        with self.assertRaises(ValueError):
            self.send('startup',60)
        self.worker.step.assert_not_called()

    def test_manual_once(self):
        self.send('home')
        self.worker.step.assert_called_once_with('home')
        self.assertFalse((self.folder/'dashboard-request.json').exists())

    def test_idle(self):
        self.assertEqual(poll(self.worker),'active')
        self.worker.step.assert_called_once_with()

    def test_invalid_command(self):
        with self.assertRaises(ValueError):
            self.send('unknown')
        self.worker.step.assert_not_called()
