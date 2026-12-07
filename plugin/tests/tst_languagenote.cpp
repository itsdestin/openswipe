// SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
//
// SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL

// Issue #27: the words of the "swipe does not work in this language" note, and when it may exist at all.
// WHY a real SwipeInputMethod: the rule "only for an unsupported language, never in a password field" lives there.
#include <QtTest>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QScopeGuard>
#include <QTemporaryDir>
#include "languageprofile.h"
#include "languageruntime.h"
#include "swiperecorder.h"
#include <memory>
#include <QtVirtualKeyboard/QVirtualKeyboardInputContext>
#include <QtVirtualKeyboard/QVirtualKeyboardInputEngine>
#include "swipeinputmethod.h"

class LanguageNoteTest : public QObject {
    Q_OBJECT
    QQmlEngine qml;
    std::unique_ptr<QObject> root;
    QQuickWindow window;
    QVirtualKeyboardInputContext *ic = nullptr;
    QTemporaryDir emptyPacks;
    // A text field in a real (offscreen) window so the input method has an input item, as in the keyboard.
    bool build(const QByteArray &hints) {
        QQmlComponent component(&qml);
        component.setData("import QtQuick\nimport QtQuick.VirtualKeyboard\nItem { width: 400; height: 200\n"
            "property QtObject context: InputContext\n function focusEditor() { editor.forceActiveFocus() }\n"
            "TextInput { id: editor; width: 300; height: 50; focus: true; inputMethodHints: " + hints + " } }", QUrl());
        root.reset(component.create());
        if (!root) { qWarning() << component.errorString(); return false; }
        window.resize(400, 200);
        qobject_cast<QQuickItem *>(root.get())->setParentItem(window.contentItem()); window.show();
        if (!QMetaObject::invokeMethod(root.get(), "focusEditor")) return false;
        ic = qobject_cast<QVirtualKeyboardInputContext *>(root->property("context").value<QObject *>());
        return ic && QTest::qWaitFor([&] { return ic->inputItem() != nullptr; });
    }
    const QStringList enLocales{"en_US"}, itOnly{"it_IT"}, itAndFr{"it_IT", "fr_FR"};
    void useLocale(SwipeInputMethod &im, const QString &locale, const QString &layout = "qwerty") {
        im.setPhysicalLayout(layout); im.setInputMode(locale, QVirtualKeyboardInputEngine::InputMode::Latin);
    }
private slots:
    // WHY every case controls its own environment (CI 2026-11-27: the full suite also runs inside flatpak-builder, where
    // FLATPAK_ID is set, and where language packs may or may not exist): no Flatpak id, and an empty pack folder, unless a
    // test says otherwise.
    void init() { qunsetenv("FLATPAK_ID"); qputenv("SWIPEKB_LANGUAGE_PACKS", emptyPacks.path().toUtf8()); }
    void cleanup() { qunsetenv("FLATPAK_ID"); qunsetenv("SWIPEKB_LANGUAGE_PACKS"); }
    void wordingIsExactForBothPlaces() {
        // The pure sentence: the Flatpak flag is a parameter, so this holds wherever the test runs.
        const auto yes = [](const QString &) { return true; };
        const auto no = [](const QString &) { return false; };
        const QString globe = swipekb::unsupportedLanguageNote(itAndFr, yes, false);
        QVERIFY2(globe.contains("Swipe works in English, Spanish, French, German and Polish."), qPrintable(globe));
        QVERIFY(globe.contains(QString::fromUtf8("\xF0\x9F\x8C\x90")));
        QCOMPARE(swipekb::unsupportedLanguageNote(itAndFr, yes, true), globe);   // same in a Flatpak
        // Regional spellings count; Italian alone does not.
        QVERIFY(swipekb::unsupportedLanguageNote({"ro_RO", "de_DE"}, yes, false).contains("Tap"));
        const QString desktop = swipekb::unsupportedLanguageNote(itOnly, yes, false);
        QVERIFY2(desktop.contains("System Settings"), qPrintable(desktop));
        const QString flatpak = swipekb::unsupportedLanguageNote(itOnly, yes, true);
        QVERIFY2(flatpak.endsWith("To add one, run in Konsole: flatpak run --command=kcmshell6 org.itsdestin.SwipeKeyboard kcm_plasmakeyboard"), qPrintable(flatpak));
        QVERIFY(!flatpak.contains("Help"));
        QVERIFY(!flatpak.contains("System Settings"));
        // An enabled swipe language whose pack is missing is NOT one tap away.
        QVERIFY(!swipekb::unsupportedLanguageNote(itAndFr, no, false).contains("Tap"));
        QVERIFY(swipekb::unsupportedLanguageNote(itAndFr, no, false).contains("System Settings"));
        // The canSwipe question is asked for supported languages only, once each at most.
        QStringList asked;
        swipekb::unsupportedLanguageNote({"it_IT", "fr_FR"}, [&](const QString &l) { asked << l; return false; }, false);
        QCOMPARE(asked, QStringList{"fr_FR"});
    }
    void flatpakDetectionIsExactlyOurAppId() {
        qunsetenv("FLATPAK_ID");
        QVERIFY(!swipekb::runningInOpenSwipeFlatpak());
        qputenv("FLATPAK_ID", "org.example.test");
        QVERIFY(!swipekb::runningInOpenSwipeFlatpak());
        qputenv("FLATPAK_ID", "org.itsdestin.SwipeKeyboard");
        QVERIFY(swipekb::runningInOpenSwipeFlatpak());
    }
    void inputMethodUsesTheEnvironmentAndInstalledPacks() {
        QVERIFY(build("Qt.ImhNone"));
        SwipeInputMethod im; ic->inputEngine()->setInputMethod(&im);
        const auto detach = qScopeGuard([&] { ic->inputEngine()->setInputMethod(nullptr); });
        useLocale(im, "it_IT");
        QCOMPARE(im.profileSnapshot().unavailableReason, QString("Unsupported language"));
        QVERIFY(im.languageNoteApplicable());
        // No packs installed (empty folder): even French+German enabled give no "tap the globe" (finding 4).
        const QString none = im.languageNote(itAndFr);
        QVERIFY2(none.contains("System Settings"), qPrintable(none));
        qputenv("FLATPAK_ID", "org.itsdestin.SwipeKeyboard");
        QVERIFY(im.languageNote(itOnly).contains("kcm_plasmakeyboard"));
        qunsetenv("FLATPAK_ID");
        // With the real pack folder from the test fixture, French is one tap away. Skipped when the fixture is absent.
        const QString packs = qEnvironmentVariable("SWIPEKB_TEST_LANGUAGE_PACKS");
        if (packs.isEmpty() || !QFileInfo::exists(packs + "/fr.json")) QSKIP("language pack fixture not available");
        qputenv("SWIPEKB_LANGUAGE_PACKS", packs.toUtf8());
        if (!swipekb::localeCanSwipe("fr_FR", SwipeRecorder::modelDir())) QSKIP("fixture pack does not resolve here");
        QVERIFY(im.languageNote(itAndFr).contains("Tap"));
    }
    void silentWhenSwipingWorksOrForOtherReasons() {
        QVERIFY(build("Qt.ImhNone"));
        SwipeInputMethod im; ic->inputEngine()->setInputMethod(&im);
        const auto detach = qScopeGuard([&] { ic->inputEngine()->setInputMethod(nullptr); });
        // A non-Latin script or input mode: a different reason, and a different problem.
        useLocale(im, "sr_Cyrl_RS");
        QVERIFY(!im.languageNoteApplicable());
        QVERIFY(im.languageNote(itOnly).isEmpty());
        im.setInputMode("it_IT", QVirtualKeyboardInputEngine::InputMode::Cyrillic);
        QVERIFY(!im.languageNoteApplicable());
        // A layout the swipe engine does not know.
        useLocale(im, "it_IT", "unknown");
        QVERIFY(!im.languageNoteApplicable());
        // Supported language: swiping may be on or off for pack reasons, never "unsupported language".
        useLocale(im, "de_DE", "qwertz");
        QVERIFY(!im.languageNoteApplicable());
        QVERIFY(im.languageNote(itOnly).isEmpty());
    }
    void silentInPasswordFields() {
        QVERIFY(build("Qt.ImhHiddenText | Qt.ImhSensitiveData"));
        SwipeInputMethod im; ic->inputEngine()->setInputMethod(&im);
        const auto detach = qScopeGuard([&] { ic->inputEngine()->setInputMethod(nullptr); });
        useLocale(im, "it_IT");
        QCOMPARE(im.profileSnapshot().unavailableReason, QString("Unsupported language"));
        QVERIFY(!im.languageNoteApplicable());
        QVERIFY(im.languageNote(itAndFr).isEmpty());
    }
};
QTEST_MAIN(LanguageNoteTest)
#include "tst_languagenote.moc"
