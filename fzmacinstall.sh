#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmacinstall.sh: interactive macOS installer (Apple recovery + OpenCore).
#
# It does:
#   1. bootable physical or external disk (partitions it, writes EFI + recovery, verifies)
#   2. .img image file (same layout as the disk, to write or test later)
#   3. writes a ready .img image to a disk, with verification
#   4. tests the boot of a disk or image in a VM (USB or SATA)
#   6. disk that already has another system: the user picks, from a list, the free block or the partition already created
#      (even unformatted) for MACOS and CATREC; nothing else changes, and OpenCore can go to the EFI partition that the
#      disk already has, in its own folder
#
# Runs as root, on the Linux host. Everything has a default (Enter).
# Variables: FZ_WORKDIR, FZ_RECOVERY_DIR, FZ_OPENCORE_IMG, FZ_ALLOW_VIRTUAL=1, FZ_EFIVARS_DIR
# (FZ_ALLOW_VIRTUAL allows an LVM or loop volume as the target, for tests; FZ_EFIVARS_DIR changes the folder that
# indicates a UEFI boot, default /sys/firmware/efi, also for tests).
#
# Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only

set -euo pipefail

# "fzmacinstall.sh sshd start|stop|status", on macOS: only the SSH part. It comes before everything because of bash 3.2.
if [[ ${1:-} == sshd ]]; then
    [[ $(uname) == Darwin ]] || { echo "ERROR: \"sshd\" is meant to run on macOS." >&2; exit 1; }
    exec bash "$(cd "$(dirname "$0")" && pwd)/mac/fzmac-ssh.command" "$@"
fi

VERSION=1.18
OSK='ourhardworkbythesewordsguardedpleasedontsteal(c)AppleComputerInc'
CATALINA_BOARD='Mac-00BE6ED71E35EB86'
# Board-ID of the Sequoia (15) recovery: Dortania installation guide, macrecovery.py
SEQUOIA_BOARD='Mac-7BA5B2D9E42DDD94'
MACRECOVERY_URL='https://raw.githubusercontent.com/acidanthera/OpenCorePkg/master/Utilities/macrecovery/macrecovery.py'
OPENCORE_API='https://api.github.com/repos/thenickdude/KVM-Opencore/releases/latest'
WORKDIR="${FZ_WORKDIR:-/var/tmp/fzmacinstall}"
ALLOW_VIRTUAL="${FZ_ALLOW_VIRTUAL:-0}"
MIN_MAC_GIB=40
# CATREC is created with twice the size of the recovery (another recovery can be written over it with room to spare) plus
# 1 GiB kept for SystemRescue, which comes in a future version of the installer; never less than 1 GiB.
SYSRESCUE_MIB=1024
rec_default() { local d=$(( 2 * $1 + SYSRESCUE_MIB )); (( d < 1024 )) && d=1024; echo "$d"; }

c_ok=$'\e[1;32m'; c_warn=$'\e[1;33m'; c_err=$'\e[1;31m'; c_q=$'\e[1;36m'; c_0=$'\e[0m'
info() { echo "${c_ok}==>${c_0} $*"; }
warn() { echo "${c_warn}WARNING:${c_0} $*" >&2; }
die()  { echo "${c_err}ERROR:${c_0} $*" >&2; exit 1; }

ask() {
    local __v=$1 __q=$2 __d=${3:-} __a
    read -r -p "${c_q}?${c_0} ${__q} [${__d}]: " __a || die "input closed."
    printf -v "$__v" '%s' "${__a:-$__d}"
}
yesno() {
    local __a __d=${2:-y}
    read -r -p "${c_q}?${c_0} $1 (y/n) [${__d}]: " __a || die "input closed."
    [[ ${__a:-$__d} =~ ^[yY] ]]
}
number() {   # number VAR "question" default minimum
    local __v=$1 __x
    while :; do
        ask __x "$2" "$3"
        if [[ $__x =~ ^[0-9]+$ ]] && (( __x >= $4 )); then printf -v "$__v" '%s' "$__x"; return; fi
        warn "enter a whole number greater than or equal to $4."
    done
}

MOUNTS=(); LOOPS=()
cleanup() {
    local i part
    for (( i=${#MOUNTS[@]}-1; i>=0; i-- )); do
        if mountpoint -q "${MOUNTS[i]}" && ! umount "${MOUNTS[i]}"; then warn "could not unmount ${MOUNTS[i]}."; fi
        rmdir "${MOUNTS[i]}" 2>/dev/null || true
    done
    for (( i=${#LOOPS[@]}-1; i>=0; i-- )); do
        # The desktop may have mounted the loop partitions on its own
        for part in "${LOOPS[i]}"p*; do
            if [[ -b $part ]] && findmnt -n "$part" >/dev/null 2>&1; then umount "$part" 2>/dev/null || warn "could not unmount $part."; fi
        done
        losetup -d "${LOOPS[i]}" 2>/dev/null || warn "could not release ${LOOPS[i]}."
    done
    MOUNTS=(); LOOPS=()
}
trap cleanup EXIT
trap 'echo; die "interrupted."' INT TERM

need() { local b; for b in "$@"; do command -v "$b" >/dev/null || die "command '$b' not found."; done; }

attach() {   # attach FILE_OR_DEV [-r]; sets LOOP
    local ss=512
    if [[ -b $1 ]]; then ss=$(blockdev --getss "$1"); fi
    LOOP=$(losetup -fP --show -b "$ss" ${2:-} "$1")
    LOOPS+=("$LOOP")
    udevadm settle
}
wait_part() {
    local n=0
    until [[ -b $1 ]]; do
        (( ++n > 50 )) && die "partition $1 did not appear."
        sleep 0.1; udevadm settle
    done
}
mount_tmp() {   # mount_tmp DEV [options]; sets MNT
    MNT=$(mktemp -d)
    MOUNTS+=("$MNT")
    mount ${2:+-o "$2"} "$1" "$MNT"
}
unmount_all() { sync; cleanup; }

# ------------------------------------------------------------------ target protection
kernel_names() { lsblk -nro KNAME "$1" 2>/dev/null; }

# Prints the reason and returns 1 when the target cannot be used
target_problem() {
    local dev real type kname line name fstype mp src k rows first=1
    dev=$1
    real=$(readlink -f "$dev")
    if [[ ! -b $real ]]; then echo "is not a block device"; return 1; fi
    type=$(lsblk -dno TYPE "$real" 2>/dev/null || true)
    case $type in
        disk) ;;
        loop|lvm)
            if [[ $ALLOW_VIRTUAL != 1 ]]; then echo "virtual device ($type); only with FZ_ALLOW_VIRTUAL=1"; return 1; fi ;;
        part) echo "is a partition; choose the whole disk"; return 1 ;;
        *) echo "type not accepted: ${type:-unknown}"; return 1 ;;
    esac

    rows=$(lsblk -nrpo NAME,FSTYPE,MOUNTPOINT,TYPE "$real" 2>/dev/null | awk -F'[ ]' '{print $1"|"$2"|"$3"|"$4}' || true)
    if [[ -z $rows ]]; then echo "could not read the state of the disk"; return 1; fi
    while IFS='|' read -r name fstype mp type; do
        if [[ -n $mp ]]; then echo "$name is mounted at $mp"; return 1; fi
        case $fstype in
            LVM2_member|linux_raid_member|zfs_member|crypto_LUKS|isw_raid_member|ddf_raid_member|bcache|ceph_bluestore)
                echo "$name is in use as $fstype"; return 1 ;;
        esac
        if (( ! first )); then
            case $type in lvm|raid*|crypt|dm)
                echo "$name ($type) depends on this disk"; return 1 ;;
            esac
        fi
        first=0
    done <<<"$rows"

    src=$(findmnt -nvro SOURCE / 2>/dev/null || true)
    if [[ -n $src ]]; then
        kname=$(lsblk -dno KNAME "$real")
        if lsblk -nsro KNAME "$src" 2>/dev/null | grep -qx "$kname"; then
            echo "is the system disk"; return 1
        fi
    fi

    for k in $(kernel_names "$real"); do
        if [[ -d /sys/class/block/$k/holders && -n $(ls -A "/sys/class/block/$k/holders" 2>/dev/null) ]]; then
            echo "/dev/$k has dependent devices"; return 1
        fi
        if [[ -n $(losetup -j "/dev/$k" 2>/dev/null) ]]; then
            echo "/dev/$k is associated with a loop device"; return 1
        fi
        line=$(find /proc/[0-9]*/fd -lname "/dev/$k" -print -quit 2>/dev/null || true)
        if [[ -n $line ]]; then
            echo "/dev/$k is open by process $(cut -d/ -f3 <<<"$line")"; return 1
        fi
    done
    return 0
}

