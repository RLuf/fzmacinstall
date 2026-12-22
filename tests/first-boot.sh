#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
# first-boot.sh: tests mac/fzmac-first-boot.command on a real macOS, without questions.
#
# It CHANGES the machine it runs on: turns remote access (SSH) on and off, changes the time zone and the name and installs a
# test key. It is for a disposable machine (the macOS of GitHub Actions); that is why it demands FZ_TEST_DISPOSABLE=1.
# It needs sudo without a password: the standard input stays closed, so any question of the program would show up here.
set -u
[ "$(uname)" = Darwin ] || { echo "runs only on macOS." >&2; exit 2; }
[ "${FZ_TEST_DISPOSABLE:-0}" = 1 ] || { echo "it changes the machine: use FZ_TEST_DISPOSABLE=1 on a disposable machine." >&2; exit 2; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
P="$T/fzmac-first-boot.command"; cp "$ROOT/mac/fzmac-first-boot.command" "$ROOT/mac/fzmac-ssh.command" "$T/"
N=0
check() { local d="$1"; shift; if "$@"; then N=$((N+1)); echo "  ok   $d"; else echo "  FAILED: $d" >&2; cat "$T/log" >&2; exit 1; fi; }
run() { bash "$P" "$@" < /dev/null > "$T/log" 2>&1; }
port_open() { nc -z 127.0.0.1 22 >/dev/null 2>&1; }
port_closed() { local _; for _ in 1 2 3 4 5; do port_open || return 0; sleep 1; done; return 1; }
logs_in() { ssh -i "$T/key" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$USER@127.0.0.1" true 2>>"$T/log"; }
conf() { printf '%s\n' "$@" > "$T/fzmac-first-boot.conf"; }

sw_vers
ssh-keygen -q -t ed25519 -N '' -f "$T/key"; cp "$T/key.pub" "$T/authorized_keys"
sudo launchctl unload -w /System/Library/LaunchDaemons/ssh.plist 2>/dev/null
check "starts with SSH off" port_closed

echo "1. without the choice in the installer, SSH does not turn on"
conf MODE=auto SSH=no
check "program finished well" run
check "SSH is still off" port_closed
conf MODE=auto
check "file without SSH=: program finished well" run
check "SSH is still off" port_closed
rm -f "$T/fzmac-first-boot.conf"
check "auto without the file of choices is refused" bash -c "! bash '$P' auto < /dev/null >/dev/null 2>&1"
check "SSH is still off" port_closed

echo "2. with the choice, it turns on without questions"
conf MODE=auto SSH=yes TIMEZONE=America/Sao_Paulo 'NAME=Test Mac'
check "program finished well" run
check "port 22 open" port_open
check "logs in with the key, no password" logs_in
check "time zone set" bash -c "sudo systemsetup -gettimezone | grep -q America/Sao_Paulo"
check "name set" test "$(scutil --get ComputerName)/$(scutil --get LocalHostName)" = "Test Mac/Test-Mac"
check "running again does not repeat the key" bash -c "bash '$P' < /dev/null >/dev/null 2>&1; test \$(grep -c fzmacinstall ~/.ssh/authorized_keys) = 1"

echo "3. switching off"
check "program finished well" bash -c "echo y | bash '$P' off > '$T/log' 2>&1"
check "port 22 closed" port_closed
check "key removed" bash -c "! grep -q fzmacinstall ~/.ssh/authorized_keys"

echo "4. mode with questions"
conf MODE=ask SSH=no
check "Enter to everything: program finished well" bash -c "printf '\n\n\n' | bash '$P' > '$T/log' 2>&1"
check "SSH is still off" port_closed
check "y to the question: program finished well" bash -c "printf '\n\ny\n' | bash '$P' > '$T/log' 2>&1"
check "port 22 open" port_open
check "logs in with the key" logs_in

echo "5. without Full Disk Access"
sudo launchctl unload -w /System/Library/LaunchDaemons/ssh.plist 2>/dev/null
check "SSH off" port_closed
# through launchd, systemsetup does not inherit the access that GitHub gives to the runner's terminal: it is the answer of a new Mac
cat > "$T/fz.notice.plist" <<END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>fz.notice</string><key>RunAtLoad</key><true/>
<key>ProgramArguments</key><array><string>/usr/sbin/systemsetup</string><string>-setremotelogin</string><string>on</string></array>
<key>StandardOutPath</key><string>/var/tmp/fz.notice</string><key>StandardErrorPath</key><string>/var/tmp/fz.notice</string>
</dict></plist>
END
sudo rm -f /var/tmp/fz.notice
sudo install -o root -g wheel -m 644 "$T/fz.notice.plist" /Library/LaunchDaemons/fz.notice.plist
sudo launchctl bootstrap system /Library/LaunchDaemons/fz.notice.plist
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -s /var/tmp/fz.notice ] && break; sleep 1; done
sudo launchctl bootout system/fz.notice 2>/dev/null; sudo rm -f /Library/LaunchDaemons/fz.notice.plist
sudo cat /var/tmp/fz.notice | cat > "$T/notice"
echo "  answer of systemsetup: $(cat "$T/notice")"
cp "$T/notice" "$T/log"
check "the answer mentions Full Disk Access" grep -q "Full Disk Access" "$T/notice"
check "SSH did not turn on" port_closed
# the screen only opens if launchctl does not turn it on either. Here sudo holds both until "open" is called with the right screen
mkdir "$T/bin"
cat > "$T/bin/sudo" <<END
#!/bin/bash
if [ ! -e "$T/opened" ]; then
    case "\$*" in
        "systemsetup -setremotelogin on") cat "$T/notice"; exit 0 ;;
        "launchctl load "*|"launchctl enable "*|"launchctl bootstrap "*) exit 1 ;;
    esac
