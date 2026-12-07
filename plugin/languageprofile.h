/*
 * SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
 *
 * SPDX-License-Identifier: MIT
 */

#pragma once
#include <QHash>
#include <functional>
#include <QString>
#include <QStringList>
#include <QtGlobal>

namespace swipekb {
struct VerifiedAsset { QString path, sha256, compatibility; };
struct ProfileCapabilities { bool swipe=false, contextRanking=false, nextWord=false; };
// WHY values only: consumers retain a snapshot across worker requests without QObject/GUI lifetimes.
struct ProfileSnapshot {
    QString profileId, requestedLocale, effectiveLanguage, layoutId, inputMode, packId, packVersion,
        textRulesVersion, regionalPolicyVersion, unavailableReason;
    ProfileCapabilities capabilities;
    QHash<QString, VerifiedAsset> assets;
    quint64 epoch=0;
};
// WHY a shared constant: the "swipe works in..." note (swipeinputmethod.cpp) must fire for exactly this reason and no
// other, so both sides name it once instead of repeating a sentence that a rewording could silently break.
inline constexpr const char *UnsupportedLanguageReason="Unsupported language";
// The sentence shown after a clear swipe in a language that cannot swipe (issue #27); both front ends use it so the
// wording lives once. `enabledLocales` = the keyboard's enabled languages ("it_IT", "fr", "es-ES" ... any spelling).
// Points at the language key when one of them swipes, else at where languages are added (different place in a Flatpak).
// `canSwipe(locale)` says whether that enabled language can really swipe right now (its pack is installed and genuine);
// only such languages count as "one tap away". A null function counts every supported language (tests of the wording).
QString unsupportedLanguageNote(const QStringList &enabledLocales, const std::function<bool(const QString &)> &canSwipe,
                               bool flatpak);
// True only inside OpenSwipe's own Flatpak (FLATPAK_ID is exactly its app id). Callers read this once and pass it in.
bool runningInOpenSwipeFlatpak();
QString canonicalLocale(const QString &locale);
// True when the language (any spelling: "it_IT", "nl", "ru-RU") is written in the Latin alphabet. False for Cyrillic, Greek,
// Devanagari, Han... and for a language Qt does not know. Used so the swipe note only ever appears for Latin languages.
bool isLatinScriptLanguage(const QString &locale);
// Path of <dir>/swipe-model.bin when its size and SHA-256 equal the pin in assets.lock.json ("trained_models.swipe"),
// else an empty string (the engine then runs geometry-only). resolveProfile() puts the verified file in the
// snapshot as asset "swipeModel" (English: <modelRoot>/language-packs, then <modelRoot>; other languages: the pack folder).
QString verifiedSwipeModel(const QString &modelRoot);
ProfileSnapshot resolveProfile(const QString &locale, const QString &layoutId, const QString &inputMode,
                               const QString &modelRoot, quint64 epoch=0);
// Serialized owner-thread state; async loaders pass their captured epoch to publish().
class ProfileEpoch {
public:
    quint64 invalidate(const QString &locale, const QString &layoutId, const QString &inputMode);
    bool publish(const ProfileSnapshot &result);
    ProfileSnapshot snapshot() const { return current_; }
private:
    ProfileSnapshot current_;
};
} // namespace swipekb
