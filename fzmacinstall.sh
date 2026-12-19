#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmacinstall.sh: instalador interativo de macOS (recovery da Apple + OpenCore).
#
# Faz:
#   1. disco físico ou externo bootável (particiona, grava EFI + recovery, verifica)
#   2. arquivo de imagem .img (mesmo layout do disco, para gravar ou testar depois)
#   3. grava uma imagem .img pronta em um disco, com verificação
#   4. testa o boot de um disco ou imagem numa VM (USB ou SATA)
#   6. disco que já tem outro sistema: o usuário escolhe, numa lista, o trecho livre ou a partição já criada (até
#      sem formato) para a MACOS e a CATREC; nada além disso muda, e o OpenCore pode ir para a partição EFI que o
#      disco já tem, em pasta própria
#
# Roda como root, no host Linux. Tudo tem valor padrão (Enter).
# Variáveis: FZ_WORKDIR, FZ_RECOVERY_DIR, FZ_OPENCORE_IMG, FZ_ALLOW_VIRTUAL=1, FZ_EFIVARS_DIR
# (FZ_ALLOW_VIRTUAL permite usar volume LVM ou loop como destino, para testes; FZ_EFIVARS_DIR troca a pasta que
# indica boot UEFI, padrão /sys/firmware/efi, também para testes).
#
# Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only

set -euo pipefail

VERSION=1.15
OSK='ourhardworkbythesewordsguardedpleasedontsteal(c)AppleComputerInc'
CATALINA_BOARD='Mac-00BE6ED71E35EB86'
# Board-ID do recovery do Sequoia (15): guia de instalação da Dortania, macrecovery.py
SEQUOIA_BOARD='Mac-7BA5B2D9E42DDD94'
MACRECOVERY_URL='https://raw.githubusercontent.com/acidanthera/OpenCorePkg/master/Utilities/macrecovery/macrecovery.py'
OPENCORE_API='https://api.github.com/repos/thenickdude/KVM-Opencore/releases/latest'
WORKDIR="${FZ_WORKDIR:-/var/tmp/fzmacinstall}"
ALLOW_VIRTUAL="${FZ_ALLOW_VIRTUAL:-0}"
MIN_MAC_GIB=40
# A CATREC nasce com o dobro do que o recovery ocupa (dá para gravar outro recovery por cima sem faltar espaço) mais
# 1 GiB reservado para o SystemRescue, que entra numa versão futura do instalador; nunca menos de 1 GiB.
SYSRESCUE_MIB=1024
rec_default() { local d=$(( 2 * $1 + SYSRESCUE_MIB )); (( d < 1024 )) && d=1024; echo "$d"; }

c_ok=$'\e[1;32m'; c_warn=$'\e[1;33m'; c_err=$'\e[1;31m'; c_q=$'\e[1;36m'; c_0=$'\e[0m'
info() { echo "${c_ok}==>${c_0} $*"; }
warn() { echo "${c_warn}AVISO:${c_0} $*" >&2; }
die()  { echo "${c_err}ERRO:${c_0} $*" >&2; exit 1; }

ask() {
    local __v=$1 __q=$2 __d=${3:-} __a
    read -r -p "${c_q}?${c_0} ${__q} [${__d}]: " __a || die "entrada encerrada."
    printf -v "$__v" '%s' "${__a:-$__d}"
}
yesno() {
    local __a __d=${2:-s}
    read -r -p "${c_q}?${c_0} $1 (s/n) [${__d}]: " __a || die "entrada encerrada."
    [[ ${__a:-$__d} =~ ^[sSyY] ]]
}
number() {   # number VAR "pergunta" padrão mínimo
    local __v=$1 __x
    while :; do
        ask __x "$2" "$3"
        if [[ $__x =~ ^[0-9]+$ ]] && (( __x >= $4 )); then printf -v "$__v" '%s' "$__x"; return; fi
        warn "informe um número inteiro maior ou igual a $4."
    done
}

MOUNTS=(); LOOPS=()
cleanup() {
    local i part
    for (( i=${#MOUNTS[@]}-1; i>=0; i-- )); do
        if mountpoint -q "${MOUNTS[i]}" && ! umount "${MOUNTS[i]}"; then warn "não consegui desmontar ${MOUNTS[i]}."; fi
        rmdir "${MOUNTS[i]}" 2>/dev/null || true
    done
    for (( i=${#LOOPS[@]}-1; i>=0; i-- )); do
        # O desktop pode ter montado as partições do loop por conta própria
        for part in "${LOOPS[i]}"p*; do
            if [[ -b $part ]] && findmnt -n "$part" >/dev/null 2>&1; then umount "$part" 2>/dev/null || warn "não consegui desmontar $part."; fi
        done
        losetup -d "${LOOPS[i]}" 2>/dev/null || warn "não consegui soltar ${LOOPS[i]}."
    done
    MOUNTS=(); LOOPS=()
}
trap cleanup EXIT
trap 'echo; die "interrompido."' INT TERM

need() { local b; for b in "$@"; do command -v "$b" >/dev/null || die "comando '$b' não encontrado."; done; }

attach() {   # attach ARQUIVO_OU_DEV [-r]; define LOOP
    local ss=512
    if [[ -b $1 ]]; then ss=$(blockdev --getss "$1"); fi
    LOOP=$(losetup -fP --show -b "$ss" ${2:-} "$1")
    LOOPS+=("$LOOP")
    udevadm settle
}
wait_part() {
    local n=0
    until [[ -b $1 ]]; do
        (( ++n > 50 )) && die "partição $1 não apareceu."
        sleep 0.1; udevadm settle
    done
}
mount_tmp() {   # mount_tmp DEV [opções]; define MNT
    MNT=$(mktemp -d)
    MOUNTS+=("$MNT")
    mount ${2:+-o "$2"} "$1" "$MNT"
}
unmount_all() { sync; cleanup; }

# ------------------------------------------------------------------ proteção do destino
kernel_names() { lsblk -nro KNAME "$1" 2>/dev/null; }

# Escreve o motivo e retorna 1 quando o destino não pode ser usado
target_problem() {
    local dev real type kname line name fstype mp src k rows first=1
    dev=$1
    real=$(readlink -f "$dev")
    if [[ ! -b $real ]]; then echo "não é um dispositivo de bloco"; return 1; fi
    type=$(lsblk -dno TYPE "$real" 2>/dev/null || true)
    case $type in
        disk) ;;
        loop|lvm)
            if [[ $ALLOW_VIRTUAL != 1 ]]; then echo "dispositivo virtual ($type); só com FZ_ALLOW_VIRTUAL=1"; return 1; fi ;;
        part) echo "é uma partição; escolha o disco inteiro"; return 1 ;;
        *) echo "tipo não aceito: ${type:-desconhecido}"; return 1 ;;
    esac

    rows=$(lsblk -nrpo NAME,FSTYPE,MOUNTPOINT,TYPE "$real" 2>/dev/null | awk -F'[ ]' '{print $1"|"$2"|"$3"|"$4}' || true)
    if [[ -z $rows ]]; then echo "não consegui ler o estado do disco"; return 1; fi
    while IFS='|' read -r name fstype mp type; do
        if [[ -n $mp ]]; then echo "$name está montado em $mp"; return 1; fi
        case $fstype in
            LVM2_member|linux_raid_member|zfs_member|crypto_LUKS|isw_raid_member|ddf_raid_member|bcache|ceph_bluestore)
                echo "$name está em uso como $fstype"; return 1 ;;
        esac
        if (( ! first )); then
            case $type in lvm|raid*|crypt|dm)
                echo "$name ($type) depende deste disco"; return 1 ;;
            esac
        fi
        first=0
    done <<<"$rows"

    src=$(findmnt -nvro SOURCE / 2>/dev/null || true)
    if [[ -n $src ]]; then
        kname=$(lsblk -dno KNAME "$real")
        if lsblk -nsro KNAME "$src" 2>/dev/null | grep -qx "$kname"; then
            echo "é o disco do sistema"; return 1
        fi
    fi

    for k in $(kernel_names "$real"); do
        if [[ -d /sys/class/block/$k/holders && -n $(ls -A "/sys/class/block/$k/holders" 2>/dev/null) ]]; then
            echo "/dev/$k tem dispositivos dependentes"; return 1
        fi
        if [[ -n $(losetup -j "/dev/$k" 2>/dev/null) ]]; then
            echo "/dev/$k está associado a um dispositivo loop"; return 1
        fi
        line=$(find /proc/[0-9]*/fd -lname "/dev/$k" -print -quit 2>/dev/null || true)
        if [[ -n $line ]]; then
            echo "/dev/$k está aberto pelo processo $(cut -d/ -f3 <<<"$line")"; return 1
        fi
    done
    return 0
}

pick_disk() {   # pick_disk VAR
    local __v=$1 name size tran rm model reason i=0 a real
    local -a ok=()
    echo
    printf '  %-3s %-14s %8s %-5s %-3s %-22s %s\n' N DISCO TAMANHO TIPO REM MODELO SITUAÇÃO
    while IFS= read -r name; do
        size=$(lsblk -dno SIZE "$name"); tran=$(lsblk -dno TRAN "$name"); rm=$(lsblk -dno RM "$name")
        model=$(lsblk -dno MODEL "$name")
        if reason=$(target_problem "$name"); then
            i=$((i+1)); ok+=("$name")
            printf '  %-3s %-14s %8s %-5s %-3s %-22s %s\n' "$i" "$name" "$size" "${tran:--}" "$rm" "${model:--}" "livre"
        else
            printf '  %-3s %-14s %8s %-5s %-3s %-22s %s\n' "-" "$name" "$size" "${tran:--}" "$rm" "${model:--}" "BLOQUEADO: $reason"
        fi
    done < <(lsblk -dnpo NAME -e 1,7,11)
    echo "  d   digitar o caminho de outro dispositivo"
    echo
    while :; do
        ask a "Disco de destino" ""
        if [[ $a == d ]]; then
            ask a "Caminho do dispositivo" ""
            if reason=$(target_problem "$a"); then printf -v "$__v" '%s' "$(readlink -f "$a")"; TARGET_TYPED=$a; return; fi
            warn "$a recusado: $reason"
        elif [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#ok[@]} )); then
            real=${ok[a-1]}; printf -v "$__v" '%s' "$real"; TARGET_TYPED=$real; return
        else
            warn "opção inválida."
        fi
    done
}

confirm_destroy() {   # confirm_destroy DEV "texto"
    local a
    echo
    echo "${c_err}TODO O CONTEÚDO DE $1 SERÁ APAGADO.${c_0} $2"
    read -r -p "Digite o caminho exato ($1) para confirmar: " a || die "entrada encerrada."
    [[ $a == "$1" ]] || die "confirmação não confere; nada foi alterado."
}

disk_identity() { lsblk -dno SERIAL,WWN,SIZE,MODEL "$1" 2>/dev/null || true; }
recheck_target() {   # recheck_target DISCO IDENTIDADE_SALVA
    local reason
    [[ $(disk_identity "$1") == "$2" ]] || die "$1 mudou desde a escolha (disco trocado?); nada foi alterado."
    reason=$(target_problem "$1") || die "$1 passou a estar em uso ($reason); nada foi alterado."
}

size_bytes() { if [[ -b $1 ]]; then blockdev --getsize64 "$1"; else stat -c %s "$1"; fi; }

# ------------------------------------------------------------------ primeiro boot do macOS (opcional)
# O macOS ainda não existe quando o disco é gravado. O que dá para fazer daqui é deixar na partição CATREC um
# programa que o usuário roda com um comando no primeiro boot, com os valores já sugeridos.
FIRST_BOOT=0
first_boot_setup() {
    local tz='' name='' key='' def='' home
    mkdir -p "$WORKDIR"
    rm -f "$WORKDIR/fzmac-primeiro-boot.conf" "$WORKDIR/authorized_keys"
    [[ -f $(dirname "$HW_TOOL")/mac/fzmac-primeiro-boot.command ]] || return 0
    echo
    echo "Primeiro boot do macOS (opcional). O instalador deixa no disco um programa para você rodar no macOS:"
    echo "ele ajusta o fuso horário e o nome da máquina e, se você quiser, liga o acesso remoto (SSH)."
    yesno "Preparar esses ajustes?" s || return 0
    tz=$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || true)
    ask tz "Fuso horário para o macOS (o macOS costuma vir com o da Califórnia)" "$tz"
    ask name "Nome da máquina no macOS (Enter deixa o nome que o macOS escolher)" ""
    echo
    echo "Acesso remoto (SSH). Serve para ligar a máquina à sua conta Claude: o Claude Code não roda no macOS"
    echo "Catalina, então ele roda em outro computador e opera o Mac pela rede."
    echo "Risco: quem tiver a chave privada entra no Mac como o seu usuário. Nada é ligado agora: o programa"
    echo "pergunta de novo no macOS, e lá também se desliga."
    home=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)
    for def in "$home/.ssh/id_ed25519.pub" "$home/.ssh/id_rsa.pub" ''; do [[ -z $def || -s $def ]] && break; done
    while :; do
        ask key "Arquivo da sua chave PÚBLICA de SSH (termina em .pub; Enter pula)" "$def"
        [[ -z $key ]] && break
        if [[ ! -s $key ]]; then warn "$key não existe."; def=''
        elif grep -q 'PRIVATE KEY' "$key"; then warn "esse arquivo é a chave PRIVADA. Ela nunca sai do seu computador. Informe o arquivo .pub."; def=''
        elif grep -qE '^(ssh-|ecdsa-|sk-)' "$key"; then
            grep -E '^(ssh-|ecdsa-|sk-)' "$key" > "$WORKDIR/authorized_keys"; break
        else warn "$key não parece uma chave pública de SSH."; def=''
        fi
    done
    {
        echo "# fzmacinstall: sugestões para o fzmac-primeiro-boot.command"
        [[ -n $tz ]] && echo "FUSO=$tz"
        [[ -n $name ]] && echo "NOME=$name"
    } > "$WORKDIR/fzmac-primeiro-boot.conf"
    FIRST_BOOT=1
}
first_boot_notes() {
    (( FIRST_BOOT )) || return 0
    cat <<'EOF'

Depois que o macOS estiver instalado e o seu usuário criado, abra o Terminal do macOS e rode:
  bash /Volumes/CATREC/fzmac/fzmac-primeiro-boot.command
Ele ajusta o fuso e o nome e pergunta se liga o acesso remoto (SSH). Para desligar o acesso depois:
  bash /Volumes/CATREC/fzmac/fzmac-primeiro-boot.command desligar
EOF
}

