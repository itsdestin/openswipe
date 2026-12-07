#!/bin/sh

# SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
#
# SPDX-License-Identifier: MIT

# WHY this exists (issue #27): the regular package has a `swipe-keyboard` command with enable/disable, and people who install
# the Flatpak type it too. The Flatpak deliberately has no such command (KDE Settings does the choosing), so they got a
# confusing "command not found" style error. This stand-in only prints plain guidance and changes nothing.
# Run it with: flatpak run --command=swipe-keyboard org.itsdestin.SwipeKeyboard <anything>
cat <<'TEXT'
This is the Flatpak version of OpenSwipe. It needs no "enable" or "disable" command.

To use it:  System Settings -> Keyboard -> Virtual Keyboard, choose "OpenSwipe (Flatpak)", then Apply.
To stop:    choose another keyboard in the same place.
Languages:  flatpak run --command=kcmshell6 org.itsdestin.SwipeKeyboard kcm_plasmakeyboard
            (swiping works in English, Spanish, French, German and Polish; the globe key switches language)
TEXT
# enable/disable belong to the regular package: exit non-zero so a script or a person notices nothing was done
case "${1:-}" in
    enable|disable) exit 2 ;;
esac
exit 0
