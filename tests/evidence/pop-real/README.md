<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# tests/evidence/pop-real/ — evidence from the real machine

Files collected on the Lenovo IdeaPad 1 `82X5` (IdeaPad 1 15AMN7, Radeon 610M) between 10 and 12 Nov 2026. The tests and the numbers in the README are measured against them.

| Item | What it is |
|---|---|
| `profile-used.json` | Hardware profile collected on the machine (`fzmacinstall.sh --collect`), the one the EFI was built from. |
| `plan-used.json` | The plan the generator produced for that profile. |
| `opencore-*.txt` | The 12 OpenCore boot logs of those days, read by `fzmac_bootdiag.py logs`. |
| `acpi-linux/` | ACPI tables dumped on Linux, input for the custom SSDTs. |
| `SysReport/` | OpenCore SysReport dump (`ACPI`, `CPU`, `Drivers`, `GOP`, `PCI`). |

## How to use

```bash
python3 fzmac_bootdiag.py logs --oc tests/evidence/pop-real
python3 fzmac_hw.py build \
  --profile tests/evidence/pop-real/profile-used.json \
  --acpi-dir tests/evidence/pop-real/acpi-linux \
  --os catalina --i2c-hid --hfs apple --max-slide 154 --xosi \
  --out /tmp/efi-test --cache /tmp/fzmac-cache
```
