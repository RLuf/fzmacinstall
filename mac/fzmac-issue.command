#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmac-issue.command: builds the diagnostic package on macOS and opens the pre-filled issue.
# Usage (in the macOS Terminal):   bash /Volumes/CATREC/fzmac/fzmac-issue.command
# fzmacinstall copies this file to the fzmac folder of the CATREC partition, which macOS mounts by itself.
# Optional. Nothing is sent by itself: the script creates a .zip on the Desktop and opens the browser; you attach and send it.
# Runs with the bash 3.2 of macOS (no mapfile, no associative arrays). Needs neither Python nor internet.

REPO="${FZ_ISSUE_REPO:-RLuf/fzmacinstall}"
HERE="$(cd "$(dirname "$0")" && pwd)"
STAMP="$(date +%Y%m%d-%H%M%S)"
WORK="$(mktemp -d /tmp/fzmac-issue.XXXXXX)"
OUT_DIR="$HOME/Desktop"; [ -d "$OUT_DIR" ] || OUT_DIR="$HOME"
ZIP="$OUT_DIR/fzmac-issue-$STAMP.zip"
MOUNTED_ESP=""

say() { printf '%s\n' "$*"; }
ask() { local a; printf '%s ' "$1"; read -r a; printf '%s' "${a:-$2}"; }
cleanup() {
    [ -n "$MOUNTED_ESP" ] && sudo diskutil unmount "$MOUNTED_ESP" >/dev/null 2>&1
    rm -rf "$WORK"
}
trap cleanup EXIT

say "== fzmacinstall: package to open an issue (optional) =="
say
say "The package helps the project understand what happened on this machine. It carries:"
say "  - the OpenCore logs and the panic reports written to the EFI partition;"
say "  - the OpenCore config.plist and the generator report;"
say "  - the list of hardware and loaded kexts, and the panics kept by macOS."
say
say "ATTENTION, read before choosing:"
say "  These files contain SERIAL NUMBERS: the serial, MLB, UUID and ROM generated for macOS,"
say "  MAC addresses of the network cards and the identification that the manufacturer wrote in the BIOS."
say "  The project asks you to keep them, because they help the analysis."
say "  The GitHub issue is PUBLIC: anyone with the link can download what you attach."
say
say "  1) Keep the serial numbers (default; it is what the project asks for)"
say "  2) Replace the serial numbers with marks (the package is less useful, but can be published without worry)"
say "  0) Leave without creating anything"
CHOICE="$(ask 'Option [1]:' 1)"
case "$CHOICE" in
    0) say "Nothing was created."; exit 0 ;;
    2) MASK=1 ;;
    *) MASK=0 ;;
esac
say
say "Where does the problem appear?"
say "  1) The OpenCore menu does not appear or is empty"
say "  2) Stops after choosing the entry (frozen screen, without reaching the installer or the system)"
say "  3) Kernel panic or reboot by itself"
say "  4) macOS opens, but something does not work (video, sound, network, Wi-Fi, Bluetooth, trackpad, USB)"
say "  5) Other"
case "$(ask 'Option [4]:' 4)" in
    1) STAGE="OpenCore menu does not appear or is empty" ;;
    2) STAGE="stops after choosing the entry in OpenCore" ;;
    3) STAGE="kernel panic or reboot by itself" ;;
    5) STAGE="other" ;;
    *) STAGE="macOS opens, but something does not work" ;;
esac
NOTE="$(ask 'Describe in one line what happens (Enter to skip):' '')"

# ---------------------------------------------------------------- EFI partition of the boot disk
root_disk() {   # physical disk that contains the root volume (APFS: through the Physical Store)
    local store
    store="$(diskutil info / 2>/dev/null | awk -F': *' '/APFS Physical Store/{print $2; exit}')"
    [ -z "$store" ] && store="$(diskutil info / 2>/dev/null | awk -F': *' '/Part of Whole/{print $2; exit}')"
    printf '%s' "$store" | sed -E 's/s[0-9]+$//'
}
DISK="$(root_disk)"
ESP=""
if [ -n "$DISK" ]; then
    ESP_DEV="/dev/${DISK}s1"
    ESP="$(diskutil info "$ESP_DEV" 2>/dev/null | awk -F': *' '/Mount Point/{print $2; exit}')"
    if [ -z "$ESP" ]; then
        say
        say "To read the OpenCore logs, the EFI partition ($ESP_DEV) must be mounted. macOS will ask for your password."
        if sudo diskutil mount "$ESP_DEV" >/dev/null 2>&1; then
            ESP="$(diskutil info "$ESP_DEV" 2>/dev/null | awk -F': *' '/Mount Point/{print $2; exit}')"
            MOUNTED_ESP="$ESP_DEV"
        else
            say "Could not mount the EFI partition. The package goes on without the OpenCore logs."
        fi
    fi
