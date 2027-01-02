<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
<div align="center">

# fzmacinstall

**Bootable external macOS disk (official Apple recovery + OpenCore) with an OpenCore EFI generated for the target machine's own hardware**

[![macOS Catalina 10.15.7 verified](https://img.shields.io/badge/Verified-macOS%20Catalina%2010.15.7-000000?style=flat-square&logo=apple&logoColor=white)](https://github.com/RLuf/fzmacinstall)
[![macOS Sequoia 15.8.5 verified](https://img.shields.io/badge/Verified-macOS%20Sequoia%2015.8.5-000000?style=flat-square&logo=apple&logoColor=white)](https://github.com/RLuf/fzmacinstall)
[![OpenCore 1.0.8](https://img.shields.io/badge/OpenCore-1.0.8-4c1?style=flat-square)](https://github.com/RLuf/fzmacinstall)
[![ocvalidate No issues found](https://img.shields.io/badge/ocvalidate-No%20issues%20found-2ea043?style=flat-square)](https://github.com/RLuf/fzmacinstall)
[![Host Linux bash + Python 3.7+](https://img.shields.io/badge/Host-Linux%20%C2%B7%20bash%20%C2%B7%20Python%203.7%2B%20stdlib-0969da?style=flat-square&logo=linux&logoColor=white)](https://github.com/RLuf/fzmacinstall)
[![Intel + AMD](https://img.shields.io/badge/CPU-Intel%20%2B%20AMD%20(AMD%20Vanilla)-ED1C24?style=flat-square)](https://github.com/RLuf/fzmacinstall)
[![License GPL-2.0](https://img.shields.io/badge/License-GPL--2.0-0969da?style=flat-square)](LICENSE)
[![DOI 10.5281/zenodo.25739039](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25739039-0969da?style=flat-square)](https://doi.org/10.5281/zenodo.25739039)

🌐 **English** · [Português (Brasil)](README.pt-BR.md)

<!-- Drop hero screenshot / GIF here before launch, e.g. ![fzmacinstall OpenCore picker](tests/evidence/01-picker.png) -->

</div>

---

## Overview

`fzmacinstall` prepares a bootable external disk with macOS — the **official Apple recovery** plus **OpenCore** — and generates an OpenCore EFI **tailored to the hardware of the target machine**. The goal is to give people who cannot buy a Mac a real chance to run macOS on any hardware where it is possible.

The workflow runs from Linux: collect a hardware profile on the target machine, let the planner decide component by component, build and validate a native OpenCore EFI from the release's `Sample.plist`, then write a GPT disk (`EFI`, `CATREC`, `MACOS`) that is read back to confirm what was written. From there the normal Apple flow takes over: boot the recovery, format with Disk Utility, Reinstall macOS.

The rules follow the [Dortania OpenCore Install Guide](https://dortania.github.io/OpenCore-Install-Guide/). Values the tools cannot source (IDs, quirks, layouts) are not invented: they are cited in the code or marked as unverified.

### Verified Highlights

| Check | Result |
|---|---|
| **Real hardware baseline (Nov 13, 2026)** | Lenovo IdeaPad 1 `82X5`, Ryzen 5 7520U, Radeon 610M: **macOS Catalina 10.15.7** installed and running from a USB SSD with framebuffer video, audio, microphone, USB Ethernet, iCloud and Apple ID |
| **Internal disk beside Linux (Dec 22, 2026)** | Same IdeaPad 1 `82X5`, internal NVMe that already held Deepin, prepared by **option 6** of v1.15 (`CATREC` + `MACOS` in the free space, OpenCore in the EFI partition the disk already had, table written by `sfdisk`): **macOS Sequoia 15.8.5 (24H350)** installed from Apple's recovery and running, with audio and USB Ethernet. Generated EFI: OpenCore 1.0.8, 14 kexts, 2 SSDTs, `ocvalidate` clean. For the installation, `ProvideMaxSlide` was set to `154` and the internal Realtek Wi-Fi entries were turned off in `config.plist`; the recovery reached the network through a USB Ethernet adapter (RTL8153) on a USB hub |
| **Real Intel build (Nov 27, 2026)** | `walker02-real.json` (i3-9100F, H310) for Catalina: **OpenCore 1.0.8**, **5 kexts**, **4 SSDTs**, internal validation clean, `ocvalidate`: **`No issues found`**, `fzmac_hw.py validate`: no problems |
| **Planner coverage** | `fzmac_hw.py plan` returns `0` on **all 6 profiles** in [`tests/profiles/`](tests/profiles/) |
| **Boot diagnostics** | `fzmac_bootdiag.py logs` read the **12 real OpenCore logs** in [`tests/evidence/pop-real/`](tests/evidence/pop-real/) |
| **Isolated GPU experiment** | `fzmac_video_exp.py make` created an isolated `EFI/OCX` instance |
| **Static checks** | `bash -n` (installer and `mac/*.command`), `py_compile` of the 4 Python tools and `shellcheck -S warning`: pass |

---

## Capabilities

| Verified | Status | Where |
|---|---|---|
| Catalina 10.15.7 install and boot from a USB SSD (IdeaPad 1 `82X5`) | ✅ | Real hardware, Nov 13 |
| Framebuffer video (no acceleration), audio, microphone, USB Ethernet, iCloud, Apple ID | ✅ | Real hardware, Nov 13 |
| Sequoia 15.8.5 (24H350) install and boot from the internal NVMe, next to Linux, through option 6 (IdeaPad 1 `82X5`); audio and USB Ethernet | ✅ | Real hardware, Dec 22 |
| Per-component plan with no hard hardware rejection (6 test profiles, incl. `pv01-real.json` with `--platform comet`) | ✅ | Offline |
| EFI build + `fzmac_hw.py validate` + `ocvalidate` (OpenCore 1.0.8) | ✅ | Offline (`walker02-real.json`; `pop-real` profile with ACPI tables) |
| Custom `SSDT-CPUR-FZ`, `SSDT-I2CSTA-FZ` and `SSDT-XOSI` generation from the target's ACPI tables | ✅ | Offline (`pop-real` build) |
| Menu modes `staged` and `manual`, `fzmac_issue.py pack`, `--identity-from` (serial/MLB/UUID/ROM kept) | ✅ | Offline (local tests, Nov 15) |
| Option 6 on a disk image: free space, partitions made earlier (even unformatted) or split, table written by `sgdisk` or `sfdisk`, checked GPT backup, OpenCore written to the existing EFI partition, boot option at the end of the order (`tests/option6.sh`, 14 cases, 83 checks) | ✅ | CI (loop device, FAT32) |

| Also included |
|---|
| Boot hang fix: `ProvideMaxSlide=154` + Apple `HfsPlus.efi` |
| Staged OpenCore picker (duplicate `EFI` entry hidden via `.contentVisibility`) |
| I2C trackpad (`ELAN06FA`) via `SSDT-I2CSTA-FZ` + `_STA -> XSTA` |
| USB Wi-Fi / Bluetooth dongles |
| Internal Realtek Wi-Fi (RTL8822CE/8822BE/8821CE, AirPort_RTW88 + legacy stack) and Realtek USB Bluetooth on macOS 14/15 |
| Isolated Radeon 610M experiment in `EFI/OCX` |
| `mac/fzmac-ssh.command`: SSH on its own, `fzmacinstall sshd start` / `stop` / `status` on macOS |
| `README.txt` at the root of `CATREC` (what the disk is and where to start) and in its `fzmac` folder (each file, when to use it and the command), with option 1, 2 or 6 |
| `mac/fzmac-first-boot.command` (time zone, Mac name and SSH chosen once in the installer; on macOS it asks only for the administrator password) |

> **macOS versions:** the installer offers High Sierra through Sequoia (board-IDs from OpenCorePkg 1.0.8 `recovery_urls.txt`). **Installed end to end on real hardware: Catalina 10.15.7 (Nov 13, 2026) and Sequoia 15.8.5 (Dec 22, 2026).** Problems seen during the Sequoia installation, and what to do, are in the [Hackintosh troubleshooting](https://github.com/RLuf/hackintosh-radeon-610m/blob/main/docs/TROUBLESHOOTING.md) guide.

---

## Technical Deep Dives

### 1. Per-component decisions instead of a hard "UNSUPPORTED"

Earlier versions could end with a single "unsupported" verdict. That verdict was removed:

- `fzmac_hw.py plan` reports the situation **per component** (processor, video, second GPU, audio, wired network, Wi-Fi, keyboard, trackpad) and always returns `0`.
- A **minimum profile** stays available, with the basic UEFI GOP framebuffer as an automatic safety net instead of a blocker (`--allow-fb-only` is kept only for compatibility).
- CPUs the rules do not recognize can try a known ruleset with `--platform` (`ivy`, `haswell`, `broadwell`, `skylake`, `kaby`, `coffee`, `comet`, `amd`).
- AMD CPUs use the [AMD Vanilla](https://github.com/AMD-OSX/AMD_Vanilla) kernel patches (families `15h`, `16h`, `17h`, `19h`), with `--amd-pat algrey|shaneee` for A/B testing and Booter quirk sets `--booter A|B|C`. For macOS 26 Tahoe, `build` adds the Tahoe form of two of them (`probeBusGated` of IOPCIFamily and the non-monotonic time panic of `thread_invoke`/`thread_dispatch`) and limits the old form to the kernels it serves: on Tahoe the old bytes match other functions. On the `82X5` with Tahoe 26.7.5 this took the start from about 23 s to 1.27 s until the system disk, and the machine, which had restarted at the beginning of the boot in 11 of 15 starts, reached the desktop at the first attempt.
- Hard blocks remain only where user data is at risk (`plan["refuse"]`) or when `build` needs an explicit `--platform`.

### 2. Safe video fallback and an isolated GPU experiment

Black screens should never trap the user:

- `--video auto|driver|try|basic` controls which video entries the OpenCore menu offers.
- A **one-shot** menu entry runs the bundled `OpenShell.efi` with `setvar` to replace `boot-args` for the **next boot only**. On the following start OpenCore deletes and rewrites `boot-args` from `config.plist` (`NVRAM` `Delete`/`Add`), so the fallback to basic video needs no file editing and does not stick.
- Risky GPU properties go to [`fzmac_video_exp.py`](fzmac_video_exp.py), which never touches the working configuration:

```text
fzmac_video_exp.py
 ├─ make    copies EFI/OC → EFI/OCX with the experiment's properties
 │          (--gpu-path, --device-id, --model, --rom → ATY,bin_image, --weg only inside the experiment)
 ├─ arm     adds the "Video EXPERIMENT" entry: creates a firmware boot option to
 │          EFI\OCX\OpenCore.efi, sets BootNext (valid for ONE boot) and reboots
 │            └─ hang / black screen → power-cycle: firmware already cleared BootNext → back to EFI/OC
 └─ remove  deletes EFI/OCX and the menu entry
```

### 3. Staged OpenCore picker

Switchable at any time with `./fzmacinstall.sh --menu DEVICE [staged|manual]` or `fzmac_hw.py menu`:

- **`staged` (default on new disks):** `HideAuxiliary=True`, a 10 s timeout, and a `ScanPolicy` locked to the boot bus (`usb` by default, also `sata`/`nvme`) with `OC_SCAN_DEVICE_LOCK`, so the default entry cannot come from another disk. Holding `SPACE` stops the countdown and reveals every entry.
- `EFI/BOOT/.contentVisibility` set to `Disabled` hides the duplicate `EFI` entry; `validate` rejects a staged menu without it, since OpenCore would otherwise chain-load itself.
- **`manual`:** shows everything and waits, as in version 1.0.

### 4. I2C trackpad SSDT generated from the machine's own ACPI tables

With `sudo ./fzmacinstall.sh --collect` (or `--acpi-dir`), the target's `DSDT.aml`/`SSDT*.aml` are embedded in the profile. The generator then:

1. Locates the I2C HID device and its `_STA` in the machine's own tables.
2. Adds an ACPI rename `_STA -> XSTA` **limited to that device**.
3. Emits `SSDT-I2CSTA-FZ.aml`, which returns `0x0F` under Darwin and the original `XSTA` on other systems.

`--i2c-hid` adds VoodooI2C plus the matching satellite kext; `--i2c-mode polling|polling-gpio|auto` picks the interrupt strategy. `iasl` (`acpica-tools`) is optional and used for the generated SSDTs (`SSDT-CPUR-FZ`, `SSDT-I2CSTA-FZ`).

### 5. Boot-hang diagnosis: `slide`, `ProvideMaxSlide` and `HfsPlus.efi`

[`fzmac_bootdiag.py`](fzmac_bootdiag.py) separates a slow recovery read from a real hang:

- `logs --oc DIR [--macos-log system.log]` classifies each OpenCore boot and looks for a relation with the kernel `slide`, matching `EXITBS:START` against the macOS `BOOT_TIME`.
- `adjust --config config.plist` changes `slide`, `ProvideMaxSlide`, `ForceExitBootServices`, Booter quirks or a UEFI driver; it only shows the diff unless `--write` is given.
- `build --max-slide 0-254` caps the slide range (`ProvideMaxSlide`); `--force-exit-bs` is meant only for logs that show `Boot failed - Aborted` right after `EXITBS:START`.
- `--hfs apple` swaps `OpenHfsPlus.efi` for Apple's `HfsPlus.efi` from acidanthera's OcBinaryData, checked against a pinned SHA-256.

> **Measured note (Nov 13, 2026, Catalina recovery):** reading the kernel took **3 s** with Apple's `HfsPlus.efi` in a virtual machine, and **212 s** on the real hardware with `OpenHfsPlus.efi` (source: comment above `HFSPLUS_URL` in [`fzmac_hw.py`](fzmac_hw.py)). The two figures come from different environments.

### 6. Network table and identity preservation

- Open tables `NET_TABLE`, `ETH_KEXTS`, `RTWLANU` (USB Wi-Fi) and `USB_BT` map Ethernet, Wi-Fi and USB Bluetooth; extra IDs can be added without touching code in a `fzmac_ids.json` placed next to `fzmac_hw.py`.
- Internal Realtek Wi-Fi `10ec:c822`/`c82f`/`b822`/`c821`/`b821`: on Sonoma and Sequoia the build adds AirPort_RTW88 2.0.1 and its legacy stack (`IOSkywalkFamily`, `IO80211FamilyLegacy`, `AMFIPass`) from the [Realtek AirPort Family](https://github.com/xnoah222/Realtek-AirPort-Family) release, blocks the system `IOSkywalkFamily` and sets `SecureBootModel` to `Disabled`, as the driver's README asks.
- Realtek USB Bluetooth (IDs listed by the kext, e.g. `0bda:c123`): from macOS 12 on the build adds `RealtekBluetoothFirmware` 1.0.2 (pinned by SHA-256 from HarveyYasuo's repository, the original one is gone), `BlueToolFixup` and the three `bluetooth*` NVRAM variables.
- `--tether android` adds HoRNDIS so the recovery can reach the network through a USB-tethered phone.
- `--identity-from CONFIG.plist` keeps serial, MLB, UUID and ROM from the `config.plist` of an EFI already in use, so a rebuilt EFI keeps the same SMBIOS identity.

---

## Install Flow

```text
Target machine (any Linux)
 └─ sudo ./fzmacinstall.sh --collect > target.json        profile v3 (+ ACPI tables with root)
     │
Writer machine (Linux, root)
 └─ sudo ./fzmacinstall.sh  →  1) physical disk  →  profile 1 (this machine) or 2 (target JSON)
     ├─ plan      per-component status, macOS version, recovery network, video, menu, layout
     ├─ build     OpenCore EFI from Sample.plist  →  internal validation  →  ocvalidate
     ├─ recovery  Apple recovery via macrecovery.py, verified
     └─ write     GPT: EFI · CATREC · MACOS  →  typed-path confirmation  →  read back
         │
Target machine boots from the external disk
 └─ OpenCore picker  →  CATREC (Apple recovery)
     └─ Disk Utility: format the macOS partition as APFS
         └─ Reinstall macOS  →  later boots: pick the installed macOS volume
             └─ optional: mac/fzmac-first-boot.command · mac/fzmac-issue.command
```

---

## Usage

On the **target machine**, from any Linux (use `sudo` to include the ACPI tables needed for a custom I2C trackpad SSDT):

```bash
sudo ./fzmacinstall.sh --collect > target.json
```

On the **machine that writes the disk**, as root:

```bash
sudo ./fzmacinstall.sh
sudo ./fzmacinstall.sh --hostname NAME   # the same, with the machine name of macOS already given
```

Options 1, 2 and 6 (when `CATREC` is written) ask for the machine name (hostname) of the new macOS with the first-boot settings; Enter uses `rluf-macos`. With `--hostname` the name is not asked, and it is prepared even if you skip the other settings. `fzmac-first-boot.command` applies it when you run it on macOS.

Main menu: `1)` physical or external bootable disk, `2)` `.img` image file, `3)` write a ready image to a disk, `4)` test booting a disk or image in a VM, `5)` build an optional issue bundle, `6)` a disk that already holds another system (you pick the free space or the partition, even unformatted, for macOS; OpenCore can go into the EFI partition the disk already has). For option 1, pick profile `1` (this machine) or `2` (target JSON). The installer analyzes the hardware, asks for the macOS version, recovery network, video mode, menu mode and partition layout, asks you to **type the disk path** to confirm, writes, and reads back what it wrote.

**Option 6, next to an existing Linux/Windows (e.g. the internal NVMe):** on a GPT disk, the installer lists every place macOS can go: each free block of 1 GiB or more and each partition that is not in use, with size, name and content, including a partition you made earlier in cfdisk or gparted and left unformatted. You pick by number where `MACOS` goes (unformatted; macOS formats it as APFS) and where `CATREC` goes (FAT32, Apple recovery, `mac/` tools): at the start of the same destination (Enter) or in another item of the list. The EFI partition, reserved partitions and mounted partitions are listed apart and are never touched; a partition with a file system is used only after you type its path. `CATREC` defaults to twice the size of the recovery plus 1 GiB kept for SystemRescue. The recommended path, Enter at each question, creates `CATREC` + `MACOS` and puts OpenCore in the EFI partition the disk already has: the disk then installs and starts macOS on its own. `MACOS` alone is the choice for those who already have the macOS installer on another disk. OpenCore goes into its own `EFI/OC` folder, with a firmware boot option for `\EFI\OC\OpenCore.efi` at the end of the boot order, so the system already installed keeps booting first. Of what is already in the EFI partition, nothing is changed (`EFI/BOOT` and the installed system's folder stay as they are); before anything is written, the whole EFI partition is copied to the work folder and the copy is checked; an entry that hides the internal disk from macOS (`class-code` `FFFFFFFF`) is offered for removal in the copy. The GPT is written by `sgdisk` when it works on the system (tested first on a scratch disk) and otherwise by `sfdisk`; the copy of the GPT is checked by restoring it on a scratch disk, and the installer stops if it does not match. It asks you to type the disk path, checks afterwards that every other partition is unchanged and that the kernel sees the new ones, and shows how to go back (`sgdisk --load-backup=FILE DISK` or `sfdisk --no-reread DISK < FILE`). Without OpenCore on the disk, it keeps booting from the disk or USB stick you already use; its `config.plist` must not hide the target disk.

**An exact macOS version (e.g. Sequoia 15.8.3):** Apple's recovery installs the newest release it serves. From a macOS that already runs, `bash mac/fzmac-sequoia.command 15.8.3` checks that Apple offers that version, downloads the full installer (`softwareupdate --fetch-full-installer`), erases only the partition you type (APFS, named `Apple`) and opens the installer; you pick the disk and accept Apple's license in the installer window.

After booting from the disk: in the OpenCore picker choose the recovery (`CATREC`), format the macOS partition as APFS in Disk Utility and run Reinstall macOS. On later boots, choose the installed macOS volume. In staged mode, hold `SPACE` to see every entry.

Other entry points:

```bash
sudo ./fzmacinstall.sh --menu DEVICE [staged|manual]   # show or switch the OpenCore menu of a prepared disk
sudo ./fzmacinstall.sh --check-target DEVICE           # only report whether DEVICE may be a target; writes nothing
sudo ./fzmacinstall.sh --issue [DEVICE]                # optional diagnostic bundle + issue link (read-only)
python3 fzmac_hw.py plan --profile target.json         # per-component report, no disk access
python3 fzmac_bootdiag.py logs --oc /path/to/EFI-root  # classify OpenCore boot logs
```

> [!WARNING]
> **This tool erases an entire disk.** Option 1 repartitions the chosen device (GPT: `EFI`, `CATREC`, `MACOS`). Disks that are mounted, are partitions, or are in use by LVM, RAID, LUKS, ZFS or bcache are refused, as are loop/LVM devices unless `FZ_ALLOW_VIRTUAL=1`, and writing only proceeds after you **type the device path**. Even so, check the device twice, keep backups of anything on the target disk and on the machine's internal drives, and keep a known-good boot option at hand. `--hide-nvme` hides the internal NVMe from macOS during installation to protect an existing Linux/Windows install.

---

## Development Framework

- **One branch per release version**: `release/vN.NN`, created from the tag and kept as history, versioning and backup. `main` changes only through pull requests.
- **Tests that run the real installer**: `tests/option6.sh` drives option 6 on a disk image with a test firmware (14 cases, 83 checks) and touches no real disk; the planner is checked against six hardware profiles.
- **CI on every pull request**: shell (`bash -n`, `shellcheck`), Python 3.9, 3.12 and 3.13, option 6 on FAT32 with the table written by `sgdisk` and by `sfdisk`, the release package, and the first-boot program on a real macOS 15 when it changes.
- **Releases by tag**: pushing `vN.NN` tests, packages and publishes, with the notes taken from [`CHANGELOG.md`](CHANGELOG.md).
- **Documentation as part of the change**: a `README.md` in every folder, the license notice in every file, and [`AGENTS.md`](AGENTS.md) with the rules for people and AI agents working on the code.

---

## Repository Map

| Path | Contents |
|---|---|
| [`fzmacinstall.sh`](fzmacinstall.sh) | Interactive installer (root): disk safety checks, partitioning, writing with read-back, menu toggle, issue flow, VM boot test |
| [`fzmac_hw.py`](fzmac_hw.py) | `collect` (v3), `plan`, `build`, `validate`, `menu`, `ai-review`; `--identity-from` |
| [`fzmac_bootdiag.py`](fzmac_bootdiag.py) | `logs` and `adjust` (`slide`, `ProvideMaxSlide`, `ForceExitBootServices`) |
| [`fzmac_video_exp.py`](fzmac_video_exp.py) | `make`, `arm`, `remove` for the isolated `EFI/OCX` GPU experiment |
| [`fzmac_issue.py`](fzmac_issue.py) | `pack`, `stages`, `warning`: diagnostic bundle and optional prefilled GitHub issue (serials kept by default, `--mask` to replace them) |
| [`mac/`](mac/) | `README.txt` (what each program does; copied to the `fzmac` folder of `CATREC`), `fzmac-issue.command`, `fzmac-first-boot.command`, `fzmac-ssh.command` and `fzmac-sequoia.command` (exact Sequoia version onto a partition), run inside the installed macOS (bash 3.2, no Python or internet needed) |
| [`tests/first-boot.sh`](tests/first-boot.sh) | Test of the first-boot program on a disposable macOS (GitHub Actions `macos-15`): SSH on and off, key login, time zone, name |
| [`tests/option6.sh`](tests/option6.sh) | Test of option 6 on a disk image: free space or existing partitions, `sgdisk` or `sfdisk`, OpenCore in the existing EFI partition, firmware boot option (run as root; also runs in CI) |
| [`tests/profiles/`](tests/profiles/) | Test profiles: `pop-real`, `walker02-real`, `pv01-real` and synthetic `papaimach-b360`, `ryzen-rx580`, `z390-rx580` |
| [`tests/evidence/pop-real/`](tests/evidence/pop-real/) | Real-hardware evidence: 12 OpenCore logs, ACPI tables, profile, plan and `config.plist` used |
| [`tests/evidence/`](tests/evidence/) | Screenshots of the picker, recovery, Disk Utility and install stages |
| [`CHANGELOG.md`](CHANGELOG.md) | Changelog (Keep a Changelog format) |
| [`AGENTS.md`](AGENTS.md) | Rules and test commands for AI agents working on the repository |
| [`AUTHORS.md`](AUTHORS.md) | Authorship and copyright, and what a redistribution must keep |
| [`CREDITS.md`](CREDITS.md) | Third-party components, origins and licenses |
| [`CITATION.cff`](CITATION.cff) · [`.zenodo.json`](.zenodo.json) | How to cite the project: author, ORCID, license and origins; data of the Zenodo record. DOI for all versions: [10.5281/zenodo.25739039](https://doi.org/10.5281/zenodo.25739039) |

---

## Requirements

- **Writer machine:** Linux with `bash`, `python3` (3.7+, standard library only), `sgdisk`, `mkfs.vfat`, `losetup`, `wipefs`, `blockdev`, `udevadm`, `lsblk`, `findmnt`, `sha256sum` and `curl`; root access; network access to download the Apple recovery, OpenCore and kexts (cached under the work directory).
- **Optional:** `iasl` (`acpica-tools`) for custom SSDTs (`SSDT-CPUR-FZ`, `SSDT-I2CSTA-FZ`); `qemu-system-x86_64` for the VM boot test; the `anthropic` Python SDK and a credential for the optional `ai-review`.
- **Target disk:** the installer warns below 40 GiB for the macOS partition, the smallest size the project tested.

---

## Credits & Licenses

- **OpenCore**, `ocvalidate`, `macserial`, `macrecovery.py`, `HfsPlus.efi` (OcBinaryData) and the kexts **Lilu**, **VirtualSMC**, **WhateverGreen**, **AppleALC**, **IntelMausi**, **NVMeFix**, **VoodooPS2**, **AppleMCEReporterDisabler**: [acidanthera](https://github.com/acidanthera).
- **Dortania** guides: [OpenCore Install Guide](https://dortania.github.io/OpenCore-Install-Guide/) and [Getting Started With ACPI](https://github.com/dortania/Getting-Started-With-ACPI) (prebuilt SSDTs).
- **AMD Vanilla** kernel patches: [AMD-OSX/AMD_Vanilla](https://github.com/AMD-OSX/AMD_Vanilla). Tahoe form of two of them: `probeBusGated` bytes by ExtremeXT with Penguin766 ([#212](https://github.com/AMD-OSX/AMD_Vanilla/pull/212), patch by CaseySJ) and `thread_invoke`/`thread_dispatch` bytes by laobamac ([#215](https://github.com/AMD-OSX/AMD_Vanilla/pull/215), patch by Visual).
- **VoodooI2C** and satellites: [VoodooI2C/VoodooI2C](https://github.com/VoodooI2C/VoodooI2C) · **ECEnabler**: [1Revenger1/ECEnabler](https://github.com/1Revenger1/ECEnabler) · **HoRNDIS**: [TomHeaven/HoRNDIS](https://github.com/TomHeaven/HoRNDIS).
- **RealtekRTL8111**, **LucyRTL8125Ethernet**, **AtherosE2200Ethernet**: [Mieze](https://github.com/Mieze).
- **AirPort_RTW88** and the Sonoma+ legacy Wi-Fi stack package: [xnoah222/Realtek-AirPort-Family](https://github.com/xnoah222/Realtek-AirPort-Family) · **AMFIPass**: dhinakg · **BlueToolFixup**: [acidanthera/BrcmPatchRAM](https://github.com/acidanthera/BrcmPatchRAM) · **RealtekBluetoothFirmware** (thegwchr), copy from [HarveyYasuo/hp-14-em0021la-sequoia](https://github.com/HarveyYasuo/hp-14-em0021la-sequoia).
- **KVM-Opencore** (VM test profile): [thenickdude/KVM-Opencore](https://github.com/thenickdude/KVM-Opencore).
- Each component keeps its own license; they are downloaded from their upstream releases at build time.

**License of this project:** [GPL-2.0](LICENSE), as declared in the source file headers. Authorship and what a redistribution must keep: [`AUTHORS.md`](AUTHORS.md). Third parties: [`CREDITS.md`](CREDITS.md).

---

## Related Repositories

- [**RLuf/hackintosh-radeon-610m**](https://github.com/RLuf/hackintosh-radeon-610m): Metal 3D and GPU-composited display for the Radeon 610M under macOS Sequoia, on the same Lenovo IdeaPad 1 `82X5` this installer first set up. Driver v0044 runs with Metal on the Sequoia 15.8.5 installed by this tool (Dec 23, 2026). That driver lives in its own repository; `fzmacinstall` itself still builds the 610M with basic framebuffer video.
- [**RLuf/fzmacscript**](https://github.com/RLuf/fzmacscript): legacy Mac OS X 10.6 on Proxmox VE virtual machines.

---

fzmacinstall by **Roger Luft** ([@RLuf](https://github.com/RLuf)) · [GPL-2.0](LICENSE) · authorship in [AUTHORS.md](AUTHORS.md) · credits in [CREDITS.md](CREDITS.md) · source: <https://github.com/RLuf/fzmacinstall>

---

RECOMMENDATION: To make research, lookups and fast switching between models, programs and agents easier — try building incredible automations with proactive, reactive agents — I use and recommend, as an extension developer and contributor, RAYCAST for Windows/Mac: https://raycast.com/?via=rlufree