fi
exec /usr/bin/sudo "\$@"
END
printf '#!/bin/bash\necho "$1" > "%s/opened"\nexec /usr/bin/open "$@"\n' "$T" > "$T/bin/open"
chmod +x "$T/bin/sudo" "$T/bin/open"
conf MODE=auto SSH=yes
check "program finished well" env PATH="$T/bin:$PATH" bash "$P" < /dev/null
check "opened the Full Disk Access screen" grep -q Privacy_AllFiles "$T/opened"
check "System Settings opened" pgrep -x "System Settings"
check "turned on after the access was given" port_open
rm "$T/opened"
check "with SSH on, the screen does not open" bash -c "PATH='$T/bin':\$PATH bash '$P' < /dev/null > '$T/log' 2>&1 && test ! -e '$T/opened'"

echo "6. fzmac-ssh.command on its own, downloaded in a .zip"
C=/usr/local/bin/fzmacinstall
sudo launchctl unload -w /System/Library/LaunchDaemons/ssh.plist 2>/dev/null
sudo rm -f "$C"
"$ROOT/tools/package-ssh.sh" "$T/zip" >/dev/null
xattr -w com.apple.quarantine "0083;00000000;Safari;" "$T/zip/fzmac-ssh.zip"
mkdir "$T/downloaded"; ditto -x -k "$T/zip/fzmac-ssh.zip" "$T/downloaded"
A="$T/downloaded/fzmac-ssh.command"
xattr -w com.apple.quarantine "0083;00000000;Safari;" "$A"   # the mark that Safari leaves on the unpacked file
echo "  Gatekeeper on the runner: $(spctl --status 2>&1); assessment: $(spctl -a -t open --context context:primary-signature -v "$A" 2>&1 | tr '\n' ' ')"
check "unpacked with permission to open" test -x "$A"
check "SSH off" port_closed
check "with the downloaded mark, bash fzmac-ssh.command runs" bash -c "bash '$A' < /dev/null > '$T/log' 2>&1"
check "created the command fzmacinstall" test -x "$C"
check "the created command does not inherit the downloaded mark" bash -c "! xattr '$C' | grep -q quarantine"
check "port 22 open" port_open
check "logs in through SSH" logs_in
check "fzmacinstall sshd stop" bash -c "fzmacinstall sshd stop > '$T/log' 2>&1"
check "port 22 closed" port_closed
check "fzmacinstall sshd start" bash -c "fzmacinstall sshd start > '$T/log' 2>&1"
check "port 22 open" port_open
check "fzmacinstall sshd status" bash -c "fzmacinstall sshd status > '$T/log' 2>&1 && grep -q 'SSH is on' '$T/log'"
check "fzmacinstall.sh sshd stop, from the installer package" bash -c "/bin/bash '$ROOT/fzmacinstall.sh' sshd stop > '$T/log' 2>&1"
check "port 22 closed" port_closed
printf '#!/bin/sh\necho other\n' | sudo tee "$C" >/dev/null
check "an fzmacinstall from another source is not replaced, and SSH turns on" bash -c "bash '$A' < /dev/null > '$T/log' 2>&1 && fzmacinstall | grep -q other"
check "port 22 open" port_open
sudo rm -f "$C"
echo "first boot: $N checks, all passed."