pick_disk() {   # pick_disk VAR
    local __v=$1 name size tran rm model reason i=0 a real
    local -a ok=()
    echo
    printf '  %-3s %-14s %8s %-5s %-3s %-22s %s\n' N DISK SIZE TYPE REM MODEL STATUS
    while IFS= read -r name; do
        size=$(lsblk -dno SIZE "$name"); tran=$(lsblk -dno TRAN "$name"); rm=$(lsblk -dno RM "$name")
        model=$(lsblk -dno MODEL "$name")
        if reason=$(target_problem "$name"); then
            i=$((i+1)); ok+=("$name")
            printf '  %-3s %-14s %8s %-5s %-3s %-22s %s\n' "$i" "$name" "$size" "${tran:--}" "$rm" "${model:--}" "free"
        else
            printf '  %-3s %-14s %8s %-5s %-3s %-22s %s\n' "-" "$name" "$size" "${tran:--}" "$rm" "${model:--}" "BLOCKED: $reason"
        fi
    done < <(lsblk -dnpo NAME -e 1,7,11)
    echo "  d   type the path of another device"
    echo
    while :; do
        ask a "Target disk" ""
        if [[ $a == d ]]; then
            ask a "Path of the device" ""
            if reason=$(target_problem "$a"); then printf -v "$__v" '%s' "$(readlink -f "$a")"; TARGET_TYPED=$a; return; fi
            warn "$a refused: $reason"
        elif [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#ok[@]} )); then
            real=${ok[a-1]}; printf -v "$__v" '%s' "$real"; TARGET_TYPED=$real; return
        else
            warn "invalid option."
        fi
    done
}

confirm_destroy() {   # confirm_destroy DEV "text"
    local a
    echo
    echo "${c_err}ALL THE CONTENT OF $1 WILL BE ERASED.${c_0} $2"
    read -r -p "Type the exact path ($1) to confirm: " a || die "input closed."
    [[ $a == "$1" ]] || die "the confirmation does not match; nothing was changed."
}

disk_identity() { lsblk -dno SERIAL,WWN,SIZE,MODEL "$1" 2>/dev/null || true; }
recheck_target() {   # recheck_target DISK SAVED_IDENTITY
    local reason
    [[ $(disk_identity "$1") == "$2" ]] || die "$1 changed since it was chosen (disk swapped?); nothing was changed."
    reason=$(target_problem "$1") || die "$1 is now in use ($reason); nothing was changed."
}

size_bytes() { if [[ -b $1 ]]; then blockdev --getsize64 "$1"; else stat -c %s "$1"; fi; }

# ------------------------------------------------------------------ macOS first boot (optional)
# macOS does not exist yet when the disk is written. What can be done from here is to leave on the CATREC partition a
# program that the user runs with one command on the first boot, with the values already suggested.
FIRST_BOOT=0
DEFAULT_HOSTNAME=rluf-macos
HOSTNAME_ARG=''          # --hostname NAME: the name is not asked
hostname_problem() {     # prints why NAME cannot be the machine name; status 1 when it can
    if [[ $1 == *$'\n'* ]]; then echo "it has more than one line"
    elif (( ${#1} > 63 )); then echo "it has more than 63 characters"
    elif [[ $1 != *[A-Za-z0-9]* ]]; then echo "it needs at least one letter or number"
    elif [[ $1 == -* ]]; then echo "it starts with a hyphen"
    else return 1; fi
}
hostname_unused() { [[ -z $HOSTNAME_ARG ]] || warn "--hostname is not used here: the name is prepared only when the CATREC partition is written."; }
first_boot_setup() {
    local tz='' name='' key='' def='' home ssh=no mode=ask
    mkdir -p "$WORKDIR"
    rm -f "$WORKDIR/fzmac-first-boot.conf" "$WORKDIR/authorized_keys"
    [[ -f $(dirname "$HW_TOOL")/mac/fzmac-first-boot.command ]] || { hostname_unused; return 0; }
    echo
    echo "macOS first boot (optional). The installer leaves on the disk a program for you to run on macOS:"
    echo "it sets the time zone and the machine name and, if you want, turns on remote access (SSH)."
    if ! yesno "Prepare these settings?" y; then
        [[ -n $HOSTNAME_ARG ]] || return 0
        echo "Only the machine name given in --hostname is prepared: $HOSTNAME_ARG"
        printf '%s\n' "# fzmacinstall: choices for fzmac-first-boot.command" MODE=auto SSH=no "NAME=$HOSTNAME_ARG" \
            > "$WORKDIR/fzmac-first-boot.conf"
        FIRST_BOOT=1
        return 0
    fi
    tz=$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || true)
    ask tz "Time zone for macOS (macOS usually comes with the California one)" "$tz"
    if [[ -n $HOSTNAME_ARG ]]; then
        name=$HOSTNAME_ARG
        echo "Machine name on macOS: $name (--hostname)"
    else
        while :; do
            ask name "Machine name on macOS (hostname)" "$DEFAULT_HOSTNAME"
            def=$(hostname_problem "$name") || break
            warn "this name cannot be used: $def."
        done
        def=''
    fi
    echo
    echo "Remote access (SSH). It connects the machine to your Claude account: Claude Code does not run on macOS"
    echo "Catalina, so it runs on another computer and operates the Mac over the network."
    echo "Risk: whoever has the private key gets into the Mac as your user. Nothing is turned on now, only on macOS,"
    echo "when you run the program; that is also where you turn it off."
    if yesno "Turn on remote access (SSH) on macOS?" n; then
        ssh=yes
        home=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)
        for def in "$home/.ssh/id_ed25519.pub" "$home/.ssh/id_rsa.pub" ''; do [[ -z $def || -s $def ]] && break; done
    fi
    while [[ $ssh == yes ]]; do
        if [[ -n $def ]]; then ask key "File with your PUBLIC SSH key (Enter uses the key shown; n = no key, log in with the password)" "$def"
        else ask key "File with your PUBLIC SSH key (ends in .pub; Enter = no key, log in with the password)" ""; fi
        [[ -z $key || $key == [nN] ]] && break
        if [[ ! -s $key ]]; then warn "$key does not exist."; def=''
        elif grep -q 'PRIVATE KEY' "$key"; then warn "that file is the PRIVATE key. It never leaves your computer. Give the .pub file."; def=''
        elif grep -qE '^(ssh-|ecdsa-|sk-)' "$key"; then
            grep -E '^(ssh-|ecdsa-|sk-)' "$key" > "$WORKDIR/authorized_keys"; break
        else warn "$key does not look like a public SSH key."; def=''
        fi
    done
    echo
    if yesno "On macOS, apply these choices without asking again? (it only asks for the administrator password)" y; then
        mode=auto
    fi
    {
        echo "# fzmacinstall: choices for fzmac-first-boot.command"
        echo "MODE=$mode"
        echo "SSH=$ssh"
        [[ -n $tz ]] && echo "TIMEZONE=$tz"
        echo "NAME=$name"
    } > "$WORKDIR/fzmac-first-boot.conf"
    FIRST_BOOT=1
}
first_boot_notes() {
    (( FIRST_BOOT )) || return 0
    cat <<'EOF'

After macOS is installed and your user is created, open the macOS Terminal and run:
  bash /Volumes/CATREC/fzmac/fzmac-first-boot.command
EOF
    if grep -qx 'MODE=auto' "$WORKDIR/fzmac-first-boot.conf"; then
        echo "It applies what you chose here without questions; macOS only asks for the administrator password, once."
        if grep -qx 'SSH=yes' "$WORKDIR/fzmac-first-boot.conf"; then echo "Remote access (SSH) will be turned on."
        else echo "Remote access (SSH) will not be changed."; fi
    else
        echo "It sets the time zone and the name, and asks whether to turn on remote access (SSH)."
    fi
    cat <<'EOF'
If /Volumes/CATREC does not appear, first run: diskutil mount CATREC. To turn remote access off later:
  bash /Volumes/CATREC/fzmac/fzmac-first-boot.command off
EOF
}

# ------------------------------------------------------------------ recovery and OpenCore
RECOVERY_DIR=''
obtain_recovery() {
    local a board dest tool
    echo
    a=${FZ_RECOVERY_DIR:-}
    ask a "com.apple.recovery.boot folder already downloaded (Enter downloads it from Apple)" "$a"
    if [[ -n $a ]]; then
        [[ -s $a/BaseSystem.dmg && -s $a/BaseSystem.chunklist ]] || die "$a has no BaseSystem.dmg and BaseSystem.chunklist."
        RECOVERY_DIR=$a
    else
        need curl python3
        ask board "Board-ID of the recovery" "${RECOVERY_BOARD:-$CATALINA_BOARD}"
        mkdir -p "$WORKDIR"
        dest=$WORKDIR/recovery-$board-${RECOVERY_MLB:-0}/com.apple.recovery.boot
        if [[ ! -s $dest/BaseSystem.dmg || ! -s $dest/BaseSystem.chunklist ]]; then
            info "Downloading the recovery from Apple (~500 MB) ..."
            # Prefers the macrecovery.py that came inside the OpenCore release already downloaded (same version as the EFI, zip checked);
            # only fetches the one from the master branch when there is no release in cache (profiles 3 and 4).
            tool=$(ls -d "$WORKDIR"/cache/oc-*/Utilities/macrecovery/macrecovery.py 2>/dev/null | sort -V | tail -1 || true)
            if [[ -z $tool ]]; then
                tool=$WORKDIR/macrecovery.py
                curl -fsSL -o "$tool" "$MACRECOVERY_URL"
            fi
            rm -rf "$dest.part" "$dest"; mkdir -p "$dest.part"
            python3 "$tool" -b "$board" -m "${RECOVERY_MLB:-00000000000000000}" -n BaseSystem -o "$dest.part" download \
                || die "the recovery download failed."
            [[ -s $dest.part/BaseSystem.dmg && -s $dest.part/BaseSystem.chunklist ]] || die "incomplete recovery download."
            mv "$dest.part" "$dest"
        fi
        RECOVERY_DIR=$dest
    fi
    info "Recovery: $RECOVERY_DIR ($(du -h "$RECOVERY_DIR/BaseSystem.dmg" | cut -f1))"
}

patch_scanpolicy() {
    python3 - "$1" <<'PY'
import plistlib, sys
p = sys.argv[1]
with open(p, "rb") as f:
    d = plistlib.load(f)
d["Misc"]["Security"]["ScanPolicy"] = 0
d["Misc"]["Boot"]["PickerMode"] = "Builtin"  # the graphical menu of KVM-Opencore v21 hangs on an AMD host
with open(p, "wb") as f:
    plistlib.dump(d, f)
print("  ScanPolicy = 0")
PY
}
read_scanpolicy() {
    python3 -c 'import plistlib,sys; print(plistlib.load(open(sys.argv[1],"rb"))["Misc"]["Security"]["ScanPolicy"])' "$1"
}

OC_IMAGE=''
obtain_oc_image() {
    local a url
    a=${FZ_OPENCORE_IMG:-}
    ask a "OpenCore KVM image (Enter downloads the latest release)" "$a"
    if [[ -n $a ]]; then
        [[ -s $a ]] || die "$a does not exist."
        OC_IMAGE=$a
    else
        need curl gunzip
        mkdir -p "$WORKDIR"
        OC_IMAGE=$WORKDIR/OpenCore.iso
        if [[ ! -s $OC_IMAGE ]]; then
            info "Downloading OpenCore (KVM-Opencore) ..."
            url=$(curl -fsSL "$OPENCORE_API" | grep -o '"browser_download_url": *"[^"]*OpenCore-v[^"]*\.iso\.gz"' | cut -d'"' -f4 | head -1 || true)
            [[ -n $url ]] || die "could not find OpenCore-*.iso.gz in the latest release."
            curl -fsSL "$url" | gunzip > "$OC_IMAGE"
        fi
    fi
}

# Generates the native EFI from a hardware profile and chooses the macOS version
HW_TOOL="$(dirname "$(readlink -f "$0")")/fzmac_hw.py"
RECOVERY_BOARD=''; RECOVERY_MLB=''
TARGET_INTERNAL=0   # 1 when macOS goes to the internal disk itself (option 6 with OpenCore in the existing EFI)
stage_native() {   # stage_native PROFILE
    local prof=$1 rc=0 a n=0 def=1 line chosen=''
    local -a rows=() flags=() opt=()
    [[ -f $HW_TOOL ]] || die "fzmac_hw.py not found next to the installer."
    echo
    info "Hardware analysis:"
    python3 "$HW_TOOL" plan --profile "$prof" --json "$WORKDIR/plan.json" || rc=$?
    (( rc == 0 )) || die "could not read the hardware profile ($prof). Collect it again with: fzmacinstall.sh --collect"
    # CPU with no rule in the generator yet: not a verdict. The user is the one who decides the way.
    mapfile -t rows < <(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
if d.get("platform_needed"):
    for p in d["platforms"]:
        print(p["key"] + "|" + p["name"])
' "$WORKDIR/plan.json")
    if (( ${#rows[@]} )); then
        echo
        echo "The generator has no rule for this CPU yet. That does not mean macOS does not run on it."
        echo "You can try with the rules of a known platform. Choose the most similar one:"
        for line in "${rows[@]}"; do n=$((n+1)); echo "  $n) ${line#*|}"; done
        echo "  0) Stop here and take another way (your own EFI, or send the profile to the project)"
        while :; do
            ask a "Platform" ""
            [[ $a =~ ^[0-9]+$ ]] && (( a <= ${#rows[@]} )) && break
            warn "choose a number from the list."
        done
        if (( a == 0 )); then
            info "Nothing was written. The profile is in $prof: use option 4 (Your own EFI folder) or send the profile to the project."
            exit 0
        fi
        opt+=(--platform "${rows[a-1]%%|*}")
        python3 "$HW_TOOL" plan --profile "$prof" --json "$WORKDIR/plan.json" "${opt[@]}" \
            || die "the analysis with the chosen platform failed."
        n=0; rows=()
    fi
    echo
    echo "Network in the recovery (Reinstall macOS downloads from Apple):"
    echo "  1) Supported Ethernet or USB-Ethernet adapter (RTL8153, AX88179, Apple)"
    echo "  2) Android phone with USB tethering (includes HoRNDIS)"
    while :; do ask a "Network" "1"; [[ $a =~ ^[12]$ ]] && break; warn "invalid option."; done
    [[ $a == 2 ]] && opt+=(--tether android)
    if [[ $TARGET_INTERNAL == 1 ]]; then
        echo "macOS goes to the internal disk: it stays visible to macOS (the option to hide the NVMe does not apply)."
    else
        yesno "Hide the internal NVMe/SSD from macOS during the installation (protects Linux/Windows)?" y && opt+=(--hide-nvme)
    fi
    yesno "ABNT2 keyboard (Brazilian Portuguese)?" y && opt+=(--lang pt-BR:128)
    yesno "Include the I2C trackpad driver (VoodooI2C)? For the first installation, prefer a USB mouse" n && opt+=(--i2c-hid)
    yesno "Use OpenCore DEBUG (writes a boot log to the EFI partition)?" y && opt+=(--oc-debug)
    mapfile -t rows < <(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
for o in d["oses"]:
    print("|".join([o["key"], o["label"], o["board"], o["mlb"], "1" if o["key"] == d["default_os"] else "0"]))
' "$WORKDIR/plan.json")
    (( ${#rows[@]} )) || die "the plan came without the list of macOS versions (generator error; send the profile to the project)."
    echo
    echo "macOS version (Catalina is the only one already tested end to end):"
    for line in "${rows[@]}"; do
        n=$((n+1))
        IFS='|' read -r _ a _ _ chosen <<<"$line"
        [[ $chosen == 1 ]] && def=$n
        echo "  $n) $a"
    done
    while :; do
        ask a "Version" "$def"
        [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#rows[@]} )) && break
        warn "invalid option."
    done
    IFS='|' read -r chosen _ RECOVERY_BOARD RECOVERY_MLB _ <<<"${rows[a-1]}"
    if python3 -c 'import anthropic' 2>/dev/null && yesno "Ask Claude to review the plan (uses your API quota)?" n; then
        python3 "$HW_TOOL" ai-review --profile "$prof" || warn "the AI review failed; going on without it."
    fi
    [[ ${FZ_NO_EXTERNAL_TOOLS:-0} == 1 ]] && flags+=(--no-external-tools)
    info "Generating the EFI for $chosen ..."
    command -v iasl >/dev/null && flags+=(--iasl "$(command -v iasl)")
    python3 "$HW_TOOL" build --profile "$prof" --os "$chosen" --out "$STAGED_EFI" --cache "$WORKDIR/cache" \
        "${opt[@]+"${opt[@]}"}" "${flags[@]+"${flags[@]}"}"
}

# Builds in $WORKDIR/EFI-staged the EFI folder that will be written, already with ScanPolicy=0
STAGED_EFI=''
stage_efi() {
    local p a
    echo
    echo "OpenCore profile:"
    echo "  1) Native: detect the hardware of this machine"
    echo "  2) Native: use the JSON profile collected on the target machine (fzmacinstall.sh --collect)"
    echo "  3) VM: KVM-Opencore (only to test the disk in a VM)"
    echo "  4) Your own EFI folder"
    while :; do
        ask p "Profile" "1"
        [[ $p =~ ^[1-4]$ ]] && break
        warn "invalid option."
    done
    mkdir -p "$WORKDIR"
    STAGED_EFI=$WORKDIR/EFI-staged
    rm -rf "$STAGED_EFI"; mkdir -p "$STAGED_EFI"
    case $p in
        1)  rm -rf "$WORKDIR/acpi"
            python3 "$HW_TOOL" collect --acpi-dir "$WORKDIR/acpi" > "$WORKDIR/profile.json"
            stage_native "$WORKDIR/profile.json" ;;
        2)  ask a "JSON profile file" ""
            [[ -s $a ]] || die "$a does not exist."
            stage_native "$a" ;;
        3)  obtain_oc_image
            attach "$OC_IMAGE" -r
            wait_part "${LOOP}p1"
            mount_tmp "${LOOP}p1" ro
            cp -r "$MNT/EFI" "$STAGED_EFI/"
            unmount_all ;;
        4)  ask a "Folder that contains EFI/OC/OpenCore.efi" ""
            [[ -f $a/EFI/OC/OpenCore.efi ]] || die "$a/EFI/OC/OpenCore.efi does not exist."
            cp -r "$a/EFI" "$STAGED_EFI/"
            warn "your own EFI: the native boot depends on config.plist matching the hardware." ;;
    esac
    [[ -f $STAGED_EFI/EFI/BOOT/BOOTx64.efi ]] || die "EFI/BOOT/BOOTx64.efi is missing: without it the external disk does not boot."
    [[ -f $STAGED_EFI/EFI/OC/config.plist ]]  || die "EFI/OC/config.plist is missing."
    patch_scanpolicy "$STAGED_EFI/EFI/OC/config.plist"
}

# ------------------------------------------------------------------ OpenCore menu
# Staged: OpenCore goes on by itself to the only visible entry (installer -> continuation -> installed macOS).
# The stage is not kept anywhere: it comes from what exists on the disk, so it depends neither on the NVRAM nor on the USB port.
MENU_MODE=manual
MENU_LABEL='Install macOS (Apple recovery)'
apply_menu() {   # apply_menu FOLDER_WITH_EFI MODE
    [[ -f $HW_TOOL ]] || return 0
    python3 "$HW_TOOL" menu --efi "$1" --mode "$2" --bus usb
    MENU_MODE=$2
    MENU_LABEL=$(python3 "$HW_TOOL" menu --efi "$1" --label)
}
choose_menu() {   # choose_menu [DISK]; depends on MAC_GIB (plan_layout) and on STAGED_EFI
    local tran='' a
    [[ -f $HW_TOOL && -f $STAGED_EFI/EFI/OC/config.plist ]] || return 0
    if [[ -n ${1:-} && -b $1 ]]; then tran=$(lsblk -dno TRAN "$1" 2>/dev/null || true); fi
    echo
    echo "OpenCore menu:"
    if [[ $MAC_GIB == 0 ]]; then
        echo "  Manual: with no macOS partition on this disk, the system goes to another disk and the menu has to show them all."
        apply_menu "$STAGED_EFI" manual; return 0
    fi
    if [[ -n $tran && $tran != usb ]]; then
        echo "  Manual: this disk is not on USB ($tran). The staged mode only scans USB disks,"
        echo "  so that it never goes on by itself to the system of another disk."
        apply_menu "$STAGED_EFI" manual; return 0
    fi
    echo "  1) Staged (the disk stays connected by USB): the menu goes on by itself after 10 seconds."
    echo "     1st boot: installer. Next boots: the installation continues. Afterwards: the installed macOS."
    echo "     The installer, the tools and the other disks stay hidden; SPACE stops the countdown and shows everything."
    echo "  2) Manual: shows everything and waits for your choice (as it was up to version 1.0)."
    while :; do ask a "Menu" "1"; [[ $a =~ ^[12]$ ]] && break; warn "invalid option."; done
    if [[ $a == 1 ]]; then
        apply_menu "$STAGED_EFI" staged
        echo
        echo "  ${c_warn}Remember this:${c_0} the menu goes on by itself at the expected stage. In an emergency or on an error,"
        echo "  hold SPACE when the menu appears: the countdown stops and all the options appear."
        echo "  The same text goes in the README.txt file of the CATREC partition."
    else
        apply_menu "$STAGED_EFI" manual
    fi
}
# README.txt at the root of CATREC. Plain ASCII: it is also read in the UEFI Shell and in the recovery Terminal.
# CATREC_HOME says where the OpenCore that starts this disk is: disk (its own EFI partition, options 1 and 2), esp (EFI
# partition that the disk already had, option 6) or other (another disk or USB stick, option 6 without OpenCore).
CATREC_HOME=disk
catrec_readme() {
    cat <<'TXT'
fzmacinstall - what this disk is and where to start
===================================================

This partition (CATREC) was created by fzmacinstall, an installer of macOS for PCs that uses
Apple's own recovery and the OpenCore boot loader. Project, guides and help:
  https://github.com/RLuf/fzmacinstall

WHAT IS HERE
  com.apple.recovery.boot  Apple's recovery. It is what opens the macOS installer. Do not delete it.
  fzmac                    programs to run on macOS after it is installed (read fzmac/README.txt)
  README.txt               this file

WHERE TO START
TXT
    case $CATREC_HOME in
        disk) echo "  1. Restart and start the computer from this disk (boot menu of the BIOS; F12 on many machines)." ;;
        esp)  echo "  1. Restart and choose \"$OC_BOOT_LABEL\" in the boot menu of the BIOS (F12 on many machines)." ;;
        *)    echo "  1. Restart and start the computer from the disk or USB stick that has your OpenCore." ;;
    esac
    cat <<TXT
  2. In the OpenCore menu, choose "$MENU_LABEL".
  3. Disk Utility > View > Show All Devices > select ONLY the MACOS partition > Erase, format APFS.
     Never erase the whole disk: the EFI and this installer are on it.
  4. Reinstall macOS > choose the volume you have just formatted. It downloads macOS from Apple, so the
     computer needs a network cable or a USB network adapter.
  5. After macOS is installed and your user is created, open the Terminal and run:
       bash /Volumes/CATREC/fzmac/fzmac-first-boot.command
     If /Volumes/CATREC does not appear, first run: diskutil mount CATREC

TXT
    if [[ $CATREC_HOME == other ]]; then
        cat <<'TXT'
THE MENU
The menu is the one of the OpenCore you already use. Its config.plist must not hide this disk.

  1st boot ....... the installer (the entry ends with "(dmg)")
  next boots ..... "macOS Installer"
  afterwards ..... the installed macOS (it appears with the name you gave to the volume)
TXT
    elif [[ $MENU_MODE == staged ]]; then
        cat <<'TXT'
STAGED MENU
The OpenCore menu goes on by itself at the expected stage after 10 seconds.
The line that is going to start has an asterisk (*). There is no countdown on the screen.
IN AN EMERGENCY OR ON AN ERROR, HOLD THE SPACE BAR when the menu appears:
the countdown stops and the menu shows all the options. Choose with the arrows and Enter.

  1st boot ....... "Install macOS: stage 1" (takes a few minutes to open)
  next boots ..... "macOS Installer": the installation continues by itself
  afterwards ..... the installed macOS (it appears with the name you gave to the volume)

After SPACE the arrow starts at the installer: go down to macOS if you want the system.
At each restart the BIOS has to start from this disk (boot menu of the BIOS; F12 on
many machines). The Linux or Windows of the internal disk does NOT appear in this menu:
enter them from the boot menu of the BIOS.

If the menu shows only "UEFI Shell" and "Reset NVRAM", without the installer, the disk was
not recognized as USB. Go back to Linux and change to the manual menu:
  sudo ./fzmacinstall.sh --menu /dev/sdX manual
TXT
    else
        cat <<'TXT'
MANUAL MENU
The menu shows all the entries and waits. Choose with the arrows and Enter.

  1st boot ....... "Install macOS" (the entry ends with "(dmg)")
  next boots ..... "macOS Installer"
  afterwards ..... the installed macOS (it appears with the name you gave to the volume)
TXT
        if [[ $CATREC_HOME == disk ]]; then
            printf '\n%s\n' "For the menu to go on by itself: sudo ./fzmacinstall.sh --menu /dev/sdX staged"
        fi
    fi
    cat <<'TXT'

HOW LONG TO WAIT
  - Screen still before the installer opens: the installer is being read. Wait up to 10 minutes.
  - Screen still on the "EXITBS:START" line for more than 2 minutes: that boot hung.
    Hold the power button until it turns off, turn it on again and repeat. Try up to 3 times.
TXT
}
switch_menu() {   # switch_menu DISK_OR_IMAGE [staged|manual]: shows or changes the menu of a disk already prepared
    local dev mode=${2:-} reason lp
    [[ -f $HW_TOOL ]] || die "fzmac_hw.py not found next to the installer."
    [[ -z $mode || $mode == staged || $mode == manual ]] || die "unknown mode: $mode (use staged or manual)."
    dev=$(readlink -f "$1")
    [[ -e $dev ]] || die "$1 does not exist."
    need losetup blockdev udevadm python3
    if [[ -b $dev ]]; then
        # Same rule as writing: nothing mounted, nothing in use, never the system disk
        reason=$(target_problem "$dev") || die "$dev: $reason"
        if [[ $mode == staged && $(lsblk -dno TRAN "$dev" 2>/dev/null) != usb ]]; then
            warn "$dev is not on USB now: the staged mode only works with the disk connected by USB at boot."
        fi
    fi
    attach "$dev"
    wait_part "${LOOP}p1"
    lp=$LOOP
    mount_tmp "${lp}p1"
    [[ -f $MNT/EFI/OC/config.plist ]] || die "partition 1 of $dev has no EFI/OC/config.plist."
    if [[ -n $mode ]]; then
        cp "$MNT/EFI/OC/config.plist" "$MNT/EFI/OC/config.before-menu.plist"   # copy to undo
        apply_menu "$MNT" "$mode"
    else
        python3 "$HW_TOOL" menu --efi "$MNT"
    fi
    sync; umount "$MNT"
    if [[ -n $mode && -b ${lp}p2 ]]; then
        mount_tmp "${lp}p2"
        if [[ -d $MNT/com.apple.recovery.boot ]]; then
            printf '%s' "$MENU_LABEL" > "$MNT/com.apple.recovery.boot/.contentDetails"
            catrec_readme > "$MNT/README.txt"
            echo "  Name of the installer in the menu: $MENU_LABEL"
        fi
        sync; umount "$MNT"
    fi
    unmount_all
}

# ------------------------------------------------------------------ layout and writing
EFI_MIB=0; REC_MIB=0; MAC_GIB=''
plan_layout() {   # plan_layout TARGET_BYTES
    local total=$1 total_mib rec_min efi_min free_mib mac_mib
    total_mib=$(( total / 1048576 ))
    efi_min=$(( $(du -sm "$STAGED_EFI" | cut -f1) + 32 ))
    (( efi_min < 200 )) && efi_min=200
    rec_min=$(( $(du -sm "$RECOVERY_DIR" | cut -f1) + 64 ))
    echo
    echo "Target size: $(( total_mib / 1024 )) GiB"
    echo "Partitioning (GPT):"
    number EFI_MIB "EFI partition, OpenCore (MiB)" 300 "$efi_min"
    local d; d=$(rec_default "$rec_min")
    number REC_MIB "CATREC partition, recovery (MiB)" "$d" "$rec_min"
    free_mib=$(( total_mib - EFI_MIB - REC_MIB - 4 ))
    (( free_mib > 0 )) || die "target too small for EFI + recovery."
    echo "$(( free_mib / 1024 )) GiB left for macOS."
    echo "  Enter = use all the rest  |  N = size in GiB  |  0 = do not create a macOS partition"
    while :; do
        ask MAC_GIB "MACOS partition (GiB)" "rest"
        if [[ $MAC_GIB == rest ]]; then
            (( free_mib / 1024 >= MIN_MAC_GIB )) && break
            warn "the rest has $(( free_mib / 1024 )) GiB. The project only tested with ${MIN_MAC_GIB} GiB or more; Apple's installer may ask for more space."
            yesno "Try anyway? (0 creates only the installer)" n && break
        elif [[ $MAC_GIB == 0 ]]; then
            break
        elif [[ $MAC_GIB =~ ^[0-9]+$ ]]; then
            mac_mib=$(( MAC_GIB * 1024 ))
            if (( mac_mib > free_mib )); then warn "does not fit: maximum of $(( free_mib / 1024 )) GiB."
            elif (( MAC_GIB < MIN_MAC_GIB )); then
                warn "the project only tested with ${MIN_MAC_GIB} GiB or more; Apple's installer may ask for more space."
                yesno "Try with ${MAC_GIB} GiB anyway?" n && break
            else break; fi
        else
            warn "invalid answer."
        fi
    done
    echo
    echo "Plan:"
    echo "  1  EFI     FAT32  ${EFI_MIB} MiB   OpenCore and the EFI/BOOT/BOOTx64.efi fallback"
    echo "  2  CATREC  FAT32  ${REC_MIB} MiB   Apple recovery"
    case $MAC_GIB in
        0)     echo "  -  (no macOS partition; the rest stays free)" ;;
        rest)  echo "  3  MACOS  unformatted, all the rest; format it as APFS in Disk Utility" ;;
        *)     echo "  3  MACOS  unformatted, ${MAC_GIB} GiB; format it as APFS in Disk Utility" ;;
    esac
}

# Tools to run on macOS (mac/ folder next to the installer, with its own README.txt): they go to the fzmac folder of the
# CATREC partition, which macOS mounts by itself at /Volumes/CATREC. The profile, the plan, the generator report and, if
# the user gave it, the public SSH key go along.
copy_mac_tools() {   # copy_mac_tools CATREC_MOUNT_POINT
    local src f
    src="$(dirname "$HW_TOOL")/mac"
    [[ -d $src ]] || return 0
    mkdir -p "$1/fzmac"
    cp -r "$src/." "$1/fzmac/"
    for f in "$WORKDIR/profile.json" "$WORKDIR/plan.json" "$STAGED_EFI/fzmac-report.json" \
             "$WORKDIR/fzmac-first-boot.conf" "$WORKDIR/authorized_keys"; do
        if [[ -f $f ]]; then cp "$f" "$1/fzmac/"; fi
    done
}

write_bootable() {   # write_bootable TARGET
    local t=$1 a b sp
    info "Partitioning $t ..."
    wipefs -a -q "$t" 2>/dev/null || true
    gpt_tool
    if [[ $GPT_TOOL == sgdisk ]]; then
        sgdisk --zap-all "$t" >/dev/null 2>&1 || true
        sgdisk -o "$t" >/dev/null
        sgdisk -n1:0:+"${EFI_MIB}"M -t1:ef00 -c1:EFI "$t" >/dev/null
        sgdisk -n2:0:+"${REC_MIB}"M -t2:0700 -c2:CATREC "$t" >/dev/null
        case $MAC_GIB in
            0) ;;
            rest) sgdisk -n3:0:0 -t3:af00 -c3:MACOS "$t" >/dev/null ;;
            *)    sgdisk -n3:0:+"${MAC_GIB}"G -t3:af00 -c3:MACOS "$t" >/dev/null ;;
        esac
    else
        # same layout with sfdisk: without "size" the last partition goes to the end of the disk
        {
            echo 'label: gpt'
            echo "size=${EFI_MIB}MiB, type=$T_ESP, name=\"EFI\""
            echo "size=${REC_MIB}MiB, type=$T_BASIC, name=\"CATREC\""
            case $MAC_GIB in
                0) ;;
                rest) echo "type=$T_HFS, name=\"MACOS\"" ;;
                *)    echo "size=${MAC_GIB}GiB, type=$T_HFS, name=\"MACOS\"" ;;
            esac
        } | "${SF[@]}" --wipe always --wipe-partitions always "$t" >/dev/null
    fi
    pt_rows "$t" >/dev/null || die "the new GPT of $t could not be read back."

    attach "$t"
    wait_part "${LOOP}p1"; wait_part "${LOOP}p2"
    local lp=$LOOP
    if [[ $MAC_GIB != 0 ]]; then
        wait_part "${lp}p3"
        dd if=/dev/zero of="${lp}p3" bs=1M count=16 conv=fsync status=none
    fi

    info "Writing OpenCore to the EFI partition ..."
    mkfs.vfat -F32 -n EFI "${lp}p1" >/dev/null
    mount_tmp "${lp}p1"
    cp -r "$STAGED_EFI/EFI" "$MNT/"
    sync; umount "$MNT"

    info "Writing the recovery to the CATREC partition ..."
    mkfs.vfat -F32 -n CATREC "${lp}p2" >/dev/null
    mount_tmp "${lp}p2"
    copy_mac_tools "$MNT"
    cp -r "$RECOVERY_DIR" "$MNT/com.apple.recovery.boot"
    printf '%s' "$MENU_LABEL" > "$MNT/com.apple.recovery.boot/.contentDetails"   # name of the entry in the OpenCore menu
    catrec_readme > "$MNT/README.txt"
    sync; umount "$MNT"
    blockdev --flushbufs "$lp"; [[ -b $t ]] && blockdev --flushbufs "$t"

    info "Verifying what was written (reading the target back) ..."
    mount_tmp "${lp}p1" ro
    sp=$(read_scanpolicy "$MNT/EFI/OC/config.plist")
    [[ $sp == "$(read_scanpolicy "$STAGED_EFI/EFI/OC/config.plist")" ]] || die "verification: written ScanPolicy = $sp, different from the prepared one."
    [[ -f $MNT/EFI/BOOT/BOOTx64.efi && -f $MNT/EFI/OC/OpenCore.efi ]] || die "verification: EFI binaries are missing."
    echo "  EFI: BOOTx64.efi and OpenCore.efi present, ScanPolicy=$sp"
    umount "$MNT"
    mount_tmp "${lp}p2" ro
    a=$(sha256sum "$RECOVERY_DIR/BaseSystem.dmg" | cut -d' ' -f1)
    b=$(sha256sum "$MNT/com.apple.recovery.boot/BaseSystem.dmg" | cut -d' ' -f1)
    [[ $a == "$b" ]] || die "verification: the written BaseSystem.dmg differs from the original."
    echo "  CATREC: BaseSystem.dmg matches, sha256 ${a:0:16}..."
    cmp -s "$RECOVERY_DIR/BaseSystem.chunklist" "$MNT/com.apple.recovery.boot/BaseSystem.chunklist" \
        || die "verification: the written chunklist differs from the original."
    unmount_all
    [[ -b $t ]] && { blockdev --rereadpt "$t" 2>/dev/null || true; udevadm settle; }
    pt_verify "$t" || die "verification: the GPT has problems."
    echo "  GPT: no problems"
    pt_print "$t"
    info "Write verified."
}

