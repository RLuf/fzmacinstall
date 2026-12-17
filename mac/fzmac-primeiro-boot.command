#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmac-primeiro-boot.command: ajustes do primeiro boot do macOS instalado pelo fzmacinstall.
# Uso (no Terminal do macOS, depois de criar o seu usuário):
#     bash /Volumes/CATREC/fzmac/fzmac-primeiro-boot.command            faz os ajustes, perguntando um por um
#     bash /Volumes/CATREC/fzmac/fzmac-primeiro-boot.command desligar   desliga o acesso remoto (SSH) e tira a chave
#     bash /Volumes/CATREC/fzmac/fzmac-primeiro-boot.command estado     só mostra como está
# Tudo é opcional e cada passo pede confirmação. Roda com o bash 3.2 do macOS. Não precisa de internet.
# Os valores sugeridos vêm do arquivo fzmac-primeiro-boot.conf e da chave em authorized_keys, gravados ao lado
# deste arquivo pelo fzmacinstall no Linux.

HERE="$(cd "$(dirname "$0")" && pwd)"
CONF="$HERE/fzmac-primeiro-boot.conf"
KEYFILE="$HERE/authorized_keys"
MARK="fzmacinstall"   # marca das linhas que este programa põe no authorized_keys, para poder tirar depois
SSH_PLIST=/System/Library/LaunchDaemons/ssh.plist

say() { printf '%s\n' "$*"; }
ask() { local a; printf '%s ' "$1" >&2; read -r a; printf '%s' "${a:-$2}"; }
sim() { case "$(ask "$1 (s/n) [$2]:" "$2")" in s*|S*|y*|Y*) return 0 ;; *) return 1 ;; esac; }
conf() { [ -f "$CONF" ] && sed -n "s/^$1=//p" "$CONF" | head -1; }
ssh_on() { sudo launchctl list com.openssh.sshd >/dev/null 2>&1; }

estado() {
    say "Fuso horário: $(sudo systemsetup -gettimezone 2>/dev/null | sed 's/^Time Zone: //')"
    say "Nome da máquina: $(scutil --get ComputerName 2>/dev/null) (na rede: $(scutil --get LocalHostName 2>/dev/null).local)"
    if ssh_on; then say "Acesso remoto (SSH): LIGADO"; else say "Acesso remoto (SSH): desligado"; fi
    if [ -f "$HOME/.ssh/authorized_keys" ]; then
        say "Chaves que entram como $USER: $(grep -c . "$HOME/.ssh/authorized_keys"), das quais $(grep -c "$MARK" "$HOME/.ssh/authorized_keys") postas por este programa"
    else
        say "Chaves que entram como $USER: nenhuma"
    fi
}

desligar() {
    say "Desligando o acesso remoto (SSH). O macOS vai pedir a sua senha."
    sudo launchctl unload -w "$SSH_PLIST" 2>/dev/null
    if [ -f "$HOME/.ssh/authorized_keys" ] && grep -q "$MARK" "$HOME/.ssh/authorized_keys"; then
        if sim "Tirar também a chave que este programa instalou?" s; then
            grep -v "$MARK" "$HOME/.ssh/authorized_keys" > "$HOME/.ssh/authorized_keys.novo"
            mv "$HOME/.ssh/authorized_keys.novo" "$HOME/.ssh/authorized_keys"
            chmod 600 "$HOME/.ssh/authorized_keys"
            say "Chave retirada."
        fi
    fi
    estado
}

case "${1:-}" in
    desligar) desligar; exit 0 ;;
    estado) estado; exit 0 ;;
esac

say "== fzmacinstall: ajustes do primeiro boot (tudo opcional) =="
say
[ "$(id -u)" = 0 ] && { say "Rode como o seu usuário, sem sudo. O programa pede a senha quando precisar."; exit 1; }

# ---------------------------------------------------------------- 1. fuso horário
TZ_NOW="$(sudo systemsetup -gettimezone 2>/dev/null | sed 's/^Time Zone: //')"
TZ_NEW="$(conf FUSO)"
say "1. Fuso horário. Hoje: ${TZ_NOW:-não consegui ler}."
TZ_NEW="$(ask "   Fuso a usar (Enter = ${TZ_NEW:-manter como está}; lista: sudo systemsetup -listtimezones):" "$TZ_NEW")"
if [ -n "$TZ_NEW" ] && [ "$TZ_NEW" != "$TZ_NOW" ]; then
    if sudo systemsetup -settimezone "$TZ_NEW" >/dev/null 2>&1; then
        sudo systemsetup -setusingnetworktime on >/dev/null 2>&1
        say "   Fuso ajustado para $TZ_NEW, com a hora vinda da internet."
    else
        say "   Não consegui ajustar. Faça à mão: Preferências do Sistema > Data e Hora > Fuso Horário."
    fi