# ------------------------------------------------------------------ recovery e OpenCore
RECOVERY_DIR=''
obtain_recovery() {
    local a board dest tool
    echo
    a=${FZ_RECOVERY_DIR:-}
    ask a "Pasta com.apple.recovery.boot já baixada (Enter baixa da Apple)" "$a"
    if [[ -n $a ]]; then
        [[ -s $a/BaseSystem.dmg && -s $a/BaseSystem.chunklist ]] || die "$a não tem BaseSystem.dmg e BaseSystem.chunklist."
        RECOVERY_DIR=$a
    else
        need curl python3
        ask board "Board-ID do recovery" "${RECOVERY_BOARD:-$CATALINA_BOARD}"
        mkdir -p "$WORKDIR"
        dest=$WORKDIR/recovery-$board-${RECOVERY_MLB:-0}/com.apple.recovery.boot
        if [[ ! -s $dest/BaseSystem.dmg || ! -s $dest/BaseSystem.chunklist ]]; then
            info "Baixando o recovery da Apple (~500 MB) ..."
            # Prefere o macrecovery.py que veio dentro da release do OpenCore já baixada (mesma versão da EFI, zip conferido);
            # só busca o da branch master quando não há release em cache (perfis 3 e 4).
            tool=$(ls -d "$WORKDIR"/cache/oc-*/Utilities/macrecovery/macrecovery.py 2>/dev/null | sort -V | tail -1 || true)
            if [[ -z $tool ]]; then
                tool=$WORKDIR/macrecovery.py
                curl -fsSL -o "$tool" "$MACRECOVERY_URL"
            fi
            rm -rf "$dest.part" "$dest"; mkdir -p "$dest.part"
            python3 "$tool" -b "$board" -m "${RECOVERY_MLB:-00000000000000000}" -n BaseSystem -o "$dest.part" download \
                || die "o download do recovery falhou."
            [[ -s $dest.part/BaseSystem.dmg && -s $dest.part/BaseSystem.chunklist ]] || die "download do recovery incompleto."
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
d["Misc"]["Boot"]["PickerMode"] = "Builtin"  # o menu gráfico do KVM-Opencore v21 trava em host AMD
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
    ask a "Imagem do OpenCore KVM (Enter baixa a última release)" "$a"
    if [[ -n $a ]]; then
        [[ -s $a ]] || die "$a não existe."
        OC_IMAGE=$a
    else
        need curl gunzip
        mkdir -p "$WORKDIR"
        OC_IMAGE=$WORKDIR/OpenCore.iso
        if [[ ! -s $OC_IMAGE ]]; then
            info "Baixando o OpenCore (KVM-Opencore) ..."
            url=$(curl -fsSL "$OPENCORE_API" | grep -o '"browser_download_url": *"[^"]*OpenCore-v[^"]*\.iso\.gz"' | cut -d'"' -f4 | head -1 || true)
            [[ -n $url ]] || die "não achei o OpenCore-*.iso.gz na última release."
            curl -fsSL "$url" | gunzip > "$OC_IMAGE"
        fi
    fi
}