maybe_register_boot() {   # maybe_register_boot DISK
    [[ -b $1 ]] || return 0
    [[ -d /sys/firmware/efi ]] || return 0
    command -v efibootmgr >/dev/null || return 0
    echo
    echo "The disk already boots from the firmware boot menu (EFI/BOOT/BOOTx64.efi)."
    echo "  A fixed entry shows up with a name in the boot menu; the current order (your system first) is kept."
    if yesno "Also register a fixed entry in the firmware of THIS machine?" n; then
        local order new
        order=$(efibootmgr | sed -n 's/^BootOrder: //p')
        efibootmgr -c -d "$1" -p 1 -L "OpenCore macOS" -l '\EFI\BOOT\BOOTx64.efi' >/dev/null
        new=$(efibootmgr | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\)\*\? OpenCore macOS.*/\1/p' | tail -1)
        # efibootmgr -c puts the new entry first; restore the original order and put the new one at the end
        if [[ -n $order && -n $new ]]; then
            efibootmgr -o "$order,$new" >/dev/null
        fi
        info "Entry 'OpenCore macOS' created at the end of the boot order."
        efibootmgr | grep -E '^BootOrder|OpenCore macOS' || true
    fi
}

# ------------------------------------------------------------------ VM: common parts
enable_msrs() {
    [[ -r /sys/module/kvm/parameters/ignore_msrs ]] || return 0
    [[ $(cat /sys/module/kvm/parameters/ignore_msrs) == Y ]] && return 0
    if yesno "kvm.ignore_msrs is off (macOS panics without it). Turn it on and make it persistent?" y; then
        echo 1 > /sys/module/kvm/parameters/ignore_msrs
        echo 0 > /sys/module/kvm/parameters/report_ignored_msrs
        echo 'options kvm ignore_msrs=1 report_ignored_msrs=0' > /etc/modprobe.d/kvm.conf
        info "ignore_msrs is on."
    fi
}

