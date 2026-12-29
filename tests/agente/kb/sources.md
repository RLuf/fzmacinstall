<!-- SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall -->
# Fontes consultadas em 2026-11-10

## Lidas diretamente (arquivo bruto)

- Dortania OpenCore Install Guide: `AMD/zen.md`, `ktext.md`, `config.plist/security.md`, `config-laptop.plist/coffee-lake.md`, `installer-guide/linux-install.md`, `troubleshooting/extended/kernel-issues.md`, `macos-limits.md`
- Dortania Getting-Started-With-ACPI: `ssdt-platform.md`, `SSDT-EC-USBX-LAPTOP.dsl`, `SSDT-CPUR.dsl`
- AMD-OSX/AMD_Vanilla: `README.md`, `patches.plist` (25 patches; MaxKernel até 25.99.99)
- acidanthera/OpenCorePkg 1.0.8: `Docs/Sample.plist`, `Utilities/macrecovery/{macrecovery.py,recovery_urls.txt}`, `Utilities/AppleKeyboardLayouts/AppleKeyboardLayouts.txt`
- acidanthera/AppleALC 1.9.8: `Info.plist` (HDAConfigDefault) e wiki Supported-codecs
- acidanthera/VoodooPS2 2.3.7, VoodooI2C 2.9.1 (Info.plist e estrutura do zip), VoodooGPIO (Info.plist)
- acidanthera/WhateverGreen `README.md` (`-radvesa`)
- corpnewt: SSDTTime `README.md`, gibMacOS `Readme.md` e argumentos, UnPlugged `README.md`
- USBToolBox tool/kext `README.md`; averycblack (ex-1Revenger1)/ECEnabler `README.md`
- jwise/HoRNDIS e TomHeaven/HoRNDIS (README, Info.plist do rel9.3)
- xnoah222/Airport_RTW88 e thegwchr/Feixiao (README, OPENCORE_GUIDE.txt)

## Páginas web

- https://github.com/ChefKissInc/NootedRed (README, CHANGELOG) e issue #92
- https://chefkiss.dev/guides/hackintosh/compatibility/
- https://github.com/OscarrWu/NootedRed, https://github.com/weachy/NootedRed/releases
- https://forum.amd-osx.com/threads/help-ryzen-5-7520u.6112/
- https://forum.amd-osx.com/threads/hello-hellooo.6385/ (VoodooI2C 2.9 em AMD)
- https://dortania.github.io/GPU-Buyers-Guide/
- https://forums.macrumors.com/threads/macos-13-ventura-on-unsupported-macs-thread.2346881/ (págs. 15 e 150)
- https://www.hackintosh-forum.de/forum/thread/47964-ethernet-adapter-bei-recovery-stick-methode/?pageNo=2
- https://www.hackintosh-forum.de/forum/thread/60935-neue-realtek-wlan-kexts-für-macos/
- https://www.insanelymac.com/forum/topic/340786-solved-realtek-rtl8153-usb/
- https://github.com/kudanilll/ryzentosh
- https://www.tonymacx86.com/threads/disable-nvme-m-2-device.260480/
- https://www.tonymacx86.com/threads/nootedred-amd-radeon-graphics-macos-sonoma.326488/

## Limites desta pesquisa

- Nenhum relato público de Mendocino (7520U/7320U) bootando macOS bare-metal foi encontrado; ausência de evidência, não prova de impossibilidade.
- NootedRed/NootRX: a licença veda uso com IA; só li páginas de status, não analisei código-fonte.
- Vários repositórios "AirportRTW" com README idêntico em contas diferentes: tratados como não confiáveis.
- Nada foi testado em hardware. Builds validados com ocvalidate 1.0.8 e iasl 20240927.
