<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Credits, Origins & Licenses

fzmacinstall is written by Roger Luft and licensed under GPL-2.0 ([`LICENSE`](LICENSE)); authorship and what a redistribution must keep are in [`AUTHORS.md`](AUTHORS.md). The project builds on the third-party work below.

- **OpenCore**, `ocvalidate`, `macserial`, `macrecovery.py`, `HfsPlus.efi` (OcBinaryData) and the kexts **Lilu**, **VirtualSMC**, **WhateverGreen**, **AppleALC**, **IntelMausi**, **NVMeFix**, **VoodooPS2**, **AppleMCEReporterDisabler**: [acidanthera](https://github.com/acidanthera).
- **Dortania** guides: [OpenCore Install Guide](https://dortania.github.io/OpenCore-Install-Guide/) and [Getting Started With ACPI](https://github.com/dortania/Getting-Started-With-ACPI) (prebuilt SSDTs).
- **AMD Vanilla** kernel patches: [AMD-OSX/AMD_Vanilla](https://github.com/AMD-OSX/AMD_Vanilla). Tahoe form of two of them: `probeBusGated` bytes by ExtremeXT with Penguin766 ([#212](https://github.com/AMD-OSX/AMD_Vanilla/pull/212), patch by CaseySJ) and `thread_invoke`/`thread_dispatch` bytes by laobamac ([#215](https://github.com/AMD-OSX/AMD_Vanilla/pull/215), patch by Visual).
- **VoodooI2C** and satellites: [VoodooI2C/VoodooI2C](https://github.com/VoodooI2C/VoodooI2C) · **ECEnabler**: [1Revenger1/ECEnabler](https://github.com/1Revenger1/ECEnabler) · **HoRNDIS**: [TomHeaven/HoRNDIS](https://github.com/TomHeaven/HoRNDIS).
- **RealtekRTL8111**, **LucyRTL8125Ethernet**, **AtherosE2200Ethernet**: [Mieze](https://github.com/Mieze).
- **AirPort_RTW88** and the Sonoma+ legacy Wi-Fi stack package: [xnoah222/Realtek-AirPort-Family](https://github.com/xnoah222/Realtek-AirPort-Family) · **AMFIPass**: dhinakg · **BlueToolFixup**: [acidanthera/BrcmPatchRAM](https://github.com/acidanthera/BrcmPatchRAM) · **RealtekBluetoothFirmware** (thegwchr), copy from [HarveyYasuo/hp-14-em0021la-sequoia](https://github.com/HarveyYasuo/hp-14-em0021la-sequoia).
- **KVM-Opencore** (VM test profile): [thenickdude/KVM-Opencore](https://github.com/thenickdude/KVM-Opencore).
- Each component keeps its own license; they are downloaded from their upstream releases at build time.
