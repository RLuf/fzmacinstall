#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmac-first-boot.command: first-boot settings for the macOS installed by fzmacinstall.
# Usage (in the macOS Terminal, after creating your user):
#     bash /Volumes/CATREC/fzmac/fzmac-first-boot.command          applies the settings: without questions, if that was
#                                                                  the choice in the installer; otherwise, one by one
#     bash /Volumes/CATREC/fzmac/fzmac-first-boot.command auto     applies what was chosen in the installer, without questions
#     bash /Volumes/CATREC/fzmac/fzmac-first-boot.command ask      asks one by one, even when the choice was made
#     bash /Volumes/CATREC/fzmac/fzmac-first-boot.command off      turns off remote access (SSH) and removes the key
#     bash /Volumes/CATREC/fzmac/fzmac-first-boot.command status   only shows how things are
# Everything is optional. Without questions, the only thing asked is the administrator password, once, and remote access
# is turned on only if the choices file has SSH=yes. Runs with the bash 3.2 of macOS. Needs no internet.
# The choices (TIMEZONE, NAME, SSH, MODE) come from the file fzmac-first-boot.conf and the key in authorized_keys, written
# next to this file by fzmacinstall on Linux.

HERE="$(cd "$(dirname "$0")" && pwd)"
CONF="$HERE/fzmac-first-boot.conf"
KEYFILE="$HERE/authorized_keys"
MARK="fzmacinstall"   # mark of the lines that this program puts in authorized_keys, to be able to remove them later

AUTO=0                # 1 = without questions: each question answers with the value chosen in the installer

say() { printf '%s\n' "$*"; }
ask() { local a; [ "$AUTO" = 1 ] && { printf '%s' "$2"; return; }; printf '%s ' "$1" >&2; read -r a; printf '%s' "${a:-$2}"; }
yes_no() { case "$(ask "$1 (y/n) [$2]:" "$2")" in y*|Y*) return 0 ;; *) return 1 ;; esac; }
conf() { [ -f "$CONF" ] && sed -n "s/^$1=//p" "$CONF" | head -1; }
[ -f "$HERE/fzmac-ssh.command" ] || { say "fzmac-ssh.command is missing; it lives next to this file. Nothing was changed."; exit 1; }
. "$HERE/fzmac-ssh.command"   # ssh_on, ssh_enable, ssh_disable and ssh_addresses
# shellcheck disable=SC2034  # used by fzmac-ssh.command
SSH_RERUN="bash \"$HERE/$(basename "$0")\""

show_status() {
    say "Time zone: $(sudo systemsetup -gettimezone 2>/dev/null | sed 's/^Time Zone: //')"
    say "Machine name: $(scutil --get ComputerName 2>/dev/null) (on the network: $(scutil --get LocalHostName 2>/dev/null).local)"
    if ssh_on; then say "Remote access (SSH): ON"; else say "Remote access (SSH): off"; fi
    if [ -f "$HOME/.ssh/authorized_keys" ]; then
        say "Keys that log in as $USER: $(grep -c . "$HOME/.ssh/authorized_keys"), of which $(grep -c "$MARK" "$HOME/.ssh/authorized_keys") added by this program"
    else
        say "Keys that log in as $USER: none"
    fi
}

turn_off() {
    say "Turning off remote access (SSH). macOS will ask for your password."
    ssh_disable
    if [ -f "$HOME/.ssh/authorized_keys" ] && grep -q "$MARK" "$HOME/.ssh/authorized_keys"; then
        if yes_no "Also remove the key that this program installed?" y; then
            grep -v "$MARK" "$HOME/.ssh/authorized_keys" > "$HOME/.ssh/authorized_keys.new"
            mv "$HOME/.ssh/authorized_keys.new" "$HOME/.ssh/authorized_keys"
            chmod 600 "$HOME/.ssh/authorized_keys"
            say "Key removed."
        fi
    fi
    show_status
}

case "${1:-}" in
    off) turn_off; exit 0 ;;
    status) show_status; exit 0 ;;
    auto) AUTO=1
        [ -f "$CONF" ] || { say "Could not find $CONF, with the choices made in the installer. Nothing was changed."; exit 1; } ;;
    ask) ;;
    '') [ "$(conf MODE)" = auto ] && AUTO=1 ;;
    *) say "Unknown option: $1. Use auto, ask, status or off."; exit 1 ;;
esac
RC=0

say "== fzmacinstall: first-boot settings (all optional) =="
say
[ "$(id -u)" = 0 ] && { say "Run as your own user, without sudo. The program asks for the password when it needs it."; exit 1; }
if [ "$AUTO" = 1 ]; then
    say "Without questions: applying what was chosen in the installer. macOS only asks for your password, once."
    sudo -v || { say "Without the administrator password nothing can be set. Nothing was changed."; exit 1; }
    say
fi

