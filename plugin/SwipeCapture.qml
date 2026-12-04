// SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
//
// SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL

import QtQuick
import QtQuick.VirtualKeyboard
import QtQuick.VirtualKeyboard.Settings
import QtQuick.VirtualKeyboard.Styles

// SwipeCapture — swipe-keyboard's finger listener and trail.
// WHY a separate layer: Qt's keyboard records paths only in handwriting boxes, never across keys.
// It only LISTENS to the keyboard's own touch area, so taps work exactly as before. Once a finger that
// started on a letter drags past `threshold`, it cancels that key press, draws the trail, and on lift
// hands the path to SwipeInputMethod. It must never sit inside the layout: Qt finds the key under a
// finger with childAt() on the layout, and an overlay there would swallow every tap.
//
// WHY the listener and the drawing are two items: the layout hook creates this item inside Qt's touch
// area, and in Keyboard.qml that touch area is a child of the layout Loader. The Loader adds the loaded
// layout (the keys) as a later child, so the keys paint ON TOP of the touch area and everything inside it,
// whatever z we use in here (z only orders siblings). That is why the trail used to draw behind the keys.
// So this item stays where it is and only listens; the trail (`trail` below) is moved up to the Keyboard
// root item, beside the whole key area, with a z above every other child there.
Item {
    id: root

    required property Item layoutItem   // the KeyboardLayout (to find the letter keys)
    required property Item touchArea    // Qt VK's keyboard.keyboardInputArea

    anchors.fill: parent
    enabled: false                      // never takes input itself

    // The trail follows the system accent colour (the owner's request), live: changing the accent in System
    // Settings recolours the next swipe without restarting the keyboard. Same colour group (Window) as the
    // keyboard's own style, so it matches the accent Plasma Keyboard uses for its highlights.
    // WHY through `themeProbe` (not `import org.kde.kirigami` at the top): a top-level import that fails would
    // make this whole file fail to load, i.e. no swipe typing at all. Plasma Keyboard itself imports Kirigami,
    // so it is always there in practice; if it ever is not, the trail falls back to Breeze blue.
    property color trailColor: themeProbe ? themeProbe.accent : "#3daee9"
    property QtObject themeProbe: null
    function makeThemeProbe(importLine) {
        try {
            // WHY no `visible: false`: Kirigami only resolves theme colours for visible items, so a hidden probe
            // reported #000000 and the trail drew black (seen live 2026-10-14). A zero-size item draws nothing
            // and takes no input, so leaving it visible is harmless.
            return Qt.createQmlObject(importLine + "\nItem { width: 0; height: 0; Kirigami.Theme.inherit: false; "
                                      + "Kirigami.Theme.colorSet: Kirigami.Theme.Window; "
                                      + "readonly property color accent: Kirigami.Theme.highlightColor }", root, "swipe-theme")
        } catch (e) {
            return null
        }
    }
    // Drag distance (fraction of a key width) before a touch counts as a swipe. Tuned in M1.
    property real thresholdKeys: 0.5

    // --- Spacebar slide: dragging sideways on Space moves the text cursor (design item 5) ---
    // WHY here: this layer already listens to the keyboard's touch area for every key, so the slide works on every
    // stock layout without editing any of them. Sizes are fractions of a letter key's width so the feel is the
    // same on a Deck, a tablet or a small window.
    // Sideways travel before a press on Space counts as a deliberate slide. WHY: a sloppy tap wobbles a few
    // pixels and must still type a space.
    property real spaceSlideStartKeys: 0.5
    // Sideways travel for each further character, at a slow, careful pace. WHY 0.1: at 0.3 even the slowest
    // slide felt sluggish (owner, 2026-10-23); a tenth of a key still lets a careful slide land on one letter.
    property real spaceSlideStepKeys: 0.1
    // WHY speed-up: with one fixed step, crossing a long line needed a slide across the whole screen (owner,
    // 2026-10-23). Like a touchpad and the phone keyboards, a slow slide still moves exactly one character per
    // step, and a faster one moves further for the same distance, up to spaceSlideMaxGain times as far.
    // Speeds are letter-key widths per second.
    property real spaceSlideSlowSpeed: 4
    property real spaceSlideFastSpeed: 16
    // WHY 3, not 5: with the smaller step above, 3x already crosses a long line in one flick; 5x overshot.
    property real spaceSlideMaxGain: 3
    // Test hook: when 0 or more, the clock (ms) the slide reads instead of the real one. WHY: tests send their
    // moves in microseconds, which would otherwise always look like a flick.
    property real slideClockMs: -1
    property int spaceId: -1            // the finger/mouse that pressed Space, -1 when none
    property bool spaceSliding: false   // past the threshold: Space will no longer type
    property real spaceStartX: 0
    property real spaceUnit: 0          // letter key width measured when Space was pressed
    property real spaceCarry: 0         // travel (after speed-up) not yet used for a character, in px
    property real spaceLastX: 0         // where the finger was at the previous move
    property real spaceSpeed: 0         // recent finger speed, letter keys per second
    property var spaceSamples: []       // recent {t, x} of the finger, for that speed

    property var points: []
    // The same points mapped into the trail's own coordinates (see `trail`), filled as the finger moves.
    // WHY a second list: `points` must stay in the touch area's coordinates for the engine, and mapping
    // each point once on arrival is cheaper than remapping the whole path on every repaint.
    property var trailPoints: []
    property int trackedId: -1
    property real startTime: 0
    property Item startKey: null
    property bool swiping: false
    // WHY: once the hold-for-accents popup has opened for this touch, sliding must pick an accent, never swipe.
    property bool popupSeen: false
    property var originMethod: null
    property int originGeneration: -1
    property var originKeys: []
    // WHY physical identity comes from measured key order, never from the locale name.
    readonly property string measuredLayoutId: identifyLayout(letterKeys())
    onMeasuredLayoutIdChanged: syncProfile()
    function syncProfile() {
        var im = InputContext.inputEngine.inputMethod
        if (im && typeof im.setPhysicalLayout === "function")
            im.setPhysicalLayout(root.identifyLayout(root.letterKeys()))
    }
    function identifyLayout(keys) {
        if (keys.length < 26) return "unknown"
        var sorted = keys.slice().sort(function(a, b) { return a.y === b.y ? a.x - b.x : a.y - b.y })
        var letters = sorted.map(function(k) { return k.letter }).filter(function(c) { return /^[a-z]$/.test(c) }).join("")
        if (letters === "qwertyuiopasdfghjklzxcvbnm") return "qwerty"
        if (letters === "qwertzuiopasdfghjklyxcvbnm") return "qwertz"
        if (letters === "azertyuiopqsdfghjklmwxcvbn") return "azerty"
        return "unknown"
    }
    // WHY bounded: an abandoned/held touch must not accumulate an unbounded path or block the UI.
    readonly property int maxPoints: 2048
    readonly property int maxDuration: 10000

    function cancelGesture() {
        // WHY only forgetting (no virtualKeyCancel): the "can't swipe in this language" watcher (below) never owns
        // a key press until it has already dropped it, so there is nothing of Qt's to undo here.
        // WHY guarded: this runs on every layout/size/rotation change, so it must cost nothing when no watch or note exists.
        if (root.hintId !== -1)
            root.hintStop()
        if (root.noteItem && root.noteItem.visible)
            root.hideLanguageNote()
        if (root.trackedId === -1 && root.spaceId === -1)
            return
        // WHY clear first: cancellation may synchronously deliver another reset/cancel signal.
        // WHY the Space slide ends here too: focus, field type, keyboard or geometry changed mid-slide, so the
        // rest of the drag must not move the cursor in whatever is there now.
        root.stopSpaceSlide()
        root.stop()
        InputContext.inputEngine.virtualKeyCancel()
        if (typeof root.touchArea.reset === "function")
            root.touchArea.reset()
    }

    function validGesture() {
        return root.originMethod !== null
            && root.originMethod === InputContext.inputEngine.inputMethod
            && root.originMethod.validateSwipe(root.originGeneration)
            && !(InputContext.inputMethodHints & (Qt.ImhSensitiveData | Qt.ImhHiddenText))
            && Date.now() - root.startTime <= root.maxDuration
            && root.points.length < root.maxPoints
            && JSON.stringify(root.originKeys) === JSON.stringify(root.letterKeys())
    }

    // WHY: a stationary finger emits no movement/hint signal when the proxy changes purpose.
    // Bound work to the held contact, reuse the same public live gate, and erase the trail on refusal.
    Timer {
        interval: 50
        repeat: true
        running: root.trackedId !== -1
        onTriggered: {
            if (!root.validGesture())
                root.cancelGesture()
        }
    }
    Timer {
        interval: root.maxDuration
        running: root.trackedId !== -1
        onTriggered: root.cancelGesture()
    }
    Connections {
        target: root.originMethod
        function onGestureInvalidated() { root.cancelGesture() }
    }
    Connections {
        target: InputContext
        function onInputItemChanged() { root.cancelGesture() }
        function onInputMethodHintsChanged() { root.cancelGesture() }
    }
    Connections {
        target: InputContext.inputEngine
        function onInputMethodChanged() { root.cancelGesture(); root.syncProfile() }
        function onInputMethodReset() { root.cancelGesture() }
    }
    // WHY immediate cancellation: the existing points are in the old key coordinate system.
    Connections {
        target: root.layoutItem
        function onWidthChanged() { root.cancelGesture() }
        function onHeightChanged() { root.cancelGesture() }
        function onXChanged() { root.cancelGesture() }
        function onYChanged() { root.cancelGesture() }
        function onScaleChanged() { root.cancelGesture() }
        function onRotationChanged() { root.cancelGesture() }
    }
    Connections {
        target: root.touchArea
        function onWidthChanged() { root.cancelGesture() }
        function onHeightChanged() { root.cancelGesture() }
        function onXChanged() { root.cancelGesture() }
        function onYChanged() { root.cancelGesture() }
    }

    // WHY: keep the guess bar always shown so the keyboard stays one height instead of growing on each swipe
    // and making the app above jump. Set once and never undone: this layer is destroyed on "?123", but the
    // swipe input method (and its guess bar) stays active on the symbols page, so undoing it there would
    // bring the jump back on every ?123/ABC toggle. Safe to leave on: Qt only applies it while the active
    // input method has a guess bar (Keyboard.qml alwaysVisibleCondition requires
    // wordCandidateListVisibleHint), so pages and keyboards without one (numbers, digits, dialpad, stock
    // keyboard) keep their normal height. It lives in memory only, and --uninstall restarts the keyboard.
    Component.onCompleted: {
        if (root.noteOnly)
            return
        root.themeProbe = root.makeThemeProbe("import QtQuick; import org.kde.kirigami as Kirigami")
        VirtualKeyboardSettings.wordCandidateList.alwaysVisible = true
        root.candidateView = root.findCandidateView()
        root.syncProfile()
        Qt.callLater(root.installPredictionCaptures)
        root.installSymbolReturn()
    }

    // WHY (owner decision, 0.3.1): after one punctuation/symbol on the "&123" page, return to letters
    // like phone keyboards. Digits and Space keep the page so numbers can be typed; number-preferring
    // fields keep Qt's own behavior. Parented to the Keyboard because this layer is destroyed on the
    // symbols page; created once and found again by objectName on later layer loads.
    function installSymbolReturn() {
        var kb = root.keyboardItem()
        if (!kb || kb.symbolMode === undefined)
            return
        for (var i = 0; i < kb.children.length; ++i)
            if (kb.children[i].objectName === "swipeSymbolReturn")
                return
        try {
            Qt.createQmlObject('import QtQuick; import QtQuick.VirtualKeyboard; Item { id: symbolReturn; objectName: "swipeSymbolReturn"\n'
                + ' Connections { target: InputContext.inputEngine\n'
                + '  function onVirtualKeyClicked(key, text, modifiers, isAutoRepeat) {\n'
                + '   var kb = symbolReturn.parent\n'
                + '   if (!kb || !kb.symbolMode || isAutoRepeat || text.length !== 1 || /[0-9\\s]/.test(text)) return\n'
                + '   if (InputContext.inputMethodHints & Qt.ImhPreferNumbers) return\n'
                + '   Qt.callLater(function() { if (kb) kb.symbolMode = false })\n'
                + '  }\n } }', kb, "swipe-symbol-return")
        } catch (e) {
            console.warn("OpenSwipe: symbol page will not return to letters automatically:", e)
        }
    }
    // WHY: give the guess bar back its stock left alignment when this layer goes away (the "?123" page, or
    // swipe-keyboard uninstalled while running). The Binding below stops with us, but the last value it wrote
    // would otherwise stay. A new swipe layer re-centers at once.
    Component.onDestruction: {
        // WHY the delegate owns the dynamic PointHandler: its deletion can leave a truthy
        // stale JS wrapper in this list. Destroy only still-live dynamically created handlers.
        for (var i = 0; i < root.predictionCaptures.length; ++i) {
            var handler = root.predictionCaptures[i].handler
            if (handler && typeof handler.destroy === "function")
                handler.destroy()
        }
        if (root.candidateView)
            root.candidateView.leftMargin = 0
    }

    // Qt's guess bar (Keyboard.qml's ListView "wordCandidateView"), found once, or null.
    property ListView candidateView: null

    // Finds the guess bar under the Keyboard root by its objectName. WHY search (not a fixed path): it is a
    // direct child in Qt 6.12, but a search a few levels deep survives Qt moving it into a wrapper item.
    function findCandidateView() {
        function walk(item, depth) {
            if (!item || depth > 3)
                return null
            for (var i = 0; i < item.children.length; ++i) {
                var c = item.children[i]
                if (c.objectName === "wordCandidateView" && c.contentWidth !== undefined)
                    return c
                var found = walk(c, depth + 1)
                if (found)
                    return found
            }
            return null
        }
        return walk(root.keyboardItem(), 0)
    }

    // Centers the guesses in the guess bar (the owner's request; Qt puts them at the left edge).
    // HOW: the bar is a horizontal ListView, and its leftMargin is empty space before the first guess. Making
    // it half of the unused width centers the guesses. WHY leftMargin and not moving or resizing the bar: the
    // bar's background is drawn by the ListView itself and must keep spanning the whole keyboard; leftMargin
    // only shifts the guesses, and the ListView re-positions itself whenever the margin changes (Flickable
    // "fixup"), so nothing fights it. It re-centers by itself because it depends on contentWidth, which Qt
    // updates every time the guesses change. With more guesses than fit, the margin is 0, which is exactly
    // the stock behaviour, so scrolling a long list is unaffected.
    // Without the swipe layer (stock keyboard, symbols page) none of this exists, so nothing changes.
    Binding {
        target: root.candidateView
        property: "leftMargin"
        when: root.candidateView !== null
        value: root.candidateView ? Math.max(0, Math.floor((root.candidateView.width - root.candidateView.contentWidth) / 2)) : 0
        restoreMode: Binding.RestoreValue
    }

    // WHY module-local delegate: Breeze puts a separator before EVERY item,
    // including the outer edge. Keep stock SelectionListItem input/selection, but
    // render only internal dividers and equal slots so rank one is truly centered.
    SystemPalette { id: candidatePalette; colorGroup: SystemPalette.Active }
    // WHY Plasma's keyboard theme may differ from the desktop palette: desktop
    // text can equal the stock strip background, hiding otherwise selectable words.
    readonly property var candidateTheme: {
        var keyboard = root.keyboardItem()
        return keyboard && keyboard.style && keyboard.style.theme ? keyboard.style.theme : null
    }
    Component {
        id: candidateDelegate
        SelectionListItem {
            id: candidateItem
            required property int index
            required property string display
            objectName: "swipeCandidate" + index
            width: root.candidateView ? root.candidateView.width / Math.max(3, root.candidateView.count) : 0
            Text {
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 24)
                text: candidateItem.display
                color: root.candidateTheme && root.candidateTheme.selectionListTextColor !== undefined
                    ? root.candidateTheme.selectionListTextColor : candidatePalette.text
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                font.family: Qt.application.font.family
                font.pixelSize: Math.max(12, parent.height * 0.52)
            }
            Rectangle {
                objectName: "swipeCandidateDivider"
                visible: candidateItem.index > 0
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(1, parent.height * 0.025)
                height: parent.height * 0.42
                color: root.candidateTheme && root.candidateTheme.selectionListSeparatorColor !== undefined
                    ? root.candidateTheme.selectionListSeparatorColor : candidatePalette.mid
            }
        }
    }
    Binding {
        target: root.candidateView
        property: "delegate"
        when: root.candidateView !== null && root.candidateView.model !== null
            && typeof root.candidateView.model.selectItem === "function"
        value: candidateDelegate
        restoreMode: Binding.RestoreBindingOrValue
    }

    // WHY passive press capture: Qt's stock candidate callback carries only an
    // index. Freeze prediction authority before the stock delegate handles release;
    // a refresh during a held touch must reject that old tap.
    property var predictionTapCapture: null
    property var predictionCaptures: []
    function installPredictionCaptures() {
        if (!root.candidateView)
            return
        root.predictionCaptures = root.predictionCaptures.filter(function(c) { return c.handler && c.target })
        function walk(item) {
            if (item.acceptedButtons !== undefined && item.pressAndHoldInterval !== undefined) {
                if (!root.predictionCaptures.some(function(c) { return c.target === item })) {
                    var handler = predictionTapComponent.createObject(item)
                    root.predictionCaptures.push({target: item, handler: handler})
                    root.predictionTapCapture = handler
                }
            }
            for (var i = 0; i < item.children.length; ++i)
                walk(item.children[i])
        }
        walk(root.candidateView.contentItem)
    }
    Connections {
        target: root.candidateView
        function onCountChanged() { Qt.callLater(root.installPredictionCaptures) }
    }
    Connections {
        target: root.candidateView ? root.candidateView.contentItem : null
        function onChildrenChanged() { Qt.callLater(root.installPredictionCaptures) }
    }
    Component {
        id: predictionTapComponent
        PointHandler {
            property var pressMethod: null
            property var pressId: 0
            function clearPress(deferred) {
                var method = pressMethod
                var id = pressId
                pressMethod = null
                pressId = 0
                if (!method || typeof method.endPredictionSelection !== "function")
                    return
                // WHY release cleanup is deferred: stock MouseArea.onClicked runs
                // during this release event. Canceled gestures revoke immediately.
                if (deferred)
                    Qt.callLater(function() { if (method) method.endPredictionSelection(id) })
                else
                    method.endPredictionSelection(id)
            }
            onCanceled: clearPress(false)
            onActiveChanged: {
                if (active) {
                    pressMethod = InputContext.inputEngine.inputMethod
                    if (pressMethod && typeof pressMethod.beginPredictionSelection === "function")
                        pressId = pressMethod.beginPredictionSelection(pressMethod.predictionSelectionToken())
                } else {
                    clearPress(true)
                }
            }
            Component.onDestruction: clearPress(false)
        }
    }

    // The Keyboard item that owns the touch area (it exposes alternativeKeys and pressAndHoldDelay).
    function keyboardItem() {
        var it = root.touchArea
        while (it && it.alternativeKeys === undefined)
            it = it.parent
        return it
    }

    // WHY alternativeKeys.active (not touchArea.initialKey): Qt also nulls initialKey when a finger drifts
    // off its key (releaseInaccuracyTimer), which is exactly what a swipe does, so it can't tell "popup
    // opened" from "started swiping". The popup's own active flag is the real signal. We latch it, so
    // once seen it stays seen for the rest of the touch even though reset()/close() clear it.
    // Fallback if the Keyboard item can't be found: a hold longer than pressAndHoldDelay (500ms default)
    // counts as a hold, the same moment Qt's own timer fires.
    function popupOpenedForThisTouch() {
        if (root.popupSeen)
            return true
        var kb = root.keyboardItem()
        if (kb) {
            // WHY only alternativeKeys: Qt's function-key popup (functionPopupList) is private to Keyboard.qml,
            // so it can't be read from here, and it only opens from the settings key, never a letter.
            if (kb.alternativeKeys.active)
                root.popupSeen = true
        } else if (Date.now() - root.startTime >= 500) {
            root.popupSeen = true
        }
        return root.popupSeen
    }

    function isLetterKey(item) {
        return !!item && item.key !== undefined && typeof item.text === "string"
            && /^[A-Za-zÀ-ÖØ-öø-ÿŒœẞ]$/.test(item.text)
    }

    function letterKeys() {
        var out = []
        function walk(item) {
            if (!item) return
            for (var i = 0; i < item.children.length; ++i) {
                var c = item.children[i]
                if (root.isLetterKey(c)) {
                    if (c.visible) {
                        var p = c.mapToItem(root.touchArea, 0, 0)
                        // WHY localX/Y: mapToItem() alone does not establish QML binding dependencies on key positions.
                        out.push({ letter: String(c.text).toLowerCase(), x: p.x, y: p.y, w: c.width, h: c.height,
                                   localX: c.x, localY: c.y })
                    }
                } else {
                    walk(c)
                }
            }
        }
        walk(layoutItem)
        return out
    }

    function trackedPoint(touchPoints) {
        for (var i = 0; i < touchPoints.length; ++i)
            if (touchPoints[i].pointId === trackedId)
                return touchPoints[i]
        return null
    }

    function stop() {
        trackedId = -1
        points = []
        trailPoints = []
        swiping = false
        popupSeen = false
        startKey = null
        originMethod = null
        originGeneration = -1
        originKeys = []
        trail.requestPaint()
    }

    function isSpaceKey(item) {
        return !!item && item.key === Qt.Key_Space
    }

    function pointById(touchPoints, id) {
        for (var i = 0; i < touchPoints.length; ++i)
            if (touchPoints[i].pointId === id)
                return touchPoints[i]
        return null
    }

    function stopSpaceSlide() {
        spaceId = -1
        spaceSliding = false
    }

    // Width of a typical letter key: the unit the slide's distances are measured in. WHY not the Space key's own
    // width: Space is about five keys wide and differs per layout, which would make the slide feel different
    // from language to language. Falls back to a seventh of Space if a layout shows no letter keys.
    function slideUnit(spaceKey) {
        var keys = root.letterKeys()
        return keys.length > 0 ? keys[0].w : Math.max(1, spaceKey.width / 7)
    }

    // Starts tracking a press on Space. Nothing is cancelled yet: until the finger really slides, Qt treats it
    // as an ordinary Space press, so a tap, and holding for key repeat, behave exactly as before.
    function beginSpaceSlide(tp, key) {
        root.spaceId = tp.pointId
        root.spaceSliding = false
        root.spaceStartX = tp.x
        root.spaceLastX = tp.x
        root.spaceCarry = 0
        root.spaceSpeed = 0
        root.spaceSamples = [{ t: root.slideNow(), x: tp.x }]
    }

    function slideNow() {
        return root.slideClockMs >= 0 ? root.slideClockMs : Date.now()
    }

    // Finger speed over the last tenth of a second. WHY a window and not the last two moves: moves arrive in
    // uneven bursts (one per frame, sometimes merged), so a single gap gives wild speeds.
    function measureSpaceSpeed(x) {
        var now = root.slideNow()
        var kept = root.spaceSamples.filter(function (s) { return now - s.t <= 100 })
        kept.push({ t: now, x: x })
        root.spaceSamples = kept
        var span = now - kept[0].t
        if (kept.length < 2)
            root.spaceSpeed = 0                       // the finger paused: start again from slow
        else if (span >= 20)
            root.spaceSpeed = Math.abs(x - kept[0].x) / root.spaceUnit / (span / 1000)
        return root.spaceSpeed
    }

    // How much further than the finger the cursor travels at this speed: 1 when slow, rising evenly to the
    // maximum when fast.
    function spaceGain(speed) {
        var f = (speed - root.spaceSlideSlowSpeed) / (root.spaceSlideFastSpeed - root.spaceSlideSlowSpeed)
        return 1 + Math.max(0, Math.min(1, f)) * (root.spaceSlideMaxGain - 1)
    }

    function updateSpaceSlide(touchPoints) {
        var tp = root.pointById(touchPoints, root.spaceId)
        if (!tp)
            return
        var unit = root.spaceUnit
        var step = unit * root.spaceSlideStepKeys
        var gain = root.spaceGain(root.measureSpaceSpeed(tp.x))
        if (!root.spaceSliding) {
            var travelled = tp.x - root.spaceStartX
            if (Math.abs(travelled) <= unit * root.spaceSlideStartKeys)
                return
            root.spaceSliding = true
            // WHY the same pair the swipe uses: virtualKeyCancel makes Qt forget "Space is down" (so lifting types
            // no space and key repeat stops); reset() clears the touch area's own state.
            InputContext.inputEngine.virtualKeyCancel()
            root.touchArea.reset()
            // Start one step's worth past the threshold so the first character moves the moment the slide starts.
            var past = Math.abs(travelled) - unit * root.spaceSlideStartKeys + step
            root.spaceCarry = travelled > 0 ? past : -past
        } else {
            root.spaceCarry += (tp.x - root.spaceLastX) * gain
        }
        root.spaceLastX = tp.x
        var steps = Math.trunc(root.spaceCarry / step)
        if (steps === 0)
            return
        // WHY a cap: a stalled UI thread can deliver one huge jump; do not flood the app with arrow keys.
        var count = Math.min(Math.abs(steps), 30)
        root.spaceCarry = Math.abs(steps) > 30 ? 0 : root.spaceCarry - steps * step
        // WHY Left/Right key presses through the input engine: they travel the same path as Backspace, so they
        // reach every Wayland app the keyboard already types into, and Swipe's own key handler sees them first
        // (it ends the suggestion/undo state for a swiped word because the cursor is leaving it). Always the
        // visual direction: dragging right moves the cursor right on screen, also in right-to-left text.
        for (var i = 0; i < count; ++i)
            InputContext.inputEngine.virtualKeyClick(steps > 0 ? Qt.Key_Right : Qt.Key_Left, "", 0)
    }

    // --- Issue #27: say why swiping does nothing when the language cannot swipe -----------------------------------
    // WHY: in a language OpenSwipe has no swipe support for (Italian, Dutch...), swiping used to fail silently: the
    // stock keyboard typed only the one letter under the lifted finger and the person thought the keyboard was broken.
    // Owner's rule: a note ONLY after a clear swipe, never for people who just tap.
    // "Clear swipe" = the finger passed over this many different letter keys AND travelled further than one key width from
    // where it landed. WHY both (review 2026-11-27): a finger resting where keys meet can jitter across 3 keys without
    // moving, and that tap must still type its letter.
    property int hintSwipeKeys: 3
    property real hintTravelKeys: 1.0   // travel needed, in key widths of the key the finger landed on
    // How long the note stays, in ms (long enough to read two short lines).
    property int languageNoteMs: 6000
    property int hintId: -1             // the finger being watched, -1 when none
    property var hintLetters: ({})      // the distinct letter keys that finger has crossed
    property int hintCount: 0
    property bool hintSwiping: false    // clear swipe: the stray stock letter was dropped
    property real hintX: 0              // where the watched finger landed
    property real hintY: 0
    property string languageNoteText: ""
    // Note-only mode (language where Qt's own input method stays in charge): ONLY the "can't swipe here" watcher and its
    // note run. No swipe typing, no Space slide, no guess-bar or symbol-page changes, so typing there is exactly stock.
    // `noteSource` supplies the words (a LanguageNoteText); with none, nothing is ever swallowed.
    property bool noteOnly: false
    property var noteSource: null
    // WHY created on first use (review 2026-11-27): this layer is rebuilt on every letters/symbols switch, and most people
    // never see the note, so the note is not built until one is actually shown.
    property var noteItem: null

    function hintStop() {
        hintId = -1
        hintLetters = ({})
        hintCount = 0
        hintSwiping = false
        popupSeen = false
    }

    // Starts watching a press, but only where the note could apply (cheap yes/no from the input method).
    function beginLanguageHint(im, tp) {
        // WHY no input-method check when noteOnly: the layout itself is the proof (this hook is only installed on layouts of
        // languages that cannot swipe).
        if (!root.noteOnly && (!im || typeof im.languageNoteApplicable !== "function" || !im.languageNoteApplicable()))
            return
        // WHY the same privacy gate as swiping: nothing is shown or tracked in password fields.
        if (InputContext.inputMethodHints & (Qt.ImhSensitiveData | Qt.ImhHiddenText))
            return
        var key = root.touchArea.keyOnPoint(tp.x, tp.y)
        // WHY letter keys only: a swipe starting on Space, Backspace or Shift is not a word gesture.
        if (!root.isLetterKey(key))
            return
        root.hintId = tp.pointId
        root.hintLetters = ({})
        root.hintLetters[String(key.text).toLowerCase()] = true
        root.hintCount = 1
        root.hintSwiping = false
        root.popupSeen = false
        root.hintX = tp.x
        root.hintY = tp.y
        root.startTime = Date.now()
        root.startKey = key
    }

    function updateLanguageHint(touchPoints) {
        var tp = root.pointById(touchPoints, root.hintId)
        if (!tp || root.hintSwiping)
            return
        // WHY: sliding to pick an accent from the hold-popup is not a swipe.
        if (root.popupOpenedForThisTouch())
            return
        var key = root.touchArea.keyOnPoint(tp.x, tp.y)
        if (root.isLetterKey(key)) {
            var letter = String(key.text).toLowerCase()
            if (!root.hintLetters[letter]) {
                root.hintLetters[letter] = true
                root.hintCount++
            }
        }
        if (root.hintCount < root.hintSwipeKeys)
            return
        var dx = tp.x - root.hintX, dy = tp.y - root.hintY
        var keyWidth = root.startKey ? root.startKey.width : 0
        if (Math.sqrt(dx * dx + dy * dy) <= keyWidth * root.hintTravelKeys)
            return
        // WHY decide the note's place BEFORE dropping the letter: a swallowed letter with no visible explanation is worse
        // than the silent failure this feature replaces. With nowhere to show it, stay out of the way: the letter types.
        if (!root.noteSpot() || (root.noteOnly && (!root.noteSource || typeof root.noteSource.text !== "function"))) {
            root.hintStop()
            return
        }
        root.hintSwiping = true
        // WHY the same pair a real swipe uses: drop Qt's "this key is down" so lifting the finger does not type
        // the one stray letter under it. Only done once the gesture is unmistakably a swipe, so a drifting tap
        // still types its letter.
        InputContext.inputEngine.virtualKeyCancel()
        root.touchArea.reset()
    }

    function finishLanguageHint(touchPoints) {
        var tp = root.pointById(touchPoints, root.hintId)
        if (!tp)
            return
        var swiped = root.hintSwiping
        root.hintStop()
        if (!swiped)
            return
        var im = root.noteOnly ? root.noteSource : InputContext.inputEngine.inputMethod
        var words = root.noteOnly ? "text" : "languageNote"
        if (!im || typeof im[words] !== "function")
            return
        // WHY activeLocales: it is what Qt's language key really cycles through. Plasma Keyboard 6.7 (main.qml updateLocales)
        // sets it to the saved language list, or with no saved list to ONLY the system language, so a person with no list
        // has nothing to switch to. availableLocales (every layout Qt has) is used only when activeLocales came out empty,
        // which is when no layout matched the system language and Qt then shows them all.
        var locales = VirtualKeyboardSettings.activeLocales
        if (!locales || locales.length === 0)
            locales = VirtualKeyboardSettings.availableLocales
        var text = im[words](locales)
        // WHY a false here is harmless: the letter was already dropped only when noteSpot() existed a moment ago, and the
        // note is re-placed now; if the keyboard vanished in between there is nothing left on screen to confuse.
        if (text !== "")
            root.showLanguageNote(text)
    }

    // Where the note goes, or null when there is no place at all. First choice: over Qt's suggestion bar (empty in an
    // unsupported language, and where eyes already go) when it really has height. Second: the top strip of the keyboard,
    // covering a row of keys for a moment. That is acceptable because the note ignores touches and the next touch
    // dismisses it. Same idea as the Plasma 6.9 front end's strip.height > 0 guard.
    function noteSpot() {
        var host = root.keyboardItem()
        if (!host || host.width <= 0 || host.height <= 0)
            return null
        // WHY looked up again when null: the bar is only searched once at load and may not have existed yet.
        var bar = root.candidateView || root.findCandidateView()
        if (bar && bar.height > 0 && bar.width > 0 && bar.parent) {
            var p = bar.mapToItem(host, 0, 0)
            return { x: p.x, y: p.y, w: bar.width, h: bar.height, host: host, overBar: true }
        }
        return { x: 0, y: 0, w: host.width, h: Math.min(host.height, 48), host: host, overBar: false }
    }

    function showLanguageNote(text) {
        var spot = root.noteSpot()
        if (!spot)
            return false
        if (!root.noteItem) {
            // WHY QObject parent = this layer (visual parent set after): the note is deleted with the layer, so it can never
            // outlive it, while it still paints on the Keyboard root above the guess bar.
            root.noteItem = noteComponent.createObject(root)
            if (!root.noteItem)
                return false
        }
        var n = root.noteItem
        if (n.parent !== spot.host)
            n.parent = spot.host
        root.languageNoteText = text
        n.x = spot.x; n.y = spot.y; n.width = spot.w
        // WHY the note only takes touches while it covers the guess bar: the bar sits outside the keys' touch area, so a tap
        // on a note that let touches through would land on a guess hidden underneath and type a word nobody can see (and the
        // note would not go away). Over the keys, touches still pass through to the keys and dismiss the note as before.
        n.overBar = spot.overBar === true
        // WHY grow taller than the bar when the words need it: squeezing two lines into a 40 px bar shrank them to ~9 px.
        // Capped at the keyboard's height; below that the text may still shrink, but never under 11 px.
        n.height = Math.min(spot.host.height - spot.y, Math.max(spot.h, n.wantedHeight))
        n.visible = true
        languageNoteTimer.restart()
        return true
    }

    function hideLanguageNote() {
        // WHY cheap exits: called from every cancelGesture (layout, size, rotation changes) and every press.
        if (!root.noteItem)
            return
        languageNoteTimer.stop()
        if (root.noteItem.visible)
            root.noteItem.visible = false
        root.noteItem.overBar = false
        if (root.languageNoteText !== "")
            root.languageNoteText = ""
    }

    // WHY: a changed guess list means whatever the note covered is no longer what it was; never leave it hiding new guesses.
    Connections {
        target: root.candidateView
        function onCountChanged() { if (root.noteItem && root.noteItem.overBar) root.hideLanguageNote() }
    }
    Connections {
        target: root.candidateView ? root.candidateView.contentItem : null
        function onChildrenChanged() { if (root.noteItem && root.noteItem.overBar) root.hideLanguageNote() }
    }

    Timer { id: languageNoteTimer; interval: root.languageNoteMs; onTriggered: root.hideLanguageNote() }

    // The note itself. WHY: its words can never be typed (it is not a guess-bar candidate). Over the keys it ignores touches
    // (enabled:false, they fall through); over the guess bar it swallows a tap and hides (see overBar below).
    Component {
        id: noteComponent
        Rectangle {
            objectName: "swipeLanguageNote"
            z: 9999
            visible: false
            // WHY a flag: true only while the note covers the guess bar; then it must catch taps itself (see showLanguageNote).
            property bool overBar: false
            enabled: overBar
            MouseArea {
                objectName: "swipeLanguageNoteCatcher"
                anchors.fill: parent
                // WHY hide on press: the tap is consumed here (never reaches a guess) and the note goes away as a tap should.
                onPressed: (mouse) => { mouse.accepted = true; root.hideLanguageNote() }
            }
            // Height the words need at a comfortable size, one measuring copy of the text at the same width.
            readonly property real wantedHeight: measure.implicitHeight + 16
            color: root.candidateTheme && root.candidateTheme.selectionListBackgroundColor !== undefined
                ? root.candidateTheme.selectionListBackgroundColor : candidatePalette.window
            Text {
                id: measure
                visible: false
                width: parent.width - 16
                text: root.languageNoteText
                // WHY wrap anywhere if needed: the Flatpak sentence ends in a long command that must never be cut off on a narrow keyboard.
                wrapMode: Text.Wrap
                font.pixelSize: 14
            }
            Text {
                objectName: "swipeLanguageNoteText"
                anchors.fill: parent
                anchors.margins: 8
                text: root.languageNoteText
                color: root.candidateTheme && root.candidateTheme.selectionListTextColor !== undefined
                    ? root.candidateTheme.selectionListTextColor : candidatePalette.text
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                // WHY wrap anywhere if needed: the Flatpak sentence ends in a long command that must never be cut off on a narrow keyboard.
                wrapMode: Text.Wrap
                fontSizeMode: Text.Fit
                minimumPixelSize: 11
                font.pixelSize: 14
                elide: Text.ElideRight
            }
        }
    }

    Connections {
        target: root.touchArea

        function onPressed(touchPoints) {
            // WHY any new press clears the note and a second finger abandons the watch: the note is only for the
            // moment right after a swipe.
            root.hideLanguageNote()
            if (root.hintId !== -1) {
                root.hintStop()
                return
            }
            if (root.noteOnly) {
                // WHY nothing else in this mode: stock typing, Space and accents are Qt's own here.
                if (touchPoints.length > 0)
                    root.beginLanguageHint(null, touchPoints[0])
                return
            }
            if (root.spaceId !== -1) {       // a second finger during a Space press: not a slide
                // WHY only forget, never virtualKeyCancel: Qt has already typed the first Space and pressed the
                // second finger's key, which a cancel would now throw away. While sliding, the new finger is ignored.
                if (!root.spaceSliding)
                    root.stopSpaceSlide()
                return
            }
            if (root.trackedId === -1 && touchPoints.length > 0) {
                var spaceKey = root.touchArea.keyOnPoint(touchPoints[0].x, touchPoints[0].y)
                if (root.isSpaceKey(spaceKey)) {
                    root.spaceUnit = root.slideUnit(spaceKey)
                    root.beginSpaceSlide(touchPoints[0], spaceKey)
                    return
                }
            }
            if (root.trackedId !== -1) {     // a second finger: not a swipe
                if (!root.swiping)
                    root.stop()
                return
            }
            var im = InputContext.inputEngine.inputMethod
            root.syncProfile()
            if (!im || typeof im.finishSwipe !== "function")
                return
            if (!im.isReady()) {
                // Swiping is off. Stock tapping stays untouched; watch quietly in case this becomes a clear swipe.
                root.beginLanguageHint(im, touchPoints[0])
                return
            }
            if (!im.isReadyForLayout(root.letterKeys()))
                return
            // WHY: no swiping in password fields: the trail would show the password's shape on screen and
            // the guess bar would show the guessed word. Plain tapping still works. (Not ImhNoPredictiveText:
            // Plasma Keyboard sets that on every field.)
            if (InputContext.inputMethodHints & (Qt.ImhSensitiveData | Qt.ImhHiddenText))
                return
            var tp = touchPoints[0]
            // WHY: a drag from a non-letter key can never become a swipe, so don't collect points for it.
            var key = root.touchArea.keyOnPoint(tp.x, tp.y)
            if (!root.isLetterKey(key))
                return
            var generation = im.beginSwipe()
            if (generation < 0)
                return
            root.originMethod = im
            root.originGeneration = generation
            root.originKeys = root.letterKeys()
            root.trackedId = tp.pointId
            root.startTime = Date.now()
            root.popupSeen = false
            root.points = [{ x: tp.x, y: tp.y, t: 0 }]
            root.trailPoints = [root.toTrail(tp.x, tp.y)]
            root.startKey = key
        }

        function onUpdated(touchPoints) {
            if (root.hintId !== -1) {
                root.updateLanguageHint(touchPoints)
                return
            }
            if (root.spaceId !== -1) {
                root.updateSpaceSlide(touchPoints)
                return
            }
            var tp = root.trackedPoint(touchPoints)
            if (!tp)
                return
            if (!root.validGesture()) {
                root.cancelGesture()
                return
            }
            root.points.push({ x: tp.x, y: tp.y, t: Date.now() - root.startTime })
            root.trailPoints.push(root.toTrail(tp.x, tp.y))
            // WHY popup check: a swipe may only start before the press-and-hold popup opens.
            if (!root.swiping && root.isLetterKey(root.startKey) && !root.popupOpenedForThisTouch()) {
                var dx = tp.x - root.points[0].x, dy = tp.y - root.points[0].y
                if (Math.sqrt(dx * dx + dy * dy) > root.startKey.width * root.thresholdKeys) {
                    root.swiping = true
                    // WHY virtualKeyCancel first: Qt already told the input engine "this key is down". Without
                    // cancelling, the engine keeps it down: the next tap is refused ("key already active") and a
                    // held Space/Backspace keeps auto-repeating. This is how Qt itself drops a press when the
                    // accent popup opens (Keyboard.qml pressAndHoldTimer). It also stops the repeat timer.
                    InputContext.inputEngine.virtualKeyCancel()
                    // Then clear the touch area's own state so lifting the finger types no letter.
                    root.touchArea.reset()
                }
            }
            if (root.swiping)
                trail.requestPaint()
        }

        function onReleased(touchPoints) {
            if (root.hintId !== -1) {
                root.finishLanguageHint(touchPoints)
                return
            }
            if (root.spaceId !== -1) {
                // Lifting ends the slide. A slide already cancelled Space, so nothing is typed; a plain tap was
                // never touched here and Qt types its space as usual.
                if (root.pointById(touchPoints, root.spaceId))
                    root.stopSpaceSlide()
                return
            }
            var tp = root.trackedPoint(touchPoints)
            if (!tp)
                return
            if (!root.validGesture()) {
                root.cancelGesture()
                return
            }
            if (root.swiping) {
                root.points.push({ x: tp.x, y: tp.y, t: Date.now() - root.startTime })
                // WHY origin, not whichever method is now active: resets must revoke the held path.
                root.originMethod.finishSwipe(root.points, root.originKeys, root.originGeneration)
            }
            root.stop()
        }

        function onCanceled(touchPoints) {
            if (root.trackedPoint(touchPoints) || root.pointById(touchPoints, root.spaceId)
                    || root.pointById(touchPoints, root.hintId))
                root.cancelGesture()
        }
    }

    // Touch-area point -> trail point. WHY mapToItem (not a fixed offset): the trail lives on a different
    // item (the Keyboard root), and Qt does the exact conversion whatever margins the style adds.
    function toTrail(x, y) {
        var p = root.touchArea.mapToItem(trail, x, y)
        return { x: p.x, y: p.y }
    }

    // The visible trail. Declared here so it is created and destroyed together with this item (it stays
    // this item's child for memory purposes), but drawn as a child of the Keyboard root (see the top comment).
    Canvas {
        id: trail
        objectName: "swipeTrail"        // lets tests find it
        // WHY the Keyboard root: it holds the key area, the guess bar and the popups as siblings, so a big
        // z there puts the trail over the keys. Qt's own highest z among them is 2 (navigation highlight),
        // so 10000 is safely above. It is NOT inside the layout Loader, so Qt's childAt() key lookup never
        // sees it. Fallback (Keyboard not found, e.g. in tests): draw on this item, the old behaviour.
        parent: root.keyboardItem() || root
        anchors.fill: parent
        z: 10000
        enabled: false                  // WHY: the trail is only paint; it must never catch a touch
        // WHY: the trail and the path it draws are only meaningful while the swipe layer is alive.
        visible: root.visible

        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            var pts = root.trailPoints
            if (!root.swiping || pts.length < 2)
                return
            ctx.lineWidth = 8
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.globalAlpha = 0.8
            ctx.strokeStyle = root.trailColor
            ctx.beginPath()
            ctx.moveTo(pts[0].x, pts[0].y)
            for (var i = 1; i < pts.length; ++i)
                ctx.lineTo(pts[i].x, pts[i].y)
            ctx.stroke()
        }
    }
}