fi

# ---------------------------------------------------------------- collection
mkdir -p "$WORK/pkg/opencore" "$WORK/pkg/macos" "$WORK/pkg/generator"
if [ -n "$ESP" ] && [ -d "$ESP/EFI/OC" ]; then
    # the 12 newest logs are enough and keep the package small
    ls -t "$ESP"/opencore-*.txt 2>/dev/null | head -12 | while read -r f; do cp "$f" "$WORK/pkg/opencore/"; done
    cp "$ESP"/panic-*.txt "$WORK/pkg/opencore/" 2>/dev/null
    cp "$ESP/EFI/OC/config.plist" "$WORK/pkg/opencore/" 2>/dev/null
    [ -d "$ESP/SysReport" ] && cp -R "$ESP/SysReport" "$WORK/pkg/opencore/SysReport"
    ( cd "$ESP" && find EFI -type f -exec ls -l {} \; ) > "$WORK/pkg/opencore/EFI-tree.txt" 2>/dev/null
fi
cp "$HERE"/fzmac-report.json "$WORK/pkg/generator/" 2>/dev/null
cp "$HERE"/../README.txt "$WORK/pkg/generator/" 2>/dev/null

M="$WORK/pkg/macos"
sw_vers > "$M/sw_vers.txt" 2>&1
uname -a > "$M/uname.txt" 2>&1
sysctl -n machdep.cpu.brand_string hw.model hw.memsize > "$M/sysctl.txt" 2>&1
kextstat 2>/dev/null | grep -v com.apple > "$M/third-party-kexts.txt"
kextstat > "$M/kextstat.txt" 2>&1
nvram -p > "$M/nvram.txt" 2>&1
diskutil list > "$M/diskutil-list.txt" 2>&1
pmset -g > "$M/pmset.txt" 2>&1
system_profiler SPHardwareDataType SPDisplaysDataType SPAudioDataType SPUSBDataType SPNetworkDataType \
    SPBluetoothDataType SPAirPortDataType SPNVMeDataType SPSerialATADataType > "$M/system_profiler.txt" 2>/dev/null
