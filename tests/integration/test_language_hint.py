# SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
#
# SPDX-License-Identifier: MIT

"""The language advice in `check` and `enable` (issue #27), using throwaway HOME/XDG folders only."""
import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from test_layout import load_module

setup = load_module('setup')
GLOBE = '\U0001F310'


# Keep identical to LOCALE_TABLE in tests/packaging/test_flatpak.py (that test checks both copies of the rule).
LOCALE_TABLE = (
    ({}, 'en_US'), ({'LANG': ''}, 'en_US'), ({'LANG': 'C'}, 'en_US'), ({'LANG': 'POSIX'}, 'en_US'),
    ({'LANG': 'C', 'LANGUAGE': 'it'}, 'en_US'), ({'LANG': 'C.UTF-8'}, 'en_US'), ({'LANG': 'C.UTF-8', 'LANGUAGE': 'it'}, 'it'),
    ({'LC_ALL': 'pl_PL.UTF-8', 'LC_MESSAGES': 'de_DE', 'LANG': 'en_US'}, 'pl_PL'),
    ({'LC_MESSAGES': 'de_DE', 'LANG': 'en_US', 'LC_NUMERIC': 'it_IT'}, 'de_DE'), ({'LC_NUMERIC': 'it_IT'}, 'en_US'),
    ({'LANG': 'en_US.UTF-8', 'LANGUAGE': 'it'}, 'it'), ({'LANG': 'en_US', 'LANGUAGE': 'pl:en'}, 'pl'),
    ({'LANG': 'en_US', 'LANGUAGE': 'en_GB'}, 'en_GB'), ({'LANG': 'en_US', 'LANGUAGE': 'en'}, 'en_US'),
    ({'LANG': 'en_us', 'LANGUAGE': 'en_US'}, 'en_us'),     # same region, spelled in another case: no override
    ({'LANG': 'en_US', 'LANGUAGE': 'en:it'}, 'en_US'),
    ({'LANG': 'no_NO.UTF-8'}, 'nb_NO'), ({'LANG': 'iw_IL'}, 'he_IL'), ({'LANG': 'in_ID'}, 'id_ID'),
    ({'LANG': 'en_US', 'LANGUAGE': 'no'}, 'nb'), ({'LANG': 'zh-CN'}, 'zh_CN'), ({'LANG': 'pt-BR.UTF-8'}, 'pt_BR'),
    ({'LANG': 'it_IT.UTF-8@euro'}, 'it_IT'),
)
IDS = 'org.kde.plasma.keyboard.'


