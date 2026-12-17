#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# opcao6.sh: testa a opção 6 do fzmacinstall.sh (espaço livre de um disco em uso) num disco de imagem.
#
# Monta um disco de 3 GiB num arquivo, com partição EFI (FAT32, com o carregador de outro sistema) e uma partição
# de sistema, e roda o instalador de verdade nele, respondendo às perguntas pela entrada padrão. Confere:
#   A. só MACOS + OpenCore na EFI que já existe: partições antigas e arquivos da EFI iguais, EFI/OC gravada,
#      entrada que esconde o disco interno retirada da cópia, opção de boot criada no fim da ordem
#   B. instalador rodado de novo: EFI/OC anterior guardada, opção de boot aproveitada
#   C. CATREC + MACOS sem OpenCore (comportamento da v1.13): EFI intacta, firmware não tocado
#   D. EFI sem espaço: para antes de alterar o disco
#   E. sem variáveis do firmware: grava o OpenCore e mostra o comando da opção de boot
#   F. disco sem partição EFI: não oferece o OpenCore
# O firmware é de mentira: um efibootmgr de teste guarda as opções numa pasta. Nenhum disco real é tocado.
#
# Uso (root):  sudo tests/opcao6.sh
# Em contêiner sem driver FAT ou sem udev:  FZ_TEST_NO_FAT=1 troca a FAT por ext4 só no teste; sem udevadm, o
# teste cria os nós das partições do loop.
#
# Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only

set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "rode como root." >&2; exit 2; }
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT=$ROOT/fzmacinstall.sh
T=$(mktemp -d /var/tmp/fzmac-teste6.XXXXXX)
LOOP=''
finish() {
    local rc=$?
    mountpoint -q "$T/m" && umount "$T/m"
    if [[ -n $LOOP ]]; then losetup -d "$LOOP" 2>/dev/null || true; rm -f "$LOOP"p[0-9]* 2>/dev/null || true; fi
    rm -rf "$T"
    exit $rc
}
trap finish EXIT

mkdir -p "$T/bin" "$T/m" "$T/efivars"
export PATH=$T/bin:$PATH FZ_ALLOW_VIRTUAL=1 FZ_WORKDIR=$T/work FZ_EFIVARS_DIR=$T/efivars FZ_TEST_NVRAM=$T/nvram

# firmware de mentira: mesma saída do efibootmgr (opções, BootOrder), guardada em $FZ_TEST_NVRAM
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
    # Boot0001 tem o mesmo nome da opção do instalador, mas é de outro disco: não pode ser confundida com a nova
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
    [[ -b $n ]] || mknod "$n" b "$ma" "$mi"
done
for n in /dev/loop*p*; do [[ -b $n && ! -e /sys/class/block/$(basename "$n") ]] && rm -f "$n"; done
exit 0
EOF
    chmod +x "$T/bin/udevadm"
fi

new_disk() {   # new_disk [MiB_DA_EFI] [com_efi=1]: disco de 3 GiB com EFI + sistema e ~2 GiB livres
    local efi_mib=${1:-300}
    mountpoint -q "$T/m" && umount "$T/m"
    if [[ -n $LOOP ]]; then losetup -d "$LOOP"; rm -f "$LOOP"p[0-9]* 2>/dev/null || true; fi
    rm -f "$T/d.img"; truncate -s 3G "$T/d.img"
    sgdisk -o "$T/d.img" >/dev/null
    sgdisk -n1:0:+"${efi_mib}"M -t1:ef00 -c1:"EFI System Partition" -n2:0:+500M -t2:8300 -c2:SISTEMA "$T/d.img" >/dev/null
    LOOP=$(losetup -fP --show "$T/d.img")
    partx -a "$LOOP" 2>/dev/null || true; udevadm settle
    "${MKFS_ESP[@]}" "${LOOP}p1" >/dev/null
    mount "${LOOP}p1" "$T/m"
    mkdir -p "$T/m/EFI/BOOT" "$T/m/EFI/linux"
    echo carregador-padrao > "$T/m/EFI/BOOT/BOOTx64.efi"; echo grub > "$T/m/EFI/linux/grubx64.efi"
    (cd "$T/m" && find EFI -type f | sort | xargs sha256sum) > "$T/esp-antes.sha"
    umount "$T/m"
    sgdisk -i 2 "$LOOP" | grep -E 'unique GUID|First sector|Last sector' > "$T/p2-antes.txt"
    rm -rf "$FZ_WORKDIR"; nvram_reset
}

