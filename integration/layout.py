# SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
#
# SPDX-License-Identifier: MIT

"""Private language hooks over each stock physical layout, without activating a profile."""
from pathlib import Path
import re
import shutil
import tempfile

# The settings window writes these; 100/False keep the stock keyboard exactly as it was.
DEFAULT_OPTIONS = {'width': 100, 'height': 100, 'extraKeys': False}

# Width is applied as side margins on every top-level row, so the keys get narrower while the
# panel keeps its normal background. Height is applied to the keyboard style (see SIZE_HOOK).
SIZE_PROPERTIES = '''
    // OpenSwipe size settings: percentages of the stock keyboard area (100 keeps the stock size).
    readonly property real swipekbWidthRatio: {width}
    readonly property real swipekbHeightRatio: {height}
    readonly property int swipekbSideMargin: Math.round((1 - swipekbWidthRatio) * width / 2)'''

ROW_MARGIN = '''
        Layout.leftMargin: swipeLayout.swipekbSideMargin
        Layout.rightMargin: swipeLayout.swipekbSideMargin'''

# WHY the style and not the layout: Qt derives the panel height from the style's design
# height, so a row can only get shorter (leaving an empty band), never the panel itself.
# keyboardDesignMaximumHeight is the documented cap; recomputing the natural height from the
# style keeps repeated runs from compounding a previous cap when the language changes.
SIZE_HOOK = '''        // OpenSwipe size setting: cap the panel height; Qt narrows the keys in proportion.
        if (keyboard && keyboard.style && typeof keyboard.style.keyboardDesignMaximumHeight !== 'undefined') {
            const naturalHeight = keyboard.style.keyboardDesignHeight * keyboard.width / keyboard.style.keyboardDesignWidth
            keyboard.style.keyboardDesignMaximumHeight = swipekbHeightRatio < 1 ? Math.round(naturalHeight * swipekbHeightRatio) : 0
        }
'''

# Extra row for the five swipe languages: arrows plus real Ctrl shortcuts. CtrlKey sends the
# combination through Qt's input engine, so the focused app sees an ordinary Ctrl+C and so on.
EXTRA_KEYS_ROW = '''
    KeyboardRow {
        keyWeight: 90
        Key { key: Qt.Key_Escape; displayText: "Esc"; functionKey: true }
        Key { key: Qt.Key_Tab; displayText: "Tab"; functionKey: true }
        Key { key: Qt.Key_Left; displayText: "\u2190"; functionKey: true; repeat: true }
        Key { key: Qt.Key_Up; displayText: "\u2191"; functionKey: true; repeat: true }
        Key { key: Qt.Key_Down; displayText: "\u2193"; functionKey: true; repeat: true }
        Key { key: Qt.Key_Right; displayText: "\u2192"; functionKey: true; repeat: true }
        SwipekbCtrlKey { comboKey: Qt.Key_A; comboText: "a"; displayText: "A" }
        SwipekbCtrlKey { comboKey: Qt.Key_C; comboText: "c"; displayText: "\u29c9" }
        SwipekbCtrlKey { comboKey: Qt.Key_X; comboText: "x"; displayText: "\u2702" }
        SwipekbCtrlKey { comboKey: Qt.Key_V; comboText: "v"; displayText: "\U0001f4cb" }
        SwipekbCtrlKey { comboKey: Qt.Key_Z; comboText: "z"; displayText: "\u21b6" }
    }
    // OpenSwipe extra key: a real Ctrl shortcut (copy, paste, cut, undo, select all).
    component SwipekbCtrlKey: BaseKey {
        property int comboKey
        property string comboText
        key: comboKey
        text: comboText
        functionKey: true
        noKeyEvent: true
        keyPanelDelegate: keyboard.style ? keyboard.style.keyPanel : undefined
        onClicked: InputContext.inputEngine.virtualKeyClick(comboKey, comboText, Qt.ControlModifier)
    }
'''

HOOK = '''
    // WHY hook, not layout replacement: Qt retains this locale and its physical keys. The plugin
    // verifies the selected profile and its assets; unavailable swiping keeps tapping.
    sharedLayouts: ['symbols']
    function createInputMethod() {
        try {
            return Qt.createQmlObject('import QtQuick; import SwipeKeyboard; SwipeInputMethod {}', parent, "swipe-keyboard")
        } catch (e) {
            console.warn("OpenSwipe unavailable; using normal tapping:", e)
            return null
        }
    }
    property Item swipeCapture: null
    Component.onCompleted: {
        var c = Qt.createComponent("SwipeKeyboard", "SwipeCapture")
        if (c.status === Component.Ready)
            swipeCapture = c.createObject(keyboard.keyboardInputArea,
                { layoutItem: swipeLayout, touchArea: keyboard.keyboardInputArea })
    }
    Component.onDestruction: if (swipeCapture) swipeCapture.destroy()
'''


