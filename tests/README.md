<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# tests/ — tests, profiles and evidence

| Item | What it is |
|---|---|
| `opcao6.sh` | Runs the real installer, option 6, on a 3 GiB disk image with a test firmware (a stand-in `efibootmgr`): new partitions only, OpenCore in the existing EFI partition, boot option at the end of the order. Touches no real disk. |
| `perfis/` | Hardware profiles the planner is checked against: three collected on real machines (`pop-real`, `walker02-real`, `pv01-real`) and three synthetic ones. |
| `evidencias/` | Screenshots of the picker, the recovery and the install stages; `evidencias/pop-real/` holds the files from the real IdeaPad 1 `82X5` (it has its own README). |
| `agente/` | Knowledge base of the specialist agent (`kb/`) and its reference material for the `82X5`. |
| `vmctl.py` | Remote control of the test VM: screen capture, keyboard and mouse. |
| `watch_picker.py` | Waits for the test VM to show the OpenCore text menu and reports what is on screen. |

## How to run

```bash
for p in tests/perfis/*.json; do python3 fzmac_hw.py plan --profile "$p"; done
sudo tests/opcao6.sh                    # needs sgdisk, mkfs.vfat, losetup and mount
sudo FZ_TEST_NO_FAT=1 tests/opcao6.sh   # container without a FAT driver: ext4 stands in for FAT inside the test
```
