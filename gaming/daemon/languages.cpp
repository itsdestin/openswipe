// SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
//
// SPDX-License-Identifier: MIT

#include "languages.hpp"

#include <QLocale>
#include <QSettings>
#include <QStandardPaths>

#include "languageprofile.h"
#include "languageruntime.h"
#include "languagetextrules.h"

namespace gamingd {

std::optional<ProfileChoice> mapSteamLayout(const std::string &id)
{
    // WHY exact, case-sensitive ids: these are Steam's internal layout names and nothing else may match by accident.
    if (id == "qwerty") return ProfileChoice{"en", "qwerty"};
    if (id == "spanish") return ProfileChoice{"es", "qwerty"};
    if (id == "french") return ProfileChoice{"fr", "azerty"};
    if (id == "german") return ProfileChoice{"de", "qwertz"};
    if (id == "polish") return ProfileChoice{"pl", "qwerty"};
    return std::nullopt;
}

QString defaultSettingsFile()
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/plasmakeyboardrc");
}

QStringList readEnabledLocales(const QString &settingsFile)
{
    // WHY QSettings and not KConfig: the daemon is Qt Core only, and this one plain key needs no KDE library.
    // The file is only ever read, never created or changed.
    QSettings settings(settingsFile, QSettings::IniFormat);
    QStringList out;
    // WHY layout ids first: newer Plasma Keyboard (6.9 development line) stores the person's choice as layout ids like
    // "org.kde.plasma.keyboard.it_IT/mobile-qwerty" and they win over enabledLocales. The locale is the part of the package
    // id after its last dot (same rule as the 6.9 front end's SwipeController::localeOfLayoutId). Empty list: use locales.
    QStringList raws;
    // WHY no "General/" prefix: QSettings treats the [General] section as its top level.
    for (const QString &id : settings.value(QStringLiteral("enabledKeyboardLayoutIds")).toStringList())
        if (!id.trimmed().isEmpty()) raws << id.trimmed().section(QLatin1Char('/'), 0, 0).section(QLatin1Char('.'), -1);
    if (raws.isEmpty()) raws = settings.value(QStringLiteral("enabledLocales")).toStringList();
    for (const QString &raw : raws) {
        // WHY the plugin's own parser: the same tag spelling and the same rejection of malformed tags.
        const QString tag = swipekb::canonicalLocale(raw.trimmed());
        if (!tag.isEmpty() && !out.contains(tag)) out.append(tag);
    }
    return out;
}

QString systemLocaleName() { return QLocale::system().name(); }

QStringList effectiveLocales(const QStringList &enabled, const QString &systemLocale)
{
    if (!enabled.isEmpty()) return enabled;
    // Plasma Keyboard 6.7 (src/qml/main.qml, updateLocales) does this when nothing is enabled: the keyboard offers only
    // Qt.locale().name, and "C" counts as en_US. (An invalid name makes Qt show every layout; we never guess that.)
    QString name = systemLocale.section('.', 0, 0).section('@', 0, 0);
    if (name.isEmpty() || name == QLatin1String("C") || name == QLatin1String("POSIX")) name = QStringLiteral("en_US");
    const QString tag = swipekb::canonicalLocale(name);
    if (tag.isEmpty()) return {};
    // WHY English as a second language (owner decision 2026-11-27): the Flatpak launcher (packaging/flatpak/launch.py) writes
    // "<system language>,en_US" into the keyboard's settings, but only when the Desktop keyboard starts. Someone who only ever
    // uses Gaming Mode would otherwise get no swiping at all, silently. The daemon runs inside the same Flatpak, so it applies
    // the same decision in memory (nothing is written): a system language that cannot swipe gets English beside it.
    static const QStringList swipeLanguages{"en", "es", "fr", "de", "pl"};
    if (!swipeLanguages.contains(tag.section('-', 0, 0))) return QStringList{tag, QStringLiteral("en-US")};
    return QStringList{tag};
}

QString pickLocale(const QStringList &enabled, const QString &language)
{
    for (const QString &tag : enabled)
        if (tag.section('-', 0, 0) == language) return tag;
    return {};
}

bool geometryCoversLanguage(const std::vector<swipekb::KeyRect> &keys, const QString &language)
{
    // The plugin's readiness check (SwipeInputMethod::isReadyForLayout): normalising a dummy swipe succeeds only if
    // every letter of the language, or its popup base key, has measured geometry.
    return swipekb::normalize({{0, 0, 0}, {1, 1, 1}}, keys, swipekb::languageAlphabet(language).toStdString(),
                              swipekb::popupAliasesFor(language)).has_value();
}

} // namespace gamingd
