# SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
#
# SPDX-License-Identifier: MIT

"""User settings for the OpenSwipe layout, shared with the settings window.

One JSON file, read at every keyboard start (the layout overlay is rebuilt then), so a
change applies the next time the keyboard opens. Nothing here is language-specific.
"""
from pathlib import Path
import json
import os

# Width/height are percentages of the space the stock keyboard would use. 100 keeps the
# stock look; the range stops short of unusable sizes.
DEFAULTS = {'width': 100, 'height': 100, 'extraKeys': False}
LIMITS = {'width': (30, 100), 'height': (40, 100)}


def settings_path(env=None):
    env = os.environ if env is None else env
    base = env.get('XDG_CONFIG_HOME') or str(Path.home() / '.config')
    return Path(base) / 'swipe-keyboard' / 'settings.json'


def _validated(values):
    result = dict(DEFAULTS)
    for key, (low, high) in LIMITS.items():
        try:
            number = int(values.get(key, result[key]))
        except (TypeError, ValueError):
            continue
        result[key] = min(high, max(low, number))
    extra = values.get('extraKeys', result['extraKeys'])
    if isinstance(extra, bool):
        result['extraKeys'] = extra
    return result


def load(path=None):
    path = settings_path() if path is None else Path(path)
    try:
        values = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(DEFAULTS)
    return _validated(values if isinstance(values, dict) else {})


def save(values, path=None):
    path = settings_path() if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = _validated({**load(path), **values})
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(merged, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)
    return merged


def apply_cli(arguments):
    """`width N`, `height N`, `extra-keys on|off`, `reset`; returns printed lines or raises ValueError."""
    current = load()
    if not arguments:
        return [f'{key}: {value}' for key, value in current.items()]
    if arguments == ['reset']:
        current = save(dict(DEFAULTS))
        return [f'{key}: {value}' for key, value in current.items()]
    if len(arguments) != 2:
        raise ValueError('use: swipe-keyboard settings width|height N | extra-keys on|off | reset')
    key, raw = arguments
    if key in LIMITS:
        try:
            number = int(raw)
        except ValueError:
            raise ValueError(f'{key} must be a whole number') from None
        low, high = LIMITS[key]
        if not low <= number <= high:
            raise ValueError(f'{key} must be between {low} and {high}')
        current = save({key: number})
    elif key == 'extra-keys':
        if raw not in ('on', 'off'):
            raise ValueError('extra-keys takes on or off')
        current = save({'extraKeys': raw == 'on'})
    else:
        raise ValueError('use: swipe-keyboard settings width|height N | extra-keys on|off | reset')
    return [f'{name}: {value}' for name, value in current.items()]