ioreg -lw0 > "$M/ioreg.txt" 2>/dev/null
ls -t /Library/Logs/DiagnosticReports/*.panic /Library/Logs/DiagnosticReports/Kernel*.panic 2>/dev/null | head -5 \
    | while read -r f; do cp "$f" "$M/"; done
ls /Library/Extensions > "$M/Library-Extensions.txt" 2>&1

# ---------------------------------------------------------------- serial numbers (only if the user asked)
if [ "$MASK" = 1 ]; then
    CFG="$WORK/pkg/opencore/config.plist"
    SERIAL=""; MLB=""; UUID=""
    if [ -f "$CFG" ]; then
        SERIAL="$(/usr/libexec/PlistBuddy -c 'Print :PlatformInfo:Generic:SystemSerialNumber' "$CFG" 2>/dev/null)"
        MLB="$(/usr/libexec/PlistBuddy -c 'Print :PlatformInfo:Generic:MLB' "$CFG" 2>/dev/null)"
        UUID="$(/usr/libexec/PlistBuddy -c 'Print :PlatformInfo:Generic:SystemUUID' "$CFG" 2>/dev/null)"
        /usr/libexec/PlistBuddy -c 'Delete :PlatformInfo:Generic:ROM' "$CFG" >/dev/null 2>&1
    fi
    HW_SERIAL="$(ioreg -c IOPlatformExpertDevice -d 2 2>/dev/null | awk -F'"' '/IOPlatformSerialNumber/{print $4; exit}')"
    HW_UUID="$(ioreg -c IOPlatformExpertDevice -d 2 2>/dev/null | awk -F'"' '/IOPlatformUUID/{print $4; exit}')"
    rm -rf "$WORK/pkg/opencore/SysReport/SMBIOS"   # binary tables with the identification written by the manufacturer
    find "$WORK/pkg" -type f \( -name '*.txt' -o -name '*.plist' -o -name '*.json' -o -name '*.panic' \) | while read -r f; do
        for value in "$SERIAL" "$MLB" "$UUID" "$HW_SERIAL" "$HW_UUID"; do
            [ ${#value} -ge 8 ] && LC_ALL=C sed -i '' "s/$value/<removed>/g" "$f" 2>/dev/null
        done
        # MAC addresses and the ROM (aa:bb:cc:dd:ee:ff): only the first 3 bytes stay, which identify the manufacturer
        LC_ALL=C sed -i '' -E 's/(([0-9A-Fa-f]{2}:){3})([0-9A-Fa-f]{2}:){2}[0-9A-Fa-f]{2}/\1xx:xx:xx/g' "$f" 2>/dev/null
    done
    say "Serial numbers replaced with marks."
fi

{
    say "fzmacinstall: diagnostic package created on macOS at $STAMP"
    say "Where the problem appears: $STAGE"
    say "Description: ${NOTE:-(not given)}"
    say "Serial numbers: $([ "$MASK" = 1 ] && echo "replaced with marks at the user's request" || echo 'kept')"
    say "macOS: $(sw_vers -productVersion 2>/dev/null) ($(sw_vers -buildVersion 2>/dev/null))"
    say "Model reported to macOS: $(sysctl -n hw.model 2>/dev/null)"
    say "CPU: $(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
} > "$WORK/pkg/SUMMARY.txt"

( cd "$WORK/pkg" && zip -q -r "$ZIP" . ) || { say "Could not create $ZIP."; exit 1; }
SIZE_KB=$(( $(stat -f %z "$ZIP") / 1024 ))

# ---------------------------------------------------------------- link to the pre-filled issue
urlencode() {   # bytes outside [A-Za-z0-9._~-] become %XX
    local LC_ALL=C s="$1" out="" c i
    for (( i = 0; i < ${#s}; i++ )); do
        c="${s:i:1}"
        case "$c" in
            [A-Za-z0-9._~-]) out="$out$c" ;;
            ' ') out="$out+" ;;
            *) out="$out$(printf '%%%02X' "'$c")" ;;
        esac
    done
    printf '%s' "$out"
}
TITLE="[$(sysctl -n hw.model 2>/dev/null)] $STAGE"
BODY="**Where the problem appears:** $STAGE
**What happens:** ${NOTE:-(describe it here)}

**macOS:** $(sw_vers -productVersion 2>/dev/null) ($(sw_vers -buildVersion 2>/dev/null))
**CPU:** $(sysctl -n machdep.cpu.brand_string 2>/dev/null)
**Third-party kexts loaded:** $(wc -l < "$M/third-party-kexts.txt" | tr -d ' ')
**Serial numbers in the package:** $([ "$MASK" = 1 ] && echo 'replaced with marks' || echo 'kept')

**Attachment:** drag the file \`$(basename "$ZIP")\`, which is on the Desktop, into this box.

_Opened by fzmac-issue.command._"
URL="https://github.com/$REPO/issues/new?title=$(urlencode "$TITLE")&body=$(urlencode "$BODY")"

say
say "Done: $ZIP ($SIZE_KB KB)"
[ "$SIZE_KB" -gt 25000 ] && say "WARNING: GitHub accepts attachments up to 25 MB. Delete the larger files from the .zip (ioreg.txt is usually the largest)."
say
say "Now:"
say "  1. The browser will open the pre-filled issue (you need a GitHub account)."
say "  2. Drag the .zip file from the Desktop into the text box of the issue."
say "  3. Check the text and click 'Submit new issue'. If you do not want to send it, close the page and delete the .zip."
say
say "If the browser does not open, copy this address:"
say "$URL"
open "$URL" 2>/dev/null
open -R "$ZIP" 2>/dev/null
exit 0