# Gera a EFI nativa a partir de um perfil de hardware e escolhe a versão do macOS
HW_TOOL="$(dirname "$(readlink -f "$0")")/fzmac_hw.py"
RECOVERY_BOARD=''; RECOVERY_MLB=''
TARGET_INTERNAL=0   # 1 quando o macOS vai para o próprio disco interno (opção 6 com OpenCore na EFI existente)
stage_native() {   # stage_native PERFIL
    local prof=$1 rc=0 a n=0 def=1 line chosen=''
    local -a rows=() flags=() opt=()
    [[ -f $HW_TOOL ]] || die "fzmac_hw.py não encontrado ao lado do instalador."
    echo
    info "Análise do hardware:"
    python3 "$HW_TOOL" plan --profile "$prof" --json "$WORKDIR/plano.json" || rc=$?
    (( rc == 0 )) || die "não consegui ler o perfil de hardware ($prof). Colete de novo com: fzmacinstall.sh --collect"
    # CPU ainda sem regra no gerador: não é veredito. Quem decide o caminho é o usuário.
    mapfile -t rows < <(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
if d.get("platform_needed"):
    for p in d["platforms"]:
        print(p["key"] + "|" + p["name"])
' "$WORKDIR/plano.json")
    if (( ${#rows[@]} )); then
        echo
        echo "O gerador ainda não tem regra para esta CPU. Isso não diz que o macOS não roda nela."
        echo "Dá para tentar com as regras de uma plataforma conhecida. Escolha a mais parecida:"
        for line in "${rows[@]}"; do n=$((n+1)); echo "  $n) ${line#*|}"; done
        echo "  0) Parar aqui e seguir por outro caminho (EFI própria, ou enviar o perfil ao projeto)"
        while :; do
            ask a "Plataforma" ""
            [[ $a =~ ^[0-9]+$ ]] && (( a <= ${#rows[@]} )) && break
            warn "escolha um número da lista."
        done
        if (( a == 0 )); then
            info "Nada foi gravado. O perfil está em $prof: use a opção 4 (Pasta EFI própria) ou envie o perfil ao projeto."
            exit 0
        fi
        opt+=(--platform "${rows[a-1]%%|*}")
        python3 "$HW_TOOL" plan --profile "$prof" --json "$WORKDIR/plano.json" "${opt[@]}" \
            || die "a análise com a plataforma escolhida falhou."
        n=0; rows=()
    fi
    echo
    echo "Rede no recovery (o Reinstall macOS baixa da Apple):"
    echo "  1) Ethernet compatível ou adaptador USB-Ethernet (RTL8153, AX88179, Apple)"
    echo "  2) Celular Android por ancoragem USB (inclui HoRNDIS)"
    while :; do ask a "Rede" "1"; [[ $a =~ ^[12]$ ]] && break; warn "opção inválida."; done
    [[ $a == 2 ]] && opt+=(--tether android)
    if [[ $TARGET_INTERNAL == 1 ]]; then
        echo "O macOS vai para o disco interno: ele fica visível para o macOS (a opção de esconder o NVMe não se aplica)."
    else
        yesno "Esconder o NVMe/SSD interno do macOS durante a instalação (protege o Linux/Windows)?" s && opt+=(--hide-nvme)
    fi
    yesno "Teclado ABNT2 (português do Brasil)?" s && opt+=(--lang pt-BR:128)
    yesno "Incluir o driver do trackpad I2C (VoodooI2C)? Na primeira instalação, prefira mouse USB" n && opt+=(--i2c-hid)
    yesno "Usar o OpenCore DEBUG (grava log do boot na partição EFI)?" s && opt+=(--oc-debug)
    mapfile -t rows < <(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
for o in d["oses"]:
    print("|".join([o["key"], o["label"], o["board"], o["mlb"], "1" if o["key"] == d["default_os"] else "0"]))
' "$WORKDIR/plano.json")
    (( ${#rows[@]} )) || die "o plano veio sem a lista de versões do macOS (erro do gerador; envie o perfil ao projeto)."
    echo
    echo "Versão do macOS (Catalina é a única já testada de ponta a ponta):"
    for line in "${rows[@]}"; do
        n=$((n+1))
        IFS='|' read -r _ a _ _ chosen <<<"$line"
        [[ $chosen == 1 ]] && def=$n
        echo "  $n) $a"
    done
    while :; do
        ask a "Versão" "$def"
        [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#rows[@]} )) && break
        warn "opção inválida."
    done
    IFS='|' read -r chosen _ RECOVERY_BOARD RECOVERY_MLB _ <<<"${rows[a-1]}"
    if python3 -c 'import anthropic' 2>/dev/null && yesno "Pedir revisão do plano ao Claude (usa a sua cota de API)?" n; then
        python3 "$HW_TOOL" ai-review --profile "$prof" || warn "a revisão por IA falhou; seguindo sem ela."
    fi
    [[ ${FZ_NO_EXTERNAL_TOOLS:-0} == 1 ]] && flags+=(--no-external-tools)
    info "Gerando a EFI para $chosen ..."
    command -v iasl >/dev/null && flags+=(--iasl "$(command -v iasl)")
    python3 "$HW_TOOL" build --profile "$prof" --os "$chosen" --out "$STAGED_EFI" --cache "$WORKDIR/cache" \
        "${opt[@]+"${opt[@]}"}" "${flags[@]+"${flags[@]}"}"
}

# Monta em $WORKDIR/EFI-staged a pasta EFI que será gravada, já com ScanPolicy=0
STAGED_EFI=''
stage_efi() {
    local p a
    echo
    echo "Perfil do OpenCore:"
    echo "  1) Nativo: detectar o hardware desta máquina"
    echo "  2) Nativo: usar o perfil JSON coletado na máquina de destino (fzmacinstall.sh --collect)"
    echo "  3) VM: KVM-Opencore (só para testar o disco numa VM)"
    echo "  4) Pasta EFI própria"
    while :; do
        ask p "Perfil" "1"
        [[ $p =~ ^[1-4]$ ]] && break
        warn "opção inválida."
    done
    mkdir -p "$WORKDIR"
    STAGED_EFI=$WORKDIR/EFI-staged
    rm -rf "$STAGED_EFI"; mkdir -p "$STAGED_EFI"
    case $p in
        1)  rm -rf "$WORKDIR/acpi"
            python3 "$HW_TOOL" collect --acpi-dir "$WORKDIR/acpi" > "$WORKDIR/perfil.json"
            stage_native "$WORKDIR/perfil.json" ;;
        2)  ask a "Arquivo do perfil JSON" ""
            [[ -s $a ]] || die "$a não existe."
            stage_native "$a" ;;
        3)  obtain_oc_image
            attach "$OC_IMAGE" -r
            wait_part "${LOOP}p1"
            mount_tmp "${LOOP}p1" ro
            cp -r "$MNT/EFI" "$STAGED_EFI/"
            unmount_all ;;
        4)  ask a "Pasta que contém EFI/OC/OpenCore.efi" ""
            [[ -f $a/EFI/OC/OpenCore.efi ]] || die "$a/EFI/OC/OpenCore.efi não existe."
            cp -r "$a/EFI" "$STAGED_EFI/"
            warn "EFI própria: o boot nativo depende de o config.plist casar com o hardware." ;;
    esac
    [[ -f $STAGED_EFI/EFI/BOOT/BOOTx64.efi ]] || die "falta EFI/BOOT/BOOTx64.efi: sem ele o disco externo não boota."
    [[ -f $STAGED_EFI/EFI/OC/config.plist ]]  || die "falta EFI/OC/config.plist."
    patch_scanpolicy "$STAGED_EFI/EFI/OC/config.plist"
}

# ------------------------------------------------------------------ menu do OpenCore
# Por etapas: o OpenCore segue sozinho para a única entrada visível (instalador -> continuação -> macOS instalado).
# A etapa não é guardada em lugar nenhum: sai do que existe no disco, por isso não depende da NVRAM nem da porta USB.
MENU_MODE=manual
MENU_LABEL='Instalar o macOS (recovery da Apple)'
apply_menu() {   # apply_menu PASTA_COM_EFI MODO
    [[ -f $HW_TOOL ]] || return 0
    python3 "$HW_TOOL" menu --efi "$1" --mode "$2" --bus usb
    MENU_MODE=$2
    MENU_LABEL=$(python3 "$HW_TOOL" menu --efi "$1" --label)
}
choose_menu() {   # choose_menu [DISCO]; depende de MAC_GIB (plan_layout) e de STAGED_EFI
    local tran='' a
    [[ -f $HW_TOOL && -f $STAGED_EFI/EFI/OC/config.plist ]] || return 0
    if [[ -n ${1:-} && -b $1 ]]; then tran=$(lsblk -dno TRAN "$1" 2>/dev/null || true); fi
    echo
    echo "Menu do OpenCore:"
    if [[ $MAC_GIB == 0 ]]; then
        echo "  Manual: sem partição do macOS neste disco, o sistema vai para outro disco e o menu precisa mostrar todos."
        apply_menu "$STAGED_EFI" manual; return 0
    fi
    if [[ -n $tran && $tran != usb ]]; then
        echo "  Manual: este disco não está em USB ($tran). O modo por etapas só varre discos USB,"
        echo "  para nunca seguir sozinho para o sistema de outro disco."
        apply_menu "$STAGED_EFI" manual; return 0
    fi
    echo "  1) Por etapas (o disco fica ligado por USB): o menu segue sozinho depois de 10 segundos."
    echo "     1º boot: instalador. Boots seguintes: continuação da instalação. Depois: o macOS instalado."
    echo "     O instalador, as ferramentas e os outros discos ficam escondidos; ESPAÇO para a contagem e mostra tudo."
    echo "  2) Manual: mostra tudo e espera a sua escolha (como era até a versão 1.0)."
    while :; do ask a "Menu" "1"; [[ $a =~ ^[12]$ ]] && break; warn "opção inválida."; done
    if [[ $a == 1 ]]; then
        apply_menu "$STAGED_EFI" etapas
        echo
        echo "  ${c_warn}Guarde isto:${c_0} o menu continua sozinho na etapa prevista. Em caso de emergência ou erro,"
        echo "  segure ESPAÇO quando o menu aparecer: a contagem para e todas as opções aparecem."
        echo "  O mesmo texto vai no arquivo LEIA-ME.txt da partição CATREC."
    else
        apply_menu "$STAGED_EFI" manual
    fi
}
menu_readme() {   # texto sem acentos: também é lido no UEFI Shell e no Terminal do recovery
    echo "fzmacinstall - como este disco inicia"
    echo "====================================="
    echo
    if [[ $MENU_MODE == etapas ]]; then
        cat <<'TXT'
MENU POR ETAPAS
O menu do OpenCore continua sozinho na etapa prevista depois de 10 segundos.
A linha que vai iniciar aparece com um asterisco (*). Nao ha contagem na tela.
EM CASO DE EMERGENCIA OU ERRO, SEGURE A TECLA ESPACO quando o menu aparecer:
a contagem para e o menu mostra todas as opcoes. Escolha com as setas e Enter.

  1o boot ........ "Instalar o macOS: etapa 1" (demora alguns minutos para abrir)
  boots seguintes  "macOS Installer": a instalacao continua sozinha
  depois ......... o macOS instalado (aparece com o nome que voce deu ao volume)

Depois de ESPACO a seta comeca no instalador: desca ate o macOS se quiser o sistema.
A cada reinicio a BIOS precisa iniciar por este disco (menu de boot da BIOS; F12 em
muitas maquinas). O Linux ou o Windows do disco interno NAO aparecem neste menu:
entre neles pelo menu de boot da BIOS.

Se o menu mostrar so "UEFI Shell" e "Reset NVRAM", sem o instalador, o disco nao
foi reconhecido como USB. Volte ao Linux e troque para o menu manual:
  sudo ./fzmacinstall.sh --menu /dev/sdX manual
TXT
    else
        cat <<'TXT'
MENU MANUAL
O menu mostra todas as entradas e espera. Escolha com as setas e Enter.

  1o boot ........ "Instalar o macOS" (a entrada termina com "(dmg)")
  boots seguintes  "macOS Installer"
  depois ......... o macOS instalado (aparece com o nome que voce deu ao volume)

Para o menu seguir sozinho: sudo ./fzmacinstall.sh --menu /dev/sdX etapas
TXT
    fi
    cat <<'TXT'

No instalador: Utilitario de Disco > apague SO a particao MACOS deste disco (APFS).
Nunca apague o disco inteiro: a EFI e o instalador estao nele.

Quanto esperar:
  - Tela parada antes de o instalador abrir: e a leitura do instalador. Espere ate 10 minutos.
  - Tela parada na linha "EXITBS:START" por mais de 2 minutos: esse boot travou.
    Segure o botao de energia ate desligar, ligue de novo e repita. Tente ate 3 vezes.
TXT
}
switch_menu() {   # switch_menu DISCO_OU_IMAGEM [etapas|manual]: mostra ou troca o menu de um disco já preparado
    local dev mode=${2:-} reason lp
    [[ -f $HW_TOOL ]] || die "fzmac_hw.py não encontrado ao lado do instalador."
    [[ -z $mode || $mode == etapas || $mode == manual ]] || die "modo desconhecido: $mode (use etapas ou manual)."
    dev=$(readlink -f "$1")
    [[ -e $dev ]] || die "$1 não existe."
    need losetup blockdev udevadm python3
    if [[ -b $dev ]]; then
        # Mesma regra da gravação: nada montado, nada em uso, nunca o disco do sistema
        reason=$(target_problem "$dev") || die "$dev: $reason"
        if [[ $mode == etapas && $(lsblk -dno TRAN "$dev" 2>/dev/null) != usb ]]; then
            warn "$dev não está em USB agora: o modo por etapas só funciona com o disco ligado por USB no boot."
        fi
    fi
    attach "$dev"
    wait_part "${LOOP}p1"
    lp=$LOOP
    mount_tmp "${lp}p1"
    [[ -f $MNT/EFI/OC/config.plist ]] || die "a partição 1 de $dev não tem EFI/OC/config.plist."
    if [[ -n $mode ]]; then
        cp "$MNT/EFI/OC/config.plist" "$MNT/EFI/OC/config.antes-do-menu.plist"   # cópia para desfazer
        apply_menu "$MNT" "$mode"
    else
        python3 "$HW_TOOL" menu --efi "$MNT"
    fi
    sync; umount "$MNT"
    if [[ -n $mode && -b ${lp}p2 ]]; then
        mount_tmp "${lp}p2"
        if [[ -d $MNT/com.apple.recovery.boot ]]; then
            printf '%s' "$MENU_LABEL" > "$MNT/com.apple.recovery.boot/.contentDetails"
            menu_readme > "$MNT/LEIA-ME.txt"
            echo "  Nome do instalador no menu: $MENU_LABEL"
        fi
        sync; umount "$MNT"
    fi
    unmount_all
}

# ------------------------------------------------------------------ layout e gravação
EFI_MIB=0; REC_MIB=0; MAC_GIB=''
plan_layout() {   # plan_layout BYTES_DO_DESTINO
    local total=$1 total_mib rec_min efi_min free_mib mac_mib
    total_mib=$(( total / 1048576 ))
    efi_min=$(( $(du -sm "$STAGED_EFI" | cut -f1) + 32 ))
    (( efi_min < 200 )) && efi_min=200
    rec_min=$(( $(du -sm "$RECOVERY_DIR" | cut -f1) + 64 ))
    echo
    echo "Tamanho do destino: $(( total_mib / 1024 )) GiB"
    echo "Particionamento (GPT):"
    number EFI_MIB "Partição EFI, OpenCore (MiB)" 300 "$efi_min"
    local d; d=$(rec_default "$rec_min")
    number REC_MIB "Partição CATREC, recovery (MiB)" "$d" "$rec_min"
    free_mib=$(( total_mib - EFI_MIB - REC_MIB - 4 ))
    (( free_mib > 0 )) || die "destino pequeno demais para EFI + recovery."
    echo "Sobram $(( free_mib / 1024 )) GiB para o macOS."
    echo "  Enter = usar todo o resto  |  N = tamanho em GiB  |  0 = não criar partição do macOS"
    while :; do
        ask MAC_GIB "Partição MACOS (GiB)" "resto"
        if [[ $MAC_GIB == resto ]]; then
            (( free_mib / 1024 >= MIN_MAC_GIB )) && break
            warn "o resto tem $(( free_mib / 1024 )) GiB. O projeto só testou com ${MIN_MAC_GIB} GiB ou mais; o instalador da Apple pode pedir mais espaço."
            yesno "Tentar assim mesmo? (0 cria só o instalador)" n && break
        elif [[ $MAC_GIB == 0 ]]; then
            break
        elif [[ $MAC_GIB =~ ^[0-9]+$ ]]; then
            mac_mib=$(( MAC_GIB * 1024 ))
            if (( mac_mib > free_mib )); then warn "não cabe: máximo de $(( free_mib / 1024 )) GiB."
            elif (( MAC_GIB < MIN_MAC_GIB )); then
                warn "o projeto só testou com ${MIN_MAC_GIB} GiB ou mais; o instalador da Apple pode pedir mais espaço."
                yesno "Tentar com ${MAC_GIB} GiB assim mesmo?" n && break
            else break; fi
        else
            warn "resposta inválida."
        fi
    done
    echo
    echo "Plano:"
    echo "  1  EFI     FAT32  ${EFI_MIB} MiB   OpenCore e fallback EFI/BOOT/BOOTx64.efi"
    echo "  2  CATREC  FAT32  ${REC_MIB} MiB   recovery da Apple"
    case $MAC_GIB in
        0)     echo "  -  (sem partição do macOS; o resto fica livre)" ;;
        resto) echo "  3  MACOS  sem formato, todo o resto; formatar em APFS no Disk Utility" ;;
        *)     echo "  3  MACOS  sem formato, ${MAC_GIB} GiB; formatar em APFS no Disk Utility" ;;
    esac
}

# Ferramentas para rodar no macOS (pasta mac/ ao lado do instalador): vão para a pasta fzmac da partição CATREC,
# que o macOS monta sozinho em /Volumes/CATREC. Junto vão o perfil, o plano, o relatório do gerador e, se o
# usuário informou, a chave pública de SSH.
copy_mac_tools() {   # copy_mac_tools PONTO_DE_MONTAGEM_DA_CATREC
    local src f
    src="$(dirname "$HW_TOOL")/mac"
    [[ -d $src ]] || return 0
    mkdir -p "$1/fzmac"
    cp -r "$src/." "$1/fzmac/"
    for f in "$WORKDIR/perfil.json" "$WORKDIR/plano.json" "$STAGED_EFI/fzmac-relatorio.json" \
             "$WORKDIR/fzmac-primeiro-boot.conf" "$WORKDIR/authorized_keys"; do
        if [[ -f $f ]]; then cp "$f" "$1/fzmac/"; fi
    done
}

write_bootable() {   # write_bootable DESTINO
    local t=$1 a b sp
    info "Particionando $t ..."
    wipefs -a -q "$t" 2>/dev/null || true
    gpt_tool
    if [[ $GPT_TOOL == sgdisk ]]; then
        sgdisk --zap-all "$t" >/dev/null 2>&1 || true
        sgdisk -o "$t" >/dev/null
        sgdisk -n1:0:+"${EFI_MIB}"M -t1:ef00 -c1:EFI "$t" >/dev/null
        sgdisk -n2:0:+"${REC_MIB}"M -t2:0700 -c2:CATREC "$t" >/dev/null
        case $MAC_GIB in
            0) ;;
            resto) sgdisk -n3:0:0 -t3:af00 -c3:MACOS "$t" >/dev/null ;;
            *)     sgdisk -n3:0:+"${MAC_GIB}"G -t3:af00 -c3:MACOS "$t" >/dev/null ;;
        esac
    else
        # mesmo layout pelo sfdisk: sem "size" a última partição vai até o fim do disco
        {
            echo 'label: gpt'
            echo "size=${EFI_MIB}MiB, type=$T_ESP, name=\"EFI\""
            echo "size=${REC_MIB}MiB, type=$T_BASIC, name=\"CATREC\""
            case $MAC_GIB in
                0) ;;
                resto) echo "type=$T_HFS, name=\"MACOS\"" ;;
                *)     echo "size=${MAC_GIB}GiB, type=$T_HFS, name=\"MACOS\"" ;;
            esac
        } | "${SF[@]}" --wipe always --wipe-partitions always "$t" >/dev/null
    fi
    pt_rows "$t" >/dev/null || die "a tabela GPT nova de $t não pôde ser lida de volta."

    attach "$t"
    wait_part "${LOOP}p1"; wait_part "${LOOP}p2"
    local lp=$LOOP
    if [[ $MAC_GIB != 0 ]]; then
        wait_part "${lp}p3"
        dd if=/dev/zero of="${lp}p3" bs=1M count=16 conv=fsync status=none
    fi

    info "Gravando o OpenCore na partição EFI ..."
    mkfs.vfat -F32 -n EFI "${lp}p1" >/dev/null
    mount_tmp "${lp}p1"
    cp -r "$STAGED_EFI/EFI" "$MNT/"
    sync; umount "$MNT"

    info "Gravando o recovery na partição CATREC ..."
    mkfs.vfat -F32 -n CATREC "${lp}p2" >/dev/null
    mount_tmp "${lp}p2"
    copy_mac_tools "$MNT"
    cp -r "$RECOVERY_DIR" "$MNT/com.apple.recovery.boot"
    printf '%s' "$MENU_LABEL" > "$MNT/com.apple.recovery.boot/.contentDetails"   # nome da entrada no menu do OpenCore
    menu_readme > "$MNT/LEIA-ME.txt"
    sync; umount "$MNT"
    blockdev --flushbufs "$lp"; [[ -b $t ]] && blockdev --flushbufs "$t"

    info "Verificando o que foi gravado (releitura do destino) ..."
    mount_tmp "${lp}p1" ro
    sp=$(read_scanpolicy "$MNT/EFI/OC/config.plist")
    [[ $sp == "$(read_scanpolicy "$STAGED_EFI/EFI/OC/config.plist")" ]] || die "verificação: ScanPolicy gravado = $sp, diferente do preparado."
    [[ -f $MNT/EFI/BOOT/BOOTx64.efi && -f $MNT/EFI/OC/OpenCore.efi ]] || die "verificação: faltam binários EFI."
    echo "  EFI: BOOTx64.efi e OpenCore.efi presentes, ScanPolicy=$sp"
    umount "$MNT"
    mount_tmp "${lp}p2" ro
    a=$(sha256sum "$RECOVERY_DIR/BaseSystem.dmg" | cut -d' ' -f1)
    b=$(sha256sum "$MNT/com.apple.recovery.boot/BaseSystem.dmg" | cut -d' ' -f1)
    [[ $a == "$b" ]] || die "verificação: BaseSystem.dmg gravado difere do original."
    echo "  CATREC: BaseSystem.dmg confere, sha256 ${a:0:16}..."
    cmp -s "$RECOVERY_DIR/BaseSystem.chunklist" "$MNT/com.apple.recovery.boot/BaseSystem.chunklist" \
        || die "verificação: chunklist gravado difere do original."
    unmount_all
    [[ -b $t ]] && { blockdev --rereadpt "$t" 2>/dev/null || true; udevadm settle; }
    pt_verify "$t" || die "verificação: a tabela GPT tem problemas."
    echo "  GPT: sem problemas"
    pt_print "$t"
    info "Gravação verificada."
}