else
    say "   Fuso mantido."
fi
say

# ---------------------------------------------------------------- 2. nome da máquina
NAME_NOW="$(scutil --get ComputerName 2>/dev/null)"
say "2. Nome da máquina. Hoje: ${NAME_NOW:-sem nome}."
NAME_NEW="$(ask "   Nome a usar (Enter = $([ -n "$(conf NOME)" ] && conf NOME || echo 'manter como está')):" "$(conf NOME)")"
if [ -n "$NAME_NEW" ] && [ "$NAME_NEW" != "$NAME_NOW" ]; then
    # nome de rede: só letras, números e hífen
    NET_NAME="$(printf '%s' "$NAME_NEW" | LC_ALL=C tr -c 'A-Za-z0-9\n' '-' | sed -e 's/--*/-/g' -e 's/^-//' -e 's/-$//')"
    sudo scutil --set ComputerName "$NAME_NEW" && sudo scutil --set LocalHostName "$NET_NAME" && sudo scutil --set HostName "$NET_NAME" \
        && say "   Nome ajustado para $NAME_NEW (na rede: $NET_NAME.local)."
else
    say "   Nome mantido."
fi
say

# ---------------------------------------------------------------- 3. acesso remoto (SSH)
say "3. Acesso remoto (SSH)."
say "   Para que serve: ligar esta máquina à sua conta Claude. O Claude Code não roda no macOS Catalina"
say "   (pede o macOS 13 ou mais novo). Com o acesso remoto ligado, o Claude roda em outro computador seu"
say "   e opera este Mac pela rede, com comandos do tipo: ssh $USER@$(scutil --get LocalHostName 2>/dev/null).local"
say "   Risco: quem tiver a chave privada correspondente entra neste Mac como $USER, sem digitar senha."
say "   Se $USER é administrador, quem entra pode pedir poderes de administrador com a senha da conta."
say "   O acesso vale em qualquer rede em que este Mac estiver ligado. Só ligue se for usar."
say "   Para desligar depois: bash \"$HERE/$(basename "$0")\" desligar"
if sim "   Ligar o acesso remoto agora?" n; then
    KEY=""
    if [ -s "$KEYFILE" ]; then
        KEY="$(grep -E '^(ssh-|ecdsa-|sk-)' "$KEYFILE" | head -1)"
        [ -n "$KEY" ] && say "   Chave pública que veio do Linux: $(printf '%s' "$KEY" | awk '{print $1, substr($2,1,16) "...", $3}')"
    fi
    if [ -z "$KEY" ]; then
        KEY="$(ask '   Cole aqui a sua chave PÚBLICA (uma linha que começa com ssh-ed25519 ou ssh-rsa; Enter pula):' '')"
    fi
    case "$KEY" in
        ssh-*|ecdsa-*|sk-*)
            mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
            touch "$HOME/.ssh/authorized_keys" && chmod 600 "$HOME/.ssh/authorized_keys"
            if grep -qF "$(printf '%s' "$KEY" | awk '{print $2}')" "$HOME/.ssh/authorized_keys"; then
                say "   Essa chave já estava instalada."
            else
                printf '%s %s\n' "$(printf '%s' "$KEY" | awk '{print $1, $2}')" "$MARK $(date +%Y-%m-%d)" >> "$HOME/.ssh/authorized_keys"
                say "   Chave instalada em $HOME/.ssh/authorized_keys."
            fi ;;
        '') say "   Sem chave: o acesso vai pedir a senha da sua conta." ;;
        *)  say "   Isso não parece uma chave pública (não começa com ssh-). Nada foi instalado."
            say "   ATENÇÃO: nunca cole aqui a chave privada." ;;
    esac
    # No Catalina, "systemsetup -setremotelogin on" exige Acesso Total ao Disco para o Terminal; o launchctl não exige.
    sudo launchctl load -w "$SSH_PLIST" 2>/dev/null
    if ssh_on; then
        say "   Acesso remoto LIGADO. No outro computador, use um destes:"
        say "     ssh $USER@$(scutil --get LocalHostName 2>/dev/null).local"
        for i in en0 en1 en2 en3 en4 en5; do
            IP="$(ipconfig getifaddr $i 2>/dev/null)"; [ -n "$IP" ] && say "     ssh $USER@$IP"
        done
    else
        say "   Não consegui ligar pelo Terminal. Ligue à mão: Preferências do Sistema > Compartilhamento > Sessão Remota."
    fi
else
    say "   Acesso remoto não foi alterado."
fi
say
say "Como ficou:"
estado
