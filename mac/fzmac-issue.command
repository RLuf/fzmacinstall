#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmac-issue.command: monta o pacote de diagnóstico no macOS e abre a issue já preenchida.
# Uso (no Terminal do macOS):   bash /Volumes/CATREC/fzmac/fzmac-issue.command
# O fzmacinstall copia este arquivo para a pasta fzmac da partição CATREC, que o macOS monta sozinho.
# Opcional. Nada é enviado sozinho: o script cria um .zip na Mesa e abre o navegador; quem anexa e envia é você.
# Roda com o bash 3.2 do macOS (sem mapfile, sem vetores associativos). Não precisa de Python nem de internet.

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

say "== fzmacinstall: pacote para abrir uma issue (opcional) =="
say
say "O pacote ajuda o projeto a entender o que aconteceu nesta máquina. Ele leva:"
say "  - os registros do OpenCore e os relatórios de panic gravados na partição EFI;"
say "  - o config.plist do OpenCore e o relatório do gerador;"
say "  - a lista de hardware, de kexts carregados e os panics guardados pelo macOS."
say
say "ATENÇÃO, leia antes de escolher:"
say "  Esses arquivos contêm NÚMEROS DE SÉRIE: o serial, o MLB, o UUID e o ROM gerados para o macOS,"
say "  endereços MAC das placas de rede e a identificação que o fabricante gravou na BIOS."
say "  O projeto pede que eles fiquem, porque ajudam na análise."
say "  A issue no GitHub é PÚBLICA: qualquer pessoa com o link baixa o que você anexar."
say
say "  1) Manter os números de série (padrão; é o que o projeto pede)"
say "  2) Trocar os números de série por marcas (o pacote fica menos útil, mas pode ser publicado sem receio)"
say "  0) Sair sem criar nada"
CHOICE="$(ask 'Opção [1]:' 1)"
case "$CHOICE" in
    0) say "Nada foi criado."; exit 0 ;;
    2) MASK=1 ;;
    *) MASK=0 ;;
esac
say
say "Onde o problema aparece?"
say "  1) O menu do OpenCore não aparece ou vem vazio"
say "  2) Para depois de escolher a entrada (tela parada, sem chegar ao instalador ou ao sistema)"
say "  3) Kernel panic ou reinício sozinho"
say "  4) O macOS abre, mas algo não funciona (vídeo, som, rede, Wi-Fi, Bluetooth, trackpad, USB)"
say "  5) Outro"
case "$(ask 'Opção [4]:' 4)" in
    1) STAGE="menu do OpenCore não aparece ou vem vazio" ;;
    2) STAGE="para depois de escolher a entrada no OpenCore" ;;
    3) STAGE="kernel panic ou reinício sozinho" ;;
    5) STAGE="outro" ;;
    *) STAGE="macOS abre, mas algo não funciona" ;;
esac
NOTE="$(ask 'Descreva em uma linha o que acontece (Enter para pular):' '')"

