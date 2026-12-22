#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# fzmac-ssh.command: turns on remote access (SSH) on this Mac. Works by itself, without the rest of fzmacinstall.
# Opened with a double click (or "bash fzmac-ssh.command"): creates the fzmacinstall command, if this Mac does not have it
# yet, and calls "fzmacinstall sshd start". After that, in the Terminal:
#     fzmacinstall sshd start    turns it on
#     fzmacinstall sshd stop     turns it off
#     fzmacinstall sshd status   shows how it is
# Only asks for the administrator password. Runs with the bash 3.2 of macOS, without internet. fzmac-first-boot.command
# uses the functions of this file.
SSH_PLIST=/System/Library/LaunchDaemons/ssh.plist
FDA_URL="x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"   # Settings > Full Disk Access
SSH_RERUN="fzmacinstall sshd start"   # command shown for running again

say() { printf '%s\n' "$*"; }
ssh_on() { sudo launchctl list com.openssh.sshd >/dev/null 2>&1; }
# Turns SSH on with the official command. From Catalina on it requires Full Disk Access for the Terminal and, without it,
# only prints a notice; then launchctl comes in, which does not require it. "load -w" is the old form, still valid; enable +
# bootstrap is the current one.
ssh_try() {
    local i
    SSH_NOTICE="$(sudo systemsetup -setremotelogin on 2>&1)"
    ssh_on || sudo launchctl load -w "$SSH_PLIST" >/dev/null 2>&1
    ssh_on || { sudo launchctl enable system/com.openssh.sshd; sudo launchctl bootstrap system "$SSH_PLIST"; } >/dev/null 2>&1
    for i in 1 2 3 4 5; do   # really on = service loaded and port 22 answering
        ssh_on && nc -z 127.0.0.1 22 >/dev/null 2>&1 && return 0
        sleep 1
    done
    return 1
}
# Only when nothing turned it on and the reason is the missing access: opens the right Settings screen and tries again while the person allows it.
ssh_request_access() {
    local i
    case "$SSH_NOTICE" in *"Full Disk Access"*) ;; *) return 1 ;; esac
    say "   macOS only turns SSH on from here if the Terminal has Full Disk Access. Opening that screen in Settings:"
    say "   turn on Terminal in the list. This program waits up to 3 minutes and goes on by itself."
    say "   If macOS closes the Terminal, open it again and run: $SSH_RERUN"
    open "$FDA_URL" || return 1
    for i in $(seq 1 18); do
        sleep 5
        ssh_try && return 0
    done
    return 1
}
ssh_enable() {
    ssh_try || ssh_request_access || return 1
    # If Remote Login was already limited to a list of users, this user must be in it.
    if dseditgroup -o read com.apple.access_ssh >/dev/null 2>&1 \
       && ! dseditgroup -o checkmember -m "$USER" com.apple.access_ssh >/dev/null 2>&1; then
        sudo dseditgroup -o edit -a "$USER" -t user com.apple.access_ssh \
            && say "   $USER added to the list of who can log in through SSH."
    fi
    return 0
}
ssh_disable() { sudo launchctl unload -w "$SSH_PLIST" 2>/dev/null; ! ssh_on; }
ssh_addresses() {
    local i ip
    say "     ssh $USER@$(scutil --get LocalHostName 2>/dev/null).local"
    for i in en0 en1 en2 en3 en4 en5; do
        ip="$(ipconfig getifaddr $i 2>/dev/null)"; [ -n "$ip" ] && say "     ssh $USER@$ip"
    done
    return 0
}

# read by another program (". fzmac-ssh.command"): only the functions above
[ "${BASH_SOURCE[0]}" = "$0" ] || return 0

CMD=/usr/local/bin/fzmacinstall
usage() { say "usage: fzmacinstall sshd start|stop|status"; }
password() { sudo -v || { say "Without the administrator password nothing can be done. Nothing was changed."; exit 1; }; }

[ "$(uname)" = Darwin ] || { say "This program runs on macOS."; exit 1; }
[ "$(id -u)" = 0 ] && { say "Run as your own user, without sudo. The program asks for the password when it needs it."; exit 1; }

case "${1:-}:${2:-}" in
    sshd:start)
        password
        if ssh_enable; then
            say "SSH is ON. On the other computer, use one of these, with the password of your account on this Mac:"
            ssh_addresses
            say "To turn it off: fzmacinstall sshd stop"
        else
            say "Could not turn it on. Do it by hand: System Settings > General > Sharing > Remote Login."; exit 1
        fi ;;
    sshd:stop) password; if ssh_disable; then say "SSH is off."; else say "Could not turn it off."; exit 1; fi ;;
    sshd:status) password; if ssh_on; then say "SSH is on:"; ssh_addresses; else say "SSH is off."; fi ;;
    :)
        [ "$(basename "$0")" = fzmacinstall ] && { usage; exit 0; }
        say "macOS will ask for your administrator password (it does not show while you type)."
        password
        # creates the command, or updates the one this program created; a fzmacinstall from another source is not touched
        if [ ! -e "$CMD" ] || grep -q '^# fzmac-ssh.command: ' "$CMD"; then
            if ! cmp -s "$0" "$CMD"; then
                # writes a new file: "install" and "cp" would carry the downloaded mark along, and macOS would block the command
                sudo mkdir -p "$(dirname "$CMD")" && sudo rm -f "$CMD" && sudo tee "$CMD" < "$0" >/dev/null \
                    && sudo chmod 755 "$CMD" && say "Command fzmacinstall created in $CMD."
            fi
        fi
        if cmp -s "$0" "$CMD"; then exec "$CMD" sshd start; else exec bash "$0" sshd start; fi ;;
    *) usage; exit 2 ;;
esac