# ---------------------------------------------------------------- 1. time zone
TZ_NOW="$(sudo systemsetup -gettimezone 2>/dev/null | sed 's/^Time Zone: //')"
TZ_NEW="$(conf TIMEZONE)"
say "1. Time zone. Now: ${TZ_NOW:-could not read it}."
TZ_NEW="$(ask "   Time zone to use (Enter = ${TZ_NEW:-keep as it is}; list: sudo systemsetup -listtimezones):" "$TZ_NEW")"
if [ -n "$TZ_NEW" ] && [ "$TZ_NEW" != "$TZ_NOW" ]; then
    if sudo systemsetup -settimezone "$TZ_NEW" >/dev/null 2>&1; then
        sudo systemsetup -setusingnetworktime on >/dev/null 2>&1
        say "   Time zone set to $TZ_NEW, with the time taken from the internet."
    else
        RC=1
        say "   Could not set it. Do it by hand: System Settings > General > Date & Time > Time zone."
    fi
else
    say "   Time zone kept."
fi
say

# ---------------------------------------------------------------- 2. machine name
NAME_NOW="$(scutil --get ComputerName 2>/dev/null)"
say "2. Machine name. Now: ${NAME_NOW:-no name}."
NAME_NEW="$(ask "   Name to use (Enter = $([ -n "$(conf NAME)" ] && conf NAME || echo 'keep as it is')):" "$(conf NAME)")"
# network name: only letters, numbers and hyphen
NET_NAME="$(printf '%s' "$NAME_NEW" | LC_ALL=C tr -c 'A-Za-z0-9\n' '-' | sed -e 's/--*/-/g' -e 's/^-//' -e 's/-$//')"
if [ -n "$NAME_NEW" ] && [ "$NAME_NEW/$NET_NAME/$NET_NAME" != "$NAME_NOW/$(scutil --get LocalHostName 2>/dev/null)/$(scutil --get HostName 2>/dev/null)" ]; then
    if sudo scutil --set ComputerName "$NAME_NEW" && sudo scutil --set LocalHostName "$NET_NAME" && sudo scutil --set HostName "$NET_NAME"; then
        say "   Name set to $NAME_NEW (on the network: $NET_NAME.local)."
    else
        RC=1; say "   The name was not set. Run this program again."
    fi
else
    say "   Name kept."
fi
say

# ---------------------------------------------------------------- 3. remote access (SSH)
say "3. Remote access (SSH)."
say "   What it is for: connecting this machine to your Claude account. Claude Code does not run on macOS Catalina"
say "   (it needs macOS 13 or newer). With remote access on, Claude runs on another computer of yours"
say "   and operates this Mac over the network, with commands like: ssh $USER@$(scutil --get LocalHostName 2>/dev/null).local"
say "   Risk: whoever has the matching private key gets into this Mac as $USER, without typing a password."
say "   If $USER is an administrator, whoever gets in can ask for administrator rights with the account password."
say "   The access works on any network this Mac is connected to. Turn it on only if you are going to use it."
say "   To turn it off later: bash \"$HERE/$(basename "$0")\" off"
SSH_DEF=n; [ "$(conf SSH)" = yes ] && SSH_DEF=y   # "y" only when the person chose it in the installer
if yes_no "   Turn on remote access now?" "$SSH_DEF"; then
    KEY=""
    if [ -s "$KEYFILE" ]; then
        KEY="$(grep -E '^(ssh-|ecdsa-|sk-)' "$KEYFILE" | head -1)"
        [ -n "$KEY" ] && say "   Public key that came from Linux: $(printf '%s' "$KEY" | awk '{print $1, substr($2,1,16) "...", $3}')"
    fi
    if [ -z "$KEY" ]; then
        KEY="$(ask '   Paste your PUBLIC key here (one line that starts with ssh-ed25519 or ssh-rsa; Enter skips):' '')"
    fi
    case "$KEY" in
        ssh-*|ecdsa-*|sk-*)
            mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
            touch "$HOME/.ssh/authorized_keys" && chmod 600 "$HOME/.ssh/authorized_keys"
            if grep -qF "$(printf '%s' "$KEY" | awk '{print $2}')" "$HOME/.ssh/authorized_keys"; then
                say "   That key was already installed."
            else
                printf '%s %s\n' "$(printf '%s' "$KEY" | awk '{print $1, $2}')" "$MARK $(date +%Y-%m-%d)" >> "$HOME/.ssh/authorized_keys"
                say "   Key installed in $HOME/.ssh/authorized_keys."
            fi ;;
        '') say "   No key: access will ask for your account password." ;;
        *)  say "   That does not look like a public key (it does not start with ssh-). Nothing was installed."
            say "   ATTENTION: never paste the private key here." ;;
    esac
    if ssh_enable; then
        say "   Remote access is ON. On the other computer, use one of these:"
        ssh_addresses
    else
        RC=1
        say "   Could not turn it on from the Terminal. Do it by hand: System Settings > General > Sharing > Remote Login."
    fi
else
    say "   Remote access was not changed."
fi
say
say "How it is now:"
show_status
exit $RC