maybe_register_boot() {   # maybe_register_boot DISCO
    [[ -b $1 ]] || return 0
    [[ -d /sys/firmware/efi ]] || return 0
    command -v efibootmgr >/dev/null || return 0
    echo
    echo "O disco já boota pelo menu de boot do firmware (EFI/BOOT/BOOTx64.efi)."
    echo "  Uma entrada fixa aparece com nome no menu de boot; a ordem atual (seu sistema primeiro) é mantida."
    if yesno "Registrar também uma entrada fixa no firmware DESTA máquina?" n; then
        local order new
        order=$(efibootmgr | sed -n 's/^BootOrder: //p')
        efibootmgr -c -d "$1" -p 1 -L "OpenCore macOS" -l '\EFI\BOOT\BOOTx64.efi' >/dev/null
        new=$(efibootmgr | sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\)\*\? OpenCore macOS.*/\1/p' | tail -1)
        # efibootmgr -c põe a entrada nova em primeiro; devolve a ordem original e coloca a nova no fim
        if [[ -n $order && -n $new ]]; then
            efibootmgr -o "$order,$new" >/dev/null
        fi
        info "Entrada 'OpenCore macOS' criada no fim da ordem de boot."
        efibootmgr | grep -E '^BootOrder|OpenCore macOS' || true
    fi
}

# ------------------------------------------------------------------ VM: partes comuns
enable_msrs() {
    [[ -r /sys/module/kvm/parameters/ignore_msrs ]] || return 0
    [[ $(cat /sys/module/kvm/parameters/ignore_msrs) == Y ]] && return 0
    if yesno "kvm.ignore_msrs está desligado (o macOS dá kernel panic sem ele). Ligar e persistir?" s; then
        echo 1 > /sys/module/kvm/parameters/ignore_msrs
        echo 0 > /sys/module/kvm/parameters/report_ignored_msrs
        echo 'options kvm ignore_msrs=1 report_ignored_msrs=0' > /etc/modprobe.d/kvm.conf
        info "ignore_msrs ligado."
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
    die "OVMF não encontrado (instale ovmf ou edk2-ovmf)."
}

qemu_ready() {
    need qemu-system-x86_64
    [[ -e /dev/kvm ]] || die "/dev/kvm não existe (VT-x desligado ou módulo kvm não carregado)."
    grep -qw sse4_2 /proc/cpuinfo || warn "a CPU deste host não tem SSE4.2, que o macOS 10.14 ou mais novo usa: a VM de teste pode parar no boot. Tentando assim mesmo."
    find_ovmf
    enable_msrs
}

# write_launcher ARQUIVO DIR NOME MEM CORES VNC ; linhas de disco vêm na entrada padrão
write_launcher() {
    local f=$1 d=$2 name=$3 mem=$4 cores=$5 vnc=$6 flags disks hotplug=''
    flags=$(cpu_flags)
    # A opção só existe a partir do QEMU 6.1; antes disso o hotplug ACPI nem está ligado no q35
    if qemu-system-x86_64 -device ICH9-LPC,help 2>/dev/null | grep -q acpi-pci-hotplug-with-bridge-support; then
        hotplug='-global ICH9-LPC.acpi-pci-hotplug-with-bridge-support=off '
    fi
    disks=$(cat)
    [[ -f $d/OVMF_VARS.fd ]] || cp "$OVMF_VARS" "$d/OVMF_VARS.fd"
    cat > "$f" <<EOF
#!/usr/bin/env bash
# Gerado por fzmacinstall.sh. VNC em ${vnc}; monitor em ${d}/monitor.sock; QMP em ${d}/qmp.sock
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

Instalação (console da VM):
  1. No menu do OpenCore escolha "Instalar o macOS ... (dmg)". No menu por etapas ele segue sozinho em 10 s
     e ESPAÇO para a contagem. A tela fica ~5 min parada antes de o instalador abrir: é normal.
  2. Disk Utility > View > Show All Devices > selecione o disco > Erase: Macintosh HD, APFS, GUID.
  3. Reinstall macOS > Macintosh HD (baixa ~8 GB da Apple).
  4. Nos reboots, escolha "macOS Installer"; no fim, "Macintosh HD".
EOF
}

# O que esperar nos boots pelo disco gravado, com tempos medidos em hardware real (10 a 12/11/2026).
boot_notes() {
    local diag
    diag="$(dirname "$HW_TOOL")/fzmac_bootdiag.py"
    cat <<EOF

O que esperar ao iniciar o computador por este disco:
  1. No menu do OpenCore escolha "CATREC (dmg)" (ou "${MENU_LABEL}").
     A tela pode ficar parada por vários minutos numa linha "Trying 64-bit XNU hook" (ou na maçã).
     Não é trava: é a leitura do instalador a partir do disco. Em USB 2 levou 3 minutos e meio.
     Espere 10 minutos antes de desistir.
  2. A linha "EXITBS:START" marca a passagem para o macOS. O texto do sistema deve aparecer em poucos segundos.
     Se a tela ficar parada nessa linha por mais de 2 minutos, esse boot travou:
     segure o botão de energia até desligar, ligue de novo e repita a mesma escolha.
  3. Travar em alguns boots e passar em outros, sem mudar nada, é um caso conhecido:
     a posição do macOS na memória é sorteada a cada boot, e em alguns computadores só parte das posições funciona.
     Tente até 3 vezes. Isso tem ajuste; não é sinal de que a máquina não serve.
EOF
    if [[ -f $diag ]]; then
        cat <<EOF
  4. Para descobrir quais posições funcionam, depois de alguns boots rode no Linux, com a partição EFI
     deste disco montada (troque /mnt/efi pelo ponto de montagem):
       python3 $diag logs --oc /mnt/efi
EOF
    fi
}

# ------------------------------------------------------------------ 1. disco físico
mode_disk() {
    local t id
    need sfdisk mkfs.vfat losetup wipefs blockdev udevadm python3 sha256sum
    pick_disk t
    id=$(disk_identity "$t")
    [[ $(lsblk -dno RM "$t") == 1 || $(lsblk -dno TRAN "$t") == usb ]] \
        || warn "$t não se identifica como disco removível ou USB: confira se é o disco certo."
    stage_efi
    first_boot_setup
    obtain_recovery
    plan_layout "$(size_bytes "$t")"
    choose_menu "$t"
    confirm_destroy "$TARGET_TYPED" "($(lsblk -dno SIZE "$t"), $(lsblk -dno MODEL "$t"))"
    # Revalida: o disco pode ter mudado durante os downloads e as perguntas
    recheck_target "$t" "$id"
    write_bootable "$t"
    maybe_register_boot "$t"
    first_boot_notes
    offer_boot_test "$t"
    boot_notes
}

# ------------------------------------------------------------------ 6. disco que já tem outro sistema
# Para instalar o macOS ao lado de outro sistema (ex.: o Linux do NVMe interno), num disco GPT. O instalador lista os
# destinos possíveis do disco escolhido: cada trecho livre de 1 GiB ou mais e cada partição que não está em uso,
# inclusive a criada antes no cfdisk/gparted e deixada sem formato. O usuário escolhe pelo número onde fica a MACOS
# (sem formato, o macOS formata em APFS) e onde fica a CATREC (FAT32, recovery da Apple e ferramentas do macOS):
# junto, no início do mesmo destino, ou noutro item da lista. Só o que foi escolhido muda; partição com sistema de
# arquivos só é usada depois de o usuário digitar o caminho dela.
# Antes de gravar guarda a tabela GPT e confere a cópia (pt_backup); no fim confere que as outras partições não
# mudaram e que o kernel vê as partições novas com o tamanho certo.
#
# OpenCore: quando o disco já tem partição EFI, o instalador pode gravar o OpenCore nela, na pasta EFI/OC, e criar
# uma opção de boot do firmware para \EFI\OC\OpenCore.efi no fim da ordem de boot. Do que já existe na partição só
# a pasta EFI/OC é escrita: EFI/BOOT e a pasta do sistema instalado ficam como estão. Desde o OpenCore 0.6.6 o
# firmware inicia o OpenCore.efi direto, sem BOOTx64.efi no meio, e assim outro sistema que regrave EFI/BOOT não
# derruba o OpenCore (guia da Dortania, OpenCore Post-Install, "Using LauncherOption").
# Sem essa escolha, o OpenCore continua sendo o de outro disco ou pendrive; o config.plist dele não pode esconder
# este disco (entrada de DeviceProperties com class-code FFFFFFFF, opção "Esconder o NVMe").
part_dev() {   # part_dev DISCO N: nome da partição N (nvme0n1 -> nvme0n1p5, sda -> sda5, loop0 -> loop0p5)
    if [[ $1 =~ [0-9]$ ]]; then echo "${1}p$2"; else echo "$1$2"; fi
}

# ------------------------------------------------------------------ tabela GPT: sgdisk ou sfdisk
# A tabela é LIDA sempre pelo sfdisk (util-linux, --json) e ESCRITA pelo sgdisk quando ele funciona de verdade aqui,
# senão pelo sfdisk. "Funcionar" é medido num disco de teste de 8 MiB: o sgdisk cria uma partição, grava a cópia da
# tabela e o sfdisk confere o resultado. Isso pega o sgdisk 1.0.9 do Deepin 25 (falha de leitura dos argumentos com
# a libpopt 1.19) e um sgdisk que roda isolado noutra raiz (chroot), que não enxerga os arquivos daqui e sai com 0.
# FZ_GPT_TOOL=sgdisk|sfdisk força uma das duas (testes).
GPT_TOOL=''
T_ESP=C12A7328-F81F-11D2-BA4B-00A0C93EC93B      # partição EFI (UEFI 2.x, tabela 5.3.3)
T_BASIC=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7    # dados básicos (FAT32 da CATREC; código 0700 do sgdisk)
T_HFS=48465300-0000-11AA-AA11-00306543ECAC      # Apple HFS+ (código AF00): o instalador do macOS converte em APFS
# tipos sem sistema de arquivos que não podem virar destino: Microsoft reservada (MSR), BIOS boot, recovery do
# Windows, Linux swap, LVM, RAID e LUKS (tabela de tipos do util-linux, libfdisk/src/gpt.c)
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
    command -v sfdisk >/dev/null || die "comando 'sfdisk' não encontrado (pacote util-linux ou fdisk da distribuição)."
    case ${FZ_GPT_TOOL:-auto} in
        sgdisk) need sgdisk; GPT_TOOL=sgdisk ;;
        sfdisk) GPT_TOOL=sfdisk ;;
        *) if sgdisk_works; then GPT_TOOL=sgdisk
           else
               GPT_TOOL=sfdisk
               command -v sgdisk >/dev/null && warn "o sgdisk deste sistema não grava corretamente num disco de teste; a tabela GPT será escrita pelo sfdisk."
           fi ;;
    esac
    echo "  Tabela GPT: escrita pelo $GPT_TOOL ($("$GPT_TOOL" --version 2>&1 | head -1))"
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
elif mode == "free":   # trechos livres alinhados, do maior para o menor: INÍCIO FIM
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
pt_rows() { pt_json "$1" | python3 -c "$PY_GPT" rows; }   # N INÍCIO FIM TIPO UUID NOME (separados por TAB)
pt_free() {   # pt_free DISCO: trechos livres de 1 GiB ou mais, alinhados em 1 MiB
    local ss; ss=$(blockdev --getss "$1" 2>/dev/null || echo 512)
    pt_json "$1" | python3 -c "$PY_GPT" free $(( 1048576 / ss )) $(( 1073741824 / ss ))
}
pt_table_len() { sfdisk --dump "$1" 2>/dev/null | sed -n 's/^table-length: *//p'; }
esp_numbers() { pt_rows "$1" | awk -F'\t' -v t="$T_ESP" '$4 == t { print $1 }'; }
esp_number() { esp_numbers "$1" | head -1; }   # primeira partição EFI do disco (vazio: não tem)