# EFI de origem (perfil 4, "Pasta EFI própria"): esconde um dispositivo, como faz a opção "Esconder o NVMe"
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
cp "$T/src/EFI/OC/config.plist" "$T/src-config-antes.plist"
mkdir -p "$T/rec/com.apple.recovery.boot"
head -c 5000000 /dev/urandom > "$T/rec/com.apple.recovery.boot/BaseSystem.dmg"; echo c > "$T/rec/com.apple.recovery.boot/BaseSystem.chunklist"

N=0
ok()   { N=$((N+1)); echo "  ok   $*"; }
fail() { echo "  FALHOU: $*" >&2; [[ -f $T/run.log ]] && sed 's/\x1b\[[0-9;]*m//g' "$T/run.log" | tail -25 >&2; exit 1; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else fail "$d"; fi; }
run()  {   # run RC_ESPERADO RESPOSTAS...: roda o instalador com as respostas, uma por linha
    local want=$1 rc=0; shift
    printf '%s\n' "$@" | bash "$SCRIPT" > "$T/run.log" 2>&1 || rc=$?
    [[ $rc == "$want" ]] || fail "instalador saiu com $rc, esperado $want"
}
log_has()      { sed 's/\x1b\[[0-9;]*m//g' "$T/run.log" | grep -qF -- "$1"; }
esp_unchanged() { mount -o ro "${LOOP}p1" "$T/m"; (cd "$T/m" && sha256sum -c --quiet "$T/esp-antes.sha"); local rc=$?; umount "$T/m"; return $rc; }
p2_unchanged()  { sgdisk -i 2 "$LOOP" | grep -E 'unique GUID|First sector|Last sector' | cmp -s - "$T/p2-antes.txt"; }
part_code()     { sgdisk -p "$LOOP" | awk -v n="$1" '$1 == n { print $6 ":" $7 }'; }
esp_has()       { mount -o ro "${LOOP}p1" "$T/m"; local rc=0; [[ -e $T/m/$1 ]] || rc=1; umount "$T/m"; return $rc; }
oc_config()     { mount -o ro "${LOOP}p1" "$T/m"; python3 -c "$1" "$T/m/EFI/OC/config.plist"; local rc=$?; umount "$T/m"; return $rc; }

echo "A. só MACOS + OpenCore na EFI que já existe"
new_disk
# respostas: opção 6, disco, só MACOS, OpenCore na EFI, perfil 4, pasta da EFI, retirar a entrada que esconde,
#            tamanho (Enter = resto), tentar com menos de 40 GiB, confirmação com o caminho do disco
run 0 6 "$LOOP" 2 1 4 "$T/src" s '' s "$LOOP"
check "partição 3 é MACOS (AF00)" test "$(part_code 3)" = AF00:MACOS
check "não criou CATREC" test -z "$(part_code 4)"
check "partição do sistema igual" p2_unchanged
check "arquivos que já estavam na EFI iguais" esp_unchanged
check "EFI/OC/OpenCore.efi gravado" esp_has EFI/OC/OpenCore.efi
check "sem sobra de cópia (EFI/OC.fznovo)" bash -c "! (mount -o ro ${LOOP}p1 $T/m && test -e $T/m/EFI/OC.fznovo; rc=\$?; umount $T/m; exit \$rc)"
check "entrada class-code FFFFFFFF retirada da cópia, a outra mantida" oc_config '
import plistlib, sys
add = plistlib.load(open(sys.argv[1], "rb"))["DeviceProperties"]["Add"]
sys.exit(0 if list(add) == ["PciRoot(0x0)/Pci(0x8,0x1)/Pci(0x0,0x0)"] else 1)'
check "menu manual na cópia (ScanPolicy 0, ShowPicker)" oc_config '
import plistlib, sys
c = plistlib.load(open(sys.argv[1], "rb"))
sys.exit(0 if c["Misc"]["Security"]["ScanPolicy"] == 0 and c["Misc"]["Boot"]["ShowPicker"] else 1)'
check "EFI de origem não foi alterada" cmp -s "$T/src/EFI/OC/config.plist" "$T/src-config-antes.plist"
check "opção de boot nova no fim da ordem, a antiga em primeiro" test "$(cat "$FZ_TEST_NVRAM/order")" = "2001,0003,0001,0000"
check "opção aponta para \\EFI\\OC\\OpenCore.efi da partição 1" grep -qF 'HD(1,GPT,' <(grep -F '\EFI\OC\OpenCore.efi' "$FZ_TEST_NVRAM/entries")
check "número informado é o da opção nova (Boot0000), não o da homônima" log_has "(Boot0000)"

