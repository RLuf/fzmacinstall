#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# option6.sh: tests option 6 of fzmacinstall.sh (free space of a disk in use) on a disk image.
#
# It builds a 3 GiB disk in a file, with an EFI partition (FAT32, with another system's boot loader) and a system
# partition, and runs the real installer on it, answering the questions through the standard input. It checks:
#   A. only MACOS + OpenCore in the existing EFI: old partitions and EFI files unchanged, EFI/OC written,
#      the entry that hides the internal disk removed from the copy, boot option created at the end of the order,
#      whole EFI partition copied beforehand
#   B. installer run again: previous EFI/OC kept in the copy, boot option reused
#   G. default way, CATREC + MACOS + OpenCore in the existing EFI: the two new partitions, the recovery and the
#      tools in CATREC, EFI/OC written, boot option at the end of the order
#   C. CATREC + MACOS without OpenCore (behavior of v1.13): EFI untouched, firmware not touched
#   D. EFI without space: stops before changing the disk
#   E. no firmware variables: writes OpenCore and shows the command for the boot option
#   F. disk without an EFI partition: does not offer OpenCore
#   H. partition created earlier (cfdisk) and unformatted becomes MACOS, CATREC goes to the chosen free space
#   I. the only unformatted partition is split into CATREC + MACOS
#   J. table written by sfdisk, with the copy of the table checked
#   K. sgdisk that exits with 0 without writing: detected, sfdisk writes the table
#   L. copy of the table that does not appear (sgdisk isolated in another root): stops before changing the disk
#   M. partition with a file system: only used when its path is typed, and the old signature goes away
#   N. first boot: the choice made in the installer (SSH on, no questions) reaches CATREC; without it, SSH=no;
#      the machine name too (default, --hostname, names it refuses)
# The firmware is a fake one: a test efibootmgr keeps the options in a folder. No real disk is touched.
#
# Usage (root):  sudo tests/option6.sh
# In a container without the FAT driver or without udev:  FZ_TEST_NO_FAT=1 replaces FAT with ext4 only in the test;
# without udevadm, the test creates the nodes of the loop partitions.
#
# Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only

set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run as root." >&2; exit 2; }
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT=$ROOT/fzmacinstall.sh
T=$(mktemp -d /var/tmp/fzmac-test6.XXXXXX)
LOOP=''
finish() {
    local rc=$?
    mountpoint -q "$T/m" && umount "$T/m"
    mountpoint -q "$T/sys" && umount "$T/sys"
    if [[ -n $LOOP ]]; then losetup -d "$LOOP" 2>/dev/null || true; rm -f "$LOOP"p[0-9]* 2>/dev/null || true; fi
    rm -rf "$T"
    exit $rc
}
trap finish EXIT

mkdir -p "$T/bin" "$T/m" "$T/sys" "$T/efivars"
export PATH=$T/bin:$PATH FZ_ALLOW_VIRTUAL=1 FZ_WORKDIR=$T/work FZ_EFIVARS_DIR=$T/efivars FZ_TEST_NVRAM=$T/nvram

