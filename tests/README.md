<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# tests/ — tests, profiles and evidence

| Item | What it is |
|---|---|
| `option6.sh` | Runs the real installer, option 6, on a 3 GiB disk image with a test firmware (a stand-in `efibootmgr`), in 14 cases and 83 checks: free space, a partition made earlier and left unformatted, one partition split into `CATREC` + `MACOS`, a partition with a file system (used only after its path is typed), the table written by `sgdisk` or by `sfdisk`, a broken `sgdisk` detected and replaced, a GPT backup that does not appear stopping the run, OpenCore in the existing EFI partition and the boot option at the end of the order. The system partition stays mounted, as on a real machine. Touches no real disk. |
| `amd-tahoe.py` | Checks the two AMD Vanilla kernel patches that changed in macOS 26 Tahoe (`amd_tahoe_patches`): which form each kernel takes, the bytes read in Sequoia 15.8.5 and Tahoe 26.7.5, a list that already brings the Tahoe forms and a second pass. 52 checks; with a `patches.plist` as argument, the same checks run on that list too. |
| `first-boot.sh` | Runs `mac/fzmac-first-boot.command` on a real macOS with the standard input closed: SSH stays off without the choice, turns on with it, key login, time zone, name, switching off, the mode with questions, the standalone `fzmac-ssh.command` as a downloaded `.zip`, and the Full Disk Access screen opening when macOS refuses `systemsetup`. It changes the machine, so it demands `FZ_TEST_DISPOSABLE=1`; `.github/workflows/first-boot.yml` runs it on `macos-15`. |
| `profiles/` | Hardware profiles the planner is checked against: three collected on real machines (`pop-real`, `walker02-real`, `pv01-real`) and three synthetic ones. |
| `evidence/` | Screenshots of the picker, the recovery and the install stages; `evidence/pop-real/` holds the files from the real IdeaPad 1 `82X5` (it has its own README). |
| `agente/` | Knowledge base of the specialist agent (`kb/`) and its reference material for the `82X5`. |
| `vmctl.py` | Remote control of the test VM: screen capture, keyboard and mouse. |
| `watch_picker.py` | Waits for the test VM to show the OpenCore text menu and reports what is on screen. |

## How to run

```bash
for p in tests/profiles/*.json; do python3 fzmac_hw.py plan --profile "$p"; done
python3 tests/amd-tahoe.py               # the two AMD kernel patches of Tahoe
sudo tests/option6.sh                    # needs sgdisk, sfdisk, mkfs.vfat, mkfs.ext4, losetup and mount
sudo FZ_GPT_TOOL=sfdisk tests/option6.sh # the same cases with the table written by sfdisk
sudo FZ_TEST_NO_FAT=1 tests/option6.sh   # container without a FAT driver: ext4 stands in for FAT inside the test
```