class LanguageAdviceTests(unittest.TestCase):
    def setUp(self):
        # WHY: with no language variables the code asks `systemctl --user show-environment`; tests must never read the real
        # session, so every test starts with that answering "nothing" (individual tests replace it).
        patcher = mock.patch.object(setup.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout=''))
        self.systemctl = patcher.start()
        self.addCleanup(patcher.stop)

    def env(self, rc=None, **extra):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        (home / 'config').mkdir()
        if rc is not None:
            (home / 'config/plasmakeyboardrc').write_bytes(rc if isinstance(rc, bytes) else rc.encode())
        return {'HOME': str(home), 'XDG_CONFIG_HOME': str(home / 'config'), **extra}

    def test_unsupported_system_language_with_no_config_says_swipe_is_unavailable(self):
        summary, advice = setup.language_advice(self.env(LANG='it_IT.UTF-8'))
        self.assertEqual(summary, 'Keyboard languages: it_IT (swipe not available).')
        self.assertIn('English, Spanish, French, German and Polish', advice)
        self.assertIn(GLOBE, advice)

    def test_first_language_unsupported_but_a_later_one_works_says_to_switch(self):
        env = self.env('[General]\nenabledLocales=it_IT,en_US\n', LANG='en_US.UTF-8')
        summary, advice = setup.language_advice(env)
        self.assertIn('it_IT (swipe not available), en_US (swipe works)', summary)
        self.assertIn('Switch', advice)
        self.assertIn(GLOBE, advice)

    def test_supported_languages_need_no_advice_in_any_spelling(self):
        for rc, lang in (('[General]\nenabledLocales[$e]=fr_CA, de_AT\n', 'it_IT'), (None, 'en_US.UTF-8'),
                         (None, 'C'), (None, 'POSIX'), (None, ''), (None, 'es_AR@euro'), (None, 'de-DE')):
            with self.subTest(rc=rc, lang=lang):
                self.assertIsNone(setup.language_advice(self.env(rc, LANG=lang))[1])

    def test_system_locale_follows_qt_order_and_language_variable(self):
        name = setup.system_locale_name
        self.assertEqual(name({'LC_ALL': 'pl_PL.UTF-8', 'LC_MESSAGES': 'de_DE', 'LANG': 'en_US'}), 'pl_PL')
        self.assertEqual(name({'LC_MESSAGES': 'de_DE', 'LANG': 'en_US', 'LC_NUMERIC': 'it_IT'}), 'de_DE')
        self.assertEqual(name({'LC_NUMERIC': 'it_IT'}), 'en_US')
        self.assertEqual(name({}), 'en_US')
        self.assertEqual(name({'LANG': 'en_US.UTF-8', 'LANGUAGE': 'it'}), 'it')
        self.assertEqual(name({'LANG': 'C', 'LANGUAGE': 'it'}), 'en_US')
        self.assertEqual(name({'LANG': 'en_US', 'LANGUAGE': 'pl:en'}), 'pl')
        self.assertEqual(name({'LANG': 'en_US', 'LANGUAGE': 'en_GB'}), 'en_GB')
        self.assertEqual(name({'LANG': 'en_US', 'LANGUAGE': 'en'}), 'en_US')

    def test_the_language_rule_matches_qt_for_every_row_of_the_shared_table(self):
        for env, expected in LOCALE_TABLE:
            with self.subTest(env=env):
                self.assertEqual(setup.system_locale_name(env), expected)

    def keyboard(self, rc, **extra):
        return setup.keyboard_locales(self.env(rc, **extra))

    def test_layout_ids_win_and_give_their_language(self):
        ids = f'{IDS}it_IT/qwerty,{IDS}en_US/qwerty,{IDS}it_IT/other'
        self.assertEqual(self.keyboard(f'[General]\nenabledKeyboardLayoutIds={ids}\n', LANG='fr_FR'), ['it_IT', 'en_US'])
        self.assertEqual(self.keyboard(f'[General]\nenabledKeyboardLayoutIds[$e]={IDS}de_DE/qwertz\n'), ['de_DE'])

    def test_ids_beat_locales_but_an_empty_id_list_does_not(self):
        both = f'[General]\nenabledKeyboardLayoutIds={IDS}it_IT/qwerty\nenabledLocales=fr_FR\n'
        self.assertEqual(self.keyboard(both), ['it_IT'])
        self.assertEqual(self.keyboard('[General]\nenabledKeyboardLayoutIds=\nenabledLocales=fr_FR,de_DE\n'), ['fr_FR', 'de_DE'])
        self.assertEqual(self.keyboard('[General]\nenabledKeyboardLayoutIds=junk\nenabledLocales=fr_FR\n'), ['fr_FR'])

    def test_kconfig_escapes_and_repeated_keys(self):
        self.assertEqual(self.keyboard('[General]\nenabledLocales=fr_FR\\,de_DE,es_ES\n'), ['fr_FR,de_DE', 'es_ES'])
        self.assertEqual(self.keyboard('[General]\nenabledLocales=a\\\\b\n'), ['a\\b'])
        # KConfig keeps the LAST of a repeated key
        self.assertEqual(self.keyboard('[General]\nenabledLocales=fr_FR\nenabledLocales=de_DE\n'), ['de_DE'])
        self.assertEqual(self.keyboard('[General][$e]\nenabledLocales=fr_FR\n'), ['fr_FR'])

    def test_language_comes_from_the_desktop_session_when_this_terminal_has_none(self):
        self.systemctl.return_value = mock.Mock(returncode=0, stdout='PATH=/bin\nLANG=it_IT.UTF-8\nLANGUAGE=it\n')
        notes = []
        self.assertEqual(setup.keyboard_locales(self.env(), notes=notes), ['it_IT'])
        self.assertEqual(notes, [])
        self.assertEqual(self.systemctl.call_args.args[0], ['systemctl', '--user', 'show-environment'])
        # when this terminal does say, the session is not asked
        self.systemctl.reset_mock()
        self.assertEqual(setup.keyboard_locales(self.env(LANG='fr_FR')), ['fr_FR'])
        self.systemctl.assert_not_called()

    def test_a_guess_is_announced_and_a_failing_session_lookup_is_ignored(self):
        for effect in (OSError('no systemctl'), subprocess.TimeoutExpired('systemctl', 3), mock.Mock(returncode=1, stdout='')):
            with self.subTest(effect=effect):
                self.systemctl.side_effect = effect if isinstance(effect, Exception) else None
                self.systemctl.return_value = effect if not isinstance(effect, Exception) else None
                summary, advice = setup.language_advice(self.env())
                self.assertIn('en_US (swipe works).', summary)
                self.assertIn('English is assumed', summary)
        self.systemctl.side_effect = None
        self.systemctl.return_value = mock.Mock(returncode=0, stdout='')
        self.assertNotIn('assumed', setup.language_advice(self.env(LANG='en_US'))[0])

    def test_display_language_italian_with_us_region_cannot_swipe(self):
        summary, advice = setup.language_advice(self.env(LANG='en_US.UTF-8', LANGUAGE='it'))
        self.assertIn('it (swipe not available)', summary)
        self.assertIsNotNone(advice)

    def test_other_groups_and_empty_lists_are_ignored(self):
        env = self.env('[Other]\nenabledLocales=it_IT\n[General]\nenabledLocales=\n', LANG='fr_FR.UTF-8')
        self.assertEqual(setup.keyboard_locales(env), ['fr_FR'])

    def test_malformed_or_binary_file_never_crashes(self):
        for rc in ('garbage\n[[[\n=\nenabledLocales', b'\xff\xfe\x00[General]\nenabledLocales=\xff', ''):
            with self.subTest(rc=rc):
                self.assertTrue(setup.language_advice(self.env(rc, LANG='it_IT'))[0].startswith('Keyboard languages:'))

    def run_main(self, action, env):
        controller = mock.Mock(env=env)
        controller.check.return_value = {}
        out = io.StringIO()
        with mock.patch.object(setup.os, 'geteuid', return_value=1000), \
             mock.patch.object(setup.sys, 'argv', ['swipe-keyboard', action, '--yes']), \
             mock.patch.object(setup, 'Controller', return_value=controller), \
             mock.patch.object(setup, 'confirm_activation', return_value=True), \
             contextlib.redirect_stdout(out):
            code = setup.main()
        return code, out.getvalue()

    def test_a_failing_language_check_never_fails_check_or_enable(self):
        for action in ('check', 'enable'):
            with self.subTest(action=action), mock.patch.object(setup, 'language_advice', side_effect=RuntimeError('boom')):
                code, text = self.run_main(action, self.env(LANG='it_IT'))
                self.assertEqual(code, 0)
                self.assertIn('could not be read', text)

    def test_check_prints_advice_and_still_passes(self):
        code, text = self.run_main('check', self.env(LANG='it_IT.UTF-8'))
        self.assertEqual(code, 0)
        self.assertIn('swipe not available', text)
        self.assertIn('Compatibility checks passed', text)

    def test_check_with_a_supported_language_is_one_short_line(self):
        code, text = self.run_main('check', self.env(LANG='en_US.UTF-8'))
        self.assertEqual(code, 0)
        self.assertIn('Keyboard languages: en_US (swipe works).', text)
        self.assertNotIn(GLOBE, text)

    def test_enable_message_is_language_aware_and_generic_when_fine(self):
        _, text = self.run_main('enable', self.env(LANG='it_IT.UTF-8'))
        self.assertIn('OpenSwipe enabled. Keyboard languages: it_IT (swipe not available).', text)
        _, text = self.run_main('enable', self.env(LANG='en_US.UTF-8'))
        self.assertIn('OpenSwipe enabled. Swipe works in English, Spanish, French, German and Polish', text)
        self.assertNotIn('assumed', text)

    def test_enable_keeps_the_english_is_assumed_caveat(self):
        # Review: with no language variables anywhere, English is only a guess; the success line must still say so.
        self.systemctl.return_value = mock.Mock(returncode=1, stdout='')
        _, text = self.run_main('enable', self.env())
        self.assertIn('OpenSwipe enabled. Swipe works in English, Spanish, French, German and Polish', text)
        self.assertIn('No language setting was found in this terminal, so English is assumed.', text)


if __name__ == '__main__':
    unittest.main()