# Issue #27, found on a real Fedora VM (2026-11-27): the note had no way to appear in Italian, because only the five swipe
# languages got a hook. This one is for every OTHER Latin layout. WHY it must stay this small: it does NOT replace
# createInputMethod, so those users keep Qt's own input method (and its Hunspell suggestions) exactly as today; it only
# starts a gesture watcher that, after an unmistakable swipe, drops the stray letter and shows the note. SwipeCapture is told
# `noteOnly`, which switches off everything else it does (swipe typing, Space slide, guess-bar changes).
NOTE_HOOK = '''
    // WHY a note-only hook: this language cannot swipe. Typing is untouched; a clear swipe earns a short explanation.
    property Item swipeCapture: null
    Component.onCompleted: {
        // WHY every step guarded: a problem here must never break typing in this language, so it just does nothing.
        try {
            var c = Qt.createComponent("SwipeKeyboard", "SwipeCapture")
            var words = Qt.createQmlObject('import QtQuick; import SwipeKeyboard; LanguageNoteText {}', swipeLayout, "swipe-note-text")
            if (c.status === Component.Ready && words)
                swipeCapture = c.createObject(keyboard.keyboardInputArea,
                    { layoutItem: swipeLayout, touchArea: keyboard.keyboardInputArea, noteOnly: true, noteSource: words })
        } catch (e) {
            console.warn("OpenSwipe language note unavailable:", e)
        }
    }
    Component.onDestruction: if (swipeCapture) swipeCapture.destroy()
'''


def _add_row_margins(body):
    """Insert side margins into every top-level KeyboardRow; nested rows keep their geometry."""
    # WHY the same token strip as patch_layout: a KeyboardRow mentioned in a comment or string is not a row.
    tokens = r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    code = re.sub(tokens, lambda m: re.sub(r'[^\n]', ' ', m[0]), body, flags=re.S)
    depth, positions = 1, []
    for index in range(len(code)):
        char = code[index]
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                break
        elif depth == 1:
            row = re.match(r'KeyboardRow\s*\{', code[index:])
            if row and (index == 0 or not (code[index - 1].isalnum() or code[index - 1] == '_')):
                positions.append(index + row.end())
    for position in reversed(positions):
        body = body[:position] + ROW_MARGIN + body[position:]
    return body


def patch_layout(source, note_only=False, options=None):
    """Preserve upstream bytes/keys; accept only an uncustomised Latin KeyboardLayout root."""
    opts = {**DEFAULT_OPTIONS, **(options or {})}
    sized = opts['width'] != 100 or opts['height'] != 100
    # WHY strip only for inspection, preserving offsets: braces/keywords in quoted keys and comments
    # are not QML structure. Never rewrite the physical source while validating the hook location.
    tokens = r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    code = re.sub(tokens, lambda m: re.sub(r'[^\n]', ' ', m[0]), source, flags=re.S)
    match = re.search(r'\bKeyboardLayout\s*\{', code)
    prefix = re.sub(r'(?m)^\s*import\s+[\w.]+(?:\s+\d+\.\d+)?(?:\s+as\s+\w+)?\s*;?\s*$', '',
                    code[:match.start()] if match else code)
    if not match or prefix.strip() or any(c in code for c in ('"', "'", '`')):
        raise ValueError('Unrecognised Plasma Keyboard Latin layout; stock keyboard is unchanged.')
    depth, end, root = 1, None, []
    for index in range(match.end(), len(code)):
        char = code[index]
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
        elif depth == 1:
            root.append(char)
        if depth == 0:
            end = index
            break
    properties = ''.join(root)
    if (end is None or code[end + 1:].strip() or not re.search(r'\bSpaceKey\s*\{', code) or
            not re.search(r'\binputMode\s*:\s*InputEngine\.InputMode\.Latin\b', properties)):
        raise ValueError('Unrecognised Plasma Keyboard Latin layout; stock keyboard is unchanged.')
    if (re.search(r'\b(?:id|inputMethod)\s*:', properties) or re.search(r'\bid\s*:\s*swipeLayout\b', code) or
            any(token in code for token in ('createInputMethod', 'sharedLayouts', 'Component.onCompleted', 'Component.onDestruction'))):
        raise ValueError('Latin layout already has custom integration; refusing to replace it.')
    if note_only:
        return source[:match.end()] + '\n    id: swipeLayout' + source[match.end():end] + NOTE_HOOK + source[end:]
    body = source[match.end():end]
    root = '\n    id: swipeLayout'
    if sized:
        body = _add_row_margins(body)
        root += SIZE_PROPERTIES.format(width=opts['width'] / 100, height=opts['height'] / 100)
    hook = HOOK
    if sized:
        hook = HOOK.replace('        var c = Qt.createComponent', SIZE_HOOK + '        var c = Qt.createComponent')
    result = source[:match.end()] + root + body + (EXTRA_KEYS_ROW if opts['extraKeys'] else '') + hook + source[end:]
    if opts['extraKeys'] and 'QtQuick.VirtualKeyboard.Components' not in result:
        # WHY: layouts usually import the components, but the shared fallback does not always.
        result = result.replace('import QtQuick.VirtualKeyboard\n',
                                'import QtQuick.VirtualKeyboard\nimport QtQuick.VirtualKeyboard.Components\n', 1)
    return result