# fake firmware: same output as efibootmgr (options, BootOrder), kept in $FZ_TEST_NVRAM
cat > "$T/bin/efibootmgr" <<'EOF'
#!/usr/bin/env bash
S=$FZ_TEST_NVRAM
echo "efibootmgr $*" >> "$S/calls"
if [[ ${1:-} == -c ]]; then
    while (( $# )); do case $1 in -d) d=$2; shift ;; -p) p=$2; shift ;; -L) L=$2; shift ;; -l) l=$2; shift ;; esac; shift; done
    if [[ $d =~ [0-9]$ ]]; then part=${d}p$p; else part=$d$p; fi
    u=$(blkid -p -s PART_ENTRY_UUID -o value "$part")
    printf 'Boot0000* %s\tHD(%s,GPT,%s,0x800,0x96000)/%s\n' "$L" "$p" "$u" "$l" >> "$S/entries"
    echo "0000,$(cat "$S/order")" > "$S/order"
elif [[ ${1:-} == -o ]]; then
    echo "$2" > "$S/order"
fi
echo "BootCurrent: 0003"; echo "BootOrder: $(cat "$S/order")"; sort "$S/entries"
EOF
chmod +x "$T/bin/efibootmgr"
nvram_reset() {
    rm -rf "$FZ_TEST_NVRAM"; mkdir -p "$FZ_TEST_NVRAM"
    echo "2001,0003,0001" > "$FZ_TEST_NVRAM/order"
    # Boot0001 has the same name as the installer's option, but is on another disk: it must not be mistaken for the new one
    printf 'Boot0001* OpenCore macOS\tHD(1,GPT,11111111-2222-3333-4444-555555555555,0x800,0x96000)/\\EFI\\BOOT\\BOOTx64.efi\nBoot0003* Linux\tHD(1,GPT,aaaaaaaa-0000-0000-0000-000000000000,0x800,0x96000)/\\EFI\\linux\\grubx64.efi\nBoot2001* EFI USB Device\tRC\n' > "$FZ_TEST_NVRAM/entries"
    : > "$FZ_TEST_NVRAM/calls"
}

MKFS_ESP=(mkfs.vfat -F32 -n EFI)
if [[ ${FZ_TEST_NO_FAT:-0} == 1 ]]; then
    REAL_BLKID=$(command -v blkid); REAL_MKFS=$(command -v mkfs.ext4)
    MKFS_ESP=("$REAL_MKFS" -q -F)
    printf '#!/usr/bin/env bash\nout=$(%s "$@"); rc=$?\nif [[ " $* " == *" TYPE "* && $out == ext4 ]]; then echo vfat; exit 0; fi\n[[ -n $out ]] && echo "$out"; exit $rc\n' "$REAL_BLKID" > "$T/bin/blkid"
    printf '#!/usr/bin/env bash\nexec %s -q -F "${@: -1}"\n' "$REAL_MKFS" > "$T/bin/mkfs.vfat"
    chmod +x "$T/bin/blkid" "$T/bin/mkfs.vfat"
fi
if ! command -v udevadm >/dev/null; then
    cat > "$T/bin/udevadm" <<'EOF'
#!/usr/bin/env bash
for d in /sys/block/loop*/loop*p*; do
    [[ -e $d/dev ]] || continue
    n=/dev/$(basename "$d"); IFS=: read -r ma mi < "$d/dev"
    # the node number changes when the partition goes away and comes back (partx -d / -a): the old node is made again
    if [[ -b $n && $(stat -c '%t:%T' "$n") != "$(printf '%x:%x' "$ma" "$mi")" ]]; then rm -f "$n"; fi
    [[ -b $n ]] || mknod "$n" b "$ma" "$mi"
done
for n in /dev/loop*p*; do [[ -b $n && ! -e /sys/class/block/$(basename "$n") ]] && rm -f "$n"; done
exit 0
EOF
    chmod +x "$T/bin/udevadm"
fi

new_disk() {   # new_disk [EFI_MiB]: 3 GiB disk with EFI + system and ~2 GiB free
    local efi_mib=${1:-300}
    mountpoint -q "$T/m" && umount "$T/m"
    mountpoint -q "$T/sys" && umount "$T/sys"
    if [[ -n $LOOP ]]; then losetup -d "$LOOP"; rm -f "$LOOP"p[0-9]* 2>/dev/null || true; fi
    rm -f "$T/d.img"; truncate -s 3G "$T/d.img"
    sgdisk -o "$T/d.img" >/dev/null
    sgdisk -n1:0:+"${efi_mib}"M -t1:ef00 -c1:"EFI System Partition" -n2:0:+500M -t2:8300 -c2:SYSTEM "$T/d.img" >/dev/null
    LOOP=$(losetup -fP --show "$T/d.img")
    partx -a "$LOOP" 2>/dev/null || true; udevadm settle
    "${MKFS_ESP[@]}" "${LOOP}p1" >/dev/null
    mount "${LOOP}p1" "$T/m"
    mkdir -p "$T/m/EFI/BOOT" "$T/m/EFI/linux"
    echo default-loader > "$T/m/EFI/BOOT/BOOTx64.efi"; echo grub > "$T/m/EFI/linux/grubx64.efi"
    (cd "$T/m" && find EFI -type f | sort | xargs sha256sum) > "$T/esp-before.sha"
    umount "$T/m"
    # partition 2 is the system in use: formatted and mounted, like the Linux that the installer runs from
    mkfs.ext4 -q -F "${LOOP}p2" >/dev/null
    mount "${LOOP}p2" "$T/sys"
    sgdisk -i 2 "$LOOP" | grep -E 'unique GUID|First sector|Last sector' > "$T/p2-before.txt"
    rm -rf "$FZ_WORKDIR"; nvram_reset
}

# Source EFI (profile 4, "Your own EFI folder"): hides a device, as the option "Hide the NVMe" does
mkdir -p "$T/src/EFI/OC/Kexts/Lilu.kext/Contents" "$T/src/EFI/OC/Drivers" "$T/src/EFI/BOOT"
head -c 300000 /dev/urandom > "$T/src/EFI/OC/OpenCore.efi"
echo boot > "$T/src/EFI/BOOT/BOOTx64.efi"; echo k > "$T/src/EFI/OC/Kexts/Lilu.kext/Contents/Info.plist"
echo d > "$T/src/EFI/OC/Drivers/OpenRuntime.efi"; echo Disabled > "$T/src/EFI/OC/.contentVisibility"
python3 - "$T/src/EFI/OC/config.plist" <<'PY'
import plistlib, sys
cfg = {"Misc": {"Security": {"ScanPolicy": 17760515},
                "Boot": {"PickerMode": "External", "HideAuxiliary": True, "Timeout": 5, "ShowPicker": False,
                         "PollAppleHotKeys": False},
                "Tools": []},
       "DeviceProperties": {"Add": {"PciRoot(0x0)/Pci(0x2,0x4)/Pci(0x0,0x0)": {"class-code": bytes.fromhex("FFFFFFFF")},
                                    "PciRoot(0x0)/Pci(0x8,0x1)/Pci(0x0,0x0)": {"device-id": bytes.fromhex("FF730000")}}}}
with open(sys.argv[1], "wb") as f:
    plistlib.dump(cfg, f)
PY
cp "$T/src/EFI/OC/config.plist" "$T/src-config-before.plist"
mkdir -p "$T/rec/com.apple.recovery.boot"
head -c 5000000 /dev/urandom > "$T/rec/com.apple.recovery.boot/BaseSystem.dmg"; echo c > "$T/rec/com.apple.recovery.boot/BaseSystem.chunklist"

N=0
ARGS=()   # options of the installer
ok()   { N=$((N+1)); echo "  ok   $*"; }
fail() { echo "  FAILED: $*" >&2; [[ -f $T/run.log ]] && sed 's/\x1b\[[0-9;]*m//g' "$T/run.log" | tail -25 >&2; exit 1; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else fail "$d"; fi; }
run()  {   # run EXPECTED_RC ANSWERS...: runs the installer with the answers, one per line
    local want=$1 rc=0; shift
    printf '%s\n' "$@" | bash "$SCRIPT" ${ARGS[@]+"${ARGS[@]}"} > "$T/run.log" 2>&1 || rc=$?
    [[ $rc == "$want" ]] || fail "the installer exited with $rc, expected $want"
}
# no pipe: with pipefail, a grep -q that finds the text early kills sed and the test failed now and then
log_has()      { grep -qF -- "$1" <(sed 's/\x1b\[[0-9;]*m//g' "$T/run.log" 2>/dev/null); }
esp_unchanged() { mount -o ro "${LOOP}p1" "$T/m"; (cd "$T/m" && sha256sum -c --quiet "$T/esp-before.sha"); local rc=$?; umount "$T/m"; return $rc; }
p2_unchanged()  { sgdisk -i 2 "$LOOP" | grep -E 'unique GUID|First sector|Last sector' | cmp -s - "$T/p2-before.txt"; }
readmes_ok()    {   # readmes_ok N TEXT: README.txt at the root and in fzmac, plain ASCII, and the root one has TEXT
    mount -o ro "${LOOP}p$1" "$T/m"; local rc=0 f
    for f in "$T/m/README.txt" "$T/m/fzmac/README.txt"; do
        [[ -s $f ]] || rc=1
        if LC_ALL=C grep -q '[^ -~]' "$f"; then rc=1; fi
    done
    grep -qF -- "$2" "$T/m/README.txt" || rc=1
    for f in "$T/m/fzmac/"*; do grep -qF -- "$(basename "$f")" "$T/m/fzmac/README.txt" || [[ $f == */README.txt ]] || rc=1; done
    umount "$T/m"; return $rc
}
part_code()     { sgdisk -p "$LOOP" | awk -v n="$1" '$1 == n { print $6 ":" $7 }'; }
esp_has()       { mount -o ro "${LOOP}p1" "$T/m"; local rc=0; [[ -e $T/m/$1 ]] || rc=1; umount "$T/m"; return $rc; }
oc_config()     { mount -o ro "${LOOP}p1" "$T/m"; python3 -c "$1" "$T/m/EFI/OC/config.plist"; local rc=$?; umount "$T/m"; return $rc; }

echo "A. only MACOS + OpenCore in the existing EFI"
new_disk
# answers: option 6, disk, only MACOS, OpenCore in the EFI, profile 4, EFI folder, remove the hiding entry,
#          size (Enter = rest), try with less than 40 GiB, confirmation with the disk path
run 0 6 "$LOOP" 2 1 4 "$T/src" y '' y "$LOOP"
check "partition 3 is MACOS (AF00)" test "$(part_code 3)" = AF00:MACOS
check "did not create CATREC" test -z "$(part_code 4)"
check "system partition unchanged" p2_unchanged
check "files already in the EFI unchanged" esp_unchanged
check "EFI/OC/OpenCore.efi written" esp_has EFI/OC/OpenCore.efi
check "no leftover copy (EFI/OC.fznew)" bash -c "! (mount -o ro ${LOOP}p1 $T/m && test -e $T/m/EFI/OC.fznew; rc=\$?; umount $T/m; exit \$rc)"
check "class-code FFFFFFFF entry removed from the copy, the other one kept" oc_config '
import plistlib, sys
add = plistlib.load(open(sys.argv[1], "rb"))["DeviceProperties"]["Add"]
sys.exit(0 if list(add) == ["PciRoot(0x0)/Pci(0x8,0x1)/Pci(0x0,0x0)"] else 1)'
check "manual menu in the copy (ScanPolicy 0, ShowPicker)" oc_config '
import plistlib, sys
c = plistlib.load(open(sys.argv[1], "rb"))
sys.exit(0 if c["Misc"]["Security"]["ScanPolicy"] == 0 and c["Misc"]["Boot"]["ShowPicker"] else 1)'
check "source EFI was not changed" cmp -s "$T/src/EFI/OC/config.plist" "$T/src-config-before.plist"
check "new boot option at the end of the order, the old one first" test "$(cat "$FZ_TEST_NVRAM/order")" = "2001,0003,0001,0000"
check "option points to \\EFI\\OC\\OpenCore.efi of partition 1" grep -qF 'HD(1,GPT,' <(grep -F '\EFI\OC\OpenCore.efi' "$FZ_TEST_NVRAM/entries")
check "the number shown is the new option's (Boot0000), not the namesake's" log_has "(Boot0000)"
check "whole EFI partition copied beforehand, same as the original" bash -c "cd $FZ_WORKDIR/efi-before-*/ && sha256sum -c --quiet $T/esp-before.sha"
check "showed the use of the GPT (2 of 128)" log_has "GPT: 2 of 128 partitions in use"

echo "B. installer run again on the same disk"
new_disk
run 0 6 "$LOOP" 2 1 4 "$T/src" y 1 y "$LOOP"
run 0 6 "$LOOP" '' 2 1 4 "$T/src" y 1 y "$LOOP"
check "second MACOS partition created (4)" test "$(part_code 4)" = AF00:MACOS
check "previous EFI/OC kept in the copy of the EFI partition" bash -c "ls $FZ_WORKDIR/efi-before-*/EFI/OC/OpenCore.efi >/dev/null"
check "boot option reused (created only once)" test "$(grep -c -- '^efibootmgr -c' "$FZ_TEST_NVRAM/calls")" = 1
check "files already in the EFI unchanged" esp_unchanged

echo "C. CATREC + MACOS, no OpenCore on this disk"
new_disk
# answers: option 6, disk, CATREC + MACOS, do not write OpenCore, no first-boot settings, recovery folder,
#          CATREC (Enter), MACOS (Enter), try with less than 40 GiB, confirmation
run 0 6 "$LOOP" 1 2 n "$T/rec/com.apple.recovery.boot" '' '' y "$LOOP"
check "partition 3 is CATREC (0700)" test "$(part_code 3)" = 0700:CATREC
check "partition 4 is MACOS (AF00)" test "$(part_code 4)" = AF00:MACOS
check "README.txt at the root of CATREC and in fzmac, for the OpenCore of another disk" readmes_ok 3 "the disk or USB stick that has your OpenCore"
check "EFI without EFI/OC" bash -c "! (mount -o ro ${LOOP}p1 $T/m && test -e $T/m/EFI/OC; rc=\$?; umount $T/m; exit \$rc)"
check "files already in the EFI unchanged" esp_unchanged
check "firmware was not touched" test ! -s "$FZ_TEST_NVRAM/calls"

echo "D. EFI without space for OpenCore"
new_disk 64
head -c 90000000 /dev/urandom > "$T/src/EFI/OC/big.bin"
run 1 6 "$LOOP" 2 1 4 "$T/src" y '' y "$LOOP"
rm -f "$T/src/EFI/OC/big.bin"
check "said that it does not fit" log_has "Nothing was changed"
check "no partition created" test -z "$(part_code 3)"
check "files already in the EFI unchanged" esp_unchanged

echo "E. no firmware variables"
new_disk
FZ_EFIVARS_DIR=$T/missing run 0 6 "$LOOP" 2 1 4 "$T/src" y '' y "$LOOP"
check "OpenCore written" esp_has EFI/OC/OpenCore.efi
check "showed the command for the boot option" log_has "efibootmgr -c -d $LOOP -p 1"
check "firmware was not touched" test ! -s "$FZ_TEST_NVRAM/calls"

echo "F. disk without an EFI partition"
new_disk
sgdisk -t1:8300 "$LOOP" >/dev/null
run 0 6 "$LOOP" 1 2 '' y "$LOOP"
check "did not offer OpenCore" bash -c "! sed 's/\x1b\[[0-9;]*m//g' $T/run.log | grep -q 'OpenCore:'"
check "partition 3 is MACOS (AF00)" test "$(part_code 3)" = AF00:MACOS

echo "G. default way: CATREC + MACOS + OpenCore in the existing EFI"
new_disk
# answers: option 6, disk, CATREC + MACOS, OpenCore in the EFI, profile 4, EFI folder, remove the hiding entry,
#          no first-boot settings, recovery folder, CATREC (Enter), MACOS (Enter), less than 40 GiB, confirmation
run 0 6 "$LOOP" 1 1 4 "$T/src" y n "$T/rec/com.apple.recovery.boot" '' '' y "$LOOP"
check "partition 3 is CATREC (0700)" test "$(part_code 3)" = 0700:CATREC
check "partition 4 is MACOS (AF00)" test "$(part_code 4)" = AF00:MACOS
check "system partition unchanged" p2_unchanged
check "files already in the EFI unchanged" esp_unchanged
check "EFI/OC/OpenCore.efi written" esp_has EFI/OC/OpenCore.efi
check "recovery and tools in CATREC" bash -c "mount -o ro ${LOOP}p3 $T/m && cmp -s $T/m/com.apple.recovery.boot/BaseSystem.dmg $T/rec/com.apple.recovery.boot/BaseSystem.dmg && test -f $T/m/fzmac/fzmac-sequoia.command; rc=\$?; umount $T/m; exit \$rc"
check "README.txt at the root of CATREC and in fzmac, for the OpenCore of this disk" readmes_ok 3 'choose "OpenCore macOS" in the boot menu'
check "new boot option at the end of the order" test "$(cat "$FZ_TEST_NVRAM/order")" = "2001,0003,0001,0000"
check "whole EFI partition copied beforehand, same as the original" bash -c "cd $FZ_WORKDIR/efi-before-*/ && sha256sum -c --quiet $T/esp-before.sha"

part_range()     { sfdisk --json "$LOOP" | python3 -c 'import json,sys,re
n=sys.argv[1]
for p in json.load(sys.stdin)["partitiontable"]["partitions"]:
    if re.search(r"(\d+)$", p["node"]).group(1) == n: print(p["start"], p["start"] + p["size"] - 1, p["uuid"])' "$1"; }
REC=$T/rec/com.apple.recovery.boot

echo "H. partition created earlier (cfdisk), unformatted, for MACOS; CATREC in the free space"
new_disk
sgdisk -n3:0:+1200M -t3:8300 "$LOOP" >/dev/null; partx -a "$LOOP" 2>/dev/null || true; udevadm settle
r3=$(part_range 3)
# answers: option 6, disk, MACOS destination = item 2 (partition 3), CATREC + MACOS, no OpenCore, no first-boot
#          settings, recovery folder, CATREC in item 1 (free space), size (Enter), use with less than 40 GiB,
#          confirmation
run 0 6 "$LOOP" 2 1 2 n "$REC" 1 '' y "$LOOP"
check "listed the unformatted partition as a destination" log_has 'partition 3, loop'
check "did not offer the mounted system partition" log_has "${LOOP}p2: mounted"
check "partition 3 became MACOS (AF00) with the same limits and UUID" bash -c "test \"\$(sgdisk -p $LOOP | awk '\$1 == 3 { print \$6 \":\" \$7 }')\" = AF00:MACOS && test \"$(part_range 3)\" = \"$r3\""
check "partition 4 is CATREC (0700) in the free space" test "$(part_code 4)" = 0700:CATREC
check "recovery in CATREC" bash -c "mount -o ro ${LOOP}p4 $T/m && cmp -s $T/m/com.apple.recovery.boot/BaseSystem.dmg $REC/BaseSystem.dmg; rc=\$?; umount $T/m; exit \$rc"
check "system partition unchanged" p2_unchanged
check "files already in the EFI unchanged" esp_unchanged

echo "I. the only unformatted partition split into CATREC + MACOS"
new_disk
sgdisk -n3:0:0 -t3:8300 "$LOOP" >/dev/null; partx -a "$LOOP" 2>/dev/null || true; udevadm settle
read -r s3 e3 _ <<<"$(part_range 3)"
run 0 6 "$LOOP" 1 2 n "$REC" '' '' y "$LOOP"
check "partition 3 is CATREC (0700), at the start of the old one" bash -c "test \"$(part_code 3)\" = 0700:CATREC && test \"\$(cut -d' ' -f1 <<<\"\$1\")\" = $s3" _ "$(part_range 3)"
check "partition 4 is MACOS (AF00), up to the end of the old one" bash -c "test \"$(part_code 4)\" = AF00:MACOS && test \"\$(cut -d' ' -f2 <<<\"\$1\")\" = $e3" _ "$(part_range 4)"
check "the kernel sees both with the size in the table" bash -c "for n in 3 4; do read -r a b _ <<<\"\$(sfdisk --json $LOOP | python3 -c 'import json,sys,re
for p in json.load(sys.stdin)[\"partitiontable\"][\"partitions\"]:
    if p[\"node\"].endswith(\"p'\$n'\"): print(p[\"start\"], p[\"size\"])')\"; test \"\$(blockdev --getsz ${LOOP}p\$n)\" = \"\$b\" || exit 1; done"
check "system partition unchanged" p2_unchanged

echo "J. table written by sfdisk (FZ_GPT_TOOL=sfdisk), default way"
new_disk
sfdisk --json "$LOOP" > "$T/table-before.json"
FZ_GPT_TOOL=sfdisk run 0 6 "$LOOP" 1 1 4 "$T/src" y n "$REC" '' '' y "$LOOP"
check "used sfdisk" log_has "GPT: written by sfdisk"
check "partition 3 is CATREC (0700)" test "$(part_code 3)" = 0700:CATREC
check "partition 4 is MACOS (AF00)" test "$(part_code 4)" = AF00:MACOS
check "system partition unchanged" p2_unchanged
check "EFI/OC/OpenCore.efi written" esp_has EFI/OC/OpenCore.efi
check "the copy of the table restores the earlier table" bash -c "b=\$(ls $FZ_WORKDIR/gpt-*.sfdisk) && truncate -s 3G $T/r.img && sfdisk -q $T/r.img < \"\$b\" >/dev/null && sfdisk --json $T/r.img | python3 -c 'import json,sys; a=json.load(open(sys.argv[1]))[\"partitiontable\"][\"partitions\"]; b=json.load(sys.stdin)[\"partitiontable\"][\"partitions\"]; k=lambda l:[(p[\"start\"],p[\"size\"],p[\"type\"],p[\"uuid\"]) for p in l]; sys.exit(k(a)!=k(b))' $T/table-before.json; rc=\$?; rm -f $T/r.img; exit \$rc"
check "showed how to undo with sfdisk" log_has "sfdisk --no-reread $LOOP <"

echo "K. broken sgdisk (exits with 0 without writing anything): the installer notices and uses sfdisk"
mkdir -p "$T/badbin"
printf '#!/usr/bin/env bash\nexit 0\n' > "$T/badbin/sgdisk"; chmod +x "$T/badbin/sgdisk"
new_disk
FZ_GPT_TOOL=auto PATH=$T/badbin:$PATH run 0 6 "$LOOP" 2 1 4 "$T/src" y '' y "$LOOP"
check "said that sgdisk does not write" log_has "the sgdisk of this system does not write correctly"
check "used sfdisk" log_has "GPT: written by sfdisk"
check "partition 3 is MACOS (AF00)" test "$(part_code 3)" = AF00:MACOS
check "system partition unchanged" p2_unchanged

echo "L. copy of the table that does not appear (sgdisk isolated in another root): stops before any change"
mkdir -p "$T/chrootbin"
printf '#!/usr/bin/env bash\nfor a in "$@"; do [[ $a == --backup=* ]] && exit 0; done\nexec %s "$@"\n' "$(command -v sgdisk)" > "$T/chrootbin/sgdisk"
chmod +x "$T/chrootbin/sgdisk"
new_disk
PATH=$T/chrootbin:$PATH FZ_GPT_TOOL=sgdisk run 1 6 "$LOOP" 2 1 4 "$T/src" y '' y "$LOOP"
check "stopped saying that the copy did not appear" log_has "the copy of the GPT did not appear"
check "no partition created" test -z "$(part_code 3)"
check "OpenCore not written" bash -c "! (mount -o ro ${LOOP}p1 $T/m && test -e $T/m/EFI/OC; rc=\$?; umount $T/m; exit \$rc)"

echo "M. partition with a file system: only with its path typed"
new_disk
sgdisk -n3:0:0 -t3:8300 "$LOOP" >/dev/null; partx -a "$LOOP" 2>/dev/null || true; udevadm settle
mkfs.ext4 -q -F -L MYDATA "${LOOP}p3" >/dev/null
run 1 6 "$LOOP" /dev/wrong
check "said that the partition with data will be erased" log_has "${LOOP}p3 has ext4 \"MYDATA\". Using this partition as the destination erases"
check "partition 3 still has the ext4" test "$(blkid -p -s LABEL -o value "${LOOP}p3")" = MYDATA
run 0 6 "$LOOP" "${LOOP}p3" 2 2 y "$LOOP"
check "partition 3 became MACOS (AF00)" test "$(part_code 3)" = AF00:MACOS
check "ext4 signature erased" test -z "$(blkid -p -s TYPE -o value "${LOOP}p3")"
check "system partition unchanged" p2_unchanged

echo "N. first boot: choices written to CATREC"
new_disk
echo "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFzmacTeste test@fzmac" > "$T/key.pub"
catrec_fz() { mount -o ro "${LOOP}p3" "$T/m"; local rc=0; "$@" || rc=1; umount "$T/m"; return $rc; }
CF=$T/m/fzmac/fzmac-first-boot.conf
# answers: option 6, disk, CATREC + MACOS, no OpenCore, first-boot settings, time zone, name, SSH yes, key,
#          no questions (Enter), recovery folder, CATREC, MACOS, less than 40 GiB, confirmation
run 0 6 "$LOOP" 1 2 y America/Sao_Paulo 'Test Mac' y "$T/key.pub" '' "$REC" '' '' y "$LOOP"
check "SSH=yes and MODE=auto" catrec_fz bash -c "grep -qx SSH=yes $CF && grep -qx MODE=auto $CF"
check "time zone and name" catrec_fz bash -c "grep -qx TIMEZONE=America/Sao_Paulo $CF && grep -qx 'NAME=Test Mac' $CF"
check "public key in CATREC" catrec_fz cmp -s "$T/key.pub" "$T/m/fzmac/authorized_keys"
check "said that SSH is turned on, without questions" log_has "Remote access (SSH) will be turned on."
new_disk
# SSH stays at the default (Enter = no): the key is not asked for, and the mode with questions is the chosen one
run 0 6 "$LOOP" 1 2 y America/Sao_Paulo '' '' n "$REC" '' '' y "$LOOP"
check "without the choice: SSH=no and MODE=ask" catrec_fz bash -c "grep -qx SSH=no $CF && grep -qx MODE=ask $CF"
check "without the choice: no key in CATREC" catrec_fz test ! -e "$T/m/fzmac/authorized_keys"
check "machine name: Enter gives rluf-macos" catrec_fz grep -qx NAME=rluf-macos "$CF"
new_disk
# --hostname: the name is not asked, so there is one answer less
ARGS=(--hostname test-mac)
run 0 6 "$LOOP" 1 2 y America/Sao_Paulo '' n "$REC" '' '' y "$LOOP"
check "--hostname: name in CATREC, not asked" catrec_fz grep -qx NAME=test-mac "$CF"
new_disk
ARGS=(--hostname=test-mac)
run 0 6 "$LOOP" 1 2 n "$REC" '' '' y "$LOOP"
check "--hostname without the other settings: only the name" catrec_fz bash -c "grep -qx NAME=test-mac $CF && grep -qx SSH=no $CF && ! grep -q TIMEZONE $CF"
ARGS=(--hostname '---')
run 1 0
check "--hostname refuses a name without letters or numbers" log_has "it needs at least one letter or number"
ARGS=(--hostname --menu)
run 1 0
check "--hostname refuses another option in place of the name" log_has "it starts with a hyphen"
ARGS=(--hostname test-mac)
run 1 3
check "--hostname warns where no CATREC is written" log_has "hostname is not used here"
ARGS=()

echo "option 6: $N checks, all passed."