# Escrita. O sfdisk não relê a tabela nem avisa o kernel (--no-reread --no-tell-kernel): o disco pode ter o sistema
# em uso. Quem chama avisa o kernel com partx depois (pt_kernel).
SF=(sfdisk -q --no-reread --no-tell-kernel)
pt_new() {   # pt_new DISCO N INÍCIO FIM TIPO NOME
    if [[ $GPT_TOOL == sgdisk ]]; then
        sgdisk -n"$2":"$3":"$4" -t"$2":"$5" -c"$2":"$6" "$1" >/dev/null
    else
        printf 'start=%s, size=%s, type=%s, name="%s"\n' "$3" $(( $4 - $3 + 1 )) "$5" "$6" \
            | "${SF[@]}" --wipe never --wipe-partitions never -N "$2" "$1" >/dev/null 2>&1
    fi
}
pt_del() {   # pt_del DISCO N
    if [[ $GPT_TOOL == sgdisk ]]; then sgdisk -d"$2" "$1" >/dev/null
    else "${SF[@]}" --delete "$1" "$2" >/dev/null; fi
}
pt_set() {   # pt_set DISCO N TIPO NOME: troca tipo e nome, mantém início, fim e UUID
    if [[ $GPT_TOOL == sgdisk ]]; then sgdisk -t"$2":"$3" -c"$2":"$4" "$1" >/dev/null
    else "${SF[@]}" --part-type "$1" "$2" "$3" >/dev/null && "${SF[@]}" --part-label "$1" "$2" "$4" >/dev/null; fi
}
pt_verify() {   # pt_verify DISCO: 0 quando a tabela não tem problema
    local a
    if [[ $GPT_TOOL == sgdisk ]]; then a=$(sgdisk -v "$1" 2>&1 || true); [[ $a == *'No problems found'* ]]
    else sfdisk --verify "$1" >/dev/null 2>&1; fi
}
pt_print() { sfdisk -l "$1" 2>/dev/null | sed -n '/^Device\|^Dispositivo/,$p'; }
pt_kernel() {   # pt_kernel DISCO N...: o kernel esquece as partições N e relê o disco
    local n
    for n in "${@:2}"; do partx -d --nr "$n" "$1" 2>/dev/null || true; done
    partx -a "$1" 2>/dev/null || true
    partx -u "$1" 2>/dev/null || true
    udevadm settle
}

# Cópia da tabela GPT antes de alterar o disco. A cópia é conferida: o arquivo existe aqui, não está vazio e,
# restaurado num disco de teste do mesmo tamanho, dá as mesmas partições. Sem isso o instalador para.
GPT_BAK=''; GPT_RESTORE=''
pt_backup() {   # pt_backup DISCO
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
    (( rc == 0 )) || die "não consegui guardar a tabela GPT ($GPT_TOOL saiu com $rc); nada foi alterado."
    [[ -s $GPT_BAK ]] || die "o $GPT_TOOL terminou sem erro, mas a cópia da tabela GPT não apareceu em $GPT_BAK; nada foi alterado."
    ss=$(blockdev --getss "$t" 2>/dev/null || echo 512)
    if [[ $ss == 512 ]]; then
        img=$(mktemp --suffix=.img "$WORKDIR/gpt-confere.XXXXXX")
        truncate -s "$(size_bytes "$t")" "$img"
        if [[ $GPT_TOOL == sgdisk ]]; then sgdisk --load-backup="$GPT_BAK" "$img" >/dev/null 2>&1 || true
        else sfdisk -q "$img" < "$GPT_BAK" >/dev/null 2>&1 || true; fi
        [[ $(pt_rows "$img") == "$(pt_rows "$t")" ]] || { rm -f "$img"; die "a cópia da tabela GPT em $GPT_BAK não restaura as mesmas partições; nada foi alterado."; }
        rm -f "$img"
        echo "  Cópia da tabela GPT: $GPT_BAK (restaurada num disco de teste: mesmas partições)"
    else
        echo "  Cópia da tabela GPT: $GPT_BAK"
    fi
}