def has_latin_letter_keys(source):
    """True when the layout's keys include (nearly) the whole a-z alphabet as plain letter keys.

    WHY (issue #27 review): Hindi's stock layout declares the Latin input mode but its keys are Devanagari, so a swipe note
    there would be nonsense. Counting actual key labels is robust against any layout's name or declared mode. 20 of 26
    (not all 26) so layouts that omit a rarely used letter still count."""
    letters = set(re.findall(r'\btext\s*:\s*"([A-Za-z])"', source))
    return len({letter.lower() for letter in letters}) >= 20


def patch_english(source, options=None):
    """Compatibility entry point; eligibility no longer implies an English locale."""
    return patch_layout(source, options=options)


def prepare_overrides(stock, options=None):
    """Read-only preflight shared by setup and staging; no fabricated absent locale directories."""
    stock = Path(stock)
    if not (stock / 'en_US').is_dir():
        raise ValueError('Stock Plasma Keyboard English layouts are missing.')
    targets = re.compile(r'(?:en_(?:US|GB)|(?:es|fr|de|pl)(?:_[A-Za-z]{4})?(?:_(?:[A-Z]{2}|[0-9]{3}))?)')
    note_only_names = re.compile(r'[a-z]{2,3}(?:_[A-Za-z]{4})?(?:_(?:[A-Z]{2}|[0-9]{3}))?')
    overrides = {}
    for folder in sorted(stock.iterdir()):
        if not folder.is_dir() or not targets.fullmatch(folder.name):
            continue
        main = folder / 'main.qml'
        if not main.is_file():
            marker = folder / 'main.fallback'
            # WHY empty only: this is Qt's default-fallback presence marker, NOT another locale's name.
            # Resolve it exactly as stock does; never substitute en_US or a same-language sibling.
            if not marker.is_file() or marker.read_text().strip():
                raise ValueError(f'Unsupported {folder.name} fallback; refusing to guess which layout to change.')
            main = stock / 'fallback/main.qml'
        try:
            overrides[folder.name] = patch_layout(main.read_text(), options=options)
        except (OSError, ValueError) as error:
            raise ValueError(f'{folder.name}: {error}') from error
    # The note-only set (issue #27): every other Latin layout. WHY errors are skipped here and nowhere above: a layout we do
    # not recognise just keeps working as stock, and this optional note must never be able to block swiping in the five
    # supported languages (a failure above still aborts, as before).
    for folder in sorted(stock.iterdir()):
        if not folder.is_dir() or folder.name in overrides or not note_only_names.fullmatch(folder.name):
            continue
        # WHY not English/Spanish/French/German/Polish variants: those are swipe languages (or variants of them that
        # stock-handle differently); telling their users "swipe works in English..." would be wrong.
        if folder.name.split('_')[0] in ('en', 'es', 'fr', 'de', 'pl'):
            continue
        try:
            main = folder / 'main.qml'
            if not main.is_file():
                marker = folder / 'main.fallback'
                if not marker.is_file() or marker.read_text().strip():
                    continue
                main = stock / 'fallback/main.qml'
            text = main.read_text()
            if not has_latin_letter_keys(text):
                continue    # e.g. hi_IN: declares Latin but has no Latin keys, so a hook would only add a useless note
            overrides[folder.name] = patch_layout(text, note_only=True)
        except (OSError, ValueError, UnicodeDecodeError):
            continue
    return overrides


def build_overlay(stock, destination, options=None):
    """Stage completely before replacing our private copy; never modify upstream/user layouts."""
    stock, destination = Path(stock), Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.layouts-', dir=destination.parent) as temp:
        staged = Path(temp) / 'layouts'
        shutil.copytree(stock, staged)
        # WHY validate the staged copy: no target is published if any locale has unsupported/custom drift,
        # and a concurrent stock update cannot mismatch the source we validate and the bytes we publish.
        for locale, patched in prepare_overrides(staged, options).items():
            (staged / locale / 'main.fallback').unlink(missing_ok=True)
            (staged / locale / 'main.qml').write_text(patched)
        # WHY rename with rollback: a failed rebuild must not destroy the last usable layout tree.
        previous = destination.with_name(destination.name + '.previous')
        if previous.exists():
            raise ValueError('An interrupted layout replacement needs inspection: ' + str(previous))
        if destination.exists():
            destination.rename(previous)
        try:
            staged.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise
        if previous.exists():
            shutil.rmtree(previous)
