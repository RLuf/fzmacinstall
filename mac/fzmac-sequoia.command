#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmac-sequoia.command: installs an EXACT macOS version (default: Sequoia 15.8.3) on a partition already created,
# from a macOS that already runs (for example the Sequoia 15.8.1 of the external disk).
# Usage (in the macOS Terminal):
#     bash fzmac-sequoia.command                 version 15.8.3
#     bash fzmac-sequoia.command 15.8.3          chosen version
#     bash fzmac-sequoia.command 15.8.3 disk0s5  also gives the target partition
# What it does, with a confirmation at each step that writes:
#   1. checks that Apple offers the version (softwareupdate --list-full-installers);
#   2. downloads Apple's full installer (softwareupdate --fetch-full-installer, ~16 GB);
#   3. formats the target partition as APFS with the name "Apple" (only that one; you type the identifier to confirm);
#   4. opens the installer. Choosing the "Apple" disk and accepting Apple's license is up to you, in the installer window.
# Runs with the bash 3.2 of macOS. Does not touch the EFI.
# Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only

VER=${1:-15.8.3}
DEST=${2:-}
NAME=Apple
APP="/Applications/Install macOS Sequoia.app"

say() { printf '%s\n' "$*"; }
stop() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }
ask() { local a; printf '%s ' "$1" >&2; read -r a; printf '%s' "${a:-$2}"; }

[ "$(uname -s)" = Darwin ] || stop "run it on macOS."
case $VER in 15.*) ;; *) stop "this program installs macOS 15 (Sequoia); requested version: $VER." ;; esac

say "== macOS in use: $(sw_vers -productVersion) ($(sw_vers -buildVersion))"

say
say "== 1. Versions that Apple offers for this machine"
LIST=$(softwareupdate --list-full-installers 2>&1)
printf '%s\n' "$LIST" | grep -i 'Version:' | sed 's/^/   /'
printf '%s\n' "$LIST" | grep -q "Version: $VER," || stop "Apple does not offer macOS $VER now (list above)."

say
say "== 2. Target partition (internal disk)"
INTERNAL=$(diskutil list internal physical 2>/dev/null)
if [ -z "$INTERNAL" ]; then
    say "   macOS does not see any internal disk."
    say "   If the OpenCore config.plist hides the NVMe (DeviceProperties with class-code FFFFFFFF), turn that entry"
    say "   off (copy the EFI first) and reboot. See the installer guide."
    stop "no internal disk visible."
fi
printf '%s\n' "$INTERNAL" | sed 's/^/   /'
[ -n "$DEST" ] || DEST=$(ask "Identifier of the MACOS partition (e.g. disk0s5):" "")
DEST=${DEST#/dev/}
INFO=$(diskutil info "$DEST" 2>/dev/null) || stop "macOS does not recognize '$DEST'."
printf '%s\n' "$INFO" | grep -E '^ *(Device Identifier|Part of Whole|Device / Media Name|Volume Name|Partition Type|Disk Size|File System Personality|Internal|Solid State):' | sed 's/^/   /'
printf '%s\n' "$INFO" | grep -Eq '^ *Device Identifier: +disk[0-9]+s[0-9]+$' || stop "$DEST is not a partition (diskXsY)."
printf '%s\n' "$INFO" | grep -Eq '^ *Partition Type: +(EFI|Microsoft Basic Data|Linux Filesystem|Linux Swap)' \
    && stop "$DEST is an EFI, Windows or Linux partition. Choose the MACOS partition."
CUR=$(printf '%s\n' "$INFO" | sed -n 's/^ *Volume Name: *//p')
[ "$CUR" = "$NAME" ] && say "   (already named $NAME: it will be formatted again)"

say
say "== 3. Full installer of macOS $VER"
if [ -d "$APP" ] && [ "$(ask "\"$APP\" already exists. Download $VER again over it? (y/n) [y]:" y)" != n ]; then GET=1
elif [ ! -d "$APP" ]; then GET=1
else GET=0; fi
if [ "$GET" = 1 ]; then
    say "   downloading from Apple (~16 GB; asks for the administrator password)"
    sudo softwareupdate --fetch-full-installer --full-installer-version "$VER" || stop "the download failed."
fi
[ -x "$APP/Contents/Resources/startosinstall" ] || stop "the installer is not in $APP."
say "   ok: $APP"

say
say "== 4. Format $DEST as APFS with the name $NAME"
say "   ALL THE CONTENT OF $DEST WILL BE ERASED. The other partitions of the disk do not change."
[ "$(ask "Type the identifier ($DEST) to confirm:" "")" = "$DEST" ] || stop "the confirmation does not match; nothing was formatted."
diskutil eraseVolume APFS "$NAME" "$DEST" || stop "formatting failed."

say
say "== 5. Opening the installer"
say "   In the window: Continue, accept Apple's license, click \"Show All Disks\" and choose \"$NAME\"."
say "   At each reboot, start from OpenCore WITHOUT the video driver (rescue USB stick or the entry without rmbstage)"
say "   and choose \"macOS Installer\"; at the end, \"$NAME\". Then check: sw_vers should show $VER."
open "$APP"
