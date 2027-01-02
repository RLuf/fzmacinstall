<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed
- AMD, macOS 26 Tahoe: two kernel patches of the AMD Vanilla list no longer found their code on Tahoe and changed other functions instead, while OpenCore reported them as applied. `build` now limits each old form to the kernels it serves and adds the Tahoe form right after it (`amd_tahoe_patches` in `fzmac_hw.py`):
  - `IOPCIFamily`, `probeBusGated`, "Disable 10 bit tags": old form up to Darwin 24.99.99, Tahoe form (`E0117340`) from Darwin 25.0.0. Bytes by ExtremeXT, [AMD-OSX/AMD_Vanilla#212](https://github.com/AMD-OSX/AMD_Vanilla/pull/212), found with Penguin766; patch by CaseySJ.
  - kernel, `thread_invoke` and `thread_dispatch`, "Remove non-monotonic time panic": old form up to Darwin 25.3.99, Tahoe form (`480000900400000F0000000000`) from Darwin 25.4.0. Bytes by laobamac, [AMD-OSX/AMD_Vanilla#215](https://github.com/AMD-OSX/AMD_Vanilla/pull/215); patch by Visual.
  - A list that already brings one of the Tahoe forms keeps it, with no second copy.
- Measured on the IdeaPad 1 `82X5` (Ryzen 5 7520U) with macOS 26.7.5 (Darwin 25.6.0). The last start before and the first start after differ only in these two patches:

  | | Before | After |
  |---|---|---|
  | Starts that reached the desktop | 4 of 15, never the first of a sequence | the first one |
  | Kernel start to the system disk (BSD root) | about 23 s | 1.27 s |
  | `triggered fail-safe by spinning` warnings in a start | 12 to 16 | 0 |
  | Wi-Fi card (RTL8822CE) on the PCI bus | no interrupt, no capability list | both present, `en1` created |
  | I2C touchpad | `Timeout waiting for bus` from VoodooI2C | opened by the touchpad driver |

  Wi-Fi, Bluetooth and the touchpad work on that start.

### Added
- `tests/amd-tahoe.py`: 52 checks of the two patches (kernels each form serves, the bytes read in Sequoia 15.8.5 and Tahoe 26.7.5, a list that already has the Tahoe forms, a second pass). The CI runs it on the three Python versions.

## [1.18] - 2026-12-30

The machine name of the new macOS is chosen in the installer.

### Added
- `--hostname NAME`: machine name (hostname) of the new macOS. Without it the installer asks, and Enter uses `rluf-macos`. The name has up to 63 characters, at least one letter or number, and does not start with a hyphen; `fzmac-first-boot.command` applies it on macOS.
- `tests/option6.sh`: checks for the default name, `--hostname` in both forms and the names it refuses (83 checks in all).
- `CITATION.cff`, `README.md` and `README.pt-BR.md`: DOI of the Zenodo record, `10.5281/zenodo.25739039`, valid for all versions.

### Changed
- Machine name question: Enter now uses `rluf-macos`; until v1.17 it kept the name macOS chooses.
- `fzmac-first-boot.command`: checks the three names of the machine (computer, local network and host), says when a name could not be set and ends with an error.
- `README.md`, `README.pt-BR.md` and `CHANGELOG.md`: the Radeon 610M driver repository is now [RLuf/hackintosh-radeon-610m](https://github.com/RLuf/hackintosh-radeon-610m); the links use the new name.

## [1.17] - 2026-12-29

Documentation release: the installer works as in v1.16.

### Citation files (2026-12-29)

- `CITATION.cff` and `.zenodo.json`: author, ORCID, license and third-party origins for citation and for the Zenodo record.
- `README.md` and `README.pt-BR.md`: row for them.
- `AUTHORS.md`: ORCID of the author. `AGENTS.md`: when to update these files.
- `tools/package.sh`: the package carries both files.
- `tests/agente/config-82X5-catalina-fbonly-REFERENCIA.plist`: the serial number, board serial, UUID and ROM of the test machine are now zeros.

### Documentation (2026-12-23)

- `README.md` and `README.pt-BR.md`: macOS Sequoia 15.8.5 (24H350) installed from Apple's recovery on the internal NVMe of the IdeaPad 1 `82X5`, next to Deepin, through option 6 of v1.15 (Dec 22, 2026), with the settings used; Catalina 10.15.7 and Sequoia 15.8.5 are the versions installed end to end; link to the Hackintosh troubleshooting guide of the Radeon 610M repository; driver v0044 with Metal on that Sequoia.
- The recommendation text closes both READMEs.

## [1.16] - 2026-12-22

Everything in English, a `README.txt` on the disk that says what it is and where to start, and the first boot of macOS set up without questions, with SSH.

### Added
- First boot without questions: time zone, Mac name and remote access (SSH) are chosen once in the installer, and `mac/fzmac-first-boot.command` applies them on macOS asking only for the administrator password. SSH turns on only when the user chose it in the installer (the default is no). The mode with questions stays: choose it in the installer or run the program with `ask`; `auto` applies the saved choices.
- `mac/fzmac-ssh.command`: turns on SSH by itself, without the rest of fzmacinstall. It creates the `fzmacinstall` command on the Mac when there is none and calls `fzmacinstall sshd start`; `sshd stop` and `sshd status` turn it off and show it. `fzmacinstall.sh sshd …` does the same from the installer package, and `tools/package-ssh.sh` makes the `.zip`.
- `tests/first-boot.sh` and `.github/workflows/first-boot.yml`: the first-boot program runs on a real macOS 15 whenever it changes. `tests/option6.sh`: case N (the choices reach `CATREC`), now 14 cases and 77 checks, the last two on the `README.txt` files.
- `README.txt` at the root of `CATREC` (what the disk is, where to start, the boot menu) and in its `fzmac` folder (each file, when to use it and the command). Options 1, 2 and 6 write both; option 6 used to write none.

### Changed
- Everything is in English: the screens of the installer, the generator, the tools and the macOS programs, the entries of the OpenCore menu, comments, tests, workflows and names. The Portuguese version is v1.15 (branch `release/v1.15`); `README.pt-BR.md` stays. Old names are not read: use the files of the same version together.

| Until v1.15 | Now |
|---|---|
| `fzmac-primeiro-boot.command` | `fzmac-first-boot.command` (choices in `fzmac-first-boot.conf`) |
| `perfil.json`, `plano.json`, `fzmac-relatorio.json` | `profile.json`, `plan.json`, `fzmac-report.json` |
| `LEIA-ME.txt` | `README.txt` |
| `--menu DEVICE etapas`, `--mode etapas` | `--menu DEVICE staged`, `--mode staged` |
| `--video tentativa`, `--video basico` | `--video try`, `--video basic` |
| `fzmac_bootdiag.py ajustar --gravar` | `fzmac_bootdiag.py adjust --write` |
| `tests/opcao6.sh`, `tests/perfis/`, `tests/evidencias/` | `tests/option6.sh`, `tests/profiles/`, `tests/evidence/` |

- Yes/no questions take `y` or `n`.
- SSH counts as on when the service is loaded and port 22 answers. The program tries `systemsetup -setremotelogin on` first, then `launchctl` (`load -w`, `enable` + `bootstrap`), which does not need Full Disk Access. If none turns it on and macOS answers that Full Disk Access is missing, the program opens that screen of System Settings, waits for the user to allow Terminal and goes on by itself; if Remote Login is limited to a list of users, the current user is added to it.
- The program ends with an error code when the time zone or SSH could not be set.

### Fixed
- The question about the public key said that Enter skips it, while Enter used the key shown. It now says what Enter does, and `n` goes on without a key.

## [1.15] - 2026-12-19

Option 6 works on any disk that already holds another system: the installer lists every place macOS can go, free space and partitions already created (even unformatted, as cfdisk leaves them), and the user picks by number. Answering Enter at each question builds the complete disk.

### Added
- Option 6 lists the destinations of the chosen disk: each free block of 1 GiB or more and each partition that is not in use, with its size, name and content. A partition made earlier in cfdisk or gparted and left unformatted is a destination; the EFI partition, reserved partitions (Microsoft reserved, BIOS boot, Windows recovery, swap, LVM, RAID, LUKS) and mounted partitions are listed apart and are never touched.
- `MACOS` goes where the user picks. `CATREC` goes at the start of the same destination (Enter) or in another item of the list. A partition used whole keeps its number, limits and UUID; only its type and name change. A partition that receives both is split in its own space.
- A partition with a file system is used only after the user types its path; its old signatures are erased.
- When the disk has more than one EFI partition, the user picks the one that receives OpenCore.
- The disk is picked by its number in the list or by its path.
- The GPT is written by `sgdisk` when it works on this system, otherwise by `sfdisk` (util-linux). The installer tests `sgdisk` on an 8 MiB scratch disk before using it: the `sgdisk` 1.0.9 shipped with Deepin 25 (argument parsing broken with libpopt 1.19) and an `sgdisk` run inside another root (chroot) that exits with 0 without writing are caught, and `sfdisk` writes the table with no change to `PATH`. `FZ_GPT_TOOL=sgdisk|sfdisk` forces one of them. Options 1, 2 and 3 use the same choice.
- `tests/opcao6.sh`: case G (the recommended path, `CATREC` + `MACOS` + OpenCore in the existing EFI partition) and cases H to M (an unformatted partition as `MACOS` with `CATREC` in free space, an unformatted partition split into `CATREC` + `MACOS`, the table written by `sfdisk`, a broken `sgdisk` detected, a GPT backup that does not appear, a partition with a file system). The system partition stays mounted during the test, as on a real machine. CI runs the test with `sgdisk` and again with `sfdisk`.

### Changed
- The copy of the GPT made before any change is checked: the file must exist where the installer runs, must not be empty and, restored on a scratch disk of the same size, must give the same partitions. Otherwise the installer stops before changing anything. The way back is shown at the end (`sgdisk --load-backup=FILE DISK` or `sfdisk --no-reread DISK < FILE`).
- After writing, the installer checks that the partitions outside the plan are unchanged, that the new ones have the planned limits and type, and that the kernel sees them with the size in the table.
- `CATREC` defaults to twice the size of the recovery plus 1 GiB kept for SystemRescue, never less than 1 GiB, in option 6 and in option 1.
- Option 6, recommended path (Enter at each question): `CATREC` + `MACOS` with OpenCore in the EFI partition the disk already has; the disk then installs and starts macOS on its own. `MACOS` alone stays as the choice for those who already have the installer on another disk.
- Option 6 shows how many entries of the GPT are in use (for example `2 of 128`): a GPT disk holds 128 partitions, and what limits new ones is the free space.
- Before writing to an existing EFI partition, the installer copies the whole partition to the work folder and checks the copy against the original; when the work folder has no room for it, it stops before changing anything. An earlier `EFI/OC` is kept inside that copy.

### Development framework
- One branch per release version (`release/vN.NN`), created from the tag and kept as history, versioning and backup; `main` changes only through pull requests.
- `tests/opcao6.sh` runs the real installer on a disk image with a test firmware: 13 cases, 69 checks, on FAT32 in CI. Any change to option 6 keeps it passing and adds a check for the new behavior.
- Every folder has its `README.md`, every file carries the license notice, and each release updates the documentation, the changelog and the version number.

### Planned
- SystemRescue on `CATREC`, in the space reserved for it since this version.

## [1.14] - 2026-12-17

Option 6 for the internal disk: macOS on a disk that already has a system and an EFI partition starts on its own, without another disk attached.

### Added
- Option 6 can write OpenCore into the EFI partition the disk already has, in its own `EFI/OC` folder, and create the firmware boot option `OpenCore macOS` for `\EFI\OC\OpenCore.efi` at the end of the boot order (the installed system keeps booting first). Only `EFI/OC` is written: `EFI/BOOT` and the installed system's folder are not changed. The free space of the EFI partition is checked before anything is altered; the new folder is written next to the old one, compared with the prepared one and only then swapped; an earlier `EFI/OC` is copied to the work folder first. Running the installer again reuses the boot option. Source for starting `OpenCore.efi` straight from the firmware: Dortania, OpenCore Post-Install, "Using LauncherOption".
- Option 6 asks what to create in the free space: `CATREC` + `MACOS` (as before) or `MACOS` alone, one new partition, for when the macOS installer comes from another disk; and the size of `MACOS` (Enter uses the whole free block).
- With macOS going to the internal disk, the generator no longer offers to hide the internal NVMe, and an entry that hides a device from macOS (`class-code` `FFFFFFFF`) in a user-supplied EFI is shown and offered for removal in the copy; the source EFI is not changed.
- `tests/opcao6.sh`: runs the real installer on a 3 GiB disk image with a test firmware and checks six cases (29 checks): `MACOS` alone with OpenCore in the existing EFI partition, installer run twice, `CATREC` + `MACOS` without OpenCore, EFI partition without room, no firmware variables, disk without an EFI partition. New CI job runs it on FAT32.
- `tests/README.md`: what the folder holds and how to run each test.
- `FZ_EFIVARS_DIR`: folder that tells the installer the machine booted in UEFI (default `/sys/firmware/efi`), for tests.

### Changed
- `AGENTS.md`: one branch per release version (`release/vN.NN`), kept as history, versioning and backup; `main` changes only through pull requests.
- The firmware boot option created by option 6 is identified by the number that did not exist before, so an option with the same name from another disk is never taken for the new one.

## [1.13] - 2026-12-17

Repository standard: English as the main language, a license notice naming the author in every file, `AUTHORS.md` and `CREDITS.md`. The installer and the tools behave as in 1.12.

### Added
- `AUTHORS.md`: authorship and copyright of the project and what a redistribution must keep.
- `CREDITS.md`: the third-party components the project downloads or builds on, with their origins and licenses.
- The notice `SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft` in every script, tool, workflow and document of the project.
- `README.md` inside `tools/` and `tests/evidencias/pop-real/`, each saying what the folder holds and how to use it.
- `AGENTS.md`: standing rules of 2026-12-17 (fix inconsistent information when found; release standard with documentation, changelog, version bump, English as the main language and a license notice naming Roger Luft; a README per folder).
- The release package now carries `AUTHORS.md` and `CREDITS.md` next to `LICENSE`.

### Changed
- `CHANGELOG.md` and `AGENTS.md` are now in English; `README.md` is the main README and `README.pt-BR.md` its Portuguese translation.
- The author line of the tools reads `License: GPL-2.0-only`, the same identifier as the file notices and `LICENSE`.
- `AGENTS.md` no longer asks for pull request reviews from Jules, GitHub Copilot and Gemini Code Assist.

## [1.12] - 2026-12-14

Internal Realtek Wi-Fi and Bluetooth on Sonoma and Sequoia.

### Added
- Realtek RTL8822CE/8822BE/8821CE Wi-Fi (`10ec:c822`, `c82f`, `b822`, `c821`, `b821`): on Sonoma and Sequoia, `build` downloads the [xnoah222/Realtek-AirPort-Family](https://github.com/xnoah222/Realtek-AirPort-Family) release (1.0.1, AirPort_RTW88 2.0.1) and copies from its "Sonoma - Tahoe" folder `AirPort_RTW88.kext` and the legacy stack (`IOSkywalkFamily`, `IO80211FamilyLegacy` without the Broadcom PlugIn, `AMFIPass`), with `MinKernel 23.0.0`, a `Kernel/Block` entry for the system's `com.apple.iokit.IOSkywalkFamily` (Exclude, `MinKernel 23.0.0`, as in the images of the driver's README) and `SecureBootModel Disabled` (the driver's `OPENCORE_GUIDE.txt`).
- Realtek USB Bluetooth (the 84 IDs of the kext's `Info.plist`, among them `0bda:c123` of the IdeaPad 1 `82X5`): from macOS 12 on, `RealtekBluetoothFirmware.kext` 1.0.2 (a copy pinned by SHA-256 at commit `5a4cae7` of [HarveyYasuo/hp-14-em0021la-sequoia](https://github.com/HarveyYasuo/hp-14-em0021la-sequoia), because the original repository left GitHub), `BlueToolFixup.kext` (acidanthera/BrcmPatchRAM) and the variables `bluetoothExternalDongleFailed`, `bluetoothInternalControllerInfo` and `bluetoothHostControllerSwitchBehavior` in `NVRAM/Add` and `NVRAM/Delete`.

### Changed
- Network table: the RTL8822CE/8822BE/8821CE row goes from "experimental" to "with a kext from Sonoma 14.4 on"; RTL8812AE/8814AE stay experimental. The Realtek Bluetooth (`0bda`) text now applies to IDs outside the kext's list.

### Verified
- `build` with the real profile of the IdeaPad 1 `82X5` (`tests/evidencias/pop-real/perfil-usado.json`): on Sequoia, 14 kexts and `ocvalidate` 1.0.8 with no issues; on Catalina, the same 8 kexts as before.

## [1.11] - 2026-12-13

Installation next to another system, in the free space of the disk, and an exact Sequoia version.

### Added
- Menu option 6 (`mode_free`): creates only new partitions (`CATREC`, FAT32 with the Sequoia recovery, and `MACOS`, unformatted) in the largest free span of a GPT disk in use, without erasing, moving or changing the existing partitions or the EFI partition; GPT copy with `sgdisk --backup` before writing, confirmation by typing the path, check that the old entries did not change, `sgdisk -v` and read-back of `BaseSystem.dmg`.
- `mac/fzmac-sequoia.command`: on a macOS that already runs, checks whether Apple offers the version (`softwareupdate --list-full-installers`), downloads the full installer (`--fetch-full-installer --full-installer-version`, default `15.8.3`), formats only the typed partition as APFS `Apple` and opens the installer.
- `SEQUOIA_BOARD` (`Mac-7BA5B2D9E42DDD94`, Dortania guide) as the default recovery board-ID in option 6.

## [1.10] - 2026-11-28

Installer and generator with the boot-hang tuning, safe video, staged menu, I2C trackpad and network work; CI, release and license.

### Added
- Stable release by tag or manual dispatch (`workflow_dispatch` with the `vN.NN` tag, created by GitHub itself): `.github/workflows/release.yml` (tests, script version equal to the tag, package `fzmacinstall-vN.NN.tar.gz` + `SHA256SUMS` and notes taken from this changelog) and `tools/package.sh`.
- CI (`.github/workflows/ci.yml`): `bash -n`, `shellcheck`, `py_compile -W error` on Python 3.9/3.12/3.13, `plan` on every profile of `tests/perfis` and packaging.
- `LICENSE` (GPL-2.0), the license the source headers already declared.
- README in English (`README.md`) and in pt-BR (`README.pt-BR.md`), in the pattern of the [hackintosh-radeon-610m](https://github.com/RLuf/hackintosh-radeon-610m) repository, with verified results and related repositories.
- **Boot hang and diagnosis (`foco-1`):** `fzmac_bootdiag.py` (cross analysis of OpenCore + `system.log` and safe adjustment of `slide`/`ProvideMaxSlide`/`ForceExitBootServices`), the options `--max-slide`, `--force-exit-bs` and `--hfs open|apple` (Apple's `HfsPlus.efi` with SHA-256 verification) and installer notices on read time versus a real hang.
- **Safe video and separate experiment (`foco-2`):** `fzmac_video_exp.py` (isolated single-boot `EFI/OCX` instance), the selection `--video auto|driver|tentativa|basico` with a fallback entry in the OpenCore menu through `OpenShell.efi`, so a black screen never traps the user, and the choice `--amd-pat algrey|shaneee` for AMD Vanilla.
- **Staged menu, report and post-install (`foco-3`):** the `fzmac_hw.py menu` subcommand (`etapas`/`manual`, `--bus`, `--timeout`, `--label`), the `.contentVisibility` file hiding the duplicated "EFI" entry, complete removal of the `INVIAVEL` verdict with a per-component map + minimal profile + `--platform` for unknown CPUs, `fzmac_issue.py` and `mac/fzmac-issue.command` (optional diagnostic bundle and issue URL, serials kept by default), and `mac/fzmac-primeiro-boot.command` (time zone, Mac name and optional SSH).
- **Hardware in general and I2C trackpad (`foco-4`):** automatic generation of `SSDT-I2CSTA-FZ.aml` and the `_STA -> XSTA` patch from the ACPI tables (`--acpi-dir` / `acpi_raw`), `--i2c-mode polling|polling-gpio|auto`, `--xosi`, open network table (`ETH_KEXTS`, `NET_TABLE`, `RTWLANU`, `USB_BT`, `fzmac_ids.json`, `net_verify`), collection v3 (`timezone`, `rtc_local`, USB hubs, RAID/VMD/CSM alerts and `acpi_raw`), informative tables `INTEL_OTHER` and AMD `15h/16h` (`FX/Jaguar`), `--release-usb auto|on|off`, reuse of the cached `macrecovery.py` in `obtain_recovery` and `--identity-from CONFIG.plist` keeping serial/MLB/UUID/ROM.

### Changed
- Basic UEFI/GOP video became an automatic safety net instead of a block; `--allow-fb-only` remains only for compatibility.
- `fzmac_hw.py plan` returns code `0` on any hardware (blocks are limited to data protection in `plan["refuse"]` or to a missing explicit `--platform` when running `build`).
- The OpenCore menu in the installer now supports the staged mode (default on new disks, with `HideAuxiliary=True`, `ScanPolicy` locked to the bus and `SPACE` to show everything) or the manual mode.

### Fixed
- `fzmac_hw.py`: the `aml_locate` docstring became a raw string (`r"""`); `\_SB_` raised `SyntaxWarning: invalid escape sequence` on Python 3.12+.

### Removed
- No feature was removed; the original pre-integration files were kept in the backup branch `backup/2026-11-15-antes-merge-patches`.

## [1.0] - 2026-11-10

### Added
- `fzmacinstall.sh`: interactive menu (physical disk, image, writing a ready image, boot test in a VM), protection against the wrong disk, GPT partitioning (EFI, CATREC, MACOS), download of Apple's recovery with verification, writing with read-back.
- `fzmac_hw.py`: hardware collection on Linux, per-platform rules, assembly of the OpenCore EFI from `Sample.plist`, internal validation, `ocvalidate` and `macserial`.
- The specialist agent's review applied to the generator: VoodooPS2 PlugIns, minimum APFS dates, `SecureBootModel` by SMBIOS, Booter quirks for AMD, audio layout read from AppleALC, ECEnabler, SSDT-CPUR through `iasl`, framebuffer mode (`--allow-fb-only`), `--hide-nvme`, `--tether android`, `--lang`, `--oc-debug`, `--booter`, `--smbios`, `--boot-arg`.
- Installer questions for the recovery network, hiding the internal disk, ABNT2 keyboard, I2C trackpad and OpenCore DEBUG.

### Changed
- The boot entry registered in the firmware now goes to the end of the order, keeping the current system first.

### Fixed
- `build` no longer erases an output folder that is not the generator's own.
