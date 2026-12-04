# SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
#
# SPDX-License-Identifier: MIT

"""Private bundle launch only; selection/restoration belongs to KDE Settings."""
import fcntl
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

sys.path.insert(0, '/app/share/swipe-keyboard/integration')
from layout import build_overlay


# Light or dark keyboard (card #502, Destin 2026-11-02: "follow light/dark").
# WHY this way: the keyboard takes its colours from KDE's colour scheme, but this app may not read the person's KDE settings
# file (it also lists recent files and folders; the manifest hides it on purpose). So we ask the desktop's standard settings
# service ONE question, "does the person prefer dark?", and give the keyboard a stock Breeze Dark scheme in the app's own
# private config folder. Nothing else is read; custom colour schemes and accent colours are not followed. A change of mode
# shows the next time KDE starts the keyboard (for example the next login).
OUR_COLORS = '# Written by OpenSwipe: the stock Breeze Dark colours, because the desktop prefers dark. Deleted when it does not.\n'
SCHEMES = Path('/usr/share/color-schemes')


def prefers_dark():
    """True when the desktop prefers dark, False when it prefers light, None when it does not say (or cannot be asked)."""
    for method in ('ReadOne', 'Read'):   # WHY both: older portals (before ReadOne existed) only have Read
        try:
            done = subprocess.run(['gdbus', 'call', '--session', '--dest', 'org.freedesktop.portal.Desktop',
                                   '--object-path', '/org/freedesktop/portal/desktop',
                                   '--method', 'org.freedesktop.portal.Settings.' + method,
                                   'org.freedesktop.appearance', 'color-scheme'],
                                  capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            return None
        found = re.search(r'uint32 (\d+)', done.stdout)
        if done.returncode == 0 and found:
            return {1: True, 2: False}.get(int(found.group(1)))   # 0 = no preference
    return None


def follow_dark_mode(config_home, dark):
    """Write (dark) or remove (otherwise) our private colour file. A kdeglobals we did not write is never touched."""
    target = Path(config_home) / 'kdeglobals'
    if target.exists() and not target.read_text(errors='replace').startswith(OUR_COLORS):
        return
    if dark:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        new = target.with_name('kdeglobals.new')
        new.write_text(OUR_COLORS + (SCHEMES / 'BreezeDark.colors').read_text())
        new.replace(target)
    elif target.exists():
        target.unlink()

# English as a second language (issue #27, Destin 2026-11-27: "Flatpak only; native package leaves computer's keyboard
# settings alone").
# WHY: this app keeps its OWN Plasma Keyboard settings file (empty at first), and with it empty Plasma Keyboard uses the
# computer's language and ignores the language list in System Settings. Swiping only exists in English, Spanish, French,
# German and Polish, so on any other computer language the keyboard typed but a swipe produced a single letter, with no
# hint why. So when the file has no language choice yet AND the computer's language cannot swipe, we write "computer language, then
# English": their language stays first, and the globe key appears so they can reach English. A choice already in the file
# is never touched (person or the language settings window put it there). Gaming Mode's background program applies this same
# English-second rule itself, in memory, so it does not depend on this launcher having run first. If the computer's language
# has no keyboard layout in Qt at all, Plasma Keyboard would have shown every layout; with the list it shows English only,
# which is still predictable and swipes, and the language settings window can add more.
# WHY ONLY enabledLocales: the Plasma Keyboard pinned in this app's manifest (6.7.5) reads the key `enabledLocales` and
# nothing else. Plasma Keyboard 6.9 (newer than the pin) adds `enabledKeyboardLayoutIds`, which wins over enabledLocales when
# it is non-empty and whose settings window moves the old list into it. When the manifest moves to such a version this rule
# MUST be revisited (write the new key instead); a test in tests/packaging fails when the pinned version changes, so it
# cannot be forgotten. Until then, if that newer key is already filled in we leave the file alone (our line would be ignored).
SWIPE_LANGUAGES = ('en', 'es', 'fr', 'de', 'pl')
LOCALE_SHAPE = re.compile(r'^[A-Za-z]{2,3}(_[A-Za-z0-9]+)?$')


STOCK_LAYOUTS = Path('/app/share/plasma/keyboard/layouts')


def _plain(name):
    """'it_IT.UTF-8@euro' -> 'it_IT'; 'zh-CN' -> 'zh_CN'; old language codes become today's (no -> nb, iw -> he, in -> id).
    WHY the aliases: Qt's QLocale() normalises them the same way, and the layout folders use the new names."""
    parts = name.strip().split('.')[0].split('@')[0].replace('-', '_').split('_', 1)
    parts[0] = {'no': 'nb', 'iw': 'he', 'in': 'id', 'ji': 'yi'}.get(parts[0].lower(), parts[0])
    return '_'.join(parts)


def system_locale(env):
    """The name Plasma Keyboard gets from Qt.locale().name, following Qt 6.10's rule for Unix (qlocale_unix.cpp).
    WHY LANGUAGE matters: KDE sets LANG from the person's *region* and LANGUAGE from their *display language*, so region
    en_US with display language Italian gives LANG=en_US.UTF-8 and LANGUAGE=it, and Qt then answers Italian. Qt: take LC_ALL,
    else LC_MESSAGES, else LANG; when that is empty or EXACTLY "C" or "POSIX" it stops there (Plasma maps C to en_US);
    otherwise the FIRST entry of LANGUAGE wins when it contradicts that (a different language, or a territory that differs
    from the one given). WHY exactly: "C.UTF-8" is not exactly "C", so with LANGUAGE=it Qt still answers Italian, while
    "C.UTF-8" alone is the C locale = en_US. May return a bare language code such as 'it'.
    (integration/setup.py has the same rule; tests/ check both against one table.)"""
    raw = next((env[k] for k in ('LC_ALL', 'LC_MESSAGES', 'LANG') if env.get(k)), '')
    if raw in ('', 'C', 'POSIX'):
        return 'en_US'
    lang = _plain(raw)
    first = _plain((env.get('LANGUAGE') or '').split(':')[0])
    if first and first not in ('C', 'POSIX'):
        same_language = first.split('_')[0].lower() == lang.split('_')[0].lower()
        if not same_language or ('_' in first and first.lower() != lang.lower()):
            return first
    return 'en_US' if lang in ('C', 'POSIX') else lang


# Hong Kong / Macau Chinese use the Taiwan layout when there is no layout of their own.
LAYOUT_PREFERENCE = {'zh_HK': 'zh_TW', 'zh_MO': 'zh_TW'}


def layout_for(locale, layouts=STOCK_LAYOUTS):
    """The layout folder name Plasma Keyboard can really show for this locale, or None when the language has no layout.
    WHY look in the folder: Plasma Keyboard points Qt Virtual Keyboard at this folder only, and keeps an enabledLocales entry
    only if a folder of exactly that name exists (an unknown entry is ignored; if none is known it shows EVERY layout). So a bare
    'it' or a territory without its own layout (nl_BE) must become a real folder name: the exact name if it exists, else the
    folder of the same language whose territory is the language in capitals (it_IT), else the first of that language, sorted."""
    try:
        names = sorted(d.name for d in Path(layouts).iterdir() if d.is_dir() and '_' in d.name and LOCALE_SHAPE.match(d.name))
    except OSError:
        return None
    # WHY the underscore is required above: a folder named just 'xx' has no territory, and the choice below reads it.
    if locale in names:
        return locale
    if LAYOUT_PREFERENCE.get(locale) in names:
        return LAYOUT_PREFERENCE[locale]
    language = locale.split('_')[0].lower()
    same = [n for n in names if n.split('_')[0].lower() == language]
    return next((n for n in same if n.split('_')[1].lower() == language), same[0] if same else None)


def add_english_second(config_home, env, layouts=STOCK_LAYOUTS):
    """Write enabledLocales=<computer language>,en_US into our private plasmakeyboardrc when it has no choice yet and the
    computer's language cannot swipe. Returns True when it wrote. Other lines in the file are kept as they were."""
    locale = system_locale(env)
    if not LOCALE_SHAPE.match(locale) or locale.split('_')[0].lower() in SWIPE_LANGUAGES:
        return False   # a swipe-capable language (or something we cannot read safely): nothing to add
    # WHY only en_US when the language has no layout at all: Plasma Keyboard would ignore an entry it has no layout for, and
    # would show every layout if that were the only entry. Typing in that language is impossible here either way, so we choose
    # the one outcome where a swipe works at once: English alone. The language settings window can add any of the others.
    first = layout_for(locale, layouts)
    wanted = first + ',en_US' if first else 'en_US'
    target = Path(config_home) / 'plasmakeyboardrc'
    lines = target.read_text(errors='replace').splitlines() if target.exists() else []
    group = None
    general_at = None   # index of the [General] header
    key_at = None       # index of an enabledLocales line inside [General]
    for number, line in enumerate(lines):
        text = line.strip()
        if text.startswith('[') and text.endswith(']'):
            if '[$i]' in text:
                return False   # WHY: KDE marks a group locked ([$i]); writing into it would fight the person's or admin's lock
            group = re.sub(r'(\[\$[a-z]+\])+$', '', text)   # '[General][$e]' is still the General group
            if group == '[General]' and general_at is None:
                general_at = number
        elif group == '[General]':
            found = re.match(r'(enabledLocales|enabledKeyboardLayoutIds)(\[\$[a-z]+\])?\s*=(.*)$', text)
            if found:
                if found.group(2) and 'i' in found.group(2):
                    return False   # WHY: this one setting is locked ([$i]); we must not change it
                if found.group(1) == 'enabledKeyboardLayoutIds' and found.group(3).strip():
                    return False   # WHY: on a newer Plasma Keyboard a filled-in id list wins, so our line would do nothing
                if found.group(1) == 'enabledLocales':
                    if found.group(3).strip():
                        return False   # the person already chose languages: never override
                    key_at = number
    new_line = 'enabledLocales=' + wanted
    if key_at is not None:
        lines[key_at] = new_line
    elif general_at is not None:
        lines.insert(general_at + 1, new_line)
    else:
        lines += (['']  if lines else []) + ['[General]', new_line]
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = target.with_name('plasmakeyboardrc.new')
    new.write_text('\n'.join(lines) + '\n')
    new.replace(target)   # WHY replace: the keyboard never sees a half-written file
    return True


def main():
    if not Path('/.flatpak-info').is_file() or os.environ.get('FLATPAK_ID') != 'org.itsdestin.SwipeKeyboard':
        raise RuntimeError('This entry point requires its Flatpak sandbox.')
    if len(sys.argv) != 1:
        raise RuntimeError('No enable/disable or other native setup actions are supported; use KDE Settings.')
    # WHY: a numeric env var alone is not proof that KWin passed a live socket.
    # Duplicate it for inspection and leave the original descriptor untouched.
    fd = int(os.environ['WAYLAND_SOCKET'])
    with socket.socket(fileno=os.dup(fd)) as inherited:
        if inherited.family != socket.AF_UNIX or inherited.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_STREAM:
            raise RuntimeError('WAYLAND_SOCKET must be an inherited Unix stream socket.')
    data = Path(os.environ['XDG_DATA_HOME'])
    if not data.is_absolute():
        raise RuntimeError('Flatpak app-scoped XDG_DATA_HOME must be absolute.')
    data = data / 'swipe-keyboard'
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (data / '.layout.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        build_overlay('/app/share/plasma/keyboard/layouts', data / 'overlay/plasma/keyboard/layouts')
    config_home = os.environ.get('XDG_CONFIG_HOME')
    if config_home and Path(config_home).is_absolute():
        try:
            follow_dark_mode(config_home, prefers_dark())
        except OSError:
            pass   # WHY: colours are cosmetic; a keyboard must still start
        try:
            add_english_second(config_home, os.environ)
        except Exception:   # noqa: BLE001
            pass   # WHY ANY error: the extra language is a convenience; a surprise in it (odd settings file) must never stop the keyboard starting
    env = dict(os.environ)
    for key in ('QML_IMPORT_PATH', 'QML2_IMPORT_PATH'):
        env[key] = '/app/share/swipe-keyboard/qml:/app/lib/qml:/usr/lib/qml'
    env['QT_PLUGIN_PATH'] = '/app/lib/plugins:/usr/share/runtime/lib/plugins'
    env['XDG_DATA_DIRS'] = str(data / 'overlay') + ':/app/share:/usr/share:/usr/share/runtime/share'
    env['SWIPEKB_MODEL_DATA'] = '/app/share/swipe-keyboard'
    env['SWIPEKB_DATA'] = str(data)
    env['QT_QPA_PLATFORM'] = 'wayland'
    # WHY Qt's own software drawing (card #502, Debian 13 VM): this app has no graphics-card access (no device permission,
    # on purpose), so it always draws on the processor. By default it did so through Mesa's imitation graphics card
    # (llvmpipe), and where KDE itself runs without a graphics card (Debian 13's KWin 6.3 in a VM; also a computer with a
    # missing or broken driver) those pictures arrived blank: an empty keyboard, so no typing at all. Qt's plain software
    # drawing showed the same keys and swipe trail everywhere we looked. setdefault: a person can still choose otherwise.
    env.setdefault('QT_QUICK_BACKEND', 'software')
    # WHY: recognition needs every touch sample, not just the last position in a
    # rendered frame. Set before Qt starts; scoped to this keyboard process only.
    env['QML_NO_TOUCH_COMPRESSION'] = '1'
    # WHY: Qt marks a window hidden after one frame slower than 100 ms, and Plasma Keyboard
    # then drops completions and corrections. A slow frame must not lose an edit.
    env.setdefault('QT_WAYLAND_FRAME_CALLBACK_TIMEOUT', '5000')
    # WHY: the session's QT_WAYLAND_RECONNECT=1 made a deselected keyboard reconnect as an
    # ordinary app and stay running invisibly (~440 MB on SteamOS). KWin relaunches it itself.
    env.pop('QT_WAYLAND_RECONNECT', None)
    # WHY: no global environment edits and no WAYLAND_SOCKET unset/close; the
    # backend must consume KWin's privileged FD rather than connect to host input.
    os.execve('/app/bin/plasma-keyboard', ['plasma-keyboard'], env)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print('OpenSwipe: ' + str(error), file=sys.stderr)
        sys.exit(1)
