fzmac - programs of fzmacinstall to run on macOS
================================================

The installer copies this folder to the CATREC partition. macOS mounts it by itself at /Volumes/CATREC.
If it does not appear, run in the Terminal:  diskutil mount CATREC

Run the programs in the macOS Terminal with "bash", as your own user, without sudo. They ask for the
administrator password when they need it. Everything here is optional.

PROGRAMS

fzmac-first-boot.command    WHEN: right after macOS is installed and your user is created.
    Sets the time zone and the Mac name and, if you chose it in the installer, turns on remote access (SSH).
      bash /Volumes/CATREC/fzmac/fzmac-first-boot.command           applies your choices, or asks one by one
      bash /Volumes/CATREC/fzmac/fzmac-first-boot.command auto      applies the choices, without questions
      bash /Volumes/CATREC/fzmac/fzmac-first-boot.command ask       asks one by one
      bash /Volumes/CATREC/fzmac/fzmac-first-boot.command status    only shows how things are
      bash /Volumes/CATREC/fzmac/fzmac-first-boot.command off       turns SSH off and removes the key

fzmac-ssh.command           WHEN: you only want to turn remote access (SSH) on.
    Creates the command "fzmacinstall" on this Mac and turns SSH on. Later, in the Terminal:
      bash /Volumes/CATREC/fzmac/fzmac-ssh.command
      fzmacinstall sshd start | stop | status

fzmac-sequoia.command       WHEN: you want an exact macOS version, from a macOS that already runs.
    Downloads Apple's full installer, formats the partition you choose as APFS and opens the installer.
    It asks you to type the partition identifier before erasing it.
      bash /Volumes/CATREC/fzmac/fzmac-sequoia.command 15.8.3

fzmac-issue.command         WHEN: something does not work and you want help.
    Puts the logs and the hardware list in a .zip on the Desktop and opens a pre-filled GitHub issue.
    Nothing is sent by itself. The package has serial numbers; the program offers to replace them.
      bash /Volumes/CATREC/fzmac/fzmac-issue.command

FILES WRITTEN BY THE INSTALLER (each one is here only when it applies to your disk)

fzmac-first-boot.conf   your choices for fzmac-first-boot.command. You can edit it with a text editor:
                          MODE=auto or ask      SSH=yes or no
                          TIMEZONE=America/New_York      NAME=My Mac
authorized_keys         your PUBLIC SSH key, used by fzmac-first-boot.command. Never put the private key here.
profile.json            the hardware that the installer detected
plan.json               the kexts, SSDTs and settings chosen for that hardware
fzmac-report.json       what was written to the EFI

fzmacinstall: https://github.com/RLuf/fzmacinstall
SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf>
