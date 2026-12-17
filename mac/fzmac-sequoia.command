#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmac-sequoia.command: instala uma versão EXATA do macOS (padrão: Sequoia 15.8.3) numa partição já criada,
# a partir de um macOS que já roda (por exemplo o Sequoia 15.8.1 do disco externo).
# Uso (no Terminal do macOS):
#     bash fzmac-sequoia.command                 versão 15.8.3
#     bash fzmac-sequoia.command 15.8.3          versão escolhida
#     bash fzmac-sequoia.command 15.8.3 disk0s5  já informa a partição de destino
# O que faz, com confirmação a cada passo que grava:
#   1. confere se a Apple oferece a versão (softwareupdate --list-full-installers);
#   2. baixa o instalador completo da Apple (softwareupdate --fetch-full-installer, ~16 GB);
#   3. formata a partição de destino em APFS com o nome "Apple" (só ela; digita-se o identificador para confirmar);
#   4. abre o instalador. A escolha do disco "Apple" e a licença da Apple ficam com você, na janela do instalador.
# Roda com o bash 3.2 do macOS. Não mexe na EFI.
# Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only

VER=${1:-15.8.3}
DEST=${2:-}
NAME=Apple
APP="/Applications/Install macOS Sequoia.app"

say() { printf '%s\n' "$*"; }
stop() { printf '\nPAROU: %s\n' "$*" >&2; exit 1; }
ask() { local a; printf '%s ' "$1" >&2; read -r a; printf '%s' "${a:-$2}"; }

[ "$(uname -s)" = Darwin ] || stop "rode no macOS."
case $VER in 15.*) ;; *) stop "este programa instala o macOS 15 (Sequoia); versão pedida: $VER." ;; esac

say "== macOS em uso: $(sw_vers -productVersion) ($(sw_vers -buildVersion))"

say
say "== 1. Versões que a Apple oferece para esta máquina"
LIST=$(softwareupdate --list-full-installers 2>&1)
printf '%s\n' "$LIST" | grep -i 'Version:' | sed 's/^/   /'
printf '%s\n' "$LIST" | grep -q "Version: $VER," || stop "a Apple não oferece o macOS $VER agora (lista acima)."

say
say "== 2. Partição de destino (disco interno)"
INTERNAL=$(diskutil list internal physical 2>/dev/null)
if [ -z "$INTERNAL" ]; then
    say "   O macOS não está vendo nenhum disco interno."
    say "   Se o config.plist do OpenCore esconde o NVMe (DeviceProperties com class-code FFFFFFFF), desligue essa"
    say "   entrada (copie a EFI antes) e reinicie. Veja o roteiro do instalador."
    stop "sem disco interno visível."
fi
printf '%s\n' "$INTERNAL" | sed 's/^/   /'
[ -n "$DEST" ] || DEST=$(ask "Identificador da partição MACOS (ex.: disk0s5):" "")
DEST=${DEST#/dev/}
INFO=$(diskutil info "$DEST" 2>/dev/null) || stop "o macOS não reconhece '$DEST'."
printf '%s\n' "$INFO" | grep -E '^ *(Device Identifier|Part of Whole|Device / Media Name|Volume Name|Partition Type|Disk Size|File System Personality|Internal|Solid State):' | sed 's/^/   /'
printf '%s\n' "$INFO" | grep -Eq '^ *Device Identifier: +disk[0-9]+s[0-9]+$' || stop "$DEST não é uma partição (diskXsY)."
printf '%s\n' "$INFO" | grep -Eq '^ *Partition Type: +(EFI|Microsoft Basic Data|Linux Filesystem|Linux Swap)' \
    && stop "$DEST é uma partição EFI, Windows ou Linux. Escolha a partição MACOS."
CUR=$(printf '%s\n' "$INFO" | sed -n 's/^ *Volume Name: *//p')
[ "$CUR" = "$NAME" ] && say "   (já se chama $NAME: será formatada de novo)"

say
say "== 3. Instalador completo do macOS $VER"
if [ -d "$APP" ] && [ "$(ask "Já existe \"$APP\". Baixar de novo o $VER por cima? (s/n) [s]:" s)" != n ]; then GET=1
elif [ ! -d "$APP" ]; then GET=1
else GET=0; fi
if [ "$GET" = 1 ]; then
    say "   baixando da Apple (~16 GB; pede a senha de administrador)"
    sudo softwareupdate --fetch-full-installer --full-installer-version "$VER" || stop "o download falhou."
fi
[ -x "$APP/Contents/Resources/startosinstall" ] || stop "o instalador não ficou em $APP."
say "   ok: $APP"

say
say "== 4. Formatar $DEST em APFS com o nome $NAME"
say "   TODO O CONTEÚDO DE $DEST SERÁ APAGADO. As outras partições do disco não mudam."
[ "$(ask "Digite o identificador ($DEST) para confirmar:" "")" = "$DEST" ] || stop "confirmação não confere; nada foi formatado."
diskutil eraseVolume APFS "$NAME" "$DEST" || stop "a formatação falhou."

say
say "== 5. Abrindo o instalador"
say "   Na janela: Continuar, aceite a licença da Apple, clique em \"Mostrar Todos os Discos\" e escolha \"$NAME\"."
say "   Nos reboots, inicie pelo OpenCore SEM o driver de vídeo (pendrive de resgate ou entrada sem rmbstage)"
say "   e escolha \"macOS Installer\"; no fim, \"$NAME\". Confira depois: sw_vers deve mostrar $VER."
open "$APP"
