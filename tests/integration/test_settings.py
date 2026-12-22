# SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
#
# SPDX-License-Identifier: MIT

"""The settings file shared by the layout and the settings window: defaults, limits, corruption."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]


def load_module(name):
    path = ROOT / 'integration' / (name + '.py')
    spec = importlib.util.spec_from_file_location('swipe_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_module('settings')
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'swipe-keyboard' / 'settings.json'

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_or_broken_file_falls_back_to_the_stock_keyboard(self):
        self.assertEqual(self.settings.load(self.path), self.settings.DEFAULTS)
        self.path.parent.mkdir(parents=True)
        for broken in ('not json', '[]', '{"width": "wide"}'):
            with self.subTest(broken=broken):
                self.path.write_text(broken)
                self.assertEqual(self.settings.load(self.path), self.settings.DEFAULTS)

    def test_values_are_clamped_and_unknown_keys_are_dropped(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({'width': 5, 'height': 500, 'extraKeys': True, 'other': 'x'}))
        self.assertEqual(self.settings.load(self.path), {'width': 30, 'height': 100, 'extraKeys': True})

    def test_save_merges_and_writes_atomically(self):
        self.settings.save({'width': 80}, self.path)
        merged = self.settings.save({'extraKeys': True}, self.path)
        self.assertEqual(merged, {'width': 80, 'height': 100, 'extraKeys': True})
        self.assertEqual(json.loads(self.path.read_text()), merged)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_path_follows_the_config_home(self):
        env = {'XDG_CONFIG_HOME': '/somewhere/config'}
        self.assertEqual(self.settings.settings_path(env),
                         Path('/somewhere/config/swipe-keyboard/settings.json'))

    def test_cli_validates_and_reports(self):
        with mock.patch.dict('os.environ', {'XDG_CONFIG_HOME': str(Path(self.tmp.name))}):
            self.assertEqual(self.settings.apply_cli(['width', '75'])[0], 'width: 75')
            self.assertEqual(self.settings.apply_cli(['extra-keys', 'on'])[2], 'extraKeys: True')
            for bad in (['width'], ['width', 'wide'], ['width', '10'], ['extra-keys', 'maybe'], ['nope', '1']):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    self.settings.apply_cli(bad)
            self.assertEqual(self.settings.apply_cli(['reset'])[0], 'width: 100')


if __name__ == '__main__':
    unittest.main()