echo "B. instalador rodado de novo no mesmo disco"
new_disk
run 0 6 "$LOOP" 2 1 4 "$T/src" s 1 s "$LOOP"
run 0 6 "$LOOP" 2 1 4 "$T/src" s 1 s "$LOOP"
check "segunda partição MACOS criada (4)" test "$(part_code 4)" = AF00:MACOS
check "EFI/OC anterior guardada na pasta de trabalho" bash -c "ls -d $FZ_WORKDIR/efi-oc-anterior-* >/dev/null"
check "opção de boot aproveitada (uma criação só)" test "$(grep -c -- '^efibootmgr -c' "$FZ_TEST_NVRAM/calls")" = 1
check "arquivos que já estavam na EFI iguais" esp_unchanged

echo "C. CATREC + MACOS, sem OpenCore neste disco"
new_disk
# respostas: opção 6, disco, CATREC + MACOS, não gravar OpenCore, sem ajustes do primeiro boot, pasta do recovery,
#            CATREC (Enter), MACOS (Enter), tentar com menos de 40 GiB, confirmação
run 0 6 "$LOOP" 1 2 n "$T/rec/com.apple.recovery.boot" '' '' s "$LOOP"
check "partição 3 é CATREC (0700)" test "$(part_code 3)" = 0700:CATREC
check "partição 4 é MACOS (AF00)" test "$(part_code 4)" = AF00:MACOS
check "EFI sem EFI/OC" bash -c "! (mount -o ro ${LOOP}p1 $T/m && test -e $T/m/EFI/OC; rc=\$?; umount $T/m; exit \$rc)"
check "arquivos que já estavam na EFI iguais" esp_unchanged
check "firmware não foi tocado" test ! -s "$FZ_TEST_NVRAM/calls"

echo "D. EFI sem espaço para o OpenCore"
new_disk 64
head -c 90000000 /dev/urandom > "$T/src/EFI/OC/grande.bin"
run 1 6 "$LOOP" 2 1 4 "$T/src" s '' s "$LOOP"
rm -f "$T/src/EFI/OC/grande.bin"
check "avisou que não cabe" log_has "Nada foi alterado"
check "nenhuma partição criada" test -z "$(part_code 3)"
check "arquivos que já estavam na EFI iguais" esp_unchanged

echo "E. sem variáveis do firmware"
new_disk
FZ_EFIVARS_DIR=$T/nao-existe run 0 6 "$LOOP" 2 1 4 "$T/src" s '' s "$LOOP"
check "OpenCore gravado" esp_has EFI/OC/OpenCore.efi
check "mostrou o comando da opção de boot" log_has "efibootmgr -c -d $LOOP -p 1"
check "firmware não foi tocado" test ! -s "$FZ_TEST_NVRAM/calls"

echo "F. disco sem partição EFI"
new_disk
sgdisk -t1:8300 "$LOOP" >/dev/null
run 0 6 "$LOOP" 2 '' s "$LOOP"
check "não ofereceu o OpenCore" bash -c "! sed 's/\x1b\[[0-9;]*m//g' $T/run.log | grep -q 'OpenCore:'"
check "partição 3 é MACOS (AF00)" test "$(part_code 3)" = AF00:MACOS

echo "opção 6: $N verificações, todas passaram."