cpu_flags() {
    local host out="kvm=on,vendor=GenuineIntel" fl
    host=$(grep -m1 '^flags' /proc/cpuinfo)
    grep -qw nonstop_tsc <<<"$host" && out+=",+invtsc,vmware-cpuid-freq=on"
    for fl in ssse3 sse4_1 sse4_2 popcnt aes pcid; do
        if grep -qw "$fl" <<<"$host"; then out+=",+${fl/_/.}"; fi
    done
    echo "$out"
}

OVMF_CODE=''; OVMF_VARS=''
find_ovmf() {
    local pair
    for pair in \
        /usr/share/pve-edk2-firmware/OVMF_CODE_4M.fd:/usr/share/pve-edk2-firmware/OVMF_VARS_4M.fd \
        /usr/share/OVMF/OVMF_CODE_4M.fd:/usr/share/OVMF/OVMF_VARS_4M.fd \
        /usr/share/edk2/ovmf/OVMF_CODE.fd:/usr/share/edk2/ovmf/OVMF_VARS.fd \
        /usr/share/OVMF/OVMF_CODE.fd:/usr/share/OVMF/OVMF_VARS.fd \
        /usr/share/edk2/x64/OVMF_CODE.4m.fd:/usr/share/edk2/x64/OVMF_VARS.4m.fd; do
        if [[ -f ${pair%%:*} && -f ${pair##*:} ]]; then OVMF_CODE=${pair%%:*}; OVMF_VARS=${pair##*:}; return; fi
    done
    die "OVMF not found (install ovmf or edk2-ovmf)."
}

qemu_ready() {
    need qemu-system-x86_64
    [[ -e /dev/kvm ]] || die "/dev/kvm does not exist (VT-x off or kvm module not loaded)."
    grep -qw sse4_2 /proc/cpuinfo || warn "the CPU of this host has no SSE4.2, which macOS 10.14 or newer uses: the test VM may stop at boot. Trying anyway."
    find_ovmf
    enable_msrs
}

# write_launcher FILE DIR NAME MEM CORES VNC ; disk lines come from the standard input
write_launcher() {
    local f=$1 d=$2 name=$3 mem=$4 cores=$5 vnc=$6 flags disks hotplug=''
    flags=$(cpu_flags)
    # The option only exists from QEMU 6.1 on; before that, ACPI hotplug is not even on in q35
    if qemu-system-x86_64 -device ICH9-LPC,help 2>/dev/null | grep -q acpi-pci-hotplug-with-bridge-support; then
        hotplug='-global ICH9-LPC.acpi-pci-hotplug-with-bridge-support=off '
    fi
    disks=$(cat)
    [[ -f $d/OVMF_VARS.fd ]] || cp "$OVMF_VARS" "$d/OVMF_VARS.fd"
    cat > "$f" <<EOF
#!/usr/bin/env bash
# Generated by fzmacinstall.sh. VNC at ${vnc}; monitor at ${d}/monitor.sock; QMP at ${d}/qmp.sock
OSK='${OSK}'
exec qemu-system-x86_64 -name ${name} -enable-kvm \\
  -machine q35 -m ${mem} -smp ${cores},cores=${cores},sockets=1 \\
  -cpu Penryn,${flags} \\
  -device isa-applesmc,osk="\$OSK" -smbios type=2 \\
  ${hotplug}-global ICH9-LPC.disable_s3=1 \\
  -drive if=pflash,format=raw,readonly=on,file=${OVMF_CODE} \\
  -drive if=pflash,format=raw,file=${d}/OVMF_VARS.fd \\
  -device usb-ehci,id=ehci -device usb-kbd,bus=ehci.0 -device usb-tablet,bus=ehci.0 \\
${disks}
  -netdev user,id=net0 -device e1000-82545em,netdev=net0,id=net0 \\
  -device VGA,vgamem_mb=64 -display none -vnc ${vnc} \\
  -monitor unix:${d}/monitor.sock,server,nowait -qmp unix:${d}/qmp.sock,server,nowait \\
  "\$@"
EOF
    chmod +x "$f"
}

next_steps() {
    cat <<EOF

Installation (VM console):
  1. In the OpenCore menu choose "Install macOS ... (dmg)". In the staged menu it goes on by itself after 10 s
     and SPACE stops the countdown. The screen stays still for ~5 min before the installer opens: this is normal.
  2. Disk Utility > View > Show All Devices > select the disk > Erase: Macintosh HD, APFS, GUID.
  3. Reinstall macOS > Macintosh HD (downloads ~8 GB from Apple).
  4. At each reboot, choose "macOS Installer"; at the end, "Macintosh HD".
EOF
}

# What to expect when booting from the written disk, with times measured on real hardware (10 to 12 Nov 2026).
boot_notes() {
    local diag
    diag="$(dirname "$HW_TOOL")/fzmac_bootdiag.py"
    cat <<EOF

What to expect when starting the computer from this disk:
  1. In the OpenCore menu choose "CATREC (dmg)" (or "${MENU_LABEL}").
     The screen may stay still for several minutes on a "Trying 64-bit XNU hook" line (or on the Apple logo).
     It is not a hang: it is the installer being read from the disk. On USB 2 it took 3 and a half minutes.
     Wait 10 minutes before giving up.
  2. The "EXITBS:START" line marks the handoff to macOS. The system text should appear in a few seconds.
     If the screen stays on that line for more than 2 minutes, that boot hung:
     hold the power button until it turns off, turn it on again and repeat the same choice.
  3. Hanging on some boots and passing on others, with nothing changed, is a known case:
     the position of macOS in memory is drawn at each boot, and on some computers only part of the positions works.
     Try up to 3 times. There is a setting for this; it does not mean the machine is unsuitable.
EOF
    if [[ -f $diag ]]; then
        cat <<EOF
  4. To find out which positions work, after a few boots run on Linux, with the EFI partition
     of this disk mounted (replace /mnt/efi with the mount point):
       python3 $diag logs --oc /mnt/efi
EOF
    fi
}

# ------------------------------------------------------------------ 1. physical disk
mode_disk() {
    local t id
    need sfdisk mkfs.vfat losetup wipefs blockdev udevadm python3 sha256sum
    pick_disk t
    id=$(disk_identity "$t")
    [[ $(lsblk -dno RM "$t") == 1 || $(lsblk -dno TRAN "$t") == usb ]] \
        || warn "$t does not identify itself as a removable or USB disk: check that it is the right disk."
    stage_efi
    first_boot_setup
    obtain_recovery
    plan_layout "$(size_bytes "$t")"
    choose_menu "$t"
    confirm_destroy "$TARGET_TYPED" "($(lsblk -dno SIZE "$t"), $(lsblk -dno MODEL "$t"))"
    # Checks again: the disk may have changed during the downloads and the questions
    recheck_target "$t" "$id"
    write_bootable "$t"
    maybe_register_boot "$t"
    first_boot_notes
    offer_boot_test "$t"
    boot_notes
}

# ------------------------------------------------------------------ 6. disk that already has another system
# To install macOS next to another system (e.g. the Linux on the internal NVMe), on a GPT disk. The installer lists the
# possible destinations of the chosen disk: each free block of 1 GiB or more and each partition that is not in use,
# including one created earlier in cfdisk/gparted and left unformatted. The user picks by number where MACOS goes
# (unformatted, macOS formats it as APFS) and where CATREC goes (FAT32, Apple recovery and macOS tools): together, at
# the start of the same destination, or in another item of the list. Only what was chosen changes; a partition with a
# file system is only used after the user types its path.
# Before writing it saves the GPT and checks the copy (pt_backup); at the end it checks that the other partitions did
# not change and that the kernel sees the new partitions with the right size.
#
# OpenCore: when the disk already has an EFI partition, the installer can write OpenCore to it, in the EFI/OC folder, and
# create a firmware boot option for \EFI\OC\OpenCore.efi at the end of the boot order. Of what already exists on the
# partition only the EFI/OC folder is written: EFI/BOOT and the installed system's folder stay as they are. Since OpenCore
# 0.6.6 the firmware starts OpenCore.efi directly, with no BOOTx64.efi in between, so another system that rewrites EFI/BOOT
# does not break OpenCore (Dortania guide, OpenCore Post-Install, "Using LauncherOption").
# Without that choice, OpenCore is still the one on another disk or USB stick; its config.plist must not hide
# this disk (DeviceProperties entry with class-code FFFFFFFF, option "Hide the NVMe").
part_dev() {   # part_dev DISK N: name of partition N (nvme0n1 -> nvme0n1p5, sda -> sda5, loop0 -> loop0p5)
    if [[ $1 =~ [0-9]$ ]]; then echo "${1}p$2"; else echo "$1$2"; fi
}

# ------------------------------------------------------------------ GPT: sgdisk or sfdisk
# The table is always READ by sfdisk (util-linux, --json) and WRITTEN by sgdisk when it really works here, otherwise
# by sfdisk. "Working" is measured on an 8 MiB test disk: sgdisk creates a partition, writes the copy of the table and
# sfdisk checks the result. This catches the sgdisk 1.0.9 of Deepin 25 (fails to read the arguments with libpopt 1.19)
# and an sgdisk that runs isolated in another root (chroot), which does not see the files here and exits with 0.
# FZ_GPT_TOOL=sgdisk|sfdisk forces one of the two (tests).
GPT_TOOL=''
T_ESP=C12A7328-F81F-11D2-BA4B-00A0C93EC93B      # EFI partition (UEFI 2.x, table 5.3.3)
T_BASIC=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7    # basic data (FAT32 of CATREC; sgdisk code 0700)
T_HFS=48465300-0000-11AA-AA11-00306543ECAC      # Apple HFS+ (code AF00): the macOS installer converts it to APFS
# types without a file system that cannot be a destination: Microsoft reserved (MSR), BIOS boot, Windows recovery,
# Linux swap, LVM, RAID and LUKS (type table of util-linux, libfdisk/src/gpt.c)
T_RESERVED='E3C9E316-0B5C-4DB8-817D-F92DF00215AE 21686148-6449-6E6F-744E-656564454649 DE94BBA4-06D1-4D40-A16A-BFD50179D6AC 0657FD6D-A4AB-43C4-84E5-0933C84B4F4F E6D6D379-F507-44C2-A23C-238F2A3DF928 A19D880F-05FC-4D3B-A006-743F0F84911E CA7D7CCB-63ED-4C53-861C-1742536059CC'

sgdisk_works() {
    local p rc=1
    command -v sgdisk >/dev/null || return 1
    p=$(mktemp -d "${TMPDIR:-/tmp}/fzgpt.XXXXXX")
    truncate -s 8M "$p/t.img"
    if sgdisk -o "$p/t.img" >/dev/null 2>&1 \
        && sgdisk -n1:2048:+2M -t1:"$T_HFS" -c1:FZPROBE "$p/t.img" >/dev/null 2>&1 \
        && sgdisk --backup="$p/b.bin" "$p/t.img" >/dev/null 2>&1 && [[ -s $p/b.bin ]] \
        && sfdisk --json "$p/t.img" 2>/dev/null | grep -q '"name": *"FZPROBE"'; then rc=0; fi
    rm -rf "$p"
    return $rc
}
gpt_tool() {
    [[ -n $GPT_TOOL ]] && return 0
    command -v sfdisk >/dev/null || die "command 'sfdisk' not found (util-linux or fdisk package of your distribution)."
    case ${FZ_GPT_TOOL:-auto} in
        sgdisk) need sgdisk; GPT_TOOL=sgdisk ;;
        sfdisk) GPT_TOOL=sfdisk ;;
        *) if sgdisk_works; then GPT_TOOL=sgdisk
           else
               GPT_TOOL=sfdisk
               command -v sgdisk >/dev/null && warn "the sgdisk of this system does not write correctly to a test disk; the GPT will be written by sfdisk."
           fi ;;
    esac
    echo "  GPT: written by $GPT_TOOL ($("$GPT_TOOL" --version 2>&1 | head -1))"
}