# ---------------------------------------------------------------- partição EFI do disco de boot
root_disk() {   # disco físico que contém o volume raiz (APFS: pelo Physical Store)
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
        say "Para ler os registros do OpenCore é preciso montar a partição EFI ($ESP_DEV). O macOS vai pedir a sua senha."
        if sudo diskutil mount "$ESP_DEV" >/dev/null 2>&1; then
            ESP="$(diskutil info "$ESP_DEV" 2>/dev/null | awk -F': *' '/Mount Point/{print $2; exit}')"
            MOUNTED_ESP="$ESP_DEV"
        else
            say "Não consegui montar a partição EFI. O pacote segue sem os registros do OpenCore."
        fi
    fi
fi

# ---------------------------------------------------------------- coleta
mkdir -p "$WORK/pkg/opencore" "$WORK/pkg/macos" "$WORK/pkg/gerador"
if [ -n "$ESP" ] && [ -d "$ESP/EFI/OC" ]; then
    # os 12 registros mais novos bastam e mantêm o pacote pequeno
    ls -t "$ESP"/opencore-*.txt 2>/dev/null | head -12 | while read -r f; do cp "$f" "$WORK/pkg/opencore/"; done
    cp "$ESP"/panic-*.txt "$WORK/pkg/opencore/" 2>/dev/null
    cp "$ESP/EFI/OC/config.plist" "$WORK/pkg/opencore/" 2>/dev/null
    [ -d "$ESP/SysReport" ] && cp -R "$ESP/SysReport" "$WORK/pkg/opencore/SysReport"
    ( cd "$ESP" && find EFI -type f -exec ls -l {} \; ) > "$WORK/pkg/opencore/arvore-da-EFI.txt" 2>/dev/null
fi
cp "$HERE"/fzmac-relatorio.json "$WORK/pkg/gerador/" 2>/dev/null
cp "$HERE"/../LEIA-ME.txt "$WORK/pkg/gerador/" 2>/dev/null

M="$WORK/pkg/macos"
sw_vers > "$M/sw_vers.txt" 2>&1
uname -a > "$M/uname.txt" 2>&1
sysctl -n machdep.cpu.brand_string hw.model hw.memsize > "$M/sysctl.txt" 2>&1
kextstat 2>/dev/null | grep -v com.apple > "$M/kexts-de-terceiros.txt"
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

# ---------------------------------------------------------------- números de série (só se o usuário pediu)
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
    rm -rf "$WORK/pkg/opencore/SysReport/SMBIOS"   # tabelas binárias com a identificação gravada pelo fabricante
    find "$WORK/pkg" -type f \( -name '*.txt' -o -name '*.plist' -o -name '*.json' -o -name '*.panic' \) | while read -r f; do
        for value in "$SERIAL" "$MLB" "$UUID" "$HW_SERIAL" "$HW_UUID"; do
            [ ${#value} -ge 8 ] && LC_ALL=C sed -i '' "s/$value/<removido>/g" "$f" 2>/dev/null
        done
        # endereços MAC e o ROM (aa:bb:cc:dd:ee:ff): ficam só os 3 primeiros bytes, que identificam o fabricante
        LC_ALL=C sed -i '' -E 's/(([0-9A-Fa-f]{2}:){3})([0-9A-Fa-f]{2}:){2}[0-9A-Fa-f]{2}/\1xx:xx:xx/g' "$f" 2>/dev/null
    done
    say "Números de série trocados por marcas."
fi

{
    say "fzmacinstall: pacote de diagnóstico criado no macOS em $STAMP"
    say "Onde o problema aparece: $STAGE"
    say "Descrição: ${NOTE:-(não informada)}"
    say "Números de série: $([ "$MASK" = 1 ] && echo 'trocados por marcas a pedido do usuário' || echo 'mantidos')"
    say "macOS: $(sw_vers -productVersion 2>/dev/null) ($(sw_vers -buildVersion 2>/dev/null))"
    say "Modelo informado ao macOS: $(sysctl -n hw.model 2>/dev/null)"
    say "CPU: $(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
} > "$WORK/pkg/RESUMO.txt"

( cd "$WORK/pkg" && zip -q -r "$ZIP" . ) || { say "Não consegui criar $ZIP."; exit 1; }
SIZE_KB=$(( $(stat -f %z "$ZIP") / 1024 ))

# ---------------------------------------------------------------- link da issue já preenchida
urlencode() {   # bytes fora de [A-Za-z0-9._~-] viram %XX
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
BODY="**Onde o problema aparece:** $STAGE
**O que acontece:** ${NOTE:-(descreva aqui)}

**macOS:** $(sw_vers -productVersion 2>/dev/null) ($(sw_vers -buildVersion 2>/dev/null))
**CPU:** $(sysctl -n machdep.cpu.brand_string 2>/dev/null)
**Kexts de terceiros carregados:** $(wc -l < "$M/kexts-de-terceiros.txt" | tr -d ' ')
**Números de série no pacote:** $([ "$MASK" = 1 ] && echo 'trocados por marcas' || echo 'mantidos')

**Anexo:** arraste para esta caixa o arquivo \`$(basename "$ZIP")\` que está na Mesa.

_Aberta pelo fzmac-issue.command._"
URL="https://github.com/$REPO/issues/new?title=$(urlencode "$TITLE")&body=$(urlencode "$BODY")"

say
say "Pronto: $ZIP ($SIZE_KB KB)"
[ "$SIZE_KB" -gt 25000 ] && say "AVISO: o GitHub aceita anexos de até 25 MB. Apague do .zip o que for maior (ioreg.txt costuma ser o maior)."
say
say "Agora:"
say "  1. O navegador vai abrir a issue já preenchida (é preciso ter conta no GitHub)."
say "  2. Arraste o arquivo .zip da Mesa para a caixa de texto da issue."
say "  3. Confira o texto e clique em 'Submit new issue'. Se não quiser enviar, feche a página e apague o .zip."
say
say "Se o navegador não abrir, copie este endereço:"
say "$URL"
open "$URL" 2>/dev/null
open -R "$ZIP" 2>/dev/null
exit 0