# EFI própria ou gerada com "Esconder o NVMe": a entrada class-code FFFFFFFF em DeviceProperties tira o disco interno
# da vista do macOS (ver fzmac_hw.py, opção --hide-nvme). Com o macOS indo para o disco interno ela tem de sair.
unhide_internal() {   # unhide_internal CONFIG.plist [aplicar]: lista as entradas; com "aplicar", retira
    python3 - "$1" "${2:-}" <<'PY'
import plistlib, sys
path, apply = sys.argv[1], sys.argv[2] == "aplicar"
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

# Opção de boot do firmware para o OpenCore de uma partição EFI. A ordem de boot atual é mantida e a opção nova
# fica no fim; se a mesma opção já existe (instalador rodado de novo), é aproveitada.
OC_BOOT_LABEL='OpenCore macOS'
OC_BOOT_NUM=''
boot_numbers() { sed -n 's/^Boot\([0-9A-Fa-f]\{4\}\)[* ].*/\1/p'; }
register_oc_option() {   # register_oc_option DISCO N_DA_PARTIÇÃO_EFI
    local order uuid cur before
    OC_BOOT_NUM=''
    if [[ ! -d ${FZ_EFIVARS_DIR:-/sys/firmware/efi} ]] || ! command -v efibootmgr >/dev/null; then
        warn "sem acesso às variáveis do firmware (boot não UEFI, ou falta o efibootmgr): a opção de boot não foi criada."
        echo "  Crie depois, com o sistema iniciado em UEFI:"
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
        echo "  Opção de boot Boot$OC_BOOT_NUM já aponta para o OpenCore desta partição: mantida."
        return 0
    fi
    order=$(sed -n 's/^BootOrder: //p' <<<"$cur")
    before=$(boot_numbers <<<"$cur")
    efibootmgr -c -d "$1" -p "$2" -L "$OC_BOOT_LABEL" -l '\EFI\OC\OpenCore.efi' >/dev/null \
        || { warn "o firmware recusou a opção de boot; o OpenCore está gravado e dá para criar a opção depois."; return 0; }
    # o número da opção nova é o que não existia antes (pode haver outra opção com o mesmo nome, de outro disco)
    OC_BOOT_NUM=$(efibootmgr | boot_numbers | grep -vxF -f <(printf '%s\n' "$before") | head -1 || true)
    # efibootmgr -c põe a opção nova em primeiro; devolve a ordem original e coloca a nova no fim
    if [[ -n $order && -n $OC_BOOT_NUM ]]; then
        efibootmgr -o "$order,$OC_BOOT_NUM" >/dev/null
    fi
    info "Opção '$OC_BOOT_LABEL' (Boot${OC_BOOT_NUM:-?}) criada no fim da ordem de boot; o sistema atual continua em primeiro."
    efibootmgr | grep -E "^BootOrder|$OC_BOOT_LABEL" || true
}

# Grava a pasta EFI/OC preparada na partição EFI que o disco já tem. Só EFI/OC é escrita. Antes de qualquer
# gravação a partição EFI inteira é copiada para a pasta de trabalho e a cópia é conferida. A troca da EFI/OC só
# acontece depois de a pasta nova conferir.
ESP_DEV=''; ESP_MNT=''; ESP_OWN_MOUNT=0; ESP_OLD_BAK=''; ESP_FULL_BAK=''
esp_open() {   # esp_open DISCO N: monta (ou acha montada) a partição EFI; define ESP_DEV e ESP_MNT
    ESP_DEV=$(part_dev "$1" "$2")
    [[ -b $ESP_DEV ]] || die "partição EFI $ESP_DEV não encontrada."
    [[ $(blkid -p -s TYPE -o value "$ESP_DEV" 2>/dev/null || lsblk -dno FSTYPE "$ESP_DEV") == vfat ]] \
        || die "$ESP_DEV não está em FAT; não gravo nela."
    ESP_MNT=$(findmnt -nro TARGET -S "$ESP_DEV" | head -1 || true)
    ESP_OWN_MOUNT=0
    if [[ -z $ESP_MNT ]]; then
        mount_tmp "$ESP_DEV"; ESP_MNT=$MNT; ESP_OWN_MOUNT=1
    elif findmnt -nro OPTIONS -S "$ESP_DEV" | head -1 | tr ',' '\n' | grep -qx ro; then
        die "$ESP_DEV está montada só para leitura em $ESP_MNT; não dá para gravar o OpenCore nela. Nada foi alterado."
    fi
}
esp_close() {
    sync
    if (( ESP_OWN_MOUNT )); then umount "$ESP_MNT"; ESP_OWN_MOUNT=0; fi
}
esp_plan() {   # esp_plan: confere o espaço antes de qualquer gravação; não altera nada
    local need_mib avail_mib old_mib=0 used_mib work_mib
    need_mib=$(( $(du -sm "$STAGED_EFI/EFI/OC" | cut -f1) + 8 ))
    avail_mib=$(( $(df -Pk "$ESP_MNT" | awk 'NR==2 {print $4}') / 1024 ))
    echo
    echo "Partição EFI que já existe: $ESP_DEV, montada em $ESP_MNT, ${avail_mib} MiB livres."
    echo "  O OpenCore preparado ocupa ${need_mib} MiB e vai para a pasta EFI/OC."
    if [[ -e $ESP_MNT/EFI/OC ]]; then
        old_mib=$(du -sm "$ESP_MNT/EFI/OC" | cut -f1)
        echo "  Já existe uma EFI/OC nela (${old_mib} MiB): fica guardada na cópia da partição e é trocada pela nova."
    fi
    # a pasta nova é gravada ao lado da antiga e só depois trocada: as duas precisam caber ao mesmo tempo
    (( avail_mib >= need_mib )) \
        || die "não cabe: faltam $(( need_mib - avail_mib )) MiB livres em $ESP_DEV. Nada foi alterado."
    used_mib=$(du -sm "$ESP_MNT" | cut -f1)
    mkdir -p "$WORKDIR"
    work_mib=$(( $(df -Pk "$WORKDIR" | awk 'NR==2 {print $4}') / 1024 ))
    (( work_mib >= used_mib + 16 )) \
        || die "a cópia da partição EFI (${used_mib} MiB) não cabe em $WORKDIR (${work_mib} MiB livres). Aponte FZ_WORKDIR para outra pasta. Nada foi alterado."
    echo "  Antes de gravar, a partição EFI inteira (${used_mib} MiB) é copiada para $WORKDIR e a cópia é conferida."
    echo "  As outras pastas da partição (EFI/BOOT e a do sistema instalado) não são alteradas."
}
esp_write() {   # esp_write: grava EFI/OC na partição EFI aberta e confere
    local new=$ESP_MNT/EFI/OC.fznovo f sp
    ESP_FULL_BAK=$WORKDIR/efi-antes-$(basename "$ESP_DEV")-$(date +%Y%m%d-%H%M%S)
    info "Copiando a partição EFI inteira para $ESP_FULL_BAK ..."
    mkdir -p "$ESP_FULL_BAK"
    cp -r "$ESP_MNT/." "$ESP_FULL_BAK/" || die "a cópia da partição EFI falhou. Nada foi alterado."
    diff -rq "$ESP_MNT" "$ESP_FULL_BAK" >/dev/null || die "a cópia da partição EFI não confere com o original. Nada foi alterado."
    echo "  Cópia conferida: $(cd "$ESP_FULL_BAK" && find . -type f | wc -l) arquivos"
    info "Gravando o OpenCore em $ESP_DEV (pasta EFI/OC) ..."
    mkdir -p "$ESP_MNT/EFI"
    rm -rf "$new"
    cp -r "$STAGED_EFI/EFI/OC" "$new" || { rm -rf "$new"; die "a cópia para $ESP_DEV falhou. A partição EFI ficou como estava."; }
    sync
    for f in OpenCore.efi config.plist; do
        cmp -s "$STAGED_EFI/EFI/OC/$f" "$new/$f" || { rm -rf "$new"; die "verificação: $f gravado difere do preparado. A partição EFI ficou como estava."; }
    done
    [[ $(cd "$STAGED_EFI/EFI/OC" && find . -type f | wc -l) == "$(cd "$new" && find . -type f | wc -l)" ]] \
        || { rm -rf "$new"; die "verificação: faltam arquivos na cópia. A partição EFI ficou como estava."; }
    if [[ -e $ESP_MNT/EFI/OC ]]; then
        ESP_OLD_BAK=$ESP_FULL_BAK/EFI/OC
        rm -rf "$ESP_MNT/EFI/OC"
        echo "  EFI/OC anterior guardada em $ESP_OLD_BAK"
    fi
    mv "$new" "$ESP_MNT/EFI/OC"
    sync
    sp=$(read_scanpolicy "$ESP_MNT/EFI/OC/config.plist")
    echo "  EFI/OC: OpenCore.efi e config.plist conferem com o preparado, ScanPolicy=$sp"
}

gib() { awk -v s="$1" -v b="$2" 'BEGIN { printf "%.1f GiB", s * b / 1073741824 }'; }   # gib SETORES BYTES_POR_SETOR

part_content() {   # part_content DEV: o que a partição tem (vazio: nenhuma assinatura, partição sem formato)
    local out rc=0 ty lb pt
    out=$(blkid -p -o export "$1" 2>/dev/null) || rc=$?
    (( rc == 2 )) && return 0
    (( rc == 0 )) || { echo "conteúdo não identificado (blkid saiu com $rc)"; return 0; }
    ty=$(sed -n 's/^TYPE=//p' <<<"$out"); lb=$(sed -n 's/^LABEL=//p' <<<"$out"); pt=$(sed -n 's/^PTTYPE=//p' <<<"$out")
    if [[ -n $ty ]]; then echo "$ty${lb:+ \"$lb\"}"
    elif [[ -n $pt ]]; then echo "tabela de partições $pt"; fi   # só os dados da entrada GPT: partição sem formato
}
part_busy() {   # part_busy DEV: escreve o motivo e retorna 0 quando a partição está em uso
    local d k
    d=$(readlink -f "$1"); k=$(basename "$d")
    if [[ -n $(lsblk -nro MOUNTPOINT "$d" 2>/dev/null | tr -d '[:space:]') ]] || findmnt -rn -S "$d" >/dev/null 2>&1; then
        echo "montada em $( (findmnt -rno TARGET -S "$d" 2>/dev/null || lsblk -nro MOUNTPOINT "$d") | grep . | head -1), em uso"; return 0
    fi
    if awk -v d="$d" '$1 == d { f = 1 } END { exit !f }' /proc/swaps 2>/dev/null; then echo "swap ativa, em uso"; return 0; fi
    if [[ -n $(ls -A "/sys/class/block/$k/holders" 2>/dev/null) ]]; then echo "em uso (LVM, RAID ou criptografia)"; return 0; fi
    return 1
}
confirm_part_erase() {   # confirm_part_erase DEV CONTEÚDO
    local a
    echo
    warn "$1 tem $2. Usar essa partição como destino apaga tudo o que está nela."
    read -r -p "Digite o caminho exato ($1) para usar essa partição: " a || die "entrada encerrada."
    [[ $a == "$1" ]] || die "confirmação não confere; nada foi alterado."
}
pick_dest() {   # pick_dest VAR "pergunta": número da lista de destinos -> índice
    local __pv=$1 __n
    while :; do
        ask __n "$2" 1
        if [[ $__n =~ ^[0-9]+$ ]] && (( __n >= 1 && __n <= ${#C_KIND[@]} )); then printf -v "$__pv" '%s' $(( __n - 1 )); return; fi
        warn "escolha um número de 1 a ${#C_KIND[@]}."
    done
}

# Destinos: os trechos livres da GPT (1 GiB ou mais) e as partições que não estão em uso, inclusive as criadas no
# cfdisk/gparted e não formatadas (sem assinatura de sistema de arquivos). Partição EFI, reservadas (MSR, BIOS boot,
# recovery do Windows, swap, LVM, RAID, LUKS) e partições montadas não entram. Partição com sistema de arquivos entra,
# com aviso, e só é usada depois de o usuário digitar o caminho dela.
mode_free() {
    local t type id ss al rows a n s e ty nm c p d i blocked='' esp_n='' with_rec=1 with_oc=0 mac_gib=resto
    local used_n max_n maxn rec_min mi ri=-1 r_mode=none r_start=0 r_end=0 r_part='' m_start m_end m_part=''
    local mac_s mac_e mac_n=0 rec_n=0 mac_inplace=0 del_n='' reuse='' after old avail rec_desc
    local -a C_KIND=() C_START=() C_END=() C_NUM=() C_DESC=() C_DATA=() disks=() nums=() touched=()
    need mkfs.vfat partx blkid blockdev udevadm python3 sha256sum wipefs
    gpt_tool
    echo
    echo "Discos:"
    mapfile -t disks < <(lsblk -dpno NAME -e 1,7,11 | grep -v "^/dev/zram")
    for i in "${!disks[@]}"; do printf '  %d) %s\n' $(( i + 1 )) "$(lsblk -dpno NAME,SIZE,TRAN,MODEL "${disks[i]}")"; done
    echo
    d=''; (( ${#disks[@]} == 1 )) && d=1
    ask a "Disco onde vai o macOS (número da lista ou caminho, ex.: /dev/nvme0n1)" "$d"
    if [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#disks[@]} )); then a=${disks[a-1]}; fi
    t=$(readlink -f "$a")
    [[ -b $t ]] || die "$a não é um dispositivo de bloco."
    type=$(lsblk -dno TYPE "$t")
    if [[ $type != disk ]]; then
        [[ $ALLOW_VIRTUAL == 1 && $type =~ ^(loop|lvm)$ ]] || die "$t é $type; escolha o disco inteiro."
    fi
    rows=$(pt_rows "$t") || die "$t não tem tabela GPT; este modo só trabalha em disco GPT."
    id=$(disk_identity "$t")
    ss=$(blockdev --getss "$t"); al=$(( 1048576 / ss ))

    echo
    echo "Tabela atual de $t:"
    while IFS=$'\t' read -r n s e ty _ nm; do
        [[ -n $n ]] || continue
        p=$(part_dev "$t" "$n")
        printf '  %-3s %-16s %11s  %-20s %s\n' "$n" "$(basename "$p")" "$(gib $(( e - s + 1 )) "$ss")" "${nm:-(sem nome)}" "$(part_content "$p")"
    done <<<"$rows"
    used_n=$(grep -c . <<<"$rows" || true)
    max_n=$(pt_table_len "$t"); max_n=${max_n:-128}
    echo "Tabela GPT: $used_n de $max_n partições em uso. Há lugar na tabela para as partições novas; o que limita é o espaço livre."

    while read -r s e; do
        [[ -n $s ]] || continue
        C_KIND+=(livre); C_START+=("$s"); C_END+=("$e"); C_NUM+=(''); C_DATA+=('')
        C_DESC+=("espaço livre (setores $s a $e)")
    done < <(pt_free "$t")
    while IFS=$'\t' read -r n s e ty _ nm; do
        [[ -n $n ]] || continue
        p=$(part_dev "$t" "$n")
        if [[ $ty == "$T_ESP" ]]; then blocked+="  $p: partição EFI (pode receber só o OpenCore, mais abaixo)"$'\n'; continue; fi
        if [[ " $T_RESERVED " == *" $ty "* ]]; then blocked+="  $p: reservada do sistema (tipo $ty)"$'\n'; continue; fi
        if c=$(part_busy "$p"); then blocked+="  $p: $c"$'\n'; continue; fi
        c=$(part_content "$p")
        C_KIND+=(partição); C_START+=("$s"); C_END+=("$e"); C_NUM+=("$n"); C_DATA+=("$c")
        C_DESC+=("partição $n, $(basename "$p")${nm:+ \"$nm\"}: ${c:-sem sistema de arquivos}${c:+ (será apagada)}")
    done <<<"$rows"
    (( ${#C_KIND[@]} )) || die "$t não tem trecho livre de 1 GiB ou mais nem partição que possa ser usada. Nada foi alterado."
    echo
    echo "Destinos possíveis em $t:"
    for i in "${!C_KIND[@]}"; do
        printf '  %d) %11s  %s\n' $(( i + 1 )) "$(gib $(( C_END[i] - C_START[i] + 1 )) "$ss")" "${C_DESC[i]}"
    done
    if [[ -n $blocked ]]; then echo "Não podem ser destino:"; printf '%s' "$blocked"; fi
    if (( ${#C_KIND[@]} == 1 )); then mi=0; echo "Destino do macOS: 1, o único da lista."
    else echo; pick_dest mi "Destino da partição MACOS (número da lista)"; fi
    m_start=${C_START[mi]}; m_end=${C_END[mi]}; m_part=${C_NUM[mi]}
    [[ -n ${C_DATA[mi]} ]] && confirm_part_erase "$(part_dev "$t" "$m_part")" "${C_DATA[mi]}"

    echo
    echo "O que criar:"
    echo "  1) CATREC (recovery da Apple e ferramentas) + MACOS: o disco fica completo, instala e inicia o macOS sozinho."
    echo "     É o caminho indicado; na dúvida, aperte Enter."
    echo "  2) Só MACOS: para quem já tem o instalador em outro disco (um macOS que já roda ou outro CATREC)."
    while :; do ask a "Partições" "1"; [[ $a =~ ^[12]$ ]] && break; warn "opção inválida."; done
    [[ $a == 2 ]] && with_rec=0

    mapfile -t nums < <(esp_numbers "$t")
    if (( ${#nums[@]} > 1 )); then
        echo
        echo "Este disco tem ${#nums[@]} partições EFI:"
        for i in "${!nums[@]}"; do printf '  %d) %s\n' $(( i + 1 )) "$(part_dev "$t" "${nums[i]}")"; done
        while :; do
            ask a "Partição EFI que pode receber o OpenCore (número da lista)" 1
            [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#nums[@]} )) && break
            warn "opção inválida."
        done
        esp_n=${nums[a-1]}
    elif (( ${#nums[@]} == 1 )); then
        esp_n=${nums[0]}
    fi
    if [[ -n $esp_n ]]; then
        echo
        echo "Este disco já tem partição EFI ($(part_dev "$t" "$esp_n")). OpenCore:"
        echo "  1) Gravar o OpenCore nessa partição EFI, na pasta EFI/OC, com uma opção própria no fim da ordem de boot."
        echo "     O macOS deste disco passa a iniciar sem depender de outro disco. O boot do sistema atual não muda."
        echo "  2) Não gravar: o OpenCore continua sendo o de outro disco ou pendrive."
        while :; do ask a "OpenCore" "1"; [[ $a =~ ^[12]$ ]] && break; warn "opção inválida."; done
        [[ $a == 1 ]] && with_oc=1
    fi
    if (( with_oc )); then
        TARGET_INTERNAL=1
        stage_efi
        apply_menu "$STAGED_EFI" manual   # o disco não é USB: o menu por etapas só varre USB (choose_menu)
        a=$(unhide_internal "$STAGED_EFI/EFI/OC/config.plist")
        if [[ -n $a ]]; then
            echo
            echo "O config.plist desta EFI esconde do macOS o dispositivo abaixo (class-code FFFFFFFF, opção \"Esconder o NVMe\"):"
            sed 's/^/  /' <<<"$a"
            echo "Com essa entrada o macOS não enxerga o disco interno, que agora é o destino."
            if yesno "Retirar essa entrada na cópia que vai para $t? (a EFI de origem não muda)" s; then
                unhide_internal "$STAGED_EFI/EFI/OC/config.plist" aplicar >/dev/null
                echo "  Entrada retirada."
            else
                warn "mantida: o macOS iniciado por este OpenCore não vai ver o disco interno."
            fi
        fi
        esp_open "$t" "$esp_n"
        esp_plan
        esp_close
    fi

    RECOVERY_BOARD=${RECOVERY_BOARD:-$SEQUOIA_BOARD}; RECOVERY_MLB=${RECOVERY_MLB:-00000000000000000}
    REC_MIB=0
    if (( with_rec )); then
        first_boot_setup
        obtain_recovery
        rec_min=$(( $(du -sm "$RECOVERY_DIR" | cut -f1) + 64 ))
        d=$(rec_default "$rec_min")
        r_mode=junto
        if (( ${#C_KIND[@]} > 1 )); then
            echo
            echo "Onde fica a CATREC:  Enter = no início do destino do MACOS (item $(( mi + 1 )))  |  número = outro item da lista"
            while :; do
                ask a "CATREC" "junto"
                if [[ $a == junto || $a == "$(( mi + 1 ))" ]]; then r_mode=junto; break; fi
                if [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#C_KIND[@]} )); then
                    ri=$(( a - 1 ))
                    avail=$(( (C_END[ri] - C_START[ri] + 1) * ss / 1048576 ))
                    if (( avail < rec_min )); then warn "o item $a tem ${avail} MiB; o recovery precisa de ${rec_min} MiB."; continue; fi
                    if [[ ${C_KIND[ri]} == partição ]]; then r_mode=partição; else r_mode=livre; fi
                    break
                fi
                warn "resposta inválida."
            done
        fi
        case $r_mode in
            partição)
                [[ -n ${C_DATA[ri]} ]] && confirm_part_erase "$(part_dev "$t" "${C_NUM[ri]}")" "${C_DATA[ri]}"
                r_start=${C_START[ri]}; r_end=${C_END[ri]}; r_part=${C_NUM[ri]}
                REC_MIB=$(( (r_end - r_start + 1) * ss / 1048576 ))
                echo "  CATREC: a partição $r_part inteira, ${REC_MIB} MiB." ;;
            livre)
                avail=$(( (C_END[ri] - C_START[ri] + 1) * ss / 1048576 ))
                (( d > avail )) && d=$avail
                while :; do
                    number REC_MIB "Partição CATREC, recovery (MiB)" "$d" "$rec_min"
                    (( REC_MIB <= avail )) && break
                    warn "não cabe: o item $(( ri + 1 )) tem ${avail} MiB."
                done
                r_start=${C_START[ri]} ;;
            junto)
                echo
                number REC_MIB "Partição CATREC, recovery (MiB)" "$d" "$rec_min"
                r_start=$m_start ;;
        esac
        [[ $r_mode == partição ]] || r_end=$(( r_start + REC_MIB * 1048576 / ss - 1 ))
    fi

    if [[ $r_mode == junto ]]; then mac_s=$(( (r_end / al + 1) * al )); else mac_s=$m_start; fi
    (( mac_s + al < m_end )) || die "o destino do MACOS não comporta a CATREC (${REC_MIB} MiB) e o macOS. Nada foi alterado."
    avail=$(( (m_end - mac_s + 1) * ss / 1073741824 ))
    echo
    if [[ -n $m_part && $r_mode != junto ]]; then
        echo "MACOS: a partição $m_part inteira, $(gib $(( m_end - mac_s + 1 )) "$ss")."
        if (( avail < MIN_MAC_GIB )); then
            warn "o projeto só testou com ${MIN_MAC_GIB} GiB ou mais; o instalador da Apple pode pedir mais espaço."
            yesno "Usar assim mesmo?" n || die "nada foi alterado."
        fi
    else
        echo "Sobram $avail GiB para o macOS.  Enter = usar todo o resto  |  N = tamanho em GiB"
        while :; do
            ask mac_gib "Partição MACOS (GiB)" "resto"
            if [[ $mac_gib == resto ]]; then
                (( avail >= MIN_MAC_GIB )) && break
                warn "o resto tem $avail GiB. O projeto só testou com ${MIN_MAC_GIB} GiB ou mais; o instalador da Apple pode pedir mais espaço."
                yesno "Tentar assim mesmo?" n && break
            elif [[ $mac_gib =~ ^[1-9][0-9]*$ ]]; then
                if (( mac_gib > avail )); then warn "não cabe: máximo de $avail GiB."
                elif (( mac_gib < MIN_MAC_GIB )); then
                    warn "o projeto só testou com ${MIN_MAC_GIB} GiB ou mais; o instalador da Apple pode pedir mais espaço."
                    yesno "Tentar com ${mac_gib} GiB assim mesmo?" n && break
                else break; fi
            else
                warn "resposta inválida."
            fi
        done
    fi
    if [[ $mac_gib == resto ]]; then mac_e=$m_end; else mac_e=$(( mac_s + mac_gib * 1073741824 / ss - 1 )); fi

    # números: uma partição existente usada inteira e sem mudança de tamanho fica com o número, o UUID e os limites
    # dela (só tipo e nome mudam); uma partição dividida sai da tabela e o número dela vai para a primeira nova.
    maxn=$(awk -F'\t' 'NF { print $1 }' <<<"$rows" | sort -n | tail -1); maxn=${maxn:-0}
    if [[ -n $m_part ]]; then
        if [[ $r_mode != junto && $mac_gib == resto ]]; then mac_inplace=1; mac_n=$m_part
        else del_n=$m_part; reuse=$m_part; fi
    fi
    if (( with_rec )); then
        if [[ $r_mode == partição ]]; then rec_n=$r_part
        elif [[ -n $reuse ]]; then rec_n=$reuse; reuse=''
        else maxn=$(( maxn + 1 )); rec_n=$maxn; fi
    fi
    if (( ! mac_inplace )); then
        if [[ -n $reuse ]]; then mac_n=$reuse; reuse=''
        else maxn=$(( maxn + 1 )); mac_n=$maxn; fi
    fi
    (( maxn <= max_n )) || die "a tabela GPT de $t tem $max_n entradas e o plano precisa da entrada $maxn. Nada foi alterado."
    touched=()
    [[ -n $del_n ]] && touched+=("$del_n")
    (( with_rec )) && [[ $rec_n != "$del_n" ]] && touched+=("$rec_n")
    [[ $mac_n != "$del_n" ]] && touched+=("$mac_n")

    echo
    echo "Plano para $t (as outras partições não mudam):"
    [[ -n $del_n ]] && echo "  $del_n  a partição existente sai da tabela; o espaço dela recebe as partições abaixo"
    if (( with_rec )); then
        if [[ $r_mode == partição ]]; then rec_desc="a partição $rec_n que já existe, formatada"; else rec_desc="nova, setores $r_start a $r_end"; fi
        echo "  $rec_n  CATREC  FAT32  ${REC_MIB} MiB, $rec_desc; recovery da Apple ($RECOVERY_DIR)"
    fi
    if (( mac_inplace )); then echo "  $mac_n  MACOS   sem formato, $(gib $(( mac_e - mac_s + 1 )) "$ss"), a partição $mac_n que já existe; o macOS formata em APFS"
    else echo "  $mac_n  MACOS   sem formato, $(gib $(( mac_e - mac_s + 1 )) "$ss"), setores $mac_s a $mac_e; o macOS formata em APFS"; fi
    (( with_oc )) && echo "  $esp_n  EFI     já existe: recebe só a pasta EFI/OC (OpenCore) e uma opção de boot no fim da ordem"
    pt_backup "$t"
    echo
    read -r -p "Digite o caminho exato ($t) para gravar esse plano: " a || die "entrada encerrada."
    [[ $a == "$t" ]] || die "confirmação não confere; nada foi alterado."
    [[ $(disk_identity "$t") == "$id" ]] || die "$t mudou desde a escolha (disco trocado?); nada foi alterado."
    [[ $(pt_rows "$t") == "$rows" ]] || die "a tabela de $t mudou desde a escolha; nada foi alterado."
    for n in "${touched[@]}"; do
        p=$(part_dev "$t" "$n")
        [[ -b $p ]] || continue
        if c=$(part_busy "$p"); then die "$p ficou $c; nada foi alterado."; fi
    done

    info "Gravando a tabela GPT ($GPT_TOOL) ..."
    if [[ -n $del_n ]]; then pt_del "$t" "$del_n" || die "não consegui tirar a partição $del_n. Restaure a tabela com: $GPT_RESTORE"; fi
    if (( with_rec )); then
        if [[ $r_mode == partição ]]; then pt_set "$t" "$rec_n" "$T_BASIC" CATREC
        else pt_new "$t" "$rec_n" "$r_start" "$r_end" "$T_BASIC" CATREC; fi \
            || die "não consegui gravar a partição CATREC. Restaure a tabela com: $GPT_RESTORE"
    fi
    if (( mac_inplace )); then pt_set "$t" "$mac_n" "$T_HFS" MACOS
    else pt_new "$t" "$mac_n" "$mac_s" "$mac_e" "$T_HFS" MACOS; fi \
        || die "não consegui gravar a partição MACOS. Restaure a tabela com: $GPT_RESTORE"
    after=$(pt_rows "$t")
    while IFS= read -r old; do
        [[ -n $old ]] || continue
        [[ " ${touched[*]} " == *" ${old%%$'\t'*} "* ]] && continue
        grep -qxF "$old" <<<"$after" || die "a partição '${old%%$'\t'*}' mudou. Restaure a tabela com: $GPT_RESTORE"
    done <<<"$rows"
    echo "  Partições que não fazem parte do plano: iguais às de antes"
    (( ! with_rec )) || [[ $(awk -F'\t' -v n="$rec_n" '$1 == n { print $2, $3, $4 }' <<<"$after") == "$r_start $r_end $T_BASIC" ]] \
        || die "a partição CATREC não ficou como planejado. Restaure a tabela com: $GPT_RESTORE"
    [[ $(awk -F'\t' -v n="$mac_n" '$1 == n { print $2, $3, $4 }' <<<"$after") == "$mac_s $mac_e $T_HFS" ]] \
        || die "a partição MACOS não ficou como planejado. Restaure a tabela com: $GPT_RESTORE"
    pt_verify "$t" || die "verificação: a tabela GPT tem problemas. Restaure com: $GPT_RESTORE"
    echo "  GPT: sem problemas"
    pt_kernel "$t" "${touched[@]}"
    for n in $rec_n $mac_n; do
        (( n )) || continue
        p=$(part_dev "$t" "$n")
        wait_part "$p"
        s=$(awk -F'\t' -v n="$n" '$1 == n { print $3 - $2 + 1 }' <<<"$after")
        [[ $(blockdev --getsz "$p") == $(( s * ss / 512 )) ]] \
            || die "o kernel ainda vê $p com o tamanho antigo. Reinicie o computador e rode a opção 6 de novo (o plano já está gravado), ou restaure: $GPT_RESTORE"
    done
    p=$(part_dev "$t" "$mac_n")
    wipefs -a -q "$p" 2>/dev/null || true
    dd if=/dev/zero of="$p" bs=1M count=16 conv=fsync status=none

    if (( with_rec )); then
        info "Gravando o recovery na partição CATREC ..."
        p=$(part_dev "$t" "$rec_n")
        wipefs -a -q "$p" 2>/dev/null || true
        mkfs.vfat -F32 -n CATREC "$p" >/dev/null
        mount_tmp "$p"
        copy_mac_tools "$MNT"
        cp -r "$RECOVERY_DIR" "$MNT/com.apple.recovery.boot"
        printf '%s' "$MENU_LABEL" > "$MNT/com.apple.recovery.boot/.contentDetails"
        sync; umount "$MNT"
        mount_tmp "$p" ro
        a=$(sha256sum "$RECOVERY_DIR/BaseSystem.dmg" | cut -d' ' -f1)
        b=$(sha256sum "$MNT/com.apple.recovery.boot/BaseSystem.dmg" | cut -d' ' -f1)
        [[ $a == "$b" ]] || die "verificação: BaseSystem.dmg gravado difere do original."
        cmp -s "$RECOVERY_DIR/BaseSystem.chunklist" "$MNT/com.apple.recovery.boot/BaseSystem.chunklist" \
            || die "verificação: chunklist gravado difere do original."
        echo "  CATREC: BaseSystem.dmg confere, sha256 ${a:0:16}..."
        unmount_all
    fi
    pt_rows "$t" | while IFS=$'\t' read -r n s e _ _ nm; do
        printf '  %-3s %-16s %11s  %s\n' "$n" "$(basename "$(part_dev "$t" "$n")")" "$(gib $(( e - s + 1 )) "$ss")" "${nm:-(sem nome)}"
    done
    info "Partições prontas em $t."

    if (( with_oc )); then
        esp_open "$t" "$esp_n"
        esp_write
        esp_close
        register_oc_option "$t" "$esp_n"
    fi

    echo
    echo "Próximos passos (instalação manual):"
    if (( with_oc )) && [[ -n $OC_BOOT_NUM ]]; then
        echo "  1. O OpenCore deste disco está na opção de boot '$OC_BOOT_LABEL' (Boot$OC_BOOT_NUM), no fim da ordem: o sistema atual"
        echo "     continua iniciando primeiro. Para entrar no OpenCore, escolha essa opção no menu de boot do firmware"
        echo "     ou, pelo Linux, marque-a só para o próximo boot: efibootmgr -n $OC_BOOT_NUM"
        echo "     O menu desse OpenCore mostra também os sistemas e instaladores dos outros discos ligados."
    elif (( with_oc )); then
        echo "  1. O OpenCore deste disco está gravado em EFI/OC de $(part_dev "$t" "$esp_n"). Crie a opção de boot com o comando"
        echo "     mostrado acima e escolha-a no menu de boot do firmware."
        echo "     O menu desse OpenCore mostra também os sistemas e instaladores dos outros discos ligados."
    else
        echo "  1. Inicie pelo OpenCore que já usa (disco/pendrive). O config.plist dele não pode esconder $t."
    fi
    if (( with_rec )); then
        echo "  2. Para a versão exata (ex.: 15.8.3), no macOS que já roda: bash /Volumes/CATREC/fzmac/fzmac-sequoia.command 15.8.3"
        echo "     Ele baixa o instalador completo da Apple, formata a partição MACOS em APFS e abre o instalador."
        echo "  3. Sem outro macOS: no menu do OpenCore escolha \"${MENU_LABEL}\" (CATREC), Disk Utility > partição MACOS > Erase,"
        echo "     APFS, e Reinstall macOS. O recovery instala a versão mais recente que a Apple entrega para ele."
        echo "  Para desfazer a tabela (volta exatamente ao que era antes): $GPT_RESTORE"
    else
        echo "  2. No macOS que já roda no outro disco, rode o fzmac-sequoia.command (pasta mac/ deste pacote; no disco feito pelo"
        echo "     instalador ela está em /Volumes/CATREC/fzmac): bash fzmac-sequoia.command 15.8.3"
        echo "     Ele baixa o instalador completo da Apple, formata a partição MACOS em APFS e abre o instalador."
        echo "  3. Ou inicie o recovery de outro disco (CATREC), Disk Utility > partição MACOS > Erase, APFS, e Reinstall macOS."
        echo "  Para desfazer a tabela (volta exatamente ao que era antes): $GPT_RESTORE"
    fi
    if (( with_oc )); then
        echo "  Para tirar o OpenCore: apague a pasta EFI/OC de $(part_dev "$t" "$esp_n")${OC_BOOT_NUM:+ e a opção de boot (efibootmgr -b $OC_BOOT_NUM -B)}."
        [[ -n $ESP_FULL_BAK ]] && echo "  A partição EFI como estava antes ficou copiada em $ESP_FULL_BAK"
    fi
    first_boot_notes
}


# ------------------------------------------------------------------ 2. imagem
mode_image() {
    local f gib
    need sfdisk mkfs.vfat losetup wipefs udevadm python3 sha256sum
    echo
    ask f "Arquivo de imagem" "$WORKDIR/macos-bootavel.img"
    [[ ! -b $f ]] || die "$f é um dispositivo; use a opção 1."
    if [[ -e $f ]]; then yesno "$f já existe. Apagar e recriar?" n || die "cancelado."; fi
    number gib "Tamanho do disco simulado (GiB)" 64 2
    stage_efi
    first_boot_setup
    obtain_recovery
    plan_layout $(( gib * 1073741824 ))
    choose_menu
    yesno "Criar a imagem?" s || die "cancelado."
    mkdir -p "$(dirname "$f")"
    rm -f "$f"; truncate -s "${gib}G" "$f"
    write_bootable "$f"
    info "Imagem pronta: $f (esparsa; ocupa $(du -h "$f" | cut -f1) em disco)"
    first_boot_notes
    offer_boot_test "$f"
}

# ------------------------------------------------------------------ 3. gravar imagem
mode_flash() {
    local f t isz tsz id
    need dd cmp sfdisk blockdev
    gpt_tool
    echo
    ask f "Imagem a gravar" "$WORKDIR/macos-bootavel.img"
    [[ -f $f ]] || die "$f não existe."
    pick_disk t
    id=$(disk_identity "$t")
    isz=$(size_bytes "$f"); tsz=$(size_bytes "$t")
    (( isz <= tsz )) || die "a imagem ($((isz/1073741824)) GiB) é maior que o disco ($((tsz/1073741824)) GiB)."
    confirm_destroy "$TARGET_TYPED" "(imagem de $((isz/1073741824)) GiB)"
    recheck_target "$t" "$id"
    [[ $(blockdev --getss "$t") == 512 ]] || die "$t usa setor diferente de 512 bytes; a imagem não serve nele."
    info "Gravando ..."
    dd if="$f" of="$t" bs=4M conv=fsync status=progress
    blockdev --flushbufs "$t"
    info "Verificando byte a byte ..."
    cmp -n "$isz" "$f" "$t" || die "verificação: o disco difere da imagem."
    echo "  $((isz/1048576)) MiB comparados, sem diferença"
    # a cópia de reserva da GPT vai para o fim do disco, que pode ser maior que a imagem
    if [[ $GPT_TOOL == sgdisk ]]; then sgdisk -e "$t" >/dev/null 2>&1 || true
    else sfdisk -q --relocate gpt-bak-std "$t" >/dev/null 2>&1 || true; fi
    pt_verify "$t" || die "a tabela GPT do disco tem problemas."
    [[ -b $t ]] && { blockdev --rereadpt "$t" 2>/dev/null || true; }
    pt_print "$t"
    info "Imagem gravada e verificada em $t."
    maybe_register_boot "$t"
    offer_boot_test "$t"
    boot_notes
}

# ------------------------------------------------------------------ 4. teste de boot
offer_boot_test() {
    echo
    if yesno "Testar o boot deste destino numa VM agora?" n; then boot_test "$1"; fi
}

boot_test() {   # boot_test DESTINO
    local t=$1 bus snap mem cores vnc d disk reason opts
    qemu_ready
    echo
    echo "Como conectar o disco na VM:"
    echo "  1) USB 3 (simula disco externo)"
    echo "  2) USB 2"
    echo "  3) SATA (só com menu manual: no modo por etapas o OpenCore varre apenas discos USB)"
    while :; do
        ask bus "Conexão" "1"
        [[ $bus =~ ^[1-3]$ ]] && break
        warn "opção inválida."
    done
    if yesno "Proteger o disco, descartando as escritas ao desligar a VM?" s; then snap=1; else snap=0; fi
    if [[ -b $t ]] && (( ! snap )); then
        reason=$(target_problem "$t") || die "$t: $reason"
    fi
    number cores "vCPUs" 4 1
    number mem "Memória (MB)" 8192 2048
    ask vnc "VNC" "0.0.0.0:1"
    d=$WORKDIR/boot-test
    if [[ -f $d/qemu.pid ]] && kill -0 "$(cat "$d/qemu.pid")" 2>/dev/null; then
        die "já existe uma VM de teste ligada (pid $(cat "$d/qemu.pid"))."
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
    info "VM de teste ligada, pid $(cat "$d/qemu.pid"). VNC em $vnc."
    echo "Desligar: kill \$(cat $d/qemu.pid)"
    echo "Tela:     echo 'screendump /tmp/tela.ppm' | socat - UNIX-CONNECT:$d/monitor.sock"
    next_steps
}

mode_boot_test() {
    local t reason
    echo
    ask t "Disco ou imagem a testar" "$WORKDIR/macos-bootavel.img"
    [[ -e $t ]] || die "$t não existe."
    boot_test "$(readlink -f "$t")"
}

# ------------------------------------------------------------------ 5. pacote para issue (opcional)
ISSUE_TOOL="$(dirname "$(readlink -f "$0")")/fzmac_issue.py"
mode_issue() {   # mode_issue [DISCO_OU_IMAGEM]
    local t=${1:-} a n=0 line stage note efi=''
    local -a stages=() opt=()
    [[ -f $ISSUE_TOOL ]] || die "fzmac_issue.py não encontrado ao lado do instalador."
    need python3
    echo
    echo "Pacote para abrir uma issue no projeto. É opcional: nada é enviado sozinho."
    echo "O pacote leva os registros do OpenCore e os panics gravados na partição EFI, o config.plist,"
    echo "o perfil de hardware e o plano do gerador."
    echo
    python3 "$ISSUE_TOOL" warning
    echo
    echo "  1) Manter os números de série (padrão; é o que o projeto pede)"
    echo "  2) Trocar os números de série por marcas (o pacote ajuda menos na análise, mas não expõe os números)"
    echo "  0) Sair sem criar nada"
    while :; do ask a "Opção" "1"; [[ $a =~ ^[012]$ ]] && break; warn "opção inválida."; done
    [[ $a == 0 ]] && { info "Nada foi criado."; return 0; }
    [[ $a == 2 ]] && opt+=(--mask)
    echo
    echo "Onde o problema aparece?"
    mapfile -t stages < <(python3 "$ISSUE_TOOL" stages)
    for line in "${stages[@]}"; do n=$((n+1)); echo "  $n) $line"; done
    while :; do ask a "Opção" "2"; [[ $a =~ ^[0-9]+$ ]] && (( a >= 1 && a <= ${#stages[@]} )) && break; warn "opção inválida."; done
    stage=${stages[a-1]}
    ask note "Descreva em uma linha o que acontece (Enter pula)" ""
    if [[ -z $t ]]; then
        ask t "Disco ou imagem preparado pelo fzmacinstall (Enter = pacote sem os registros do OpenCore)" ""
    fi
    if [[ -n $t ]]; then
        [[ -e $t ]] || die "$t não existe."
        need losetup blockdev udevadm
        # Só leitura: o disco não é alterado
        attach "$(readlink -f "$t")" -r
        wait_part "${LOOP}p1"
        mount_tmp "${LOOP}p1" ro
        efi=$MNT
        [[ -d $efi/EFI ]] || die "a partição 1 de $t não tem a pasta EFI."
        opt+=(--efi "$efi")
    fi
    yesno "Incluir o perfil de hardware desta máquina, coletado agora?" s && opt+=(--collect)
    python3 "$ISSUE_TOOL" pack --workdir "$WORKDIR" --stage "$stage" --note "$note" --out "$PWD" "${opt[@]+"${opt[@]}"}"
    unmount_all
}

# ------------------------------------------------------------------ início
usage() {
    cat <<EOF
fzmacinstall.sh $VERSION
Uso: fzmacinstall.sh                     menu interativo (como root)
     fzmacinstall.sh --menu DEV [etapas|manual]  mostra ou troca o menu do OpenCore de um disco já preparado
     fzmacinstall.sh --check-target DEV  só informa se DEV pode ser destino; não grava nada
     fzmacinstall.sh --collect > x.json  coleta o perfil desta máquina para gerar a EFI em outra
     fzmacinstall.sh --issue [DEV]       monta o pacote de diagnóstico e o link de uma issue (opcional; só lê o disco)
     fzmacinstall.sh --version | --help
EOF
}

case ${1:-} in
    --help|-h)    usage; exit 0 ;;
    --version)    echo "$VERSION"; exit 0 ;;
    --collect)    exec python3 "$HW_TOOL" collect ;;
    --menu)
        [[ $# -ge 2 && $# -le 3 ]] || die "uso: fzmacinstall.sh --menu DISCO_OU_IMAGEM [etapas|manual]"
        [[ $EUID -eq 0 ]] || die "rode como root."
        need lsblk findmnt
        switch_menu "$2" "${3:-}"; exit 0 ;;
    --check-target)
        [[ $# -eq 2 ]] || die "informe o dispositivo."
        [[ $EUID -eq 0 ]] || die "rode como root (sem root a checagem de uso fica incompleta)."
        if reason=$(target_problem "$2"); then echo "OK: $2 pode ser destino"; exit 0; fi
        echo "RECUSADO: $2: $reason"; exit 3 ;;
    --issue)
        [[ $# -le 2 ]] || die "uso: fzmacinstall.sh --issue [DISCO_OU_IMAGEM]"
        [[ $EUID -eq 0 || $# -eq 1 ]] || die "para ler a partição EFI do disco, rode como root."
        mode_issue "${2:-}"; exit 0 ;;
    '') ;;
    *) usage; exit 2 ;;
esac

[[ $EUID -eq 0 ]] || die "rode como root."
need lsblk findmnt
echo
echo "${c_ok}== fzmacinstall $VERSION: macOS com recovery da Apple + OpenCore ==${c_0}"
echo
echo "  1) Disco físico ou externo bootável"
echo "  2) Arquivo de imagem (.img)"
echo "  3) Gravar imagem pronta em um disco"
echo "  4) Testar o boot de um disco ou imagem numa VM"
echo "  5) Montar o pacote para abrir uma issue no projeto (opcional)"
echo "  6) Disco que já tem outro sistema: escolha o espaço livre ou a partição (até sem formato) para o macOS"
echo "  0) Sair"
echo
while :; do
    ask MODE "Opção" "1"
    case $MODE in
        1) mode_disk; break ;;
        2) mode_image; break ;;
        3) mode_flash; break ;;
        4) mode_boot_test; break ;;
        5) mode_issue; break ;;
        6) mode_free; break ;;
        0) exit 0 ;;
        *) warn "opção inválida." ;;
    esac
done