read -r -d '' PY_GPT <<'PY' || true
import json, re, sys
mode = sys.argv[1]
try:
    d = json.load(sys.stdin)["partitiontable"]
except Exception:
    sys.exit(3)
if d.get("label") != "gpt":
    sys.exit(3)
parts = []
for p in d.get("partitions", []):
    n = int(re.search(r"(\d+)$", p["node"]).group(1))
    s = int(p["start"]); z = int(p["size"])
    parts.append((n, s, s + z - 1, p.get("type", "").upper(), p.get("uuid", "").upper(), p.get("name", "")))
parts.sort()
if mode == "rows":
    for r in parts:
        print("\t".join(map(str, r)))
elif mode == "free":   # aligned free blocks, from largest to smallest: START END
    align, minsec = int(sys.argv[2]), int(sys.argv[3])
    first, last = int(d["firstlba"]), int(d["lastlba"])
    cur, gaps = first, []
    for s, e in sorted((r[1], r[2]) for r in parts) + [(last + 1, last + 1)]:
        a = -(-cur // align) * align
        if s - a >= minsec:
            gaps.append((a, s - 1))
        cur = max(cur, e + 1)
    for a, b in sorted(gaps, key=lambda g: g[0] - g[1]):
        print(a, b)
PY
pt_json() { sfdisk --json "$1" 2>/dev/null; }
pt_rows() { pt_json "$1" | python3 -c "$PY_GPT" rows; }   # N START END TYPE UUID NAME (separated by TAB)
pt_free() {   # pt_free DISK: free blocks of 1 GiB or more, aligned to 1 MiB
    local ss; ss=$(blockdev --getss "$1" 2>/dev/null || echo 512)
    pt_json "$1" | python3 -c "$PY_GPT" free $(( 1048576 / ss )) $(( 1073741824 / ss ))
}
pt_table_len() { sfdisk --dump "$1" 2>/dev/null | sed -n 's/^table-length: *//p'; }
esp_numbers() { pt_rows "$1" | awk -F'\t' -v t="$T_ESP" '$4 == t { print $1 }'; }
esp_number() { esp_numbers "$1" | head -1; }   # first EFI partition of the disk (empty: it has none)

# Writing. sfdisk neither re-reads the table nor tells the kernel (--no-reread --no-tell-kernel): the disk may hold the
# system in use. The caller tells the kernel with partx afterwards (pt_kernel).
SF=(sfdisk -q --no-reread --no-tell-kernel)
pt_new() {   # pt_new DISK N START END TYPE NAME
    if [[ $GPT_TOOL == sgdisk ]]; then
        sgdisk -n"$2":"$3":"$4" -t"$2":"$5" -c"$2":"$6" "$1" >/dev/null
    else
        printf 'start=%s, size=%s, type=%s, name="%s"\n' "$3" $(( $4 - $3 + 1 )) "$5" "$6" \
            | "${SF[@]}" --wipe never --wipe-partitions never -N "$2" "$1" >/dev/null 2>&1
    fi
}
pt_del() {   # pt_del DISK N
    if [[ $GPT_TOOL == sgdisk ]]; then sgdisk -d"$2" "$1" >/dev/null
    else "${SF[@]}" --delete "$1" "$2" >/dev/null; fi
}
pt_set() {   # pt_set DISK N TYPE NAME: changes type and name, keeps start, end and UUID
    if [[ $GPT_TOOL == sgdisk ]]; then sgdisk -t"$2":"$3" -c"$2":"$4" "$1" >/dev/null
    else "${SF[@]}" --part-type "$1" "$2" "$3" >/dev/null && "${SF[@]}" --part-label "$1" "$2" "$4" >/dev/null; fi
}
pt_verify() {   # pt_verify DISK: 0 when the table has no problem
    local a
    if [[ $GPT_TOOL == sgdisk ]]; then a=$(sgdisk -v "$1" 2>&1 || true); [[ $a == *'No problems found'* ]]
    else sfdisk --verify "$1" >/dev/null 2>&1; fi
}
pt_print() { LC_ALL=C sfdisk -l "$1" 2>/dev/null | sed -n '/^Device/,$p'; }
pt_kernel() {   # pt_kernel DISK N...: the kernel forgets partitions N and re-reads the disk
    local n
    for n in "${@:2}"; do partx -d --nr "$n" "$1" 2>/dev/null || true; done
    partx -a "$1" 2>/dev/null || true
    partx -u "$1" 2>/dev/null || true
    udevadm settle
}

# Copy of the GPT before changing the disk. The copy is checked: the file exists here, is not empty and, restored on a
# test disk of the same size, gives the same partitions. Otherwise the installer stops.
GPT_BAK=''; GPT_RESTORE=''
pt_backup() {   # pt_backup DISK
    local t=$1 ss img rc=0
    mkdir -p "$WORKDIR"
    GPT_BAK=$WORKDIR/gpt-$(basename "$t")-$(date +%Y%m%d-%H%M%S)
    if [[ $GPT_TOOL == sgdisk ]]; then
        GPT_BAK+=.bin; sgdisk --backup="$GPT_BAK" "$t" >/dev/null 2>&1 || rc=$?
        GPT_RESTORE="sgdisk --load-backup=$GPT_BAK $t"
    else
        GPT_BAK+=.sfdisk; sfdisk --dump "$t" > "$GPT_BAK" 2>/dev/null || rc=$?
        GPT_RESTORE="sfdisk --no-reread $t < $GPT_BAK"
    fi
    (( rc == 0 )) || die "could not save the GPT ($GPT_TOOL exited with $rc); nothing was changed."
    [[ -s $GPT_BAK ]] || die "$GPT_TOOL finished without an error, but the copy of the GPT did not appear in $GPT_BAK; nothing was changed."
    ss=$(blockdev --getss "$t" 2>/dev/null || echo 512)
    if [[ $ss == 512 ]]; then
        img=$(mktemp --suffix=.img "$WORKDIR/gpt-check.XXXXXX")
        truncate -s "$(size_bytes "$t")" "$img"
        if [[ $GPT_TOOL == sgdisk ]]; then sgdisk --load-backup="$GPT_BAK" "$img" >/dev/null 2>&1 || true
        else sfdisk -q "$img" < "$GPT_BAK" >/dev/null 2>&1 || true; fi
        [[ $(pt_rows "$img") == "$(pt_rows "$t")" ]] || { rm -f "$img"; die "the copy of the GPT in $GPT_BAK does not restore the same partitions; nothing was changed."; }
        rm -f "$img"
        echo "  Copy of the GPT: $GPT_BAK (restored on a test disk: same partitions)"
    else
        echo "  Copy of the GPT: $GPT_BAK"
    fi
}

# Your own EFI, or one generated with "Hide the NVMe": the class-code FFFFFFFF entry in DeviceProperties takes the internal
# disk out of macOS's sight (see fzmac_hw.py, option --hide-nvme). With macOS going to the internal disk it has to go.
unhide_internal() {   # unhide_internal CONFIG.plist [apply]: lists the entries; with "apply", removes them
    python3 - "$1" "${2:-}" <<'PY'
import plistlib, sys
path, apply = sys.argv[1], sys.argv[2] == "apply"
with open(path, "rb") as f:
    cfg = plistlib.load(f)
add = cfg.get("DeviceProperties", {}).get("Add", {})
hidden = [k for k, v in add.items() if isinstance(v, dict) and v.get("class-code") == bytes.fromhex("FFFFFFFF")]
for k in hidden:
    print(k)
    if apply:
        del add[k]["class-code"]
        if not add[k]:
            del add[k]
if apply and hidden:
    with open(path, "wb") as f:
        plistlib.dump(cfg, f)
PY
}

# Firmware boot option for the OpenCore of an EFI partition. The current boot order is kept and the new option goes
# at the end; if the same option already exists (installer run again), it is reused.
OC_BOOT_LABEL='OpenCore macOS'
OC_BOOT_NUM=''
boot_numbers() { sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\)[* ].*/\1/p'; }
register_oc_option() {   # register_oc_option DISK EFI_PARTITION_N
    local order uuid cur before
    OC_BOOT_NUM=''
    if [[ ! -d ${FZ_EFIVARS_DIR:-/sys/firmware/efi} ]] || ! command -v efibootmgr >/dev/null; then
        warn "no access to the firmware variables (not a UEFI boot, or efibootmgr is missing): the boot option was not created."
        echo "  Create it later, with the system started in UEFI mode:"
        echo "    efibootmgr -c -d $1 -p $2 -L \"$OC_BOOT_LABEL\" -l '\\EFI\\OC\\OpenCore.efi'"
        return 0
    fi
    uuid=$(lsblk -dno PARTUUID "$(part_dev "$1" "$2")" 2>/dev/null || true)
    [[ -n $uuid ]] || uuid=$(blkid -p -s PART_ENTRY_UUID -o value "$(part_dev "$1" "$2")" 2>/dev/null || true)
    cur=$(efibootmgr -v 2>/dev/null || efibootmgr)
    if [[ -n $uuid ]]; then
        OC_BOOT_NUM=$(grep -i -F "$uuid" <<<"$cur" | grep -i -F '\EFI\OC\OpenCore.efi' \
            | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\).*/\1/p' | head -1 || true)
    fi
    if [[ -n $OC_BOOT_NUM ]]; then
        echo "  Boot option Boot$OC_BOOT_NUM already points to the OpenCore of this partition: kept."
        return 0
    fi
    order=$(sed -n 's/^BootOrder: //p' <<<"$cur")
    before=$(boot_numbers <<<"$cur")
    efibootmgr -c -d "$1" -p "$2" -L "$OC_BOOT_LABEL" -l '\EFI\OC\OpenCore.efi' >/dev/null \
        || { warn "the firmware refused the boot option; OpenCore is written and the option can be created later."; return 0; }
    # the number of the new option is the one that did not exist before (another option may have the same name, from another disk)
    OC_BOOT_NUM=$(efibootmgr | boot_numbers | grep -vxF -f <(printf '%s\n' "$before") | head -1 || true)
    # efibootmgr -c puts the new option first; restore the original order and put the new one at the end
    if [[ -n $order && -n $OC_BOOT_NUM ]]; then
        efibootmgr -o "$order,$OC_BOOT_NUM" >/dev/null
    fi
    info "Option '$OC_BOOT_LABEL' (Boot${OC_BOOT_NUM:-?}) created at the end of the boot order; the current system is still first."
    efibootmgr | grep -E "^BootOrder|$OC_BOOT_LABEL" || true
}

# Writes the prepared EFI/OC folder to the EFI partition that the disk already has. Only EFI/OC is written. Before any
# write the whole EFI partition is copied to the work folder and the copy is checked. EFI/OC is only swapped
# after the new folder is checked.
ESP_DEV=''; ESP_MNT=''; ESP_OWN_MOUNT=0; ESP_OLD_BAK=''; ESP_FULL_BAK=''
esp_open() {   # esp_open DISK N: mounts (or finds mounted) the EFI partition; sets ESP_DEV and ESP_MNT
    ESP_DEV=$(part_dev "$1" "$2")
    [[ -b $ESP_DEV ]] || die "EFI partition $ESP_DEV not found."
    [[ $(blkid -p -s TYPE -o value "$ESP_DEV" 2>/dev/null || lsblk -dno FSTYPE "$ESP_DEV") == vfat ]] \
        || die "$ESP_DEV is not FAT; not writing to it."
    ESP_MNT=$(findmnt -nro TARGET -S "$ESP_DEV" | head -1 || true)
    ESP_OWN_MOUNT=0
    if [[ -z $ESP_MNT ]]; then
        mount_tmp "$ESP_DEV"; ESP_MNT=$MNT; ESP_OWN_MOUNT=1
    elif findmnt -nro OPTIONS -S "$ESP_DEV" | head -1 | tr ',' '\n' | grep -qx ro; then
        die "$ESP_DEV is mounted read-only at $ESP_MNT; OpenCore cannot be written to it. Nothing was changed."
    fi
}
esp_close() {
    sync
    if (( ESP_OWN_MOUNT )); then umount "$ESP_MNT"; ESP_OWN_MOUNT=0; fi
}
esp_plan() {   # esp_plan: checks the space before any write; changes nothing
    local need_mib avail_mib old_mib=0 used_mib work_mib
    need_mib=$(( $(du -sm "$STAGED_EFI/EFI/OC" | cut -f1) + 8 ))
    avail_mib=$(( $(df -Pk "$ESP_MNT" | awk 'NR==2 {print $4}') / 1024 ))
    echo
    echo "Existing EFI partition: $ESP_DEV, mounted at $ESP_MNT, ${avail_mib} MiB free."
    echo "  The prepared OpenCore takes ${need_mib} MiB and goes to the EFI/OC folder."
    if [[ -e $ESP_MNT/EFI/OC ]]; then
        old_mib=$(du -sm "$ESP_MNT/EFI/OC" | cut -f1)
        echo "  It already has an EFI/OC (${old_mib} MiB): it is kept in the copy of the partition and replaced with the new one."
    fi
    # the new folder is written next to the old one and only then swapped: both have to fit at the same time
    (( avail_mib >= need_mib )) \
        || die "does not fit: $(( need_mib - avail_mib )) MiB of free space missing on $ESP_DEV. Nothing was changed."
    used_mib=$(du -sm "$ESP_MNT" | cut -f1)
    mkdir -p "$WORKDIR"
    work_mib=$(( $(df -Pk "$WORKDIR" | awk 'NR==2 {print $4}') / 1024 ))
    (( work_mib >= used_mib + 16 )) \
        || die "the copy of the EFI partition (${used_mib} MiB) does not fit in $WORKDIR (${work_mib} MiB free). Point FZ_WORKDIR to another folder. Nothing was changed."
    echo "  Before writing, the whole EFI partition (${used_mib} MiB) is copied to $WORKDIR and the copy is checked."
    echo "  The other folders of the partition (EFI/BOOT and the installed system's) are not changed."
}
esp_write() {   # esp_write: writes EFI/OC to the open EFI partition and checks it
    local new=$ESP_MNT/EFI/OC.fznew f sp
    ESP_FULL_BAK=$WORKDIR/efi-before-$(basename "$ESP_DEV")-$(date +%Y%m%d-%H%M%S)
    info "Copying the whole EFI partition to $ESP_FULL_BAK ..."
    mkdir -p "$ESP_FULL_BAK"
    cp -r "$ESP_MNT/." "$ESP_FULL_BAK/" || die "the copy of the EFI partition failed. Nothing was changed."
    diff -rq "$ESP_MNT" "$ESP_FULL_BAK" >/dev/null || die "the copy of the EFI partition does not match the original. Nothing was changed."
    echo "  Copy checked: $(cd "$ESP_FULL_BAK" && find . -type f | wc -l) files"
    info "Writing OpenCore to $ESP_DEV (EFI/OC folder) ..."
    mkdir -p "$ESP_MNT/EFI"
    rm -rf "$new"
    cp -r "$STAGED_EFI/EFI/OC" "$new" || { rm -rf "$new"; die "the copy to $ESP_DEV failed. The EFI partition is as it was."; }
    sync
    for f in OpenCore.efi config.plist; do
        cmp -s "$STAGED_EFI/EFI/OC/$f" "$new/$f" || { rm -rf "$new"; die "verification: the written $f differs from the prepared one. The EFI partition is as it was."; }
    done
    [[ $(cd "$STAGED_EFI/EFI/OC" && find . -type f | wc -l) == "$(cd "$new" && find . -type f | wc -l)" ]] \
        || { rm -rf "$new"; die "verification: files are missing in the copy. The EFI partition is as it was."; }
    if [[ -e $ESP_MNT/EFI/OC ]]; then
        ESP_OLD_BAK=$ESP_FULL_BAK/EFI/OC
        rm -rf "$ESP_MNT/EFI/OC"
        echo "  Previous EFI/OC kept in $ESP_OLD_BAK"
    fi
    mv "$new" "$ESP_MNT/EFI/OC"
    sync
    sp=$(read_scanpolicy "$ESP_MNT/EFI/OC/config.plist")
    echo "  EFI/OC: OpenCore.efi and config.plist match the prepared ones, ScanPolicy=$sp"
}

gib() { awk -v s="$1" -v b="$2" 'BEGIN { printf "%.1f GiB", s * b / 1073741824 }'; }   # gib SECTORS BYTES_PER_SECTOR

part_content() {   # part_content DEV: what the partition holds (empty: no signature, unformatted partition)
    local out rc=0 ty lb pt
    out=$(blkid -p -o export "$1" 2>/dev/null) || rc=$?
    (( rc == 2 )) && return 0
    (( rc == 0 )) || { echo "content not identified (blkid exited with $rc)"; return 0; }
    ty=$(sed -n 's/^TYPE=//p' <<<"$out"); lb=$(sed -n 's/^LABEL=//p' <<<"$out"); pt=$(sed -n 's/^PTTYPE=//p' <<<"$out")
    if [[ -n $ty ]]; then echo "$ty${lb:+ \"$lb\"}"
    elif [[ -n $pt ]]; then echo "$pt partition table"; fi   # only the data of the GPT entry: unformatted partition
}
part_busy() {   # part_busy DEV: prints the reason and returns 0 when the partition is in use
    local d k
    d=$(readlink -f "$1"); k=$(basename "$d")
    if [[ -n $(lsblk -nro MOUNTPOINT "$d" 2>/dev/null | tr -d '[:space:]') ]] || findmnt -rn -S "$d" >/dev/null 2>&1; then
        echo "mounted at $( (findmnt -rno TARGET -S "$d" 2>/dev/null || lsblk -nro MOUNTPOINT "$d") | grep . | head -1), in use"; return 0
    fi
    if awk -v d="$d" '$1 == d { f = 1 } END { exit !f }' /proc/swaps 2>/dev/null; then echo "active swap, in use"; return 0; fi
    if [[ -n $(ls -A "/sys/class/block/$k/holders" 2>/dev/null) ]]; then echo "in use (LVM, RAID or encryption)"; return 0; fi
    return 1
}
confirm_part_erase() {   # confirm_part_erase DEV CONTENT
    local a
    echo
    warn "$1 has $2. Using this partition as the destination erases everything on it."
    read -r -p "Type the exact path ($1) to use this partition: " a || die "input closed."
    [[ $a == "$1" ]] || die "the confirmation does not match; nothing was changed."
}
pick_dest() {   # pick_dest VAR "question": number from the list of destinations -> index
    local __pv=$1 __n
    while :; do
        ask __n "$2" 1
        if [[ $__n =~ ^[0-9]+$ ]] && (( __n >= 1 && __n <= ${#C_KIND[@]} )); then printf -v "$__pv" '%s' $(( __n - 1 )); return; fi
        warn "choose a number from 1 to ${#C_KIND[@]}."
    done
}

# Destinations: the free blocks of the GPT (1 GiB or more) and the partitions that are not in use, including the ones
# created in cfdisk/gparted and not formatted (no file system signature). The EFI partition, reserved ones (MSR, BIOS boot,
# Windows recovery, swap, LVM, RAID, LUKS) and mounted partitions are left out. A partition with a file system is listed,
# with a warning, and is only used after the user types its path.
mode_free() {
    local t type id ss al rows a n s e ty nm c p d i blocked='' esp_n='' with_rec=1 with_oc=0 mac_gib=rest
    local used_n max_n maxn rec_min mi ri=-1 r_mode=none r_start=0 r_end=0 r_part='' m_start m_end m_part=''
    local mac_s mac_e mac_n=0 rec_n=0 mac_inplace=0 del_n='' reuse='' after old avail rec_desc
    local -a C_KIND=() C_START=() C_END=() C_NUM=() C_DESC=() C_DATA=() disks=() nums=() touched=()
    need mkfs.vfat partx blkid blockdev udevadm python3 sha256sum wipefs
    gpt_tool
    echo
    echo "Disks:"
    mapfile -t disks < <(lsblk -dpno NAME -e 1,7,11 | grep -v "^/dev/zram")
    for i in "${!disks[@]}"; do printf '  %d) %s\n' $(( i + 1 )) "$(lsblk -dpno NAME,SIZE,TRAN,MODEL "${disks[i]}")"; done
    echo
    d=''; (( ${#disks[@]} == 1 )) && d=1
    ask a "Disk where macOS goes (number from the list or path, e.g. /dev/nvme0n1)" "$d"
    if [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#disks[@]} )); then a=${disks[a-1]}; fi
    t=$(readlink -f "$a")
    [[ -b $t ]] || die "$a is not a block device."
    type=$(lsblk -dno TYPE "$t")
    if [[ $type != disk ]]; then
        [[ $ALLOW_VIRTUAL == 1 && $type =~ ^(loop|lvm)$ ]] || die "$t is $type; choose the whole disk."
    fi
    rows=$(pt_rows "$t") || die "$t has no GPT; this mode only works on a GPT disk."
    id=$(disk_identity "$t")
    ss=$(blockdev --getss "$t"); al=$(( 1048576 / ss ))

    echo
    echo "Current table of $t:"
    while IFS=$'\t' read -r n s e ty _ nm; do
        [[ -n $n ]] || continue
        p=$(part_dev "$t" "$n")
        printf '  %-3s %-16s %11s  %-20s %s\n' "$n" "$(basename "$p")" "$(gib $(( e - s + 1 )) "$ss")" "${nm:-(no name)}" "$(part_content "$p")"
    done <<<"$rows"
    used_n=$(grep -c . <<<"$rows" || true)
    max_n=$(pt_table_len "$t"); max_n=${max_n:-128}
    echo "GPT: $used_n of $max_n partitions in use. The table has room for the new partitions; what limits them is the free space."

    while read -r s e; do
        [[ -n $s ]] || continue
        C_KIND+=(free); C_START+=("$s"); C_END+=("$e"); C_NUM+=(''); C_DATA+=('')
        C_DESC+=("free space (sectors $s to $e)")
    done < <(pt_free "$t")
    while IFS=$'\t' read -r n s e ty _ nm; do
        [[ -n $n ]] || continue
        p=$(part_dev "$t" "$n")
        if [[ $ty == "$T_ESP" ]]; then blocked+="  $p: EFI partition (can receive only OpenCore, further below)"$'\n'; continue; fi
        if [[ " $T_RESERVED " == *" $ty "* ]]; then blocked+="  $p: reserved by the system (type $ty)"$'\n'; continue; fi
        if c=$(part_busy "$p"); then blocked+="  $p: $c"$'\n'; continue; fi
        c=$(part_content "$p")
        C_KIND+=(partition); C_START+=("$s"); C_END+=("$e"); C_NUM+=("$n"); C_DATA+=("$c")
        C_DESC+=("partition $n, $(basename "$p")${nm:+ \"$nm\"}: ${c:-no file system}${c:+ (will be erased)}")
    done <<<"$rows"
    (( ${#C_KIND[@]} )) || die "$t has neither a free block of 1 GiB or more nor a partition that can be used. Nothing was changed."
    echo
    echo "Possible destinations on $t:"
    for i in "${!C_KIND[@]}"; do
        printf '  %d) %11s  %s\n' $(( i + 1 )) "$(gib $(( C_END[i] - C_START[i] + 1 )) "$ss")" "${C_DESC[i]}"
    done
    if [[ -n $blocked ]]; then echo "Cannot be a destination:"; printf '%s' "$blocked"; fi
    if (( ${#C_KIND[@]} == 1 )); then mi=0; echo "macOS destination: 1, the only one in the list."
    else echo; pick_dest mi "Destination of the MACOS partition (number from the list)"; fi
    m_start=${C_START[mi]}; m_end=${C_END[mi]}; m_part=${C_NUM[mi]}
    [[ -n ${C_DATA[mi]} ]] && confirm_part_erase "$(part_dev "$t" "$m_part")" "${C_DATA[mi]}"

    echo
    echo "What to create:"
    echo "  1) CATREC (Apple recovery and tools) + MACOS: the disk is complete, it installs and starts macOS on its own."
    echo "     This is the recommended way; if in doubt, press Enter."
    echo "  2) Only MACOS: for those who already have the installer on another disk (a macOS that already runs or another CATREC)."
    while :; do ask a "Partitions" "1"; [[ $a =~ ^[12]$ ]] && break; warn "invalid option."; done
    [[ $a == 2 ]] && with_rec=0

    mapfile -t nums < <(esp_numbers "$t")
    if (( ${#nums[@]} > 1 )); then
        echo
        echo "This disk has ${#nums[@]} EFI partitions:"
        for i in "${!nums[@]}"; do printf '  %d) %s\n' $(( i + 1 )) "$(part_dev "$t" "${nums[i]}")"; done
        while :; do
            ask a "EFI partition that can receive OpenCore (number from the list)" 1
            [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#nums[@]} )) && break
            warn "invalid option."
        done
        esp_n=${nums[a-1]}
    elif (( ${#nums[@]} == 1 )); then
        esp_n=${nums[0]}
    fi
    if [[ -n $esp_n ]]; then
        echo
        echo "This disk already has an EFI partition ($(part_dev "$t" "$esp_n")). OpenCore:"
        echo "  1) Write OpenCore to that EFI partition, in the EFI/OC folder, with its own option at the end of the boot order."
        echo "     The macOS of this disk then starts without depending on another disk. The boot of the current system does not change."
        echo "  2) Do not write it: OpenCore is still the one on another disk or USB stick."
        while :; do ask a "OpenCore" "1"; [[ $a =~ ^[12]$ ]] && break; warn "invalid option."; done
        [[ $a == 1 ]] && with_oc=1
    fi
    if (( with_oc )); then
        TARGET_INTERNAL=1
        stage_efi
        apply_menu "$STAGED_EFI" manual   # the disk is not USB: the staged menu only scans USB (choose_menu)
        a=$(unhide_internal "$STAGED_EFI/EFI/OC/config.plist")
        if [[ -n $a ]]; then
            echo
            echo "The config.plist of this EFI hides the device below from macOS (class-code FFFFFFFF, option \"Hide the NVMe\"):"
            sed 's/^/  /' <<<"$a"
            echo "With that entry macOS does not see the internal disk, which is now the destination."
            if yesno "Remove that entry in the copy that goes to $t? (the source EFI does not change)" y; then
                unhide_internal "$STAGED_EFI/EFI/OC/config.plist" apply >/dev/null
                echo "  Entry removed."
            else
                warn "kept: the macOS started by this OpenCore will not see the internal disk."
            fi
        fi
        esp_open "$t" "$esp_n"
        esp_plan
        esp_close
    fi

    RECOVERY_BOARD=${RECOVERY_BOARD:-$SEQUOIA_BOARD}; RECOVERY_MLB=${RECOVERY_MLB:-00000000000000000}
    REC_MIB=0
    (( with_rec )) || hostname_unused
    if (( with_rec )); then
        first_boot_setup
        obtain_recovery
        rec_min=$(( $(du -sm "$RECOVERY_DIR" | cut -f1) + 64 ))
        d=$(rec_default "$rec_min")
        r_mode=same
        if (( ${#C_KIND[@]} > 1 )); then
            echo
            echo "Where CATREC goes:  Enter = at the start of the MACOS destination (item $(( mi + 1 )))  |  number = another item of the list"
            while :; do
                ask a "CATREC" "same"
                if [[ $a == same || $a == "$(( mi + 1 ))" ]]; then r_mode=same; break; fi
                if [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#C_KIND[@]} )); then
                    ri=$(( a - 1 ))
                    avail=$(( (C_END[ri] - C_START[ri] + 1) * ss / 1048576 ))
                    if (( avail < rec_min )); then warn "item $a has ${avail} MiB; the recovery needs ${rec_min} MiB."; continue; fi
                    r_mode=${C_KIND[ri]}
                    break
                fi
                warn "invalid answer."
            done
        fi
        case $r_mode in
            partition)
                [[ -n ${C_DATA[ri]} ]] && confirm_part_erase "$(part_dev "$t" "${C_NUM[ri]}")" "${C_DATA[ri]}"
                r_start=${C_START[ri]}; r_end=${C_END[ri]}; r_part=${C_NUM[ri]}
                REC_MIB=$(( (r_end - r_start + 1) * ss / 1048576 ))
                echo "  CATREC: the whole partition $r_part, ${REC_MIB} MiB." ;;
            free)
                avail=$(( (C_END[ri] - C_START[ri] + 1) * ss / 1048576 ))
                (( d > avail )) && d=$avail
                while :; do
                    number REC_MIB "CATREC partition, recovery (MiB)" "$d" "$rec_min"
                    (( REC_MIB <= avail )) && break
                    warn "does not fit: item $(( ri + 1 )) has ${avail} MiB."
                done
                r_start=${C_START[ri]} ;;
            same)
                echo
                number REC_MIB "CATREC partition, recovery (MiB)" "$d" "$rec_min"
                r_start=$m_start ;;
        esac
        [[ $r_mode == partition ]] || r_end=$(( r_start + REC_MIB * 1048576 / ss - 1 ))
    fi

    if [[ $r_mode == same ]]; then mac_s=$(( (r_end / al + 1) * al )); else mac_s=$m_start; fi
    (( mac_s + al < m_end )) || die "the MACOS destination does not hold CATREC (${REC_MIB} MiB) and macOS. Nothing was changed."
    avail=$(( (m_end - mac_s + 1) * ss / 1073741824 ))
    echo
    if [[ -n $m_part && $r_mode != same ]]; then
        echo "MACOS: the whole partition $m_part, $(gib $(( m_end - mac_s + 1 )) "$ss")."
        if (( avail < MIN_MAC_GIB )); then
            warn "the project only tested with ${MIN_MAC_GIB} GiB or more; Apple's installer may ask for more space."
            yesno "Use it anyway?" n || die "nothing was changed."
        fi
    else
        echo "$avail GiB left for macOS.  Enter = use all the rest  |  N = size in GiB"
        while :; do
            ask mac_gib "MACOS partition (GiB)" "rest"
            if [[ $mac_gib == rest ]]; then
                (( avail >= MIN_MAC_GIB )) && break
                warn "the rest has $avail GiB. The project only tested with ${MIN_MAC_GIB} GiB or more; Apple's installer may ask for more space."
                yesno "Try anyway?" n && break
            elif [[ $mac_gib =~ ^[1-9][0-9]*$ ]]; then
                if (( mac_gib > avail )); then warn "does not fit: maximum of $avail GiB."
                elif (( mac_gib < MIN_MAC_GIB )); then
                    warn "the project only tested with ${MIN_MAC_GIB} GiB or more; Apple's installer may ask for more space."
                    yesno "Try with ${mac_gib} GiB anyway?" n && break
                else break; fi
            else
                warn "invalid answer."
            fi
        done
    fi
    if [[ $mac_gib == rest ]]; then mac_e=$m_end; else mac_e=$(( mac_s + mac_gib * 1073741824 / ss - 1 )); fi

    # numbers: an existing partition used whole and with no size change keeps its number, UUID and limits (only type and
    # name change); a partition that is split leaves the table and its number goes to the first new one.
    maxn=$(awk -F'\t' 'NF { print $1 }' <<<"$rows" | sort -n | tail -1); maxn=${maxn:-0}
    if [[ -n $m_part ]]; then
        if [[ $r_mode != same && $mac_gib == rest ]]; then mac_inplace=1; mac_n=$m_part
        else del_n=$m_part; reuse=$m_part; fi
    fi
    if (( with_rec )); then
        if [[ $r_mode == partition ]]; then rec_n=$r_part
        elif [[ -n $reuse ]]; then rec_n=$reuse; reuse=''
        else maxn=$(( maxn + 1 )); rec_n=$maxn; fi
    fi
    if (( ! mac_inplace )); then
        if [[ -n $reuse ]]; then mac_n=$reuse; reuse=''
        else maxn=$(( maxn + 1 )); mac_n=$maxn; fi
    fi
    (( maxn <= max_n )) || die "the GPT of $t has $max_n entries and the plan needs entry $maxn. Nothing was changed."
    touched=()
    [[ -n $del_n ]] && touched+=("$del_n")
    (( with_rec )) && [[ $rec_n != "$del_n" ]] && touched+=("$rec_n")
    [[ $mac_n != "$del_n" ]] && touched+=("$mac_n")

    echo
    echo "Plan for $t (the other partitions do not change):"
    [[ -n $del_n ]] && echo "  $del_n  the existing partition leaves the table; its space receives the partitions below"
    if (( with_rec )); then
        if [[ $r_mode == partition ]]; then rec_desc="the existing partition $rec_n, formatted"; else rec_desc="new, sectors $r_start to $r_end"; fi
        echo "  $rec_n  CATREC  FAT32  ${REC_MIB} MiB, $rec_desc; Apple recovery ($RECOVERY_DIR)"
    fi
    if (( mac_inplace )); then echo "  $mac_n  MACOS   unformatted, $(gib $(( mac_e - mac_s + 1 )) "$ss"), the existing partition $mac_n; macOS formats it as APFS"
    else echo "  $mac_n  MACOS   unformatted, $(gib $(( mac_e - mac_s + 1 )) "$ss"), sectors $mac_s to $mac_e; macOS formats it as APFS"; fi
    (( with_oc )) && echo "  $esp_n  EFI     already exists: receives only the EFI/OC folder (OpenCore) and a boot option at the end of the order"
    pt_backup "$t"
    echo
    read -r -p "Type the exact path ($t) to write this plan: " a || die "input closed."
    [[ $a == "$t" ]] || die "the confirmation does not match; nothing was changed."
    [[ $(disk_identity "$t") == "$id" ]] || die "$t changed since it was chosen (disk swapped?); nothing was changed."
    [[ $(pt_rows "$t") == "$rows" ]] || die "the table of $t changed since it was chosen; nothing was changed."
    for n in "${touched[@]}"; do
        p=$(part_dev "$t" "$n")
        [[ -b $p ]] || continue
        if c=$(part_busy "$p"); then die "$p is now $c; nothing was changed."; fi
    done

    info "Writing the GPT ($GPT_TOOL) ..."
    if [[ -n $del_n ]]; then pt_del "$t" "$del_n" || die "could not remove partition $del_n. Restore the table with: $GPT_RESTORE"; fi
    if (( with_rec )); then
        if [[ $r_mode == partition ]]; then pt_set "$t" "$rec_n" "$T_BASIC" CATREC
        else pt_new "$t" "$rec_n" "$r_start" "$r_end" "$T_BASIC" CATREC; fi \
            || die "could not write the CATREC partition. Restore the table with: $GPT_RESTORE"
    fi
    if (( mac_inplace )); then pt_set "$t" "$mac_n" "$T_HFS" MACOS
    else pt_new "$t" "$mac_n" "$mac_s" "$mac_e" "$T_HFS" MACOS; fi \
        || die "could not write the MACOS partition. Restore the table with: $GPT_RESTORE"
    after=$(pt_rows "$t")
    while IFS= read -r old; do
        [[ -n $old ]] || continue
        [[ " ${touched[*]} " == *" ${old%%$'\t'*} "* ]] && continue
        grep -qxF "$old" <<<"$after" || die "partition '${old%%$'\t'*}' changed. Restore the table with: $GPT_RESTORE"
    done <<<"$rows"
    echo "  Partitions that are not part of the plan: same as before"
    (( ! with_rec )) || [[ $(awk -F'\t' -v n="$rec_n" '$1 == n { print $2, $3, $4 }' <<<"$after") == "$r_start $r_end $T_BASIC" ]] \
        || die "the CATREC partition did not end up as planned. Restore the table with: $GPT_RESTORE"
    [[ $(awk -F'\t' -v n="$mac_n" '$1 == n { print $2, $3, $4 }' <<<"$after") == "$mac_s $mac_e $T_HFS" ]] \
        || die "the MACOS partition did not end up as planned. Restore the table with: $GPT_RESTORE"
    pt_verify "$t" || die "verification: the GPT has problems. Restore it with: $GPT_RESTORE"
    echo "  GPT: no problems"
    pt_kernel "$t" "${touched[@]}"
    for n in $rec_n $mac_n; do
        (( n )) || continue
        p=$(part_dev "$t" "$n")
        wait_part "$p"
        s=$(awk -F'\t' -v n="$n" '$1 == n { print $3 - $2 + 1 }' <<<"$after")
        [[ $(blockdev --getsz "$p") == $(( s * ss / 512 )) ]] \
            || die "the kernel still sees $p with the old size. Restart the computer and run option 6 again (the plan is already written), or restore: $GPT_RESTORE"
    done
    p=$(part_dev "$t" "$mac_n")
    wipefs -a -q "$p" 2>/dev/null || true
    dd if=/dev/zero of="$p" bs=1M count=16 conv=fsync status=none

    if (( with_rec )); then
        CATREC_HOME=other; (( with_oc )) && CATREC_HOME=esp
        info "Writing the recovery to the CATREC partition ..."
        p=$(part_dev "$t" "$rec_n")
        wipefs -a -q "$p" 2>/dev/null || true
        mkfs.vfat -F32 -n CATREC "$p" >/dev/null
        mount_tmp "$p"
        copy_mac_tools "$MNT"
        cp -r "$RECOVERY_DIR" "$MNT/com.apple.recovery.boot"
        printf '%s' "$MENU_LABEL" > "$MNT/com.apple.recovery.boot/.contentDetails"
        catrec_readme > "$MNT/README.txt"
        sync; umount "$MNT"
        mount_tmp "$p" ro
        a=$(sha256sum "$RECOVERY_DIR/BaseSystem.dmg" | cut -d' ' -f1)
        b=$(sha256sum "$MNT/com.apple.recovery.boot/BaseSystem.dmg" | cut -d' ' -f1)
        [[ $a == "$b" ]] || die "verification: the written BaseSystem.dmg differs from the original."
        cmp -s "$RECOVERY_DIR/BaseSystem.chunklist" "$MNT/com.apple.recovery.boot/BaseSystem.chunklist" \
            || die "verification: the written chunklist differs from the original."
        echo "  CATREC: BaseSystem.dmg matches, sha256 ${a:0:16}..."
        unmount_all
    fi
    pt_rows "$t" | while IFS=$'\t' read -r n s e _ _ nm; do
        printf '  %-3s %-16s %11s  %s\n' "$n" "$(basename "$(part_dev "$t" "$n")")" "$(gib $(( e - s + 1 )) "$ss")" "${nm:-(no name)}"
    done
    info "Partitions ready on $t."

    if (( with_oc )); then
        esp_open "$t" "$esp_n"
        esp_write
        esp_close
        register_oc_option "$t" "$esp_n"
    fi

    echo
    echo "Next steps (manual installation):"
    if (( with_oc )) && [[ -n $OC_BOOT_NUM ]]; then
        echo "  1. The OpenCore of this disk is in the boot option '$OC_BOOT_LABEL' (Boot$OC_BOOT_NUM), at the end of the order: the current"
        echo "     system still starts first. To enter OpenCore, choose that option in the firmware boot menu"
        echo "     or, from Linux, mark it only for the next boot: efibootmgr -n $OC_BOOT_NUM"
        echo "     The menu of this OpenCore also shows the systems and installers of the other connected disks."
    elif (( with_oc )); then
        echo "  1. The OpenCore of this disk is written in EFI/OC of $(part_dev "$t" "$esp_n"). Create the boot option with the command"
        echo "     shown above and choose it in the firmware boot menu."
        echo "     The menu of this OpenCore also shows the systems and installers of the other connected disks."
    else
        echo "  1. Start from the OpenCore you already use (disk/USB stick). Its config.plist must not hide $t."
    fi
    if (( with_rec )); then
        echo "  2. For the exact version (e.g. 15.8.3), on the macOS that already runs: bash /Volumes/CATREC/fzmac/fzmac-sequoia.command 15.8.3"
        echo "     It downloads Apple's full installer, formats the MACOS partition as APFS and opens the installer."
        echo "  3. Without another macOS: in the OpenCore menu choose \"${MENU_LABEL}\" (CATREC), Disk Utility > MACOS partition > Erase,"
        echo "     APFS, and Reinstall macOS. The recovery installs the newest version that Apple delivers to it."
        echo "  To undo the table (goes back exactly to what it was): $GPT_RESTORE"
    else
        echo "  2. On the macOS that already runs on the other disk, run fzmac-sequoia.command (mac/ folder of this package; on the disk made by"
        echo "     the installer it is in /Volumes/CATREC/fzmac): bash fzmac-sequoia.command 15.8.3"
        echo "     It downloads Apple's full installer, formats the MACOS partition as APFS and opens the installer."
        echo "  3. Or start the recovery of another disk (CATREC), Disk Utility > MACOS partition > Erase, APFS, and Reinstall macOS."
        echo "  To undo the table (goes back exactly to what it was): $GPT_RESTORE"
    fi
    if (( with_oc )); then
        echo "  To remove OpenCore: delete the EFI/OC folder of $(part_dev "$t" "$esp_n")${OC_BOOT_NUM:+ and the boot option (efibootmgr -b $OC_BOOT_NUM -B)}."
        [[ -n $ESP_FULL_BAK ]] && echo "  The EFI partition as it was before is copied in $ESP_FULL_BAK"
    fi
    first_boot_notes
}


# ------------------------------------------------------------------ 2. image
mode_image() {
    local f gib
    need sfdisk mkfs.vfat losetup wipefs udevadm python3 sha256sum
    echo
    ask f "Image file" "$WORKDIR/macos-bootable.img"
    [[ ! -b $f ]] || die "$f is a device; use option 1."
    if [[ -e $f ]]; then yesno "$f already exists. Delete and create it again?" n || die "cancelled."; fi
    number gib "Size of the simulated disk (GiB)" 64 2
    stage_efi
    first_boot_setup
    obtain_recovery
    plan_layout $(( gib * 1073741824 ))
    choose_menu
    yesno "Create the image?" y || die "cancelled."
    mkdir -p "$(dirname "$f")"
    rm -f "$f"; truncate -s "${gib}G" "$f"
    write_bootable "$f"
    info "Image ready: $f (sparse; takes $(du -h "$f" | cut -f1) on disk)"
    first_boot_notes
    offer_boot_test "$f"
}

# ------------------------------------------------------------------ 3. write an image
mode_flash() {
    local f t isz tsz id
    need dd cmp sfdisk blockdev
    gpt_tool
    echo
    ask f "Image to write" "$WORKDIR/macos-bootable.img"
    [[ -f $f ]] || die "$f does not exist."
    pick_disk t
    id=$(disk_identity "$t")
    isz=$(size_bytes "$f"); tsz=$(size_bytes "$t")
    (( isz <= tsz )) || die "the image ($((isz/1073741824)) GiB) is larger than the disk ($((tsz/1073741824)) GiB)."
    confirm_destroy "$TARGET_TYPED" "($((isz/1073741824)) GiB image)"
    recheck_target "$t" "$id"
    [[ $(blockdev --getss "$t") == 512 ]] || die "$t uses a sector size other than 512 bytes; the image does not fit it."
    info "Writing ..."
    dd if="$f" of="$t" bs=4M conv=fsync status=progress
    blockdev --flushbufs "$t"
    info "Verifying byte by byte ..."
    cmp -n "$isz" "$f" "$t" || die "verification: the disk differs from the image."
    echo "  $((isz/1048576)) MiB compared, no difference"
    # the backup copy of the GPT goes to the end of the disk, which may be larger than the image
    if [[ $GPT_TOOL == sgdisk ]]; then sgdisk -e "$t" >/dev/null 2>&1 || true
    else sfdisk -q --relocate gpt-bak-std "$t" >/dev/null 2>&1 || true; fi
    pt_verify "$t" || die "the GPT of the disk has problems."
    [[ -b $t ]] && { blockdev --rereadpt "$t" 2>/dev/null || true; }
    pt_print "$t"
    info "Image written and verified on $t."
    maybe_register_boot "$t"
    offer_boot_test "$t"
    boot_notes
}

# ------------------------------------------------------------------ 4. boot test
offer_boot_test() {
    echo
    if yesno "Test the boot of this target in a VM now?" n; then boot_test "$1"; fi
}

boot_test() {   # boot_test TARGET
    local t=$1 bus snap mem cores vnc d disk reason opts
    qemu_ready
    echo
    echo "How to connect the disk in the VM:"
    echo "  1) USB 3 (simulates an external disk)"
    echo "  2) USB 2"
    echo "  3) SATA (only with the manual menu: in the staged mode OpenCore scans only USB disks)"
    while :; do
        ask bus "Connection" "1"
        [[ $bus =~ ^[1-3]$ ]] && break
        warn "invalid option."
    done
    if yesno "Protect the disk, discarding the writes when the VM is turned off?" y; then snap=1; else snap=0; fi
    if [[ -b $t ]] && (( ! snap )); then
        reason=$(target_problem "$t") || die "$t: $reason"
    fi
    number cores "vCPUs" 4 1
    number mem "Memory (MB)" 8192 2048
    ask vnc "VNC" "0.0.0.0:1"
    d=$WORKDIR/boot-test
    if [[ -f $d/qemu.pid ]] && kill -0 "$(cat "$d/qemu.pid")" 2>/dev/null; then
        die "a test VM is already running (pid $(cat "$d/qemu.pid"))."
    fi
    rm -rf "$d"; mkdir -p "$d"
    opts="if=none,id=ext,format=raw,file=$t"
    if (( snap )); then opts+=",snapshot=on,cache=unsafe"; else opts+=",cache=writeback"; fi
    if [[ $bus == 1 ]]; then
        disk="  -device nec-usb-xhci,id=xhci -drive $opts -device usb-storage,bus=xhci.0,drive=ext,removable=on,bootindex=0 \\"
    elif [[ $bus == 2 ]]; then
        disk="  -drive $opts -device usb-storage,bus=ehci.0,drive=ext,removable=on,bootindex=0 \\"
    else
        disk="  -drive $opts -device ich9-ahci,id=sata -device ide-hd,bus=sata.0,drive=ext,bootindex=0 \\"
    fi
    if [[ -b $t ]] && (( ! snap )); then
        reason=$(target_problem "$t") || die "$t: $reason"
    fi
    write_launcher "$d/run.sh" "$d" fzmac-boot-test "$mem" "$cores" "$vnc" <<<"$disk"
    "$d/run.sh" -daemonize -pidfile "$d/qemu.pid"
    info "Test VM running, pid $(cat "$d/qemu.pid"). VNC at $vnc."
    echo "Turn off: kill \$(cat $d/qemu.pid)"
    echo "Screen:   echo 'screendump /tmp/screen.ppm' | socat - UNIX-CONNECT:$d/monitor.sock"
    next_steps
}

mode_boot_test() {
    local t reason
    echo
    ask t "Disk or image to test" "$WORKDIR/macos-bootable.img"
    [[ -e $t ]] || die "$t does not exist."
    boot_test "$(readlink -f "$t")"
}

# ------------------------------------------------------------------ 5. package for an issue (optional)
ISSUE_TOOL="$(dirname "$(readlink -f "$0")")/fzmac_issue.py"
mode_issue() {   # mode_issue [DISK_OR_IMAGE]
    local t=${1:-} a n=0 line stage note efi=''
    local -a stages=() opt=()
    [[ -f $ISSUE_TOOL ]] || die "fzmac_issue.py not found next to the installer."
    need python3
    echo
    echo "Package to open an issue in the project. It is optional: nothing is sent by itself."
    echo "The package carries the OpenCore logs and the panics written to the EFI partition, config.plist,"
    echo "the hardware profile and the generator plan."
    echo
    python3 "$ISSUE_TOOL" warning
    echo
    echo "  1) Keep the serial numbers (default; it is what the project asks for)"
    echo "  2) Replace the serial numbers with marks (the package helps the analysis less, but does not expose the numbers)"
    echo "  0) Leave without creating anything"
    while :; do ask a "Option" "1"; [[ $a =~ ^[012]$ ]] && break; warn "invalid option."; done
    [[ $a == 0 ]] && { info "Nothing was created."; return 0; }
    [[ $a == 2 ]] && opt+=(--mask)
    echo
    echo "Where does the problem appear?"
    mapfile -t stages < <(python3 "$ISSUE_TOOL" stages)
    for line in "${stages[@]}"; do n=$((n+1)); echo "  $n) $line"; done
    while :; do ask a "Option" "2"; [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#stages[@]} )) && break; warn "invalid option."; done
    stage=${stages[a-1]}
    ask note "Describe in one line what happens (Enter skips)" ""
    if [[ -z $t ]]; then
        ask t "Disk or image prepared by fzmacinstall (Enter = package without the OpenCore logs)" ""
    fi
    if [[ -n $t ]]; then
        [[ -e $t ]] || die "$t does not exist."
        need losetup blockdev udevadm
        # Read-only: the disk is not changed
        attach "$(readlink -f "$t")" -r
        wait_part "${LOOP}p1"
        mount_tmp "${LOOP}p1" ro
        efi=$MNT
        [[ -d $efi/EFI ]] || die "partition 1 of $t has no EFI folder."
        opt+=(--efi "$efi")
    fi
    yesno "Include the hardware profile of this machine, collected now?" y && opt+=(--collect)
    python3 "$ISSUE_TOOL" pack --workdir "$WORKDIR" --stage "$stage" --note "$note" --out "$PWD" "${opt[@]+"${opt[@]}"}"
    unmount_all
}

# ------------------------------------------------------------------ start
usage() {
    cat <<EOF
fzmacinstall.sh $VERSION
Usage: fzmacinstall.sh                     interactive menu (as root)
       fzmacinstall.sh --hostname NAME      the same menu, with the machine name of macOS given here (default: $DEFAULT_HOSTNAME)
       fzmacinstall.sh sshd start|stop|status      on macOS: turns remote access (SSH) on or off, or shows it
       fzmacinstall.sh --menu DEV [staged|manual]  shows or changes the OpenCore menu of a disk already prepared
       fzmacinstall.sh --check-target DEV  only tells whether DEV can be a target; writes nothing
       fzmacinstall.sh --collect > x.json  collects the profile of this machine to generate the EFI on another one
       fzmacinstall.sh --issue [DEV]       builds the diagnostic package and an issue link (optional; only reads the disk)
       fzmacinstall.sh --version | --help
EOF
}

if [[ ${1:-} == --hostname || ${1:-} == --hostname=* ]]; then
    if [[ $1 == --hostname=* ]]; then HOSTNAME_ARG=${1#--hostname=}; shift
    else [[ $# -ge 2 ]] || die "usage: fzmacinstall.sh --hostname NAME"; HOSTNAME_ARG=$2; shift 2; fi
    [[ $# -eq 0 ]] || die "--hostname goes alone, with the menu."
    if reason=$(hostname_problem "$HOSTNAME_ARG"); then die "--hostname: $reason."; fi
fi

case ${1:-} in
    --help|-h)    usage; exit 0 ;;
    --version)    echo "$VERSION"; exit 0 ;;
    --collect)    exec python3 "$HW_TOOL" collect ;;
    --menu)
        [[ $# -ge 2 && $# -le 3 ]] || die "usage: fzmacinstall.sh --menu DISK_OR_IMAGE [staged|manual]"
        [[ $EUID -eq 0 ]] || die "run as root."
        need lsblk findmnt
        switch_menu "$2" "${3:-}"; exit 0 ;;
    --check-target)
        [[ $# -eq 2 ]] || die "give the device."
        [[ $EUID -eq 0 ]] || die "run as root (without root the check of what is in use is incomplete)."
        if reason=$(target_problem "$2"); then echo "OK: $2 can be a target"; exit 0; fi
        echo "REFUSED: $2: $reason"; exit 3 ;;
    --issue)
        [[ $# -le 2 ]] || die "usage: fzmacinstall.sh --issue [DISK_OR_IMAGE]"
        [[ $EUID -eq 0 || $# -eq 1 ]] || die "to read the EFI partition of the disk, run as root."
        mode_issue "${2:-}"; exit 0 ;;
    '') ;;
    *) usage; exit 2 ;;
esac

[[ $EUID -eq 0 ]] || die "run as root."
need lsblk findmnt
echo
echo "${c_ok}== fzmacinstall $VERSION: macOS with Apple recovery + OpenCore ==${c_0}"
echo
echo "  1) Bootable physical or external disk"
echo "  2) Image file (.img)"
echo "  3) Write a ready image to a disk"
echo "  4) Test the boot of a disk or image in a VM"
echo "  5) Build the package to open an issue in the project (optional)"
echo "  6) Disk that already has another system: choose the free space or the partition (even unformatted) for macOS"
echo "  0) Leave"
echo
while :; do
    ask MODE "Option" "1"
    case $MODE in
        1) mode_disk; break ;;
        2) mode_image; break ;;
        3) hostname_unused; mode_flash; break ;;
        4) hostname_unused; mode_boot_test; break ;;
        5) hostname_unused; mode_issue; break ;;
        6) mode_free; break ;;
        0) exit 0 ;;
        *) warn "invalid option." ;;
    esac
done
