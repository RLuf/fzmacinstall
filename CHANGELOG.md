<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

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
- `AGENTS.md`: a backup branch of the current state and a version branch before any change; `main` of the public repository changes only through pull requests.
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
- README in English (`README.md`) and in pt-BR (`README.pt-BR.md`), in the pattern of the [hackintosh-radeon-610m-sequoia](https://github.com/RLuf/hackintosh-radeon-610m-sequoia) repository, with verified results and related repositories.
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
