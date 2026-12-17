#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""fzmac_hw.py: detecta o hardware e gera a pasta EFI nativa do OpenCore.

Subcomandos:
  collect [--acpi-dir DIR]        imprime o perfil JSON da máquina atual (com root e --acpi-dir, copia as tabelas ACPI)
  plan  --profile P [--json F]    analisa o perfil e mostra a situação por componente (informa, nunca bloqueia)
  build --profile P --os KEY --out DIR --cache DIR [--no-external-tools]
  Opções de plan/build: --allow-fb-only  --platform CHAVE  --tether android  --i2c-hid  --i2c-mode polling|polling-gpio|auto
                        --acpi-dir PASTA  --hide-nvme  --lang pt-BR:128  --xosi
  Opções só de build:   --booter A|B|C  --amd-pat algrey|shaneee  --max-slide 0-254  --hfs open|apple
                        --release-usb auto|on|off  --force-exit-bs  --video auto|driver|tentativa|basico
                        --oc-debug  --iasl CAMINHO  --smbios MODELO  --boot-arg ARG (repetível)
  validate --efi DIR --sample PLIST   confere a EFI gerada contra o Sample.plist
  menu --efi DIR [--mode etapas|manual] [--bus usb] [--timeout N] [--label]   mostra ou ajusta o menu do OpenCore
  ai-review --profile P           revisão opcional pelo Claude (precisa de SDK e credencial)
Opção geral, antes do subcomando:  --identity-from CONFIG.plist   (build) mantém serial, MLB, UUID e ROM de uma EFI já em uso

As regras seguem o OpenCore Install Guide da Dortania. Compatível com Python 3.7+.
Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only
"""
import argparse
import base64
import glob
import hashlib
import json
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
import zlib

UA = {"User-Agent": "fzmacinstall"}
LAPTOP_CHASSIS = {8, 9, 10, 11, 14, 30, 31, 32}

# (chave, versão, nome, board-id, MLB): tabela do recovery_urls.txt do OpenCorePkg 1.0.8
OS_TABLE = [
    ("highsierra", 10.13, "macOS 10.13 High Sierra", "Mac-7BA5B2D9E42DDD94", "00000000000J80300"),
    ("mojave", 10.14, "macOS 10.14 Mojave", "Mac-7BA5B2DFE22DDD8C", "00000000000KXPG00"),
    ("catalina", 10.15, "macOS 10.15 Catalina", "Mac-00BE6ED71E35EB86", "00000000000000000"),
    ("bigsur", 11.0, "macOS 11 Big Sur", "Mac-2BD1B31983FE1663", "00000000000000000"),
    ("monterey", 12.0, "macOS 12 Monterey", "Mac-E43C1C25D4880AD6", "00000000000000000"),
    ("ventura", 13.0, "macOS 13 Ventura", "Mac-B4831CEBD52A0C4C", "00000000000000000"),
    ("sonoma", 14.0, "macOS 14 Sonoma", "Mac-827FAC58A8FDFA22", "00000000000000000"),
    ("sequoia", 15.0, "macOS 15 Sequoia", "Mac-7BA5B2D9E42DDD94", "00000000000000000"),
]

COFFEE_FB = {"AAPL,ig-platform-id": bytes.fromhex("07009B3E"),
             "framebuffer-patch-enable": bytes.fromhex("01000000"),
             "framebuffer-stolenmem": bytes.fromhex("00003001")}

# Plataformas Intel: SMBIOS desktop com iGPU, com dGPU, laptop; framebuffer; SSDTs; macOS mín/máx
INTEL = {
    "ivy": dict(name="3ª geração (Ivy Bridge)", smbios="iMac13,1", smbios_dgpu="iMac13,2", laptop="MacBookPro10,1",
                fb={"AAPL,ig-platform-id": bytes.fromhex("0A006601")}, headless="07006201",
                lfb={"AAPL,ig-platform-id": bytes.fromhex("03006601")},
                ssdt=["SSDT-EC-DESKTOP"], lssdt=["SSDT-EC-LAPTOP", "SSDT-PNLF"], cfg="AppleCpuPmCfgLock", min=10.13, max=10.15),
    "haswell": dict(name="4ª geração (Haswell)", smbios="iMac14,4", smbios_dgpu="iMac15,1", laptop="MacBookPro11,1",
                    fb={"AAPL,ig-platform-id": bytes.fromhex("0300220D")}, headless="04001204",
                    lfb={"AAPL,ig-platform-id": bytes.fromhex("0600260A"), "device-id": bytes.fromhex("12040000")},
                    ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-LAPTOP", "SSDT-PNLF"],
                    cfg="AppleXcpmCfgLock", min=10.13, max=11.0),
    "broadwell": dict(name="5ª geração (Broadwell)", smbios="iMac16,2", smbios_dgpu="iMac17,1", laptop="MacBookPro12,1",
                      fb={"AAPL,ig-platform-id": bytes.fromhex("07002216")}, headless=None,
                      lfb={"AAPL,ig-platform-id": bytes.fromhex("06002616")},
                      ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-LAPTOP", "SSDT-PNLF"],
                      cfg="AppleXcpmCfgLock", min=10.13, max=12.0),
    "skylake": dict(name="6ª geração (Skylake)", smbios="iMac17,1", smbios_dgpu="iMac17,1", laptop="MacBookPro13,1",
                    fb={"AAPL,ig-platform-id": bytes.fromhex("00001219")}, headless="01001219",
                    lfb={"AAPL,ig-platform-id": bytes.fromhex("00001619")},
                    ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF"],
                    cfg="AppleXcpmCfgLock", min=10.13, max=12.0),
    "kaby": dict(name="7ª geração (Kaby Lake)", smbios="iMac18,1", smbios_dgpu="iMac18,3", laptop="MacBookPro14,1",
                 fb={"AAPL,ig-platform-id": bytes.fromhex("00001259")}, headless="03001259",
                 lfb={"AAPL,ig-platform-id": bytes.fromhex("00001B59")},
                 ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF"],
                 cfg="AppleXcpmCfgLock", min=10.13, max=13.0),
    "coffee": dict(name="8ª/9ª geração (Coffee Lake)", smbios="iMac19,1", smbios_dgpu="iMac19,1", laptop="MacBookPro15,2",
                   fb=COFFEE_FB, headless="0300913E",
                   lfb={"AAPL,ig-platform-id": bytes.fromhex("0900A53E")},
                   ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF"],
                   cfg="AppleXcpmCfgLock", min=10.14, max=15.0),
    "comet": dict(name="10ª geração (Comet Lake)", smbios="iMac20,1", smbios_dgpu="iMac20,1", laptop="MacBookPro16,1",
                  fb=COFFEE_FB, headless="0300C89B",
                  lfb={"AAPL,ig-platform-id": bytes.fromhex("0900A53E")},
                  ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP", "SSDT-AWAC"],
                  lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF", "SSDT-AWAC"],
                  cfg="AppleXcpmCfgLock", min=10.15, max=15.0),
}

# Gerações Intel que o guia da Dortania cobre (ou que a documentação do OpenCore cita) e que este gerador ainda não tem.
# Modelo (família 6) -> (nome, onde está o que falta). Modelos: arch/x86/include/asm/intel-family.h do Linux 6.6.
GUIA = "dortania.github.io/OpenCore-Install-Guide/"
INTEL_OTHER = {
    15: ("Core 2 (Conroe/Merom)", GUIA + "config.plist/penryn"), 22: ("Core 2 (Merom-L)", GUIA + "config.plist/penryn"),
    23: ("Core 2 (Penryn)", GUIA + "config.plist/penryn"),
    30: ("1ª geração (Lynnfield/Clarksfield)", GUIA + "config.plist/clarkdale"),
    37: ("1ª geração (Clarkdale/Arrandale)", GUIA + "config.plist/clarkdale e config-laptop.plist/arrandale"),
    26: ("Nehalem (HEDT/servidor)", GUIA + "config-HEDT/nehalem"), 44: ("Westmere (HEDT/servidor)", GUIA + "config-HEDT/nehalem"),
    46: ("Nehalem-EX", GUIA + "config-HEDT/nehalem"), 47: ("Westmere-EX", GUIA + "config-HEDT/nehalem"),
    42: ("2ª geração (Sandy Bridge)", GUIA + "config.plist/sandy-bridge e config-laptop.plist/sandy-bridge"),
    45: ("Sandy Bridge-E", GUIA + "config-HEDT/ivy-bridge-e"), 62: ("Ivy Bridge-E", GUIA + "config-HEDT/ivy-bridge-e"),
    63: ("Haswell-E", GUIA + "config-HEDT/haswell-e"), 79: ("Broadwell-E", GUIA + "config-HEDT/broadwell-e"),
    85: ("Skylake-X/W ou Cascade Lake-X", GUIA + "config-HEDT/skylake-x"),
    125: ("10ª geração (Ice Lake)", GUIA + "config-laptop.plist/icelake"), 126: ("10ª geração (Ice Lake)", GUIA + "config-laptop.plist/icelake"),
    167: ("11ª geração (Rocket Lake)", "sem página no guia; a documentação do OpenCore (Kernel/Emulate/Cpuid1Data) dá o CPUID de "
          "Comet Lake para ela: 55060A00"),
    151: ("12ª geração (Alder Lake)", "sem página no guia; a documentação do OpenCore (Kernel/Emulate/Cpuid1Data) dá o CPUID de "
          "Comet Lake para ela: 55060A00"),
    154: ("12ª geração (Alder Lake móvel)", "sem página no guia; a documentação do OpenCore cita o CPUID de Comet Lake para Alder Lake"),
    140: ("11ª geração (Tiger Lake)", "sem página no guia e sem registro aqui"), 141: ("11ª geração (Tiger Lake)", "sem página no guia e sem registro aqui"),
    183: ("13ª/14ª geração (Raptor Lake)", "sem página no guia e sem registro aqui"), 186: ("13ª geração (Raptor Lake móvel)", "sem página no guia e sem registro aqui"),
    191: ("13ª/14ª geração (Raptor Lake)", "sem página no guia e sem registro aqui"),
}

# Chipsets 300 (menos Z370) pedem AWAC e PMC
PCH300 = {"a303": "H310", "a304": "H370", "a305": "Z390", "a306": "Q370", "a308": "B360", "a2cc": "B365"}

AMD_DGPU = {  # device: (nome, macOS mínimo, navi)
    "67df": ("Polaris RX 470/480/570/580", 10.13, False), "67ef": ("Polaris RX 460/560", 10.13, False),
    "67ff": ("Polaris RX 550/560", 10.13, False),
    "687f": ("Vega 56/64", 10.13, False), "66af": ("Radeon VII", 10.14, False),
    "731f": ("Navi RX 5600/5700", 10.15, True), "7340": ("Navi RX 5500", 10.15, True),
    "73bf": ("Navi RX 6800/6900", 11.0, True), "73ff": ("Navi RX 6600", 12.0, True),
}
AMD_VEGA_APU = {"15d8", "15dd", "1636", "1638", "164c", "15e7"}
AMD_RDNA_APU = {"1506", "1681", "15bf", "164e", "1900", "1901", "150e"}  # Mendocino, Rembrandt, Phoenix, Raphael e afins

# Ethernet com kext: IDs lidos do IOPCIMatch do Info.plist de cada kext (releases conferidas em 13/11/2026: IntelMausi 1.0.8,
# RealtekRTL8111 3.0.0, LucyRTL8125Ethernet 1.2.4, AtherosE2200Ethernet 2.4.0). O build confere de novo contra o kext baixado.
ETH_KEXTS = {
    "IntelMausi": ("8086:0d4c 8086:0d4d 8086:0d4e 8086:0d4f 8086:0d53 8086:0d55 8086:10ea 8086:10eb 8086:10ef "
                   "8086:10f0 8086:1502 8086:1503 8086:153a 8086:153b 8086:1559 8086:155a 8086:156f 8086:1570 "
                   "8086:15a0 8086:15a1 8086:15a2 8086:15a3 8086:15b7 8086:15b8 8086:15b9 8086:15bb 8086:15bc "
                   "8086:15bd 8086:15be 8086:15d6 8086:15d7 8086:15d8 8086:15df 8086:15e0 8086:15e1 8086:15e2 "
                   "8086:15e3 8086:15f4 8086:15f5 8086:15f9 8086:15fa 8086:15fb 8086:15fc 8086:1a1c 8086:1a1d "
                   "8086:1a1e 8086:1a1f 8086:550a 8086:550b 8086:550c 8086:550d").split(),
    "RealtekRTL8111": "10ec:2502 10ec:2600 10ec:8168 1186:8168".split(),
    "LucyRTL8125Ethernet": "10ec:3000 10ec:5000 10ec:8125 10ec:8126 1186:8125".split(),
    "AtherosE2200Ethernet": "1969:1090 1969:1091 1969:10a0 1969:10a1 1969:e091 1969:e0a1 1969:e0b1".split(),
}

# Tabela aberta: o que se sabe por ID de rede. Linha = (classe PCI, IDs "vvvv:dddd" ou "vvvv:*", situação, texto, fonte).
# ID que não está aqui sai como "ainda sem registro": nada bloqueia, e a rede do perfil mínimo é um adaptador USB.
# Para acrescentar um ID sem mexer no código: arquivo fzmac_ids.json ao lado deste, no mesmo formato (lista de listas).
FONTES = {"ktext": "https://dortania.github.io/OpenCore-Install-Guide/ktext.html",
          "wifi": "https://dortania.github.io/Wireless-Buyers-Guide/unsupported.html",
          "wifi-kext": "https://dortania.github.io/Wireless-Buyers-Guide/Kext.html",
          "feixiao": "https://github.com/thegwchr/Feixiao (Info.plist da v1.0.2) e https://github.com/xnoah222/Airport_RTW88",
          "rtw88": "https://github.com/xnoah222/Realtek-AirPort-Family (release 1.0.1, AirPort_RTW88 2.0.1)"}
NET_TABLE = [
    ("0200", "8086:1533 8086:1096 8086:100f 8086:105e 8086:104b 8086:10f6", "nativo",
     "Intel I210, 80003ES2LAN, 82545EM, 82571, 82566DC ou 82574L: driver da Apple.", "ktext"),
    ("0200", "8086:15f2", "nativo", "Intel I225-LM: driver da Apple do macOS 10.15 em diante.", "ktext"),
    ("0200", "8086:15f3", "ajuste manual", "Intel I225-V: pede as DeviceProperties do guia Comet Lake (10.15+); do macOS 13 em diante, "
     "o AppleIntelI210Ethernet antigo ou o AppleIGC. Ainda não automatizado.", "ktext"),
    ("0200", "8086:125b 8086:125c", "kext manual", "Intel I226: AppleIGC. Ainda não automatizado.", "ktext"),
    ("0200", "8086:1539", "kext manual", "Intel I211: SmallTreeIntel82576 até o macOS 11; AppleIGB do macOS 12 em diante. "
     "Ainda não automatizado.", "ktext"),
    ("0200", "10ec:8136", "kext manual", "Realtek RTL810x (10/100): RealtekRTL8100, macOS 10.12 em diante. Ainda não automatizado.", "ktext"),
    ("0200", "1d6a:0001 1d6a:d107 1d6a:07b1 1d6a:80b1 1d6a:87b1 1d6a:88b1 1d6a:89b1 1d6a:91b1 1d6a:92b1 1d6a:00c0 1d6a:04c0", "nativo",
     "Aquantia AQC107/AQC113: driver da Apple; firmware antigo da placa pode precisar de atualização.", "ktext"),
    ("0200", "14e4:1684 14e4:16b0 14e4:16b4 14e4:1682 14e4:1686", "nativo",
     "Broadcom BCM5764M/57761/57762/57765/57766: driver da Apple.", "ktext"),
    ("0200", "14e4:165a", "kext manual", "Broadcom BCM5722: BCM5722D. Ainda não automatizado.", "ktext"),
    ("0280", "8086:*", "kext manual", "Wi-Fi Intel: AirportItlwm (um arquivo por versão, do macOS 10.13 ao 14; funciona no recovery e pede "
     "SecureBootModel ligado) ou itlwm com o app HeliPort (não funciona no recovery). Ainda não automatizado.", "ktext"),
    ("0280", "14e4:43a0 14e4:43ba 14e4:43b1 14e4:43a3", "nativo", "Broadcom BCM4360/43602/4352/4350: driver da Apple até o macOS 12, "
     "segundo o guia; placa que não é Apple nem Fenvi pede AirportBrcmFixup.", "wifi"),
    ("0280", "14e4:4353 14e4:4331", "nativo até o 10.15", "Broadcom BCM43224/BCM4331: driver da Apple até o macOS 10.15.", "wifi"),
    ("0280", "14e4:432b", "nativo até o 10.14", "Broadcom BCM4322: driver da Apple até o macOS 10.14.", "wifi"),
    ("0280", "168c:002a 168c:002b 168c:002e 168c:0030 168c:0023 168c:0024 168c:001c", "nativo até o 10.13",
     "Atheros AR928x/AR9285/AR9287/AR9380/AR5416/AR5418/AR242x: driver da Apple até o macOS 10.13; depois, o kext "
     "IO80211HighSierra indicado no guia.", "wifi-kext"),
    ("0280", "168c:0034 168c:0032 168c:0036", "kext manual", "Atheros AR946x/AR9485/AR9565: ATH9KFixup. Ainda não automatizado.", "wifi-kext"),
    ("0280", "14e4:4315 14e4:4727 14e4:43ec 14e4:4365 14e4:4359", "sem driver conhecido",
     "Broadcom BCM4312/4313/4356/43142/43228: o guia lista como sem suporte. Alternativa: adaptador USB ou trocar a placa.", "wifi"),
    ("0280", "10ec:c822 10ec:c82f 10ec:b822 10ec:c821 10ec:b821", "com kext do Sonoma 14.4 em diante",
     "Realtek RTL8822CE/8822BE/8821CE: AirPort_RTW88 com a pilha Wi-Fi antiga (IOSkywalkFamily, IO80211FamilyLegacy e "
     "AMFIPass) e o bloqueio do IOSkywalkFamily do sistema, incluídos pelo gerador no Sonoma e no Sequoia. Do Ventura para "
     "trás: adaptador USB (o Ventura 13.7.7 tem configuração própria no pacote do driver, que o gerador ainda não monta).",
     "rtw88"),
    ("0280", "10ec:8812 10ec:8813", "experimental",
     "Realtek RTL8812AE/8814AE: sem driver da Apple. Porta experimental: Feixiao (rtw88.kext + rtw88ctl, macOS 11 em diante). "
     "No 10.15 ou anterior: adaptador USB.", "feixiao"),
    ("0280", "10ec:*", "sem driver conhecido", "Wi-Fi Realtek PCIe: sem driver da Apple e sem porta conhecida para este ID. "
     "Alternativa: adaptador USB.", "wifi"),
]
# Adaptadores Wi-Fi USB: IDs do Info.plist do RtWlanU.kext 1830.32.b13 (driver da Realtek; pacote oficial TP-Link
# "Archer T2U_Plus_Nano_200105_Mac10.15.zip", SHA-256 42b59b0b...4714, lido em 13/11/2026).
RTWLANU = ("0409:0408 0411:0242 0411:025d 0411:029b 0411:029d 04bb:0952 04bb:0953 04bb:0959 04bb:095a 04ca:8602 "
           "050d:1106 050d:1109 056e:4007 056e:4008 056e:400b 056e:400d 056e:400e 056e:400f 056e:4010 056e:4011 "
           "0586:3426 058c:ff20 0789:016e 07b8:0811 07b8:8179 07b8:818b 07b8:8812 0846:9051 0846:9052 0846:9054 "
           "0846:9055 08c4:0115 0b05:17d2 0b05:1817 0b05:1841 0b05:184c 0b05:1852 0b05:1853 0b05:1870 0b05:1874 "
           "0b05:18e9 0b05:18f0 0b05:18f1 0bda:0170 0bda:0179 0bda:0811 0bda:0823 0bda:2003 0bda:2005 0bda:2006 "
           "0bda:2102 0bda:318b 0bda:8179 0bda:818b 0bda:818c 0bda:8812 0bda:8813 0bda:881a 0bda:881b 0bda:881c "
           "0bda:a179 0bda:a811 0bda:a812 0bda:b711 0bda:b720 0bda:b812 0bda:b814 0bda:b81a 0bda:b82c 0bda:c811 "
           "0bda:c812 0bda:c820 0bda:c82b 0bda:c82c 0bda:f192 0df6:0074 0df6:0076 0df6:007a 0df6:007b 0e66:0022 "
           "0e66:0023 0e66:0024 0e66:0025 0e66:0026 1058:0632 13b1:003f 13b1:0043 148f:9097 1668:8105 1668:8108 "
           "1740:0100 1eda:2520 1eda:2525 2001:330e 2001:330f 2001:3310 2001:3311 2001:3312 2001:3313 2001:3314 "
           "2001:3315 2001:3316 2001:3318 2001:3319 2001:331a 2001:331b 2001:331c 2001:331d 2001:331e 2019:ab30 "
           "2019:ab32 2019:ab33 20f4:108a 20f4:804b 20f4:805b 20f4:808a 20f4:809a 2357:0101 2357:0103 2357:0106 "
           "2357:0107 2357:0108 2357:0109 2357:010c 2357:010d 2357:010e 2357:010f 2357:0111 2357:0112 2357:0113 "
           "2357:0114 2357:0115 2357:0116 2357:0117 2357:011e 2357:011f 2357:0120 2357:0121 2357:0122 2357:0126 "
           "2357:0127 2357:0128 2357:0129 2357:012a 2357:012c 2357:012d 2357:012e 2357:012f 2357:0132 2604:0012 "
           "2c2b:0002 7392:a611 7392:a811 7392:a812 7392:a813 7392:a822 7392:a833 7392:a834 7392:b611 7392:b722 "
           "7392:b811 7392:b822 7392:c822 7392:d822 7392:e822").split()
USB_WIFI_TEXT = ("coberto pelo driver da Realtek RtWlanU 1830.32.b13: pacote do fabricante até o macOS 10.15; do 11 em diante só "
                 "o pacote da comunidade (chris1111/Wireless-USB-Big-Sur-Adapter, sem código-fonte, pede SIP desligado). "
                 "Instala em /Library/Extensions depois do sistema pronto: não dá rede no recovery.")
# Bluetooth USB por fabricante. Fontes: acidanthera/BrcmPatchRAM (README), OpenIntelWireless/IntelBluetoothFirmware,
# apple.stackexchange.com/questions/94402 e kb.parallels.com/en/124812 (troca para o adaptador externo no 10.15).
USB_BT = {
    "8087": ("kext manual", "Bluetooth Intel: IntelBluetoothFirmware + IntelBTPatcher (mais IntelBluetoothInjector do 10.13 ao 11 e "
             "BlueToolFixup do 12 em diante). Ainda não automatizado."),
    "0bda": ("sem driver conhecido", "Bluetooth Realtek fora da lista do RealtekBluetoothFirmware. Alternativa: adaptador "
             "USB; no 10.15 o sistema passa a usar o adaptador externo sozinho (se não passar: "
             "sudo nvram bluetoothHostControllerSwitchBehavior=always)."),
    "0a12": ("a testar", "Bluetooth CSR: controlador HCI padrão; relatos divididos no 10.15 (alguns funcionam ao ligar, clones baratos "
             "não). Do macOS 12 em diante pede BlueToolFixup."),
    "0a5c": ("kext manual", "Bluetooth Broadcom: BrcmPatchRAM + BrcmFirmwareData (mais BrcmBluetoothInjector até o 11 e BlueToolFixup "
             "do 12 em diante), se o ID estiver no Info.plist do BrcmPatchRAM. Ainda não automatizado."),
}

# Wi-Fi Realtek RTL8822CE/8822BE/8821CE: AirPort_RTW88 (xnoah222). Do Sonoma 14.4 em diante ele roda sobre a pilha Wi-Fi
# antiga que vem no mesmo pacote (pasta "Sonoma - Tahoe"): IOSkywalkFamily, IO80211FamilyLegacy e AMFIPass, com o
# IOSkywalkFamily do sistema bloqueado (Kernel/Block, Exclude, MinKernel 23.0.0, como nas imagens do README do driver).
# A mesma combinação, com o AirPort_RTW89, roda no Sequoia 15.8.3 do HP 14-em0021la (HarveyYasuo/hp-14-em0021la-sequoia).
RTW88_REPO = "xnoah222/Realtek-AirPort-Family"
RTW88_IDS = "10ec:c822 10ec:c82f 10ec:b822 10ec:c821 10ec:b821".split()  # IOPCIMatch do AirPort_RTW88 2.0.1
RTW88_KEXTS = ["IOSkywalkFamily", "IO80211FamilyLegacy", "AMFIPass", "AirPort_RTW88"]
RTW88_MIN_OS = 14.0
# Bluetooth Realtek USB: RealtekBluetoothFirmware 1.0.2 (thegwchr; o repositório de origem saiu do GitHub). Cópia
# fixada no commit do HarveyYasuo em que ela roda no Sequoia 15.8.3, com BlueToolFixup (acidanthera) e as variáveis
# de NVRAM do docs/BLUETOOTH.md dele. IDs: IOKitPersonalities do Info.plist dessa cópia.
RTKBT_BASE = ("https://raw.githubusercontent.com/HarveyYasuo/hp-14-em0021la-sequoia/"
              "5a4cae73051277ff2276876cfad53ecb9428fe61/EFI/OC/Kexts/RealtekBluetoothFirmware.kext/Contents/")
RTKBT_FILES = {"Info.plist": "ebf63628758e2bc8312fae6ec58357c24b6d606cdb14c14f3e1a9e11e386cdbc",
               "MacOS/RealtekBluetoothFirmware": "6fd125ba1e1378813054f056e37f4f406e209728c3064f9921442b9726cf50ba",
               "_CodeSignature/CodeResources": "6686de10a28a2fe11b36cbb86dcbacc827cfc4ea116b4dabf1845e5aee629e9b"}
RTKBT_IDS = ("0489:e085 0489:e08b 0489:e112 0489:e122 0489:e123 0489:e125 0489:e12f 0489:e130 04c5:161f 04c5:165c "
             "04c5:1675 04ca:4005 04ca:4006 04ca:4007 04f2:b49f 0930:021d 0b05:17dc 0b05:185c 0b05:18ef 0b05:190e "
             "0bda:2852 0bda:385a 0bda:4852 0bda:4853 0bda:8520 0bda:8771 0bda:887b 0bda:8922 0bda:b009 0bda:b00c "
             "0bda:b850 0bda:b85b 0bda:b85d 0bda:c123 0bda:c822 0bda:c852 0cb5:c547 0cb8:c549 0cb8:c558 0cb8:c559 "
             "1358:c123 13d3:3394 13d3:3410 13d3:3414 13d3:3416 13d3:3458 13d3:3459 13d3:3461 13d3:3462 13d3:3494 "
             "13d3:3526 13d3:3529 13d3:3533 13d3:3548 13d3:3549 13d3:3553 13d3:3555 13d3:3570 13d3:3571 13d3:3572 "
             "13d3:3586 13d3:3587 13d3:3591 13d3:3592 13d3:3600 13d3:3601 13d3:3612 13d3:3616 13d3:3617 13d3:3618 "
             "13d3:3619 2001:332a 2357:0604 2550:8761 2b89:6275 2b89:8761 2c0a:8761 2ff8:3051 2ff8:b011 3625:010b "
             "6655:8771 7392:a611 7392:c611 7392:e611").split()
RTKBT_MIN_OS = 12.0  # BlueToolFixup: macOS 12 em diante (README do BrcmPatchRAM)
RTKBT_NVRAM = {"bluetoothExternalDongleFailed": bytes.fromhex("00"),
               "bluetoothInternalControllerInfo": bytes(14),
               "bluetoothHostControllerSwitchBehavior": "always"}  # String, como na EFI do HarveyYasuo

COMPONENTS = {  # kext/arquivo: (repositório, padrão do asset, nome da .kext dentro do zip)
    "Lilu": ("acidanthera/Lilu", "RELEASE", ["Lilu.kext"]),
    "VirtualSMC": ("acidanthera/VirtualSMC", "RELEASE", ["VirtualSMC.kext", "SMCProcessor.kext", "SMCSuperIO.kext", "SMCBatteryManager.kext"]),
    "WhateverGreen": ("acidanthera/WhateverGreen", "RELEASE", ["WhateverGreen.kext"]),
    "AppleALC": ("acidanthera/AppleALC", "RELEASE", ["AppleALC.kext"]),
    "IntelMausi": ("acidanthera/IntelMausi", "RELEASE", ["IntelMausi.kext"]),
    "RealtekRTL8111": ("Mieze/RTL8111_driver_for_OS_X", "RealtekRTL8111", ["RealtekRTL8111.kext"]),
    "LucyRTL8125Ethernet": ("Mieze/LucyRTL8125Ethernet", "LucyRTL8125", ["LucyRTL8125Ethernet.kext"]),
    "AtherosE2200Ethernet": ("Mieze/AtherosE2200Ethernet", "AtherosE2200", ["AtherosE2200Ethernet.kext"]),
    "NVMeFix": ("acidanthera/NVMeFix", "RELEASE", ["NVMeFix.kext"]),
    "VoodooPS2Controller": ("acidanthera/VoodooPS2", "RELEASE", ["VoodooPS2Controller.kext"]),
    "ECEnabler": ("1Revenger1/ECEnabler", "RELEASE", ["ECEnabler.kext"]),
    "VoodooI2C": ("VoodooI2C/VoodooI2C", "RELEASE", ["VoodooI2C.kext", "VoodooI2CHID.kext", "VoodooI2CELAN.kext",
                                                     "VoodooI2CFTE.kext", "VoodooI2CAtmelMXT.kext", "VoodooI2CSynaptics.kext"]),
    "HoRNDIS": ("TomHeaven/HoRNDIS", "Release", ["HoRNDIS.kext"]),
    "BrcmPatchRAM": ("acidanthera/BrcmPatchRAM", "RELEASE", ["BlueToolFixup.kext"]),
}
# Kexts fora de release do GitHub: URL fixa (a mesma do ktext.md da Dortania) e SHA-256 conferido
DIRECT = {
    "AppleMCEReporterDisabler": ("https://github.com/acidanthera/bugtracker/files/3703498/AppleMCEReporterDisabler.kext.zip",
                                 "470417c4958dd6ecb982182140a6b76cf85f847c15f1b0f6f59617d5abcc5f76"),
}
# Ordem de carga: dependências antes dos plugins
KEXT_ORDER = ["Lilu", "VirtualSMC", "WhateverGreen", "AppleALC", "SMCProcessor", "SMCSuperIO", "SMCBatteryManager",
              "ECEnabler", "AppleMCEReporterDisabler", "IntelMausi", "RealtekRTL8111", "LucyRTL8125Ethernet",
              "AtherosE2200Ethernet", "HoRNDIS", "IOSkywalkFamily", "IO80211FamilyLegacy", "AMFIPass", "AirPort_RTW88",
              "RealtekBluetoothFirmware", "BlueToolFixup", "NVMeFix", "VoodooPS2Controller", "VoodooI2C", "VoodooI2CHID",
              "VoodooI2CELAN", "VoodooI2CFTE", "VoodooI2CAtmelMXT", "VoodooI2CSynaptics"]
SSDT_URL = "https://github.com/dortania/Getting-Started-With-ACPI/raw/master/extra-files/compiled/%s.aml"
AMD_PATCHES_URL = "https://raw.githubusercontent.com/AMD-OSX/AMD_Vanilla/master/patches.plist"
OC_REPO = "acidanthera/OpenCorePkg"
DRIVERS = ["OpenRuntime.efi", "OpenHfsPlus.efi", "ResetNvramEntry.efi"]
CACHE_TTL = 86400  # releases e patches do AMD Vanilla mudam: cache de 24 h, não eterno
MARKER = ".fzmac-build"
DEFAULT_OPTS = {"fb_only": False, "tether": "none", "i2c_hid": False, "hide_nvme": False, "lang": "en-US:0",
                "booter": "A", "oc_debug": False, "iasl": "", "smbios": "", "boot_arg": [],
                "max_slide": 0, "hfs": "open", "video": "auto", "amd_pat": "algrey",
                "platform": "", "i2c_mode": "polling", "acpi_dir": "", "xosi": False,
                "release_usb": "auto", "force_exit_bs": False}
# Argumentos que deixam o macOS no vídeo básico, sem aceleração. Cada um só é lido pelo driver da sua família; os outros
# o ignoram. -radvesa e -igfxvesa: WhateverGreen (README). nv_disable=1 e -amd_no_dgpu_accel: do próprio macOS
# (Dortania, GPU Buyers Guide, misc/bootflag.md).
BASIC_VIDEO_ARGS = ["-radvesa", "-igfxvesa", "nv_disable=1", "-amd_no_dgpu_accel"]
APPLE_BOOT_GUID = "7C436110-AB2A-4BBB-A880-FE41995C9F82"
# Satélites do VoodooI2C que casam pelo nome ACPI do dispositivo (IOPropertyMatch "name" dos Info.plist da release 2.9.1).
# Todo dispositivo com _CID PNP0C50 (HID sobre I2C, o protocolo da Microsoft) usa o VoodooI2CHID.
I2C_SATELLITE = {"ELAN0000": "VoodooI2CELAN", "FTE1001": "VoodooI2CFTE", "ATML0001": "VoodooI2CAtmelMXT",
                 "SYNA2B33": "VoodooI2CSynaptics"}

# Dortania, config.plist/security.md: em 10.13-10.15 só SMBIOS com T2 (e na versão mínima) aceitam SecureBootModel=Default
T2_MIN = {"iMacPro1,1": 10.13, "MacBookPro15,1": 10.13, "MacBookPro15,2": 10.13, "Macmini8,1": 10.14,
          "MacBookAir8,1": 10.14, "MacBookPro15,3": 10.14, "MacBookPro15,4": 10.14, "MacBookAir8,2": 10.14,
          "MacBookPro16,1": 10.15, "MacPro7,1": 10.15, "MacBookAir9,1": 10.15, "MacBookPro16,2": 10.15,
          "MacBookPro16,3": 10.15, "MacBookPro16,4": 10.15, "iMac20,1": 10.15, "iMac20,2": 10.15}
# Dortania, UEFI -> APFS: sem isto o OpenCore só carrega o driver APFS do Big Sur em diante
APFS_MIN = {10.13: (748077008000000, 20180621), 10.14: (945275007000000, 20190820), 10.15: (1412101001000000, 20200306)}
# Dortania, AMD/zen.md (Booter -> Quirks). A = tabela; B = alternativa da própria página quando o firmware OEM falha
# com RebuildAppleMemoryMap; C = SetupVirtualMap desligado (firmwares AMD recentes)
BOOTER_AMD = {
    "A": {"EnableWriteUnprotector": False, "RebuildAppleMemoryMap": True, "SyncRuntimePermissions": True, "SetupVirtualMap": True},
    "B": {"EnableWriteUnprotector": True, "RebuildAppleMemoryMap": False, "SyncRuntimePermissions": False, "SetupVirtualMap": True},
    "C": {"EnableWriteUnprotector": False, "RebuildAppleMemoryMap": True, "SyncRuntimePermissions": True, "SetupVirtualMap": False},
}
# Menu por etapas. Fontes: OpenCorePkg 1.0.8, Docs/Configuration.tex (Boot Algorithm, HideAuxiliary, Timeout, ScanPolicy)
# e Library/OcBootManagementLib (BootEntryManagement.c, OcBootManagementLib.c, BuiltinPicker.c).
OC_SCAN_DEVICE_LOCK = 0x00000002
MENU_BUS = {"usb": 0x00200000, "sata": 0x00010000, "nvme": 0x00080000}
MENU_TIMEOUT = 10
# Nome do instalador no menu (.contentDetails): só ASCII e no máximo 64 bytes (OC_MAX_VOLUME_LABEL_SIZE).
MENU_LABEL = {"etapas": "Instalar o macOS: etapa 1 (ESPACO = parar e ver tudo)",
              "manual": "Instalar o macOS (recovery da Apple)"}


# ---------------------------------------------------------------- coleta
def read(path, default=""):
    try:
        with open(path, errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return default


def pci_chain(path):
    """Cadeia de pontes até o dispositivo (ex.: ["00:08.1", "04:00.0"]) e _UID da raiz PCI, para montar o DevicePath."""
    real = os.path.realpath(path)
    parts = [p for p in real.split("/") if re.match(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-9a-f]$", p)]
    if not parts:
        return [], ""
    root = real[:real.index("/" + parts[0])]
    return [p[5:] for p in parts], read(root + "/firmware_node/uid")


def collect_extra():
    """Dados que as regras de AMD/laptop precisam e que o Linux expõe sem root."""
    acpi = []
    for path in sorted(glob.glob("/sys/bus/acpi/devices/*")):
        hid = read(path + "/hid")
        if hid:
            acpi.append({"hid": hid, "path": read(path + "/path"), "uid": read(path + "/uid"),
                         "status": read(path + "/status"), "modalias": read(path + "/modalias")})
    inputs = []
    for block in read("/proc/bus/input/devices").split("\n\n"):
        bus = re.search(r"Bus=([0-9a-f]{4})", block)
        name = re.search(r'Name="(.*)"', block)
        phys = re.search(r"Phys=(.*)", block)
        if bus and name:
            inputs.append({"bus": bus.group(1), "name": name.group(1), "phys": phys.group(1).strip() if phys else ""})
    hubs, devices = [], []
    for path in sorted(glob.glob("/sys/bus/usb/devices/usb*")):
        ports = []
        for port in sorted(glob.glob(path + "/*:1.0/usb*-port*")):
            peer = os.path.basename(os.path.realpath(port + "/peer")) if os.path.exists(port + "/peer") else ""
            ports.append({"port": os.path.basename(port), "connect_type": read(port + "/connect_type"), "peer": peer})
        hubs.append({"bus": os.path.basename(path), "speed": read(path + "/speed"), "maxchild": read(path + "/maxchild"),
                     "pci": os.path.basename(os.path.dirname(os.path.realpath(path))), "ports": ports})
    for path in sorted(glob.glob("/sys/bus/usb/devices/*-*")):
        if ":" not in os.path.basename(path):
            devices.append({"path": os.path.basename(path), "id": read(path + "/idVendor") + ":" + read(path + "/idProduct"),
                            "product": read(path + "/product"), "speed": read(path + "/speed"),
                            "removable": read(path + "/removable")})
    codec_ids = []
    for path in sorted(glob.glob("/proc/asound/card*/codec#*")):
        text = read(path)
        name = re.search(r"^Codec: (.+)$", text, re.M)
        vendor = re.search(r"^Vendor Id: (0x[0-9a-f]+)$", text, re.M)
        if name and vendor:
            codec_ids.append({"name": name.group(1), "vendor_id": vendor.group(1)})
    displays = []
    for path in sorted(glob.glob("/sys/class/drm/card*-*")):
        displays.append({"name": os.path.basename(path), "status": read(path + "/status"),
                         "mode": (read(path + "/modes").splitlines() or [""])[0]})
    secure = None
    try:
        with open("/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c", "rb") as handle:
            secure = bool(handle.read()[4:5] == b"\x01")
    except OSError:
        pass
    layout = re.search(r'XKBLAYOUT="?([^"\n]+)', read("/etc/default/keyboard")) or re.search(r"KEYMAP=([^\n]+)", read("/etc/vconsole.conf"))
    try:
        tables = sorted(os.listdir("/sys/firmware/acpi/tables"))
    except OSError:
        tables = []
    return {"collector": 2, "acpi": acpi, "input": inputs, "usb_hubs": hubs, "usb_devices": devices, "codec_ids": codec_ids,
            "displays": displays, "secure_boot": secure, "kbd_layout": layout.group(1).strip() if layout else "",
            "lang": os.environ.get("LANG", ""), "acpi_tables": tables,
            "battery": [os.path.basename(p) for p in glob.glob("/sys/class/power_supply/BAT*")],
            "bios": {"version": read("/sys/class/dmi/id/bios_version"), "date": read("/sys/class/dmi/id/bios_date"),
                     "product_version": read("/sys/class/dmi/id/product_version")}}


def collect_acpi(dest):
    """Copia as tabelas ACPI cruas (precisa de root): é delas que saem SSDT-HPET, XOSI, bateria e trackpad."""
    os.makedirs(dest, exist_ok=True)
    copied = 0
    for path in glob.glob("/sys/firmware/acpi/tables/*") + glob.glob("/sys/firmware/acpi/tables/dynamic/*"):
        if os.path.isfile(path):
            try:
                shutil.copy(path, os.path.join(dest, os.path.basename(path) + ".aml"))
                copied += 1
            except OSError:
                pass
    if not copied:
        raise SystemExit("nenhuma tabela ACPI copiada: rode como root (sudo).")
    return copied


def collect_acpi_raw():
    """DSDT e SSDTs embutidos no perfil (zlib + base64), para o JSON bastar quando a EFI é gerada em outra máquina.
    Só o root lê /sys/firmware/acpi/tables; sem root devolve {}."""
    raw = {}
    for path in sorted(glob.glob("/sys/firmware/acpi/tables/[DS]SDT*")):
        try:
            with open(path, "rb") as handle:
                raw[os.path.basename(path)] = base64.b64encode(zlib.compress(handle.read(), 9)).decode()
        except OSError:
            pass
    return raw


def collect():
    cpu = {}
    cores = set()
    current = {}
    for line in read("/proc/cpuinfo").splitlines():
        if ":" not in line:
            if current:
                cores.add((current.get("physical id"), current.get("core id")))
                cpu.setdefault("first", current)
                current = {}
            continue
        key, value = [x.strip() for x in line.split(":", 1)]
        current[key] = value
    if current:
        cores.add((current.get("physical id"), current.get("core id")))
        cpu.setdefault("first", current)
    first = cpu.get("first", {})
    flags = set(first.get("flags", "").split())
    pci = []
    for path in sorted(glob.glob("/sys/bus/pci/devices/*")):
        chain, root_uid = pci_chain(path)
        pci.append({"addr": os.path.basename(path),
                    "vendor": read(path + "/vendor").replace("0x", ""),
                    "device": read(path + "/device").replace("0x", ""),
                    "class": read(path + "/class").replace("0x", ""),
                    "subsys": read(path + "/subsystem_vendor").replace("0x", "") + ":" + read(path + "/subsystem_device").replace("0x", ""),
                    "chain": chain, "root_uid": root_uid, "acpi_path": read(path + "/firmware_node/path")})
    codecs = []
    for path in glob.glob("/proc/asound/card*/codec#*"):
        match = re.search(r"^Codec: (.+)$", read(path), re.M)
        if match:
            codecs.append(match.group(1))
    nics = []
    for path in glob.glob("/sys/class/net/*"):
        if os.path.exists(path + "/device"):
            nics.append({"iface": os.path.basename(path), "mac": read(path + "/address"),
                         "pci": os.path.basename(os.path.realpath(path + "/device"))})
    chassis = read("/sys/class/dmi/id/chassis_type", "0")
    mem = re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))
    profile = collect_extra()
    profile.update({"cpu": {"vendor": first.get("vendor_id", ""), "name": first.get("model name", ""),
                    "family": int(first.get("cpu family", 0)), "model": int(first.get("model", 0)),
                    "stepping": int(first.get("stepping", 0) or 0), "cores": len(cores),
                    "threads": int(first.get("siblings", 0) or 0),
                    "avx": "avx" in flags, "avx2": "avx2" in flags, "sse4_2": "sse4_2" in flags,
                    "hypervisor": "hypervisor" in flags},
            "pci": pci, "codecs": codecs, "nics": nics,
            "chassis": int(chassis) if chassis.isdigit() else 0,
            "vendor": read("/sys/class/dmi/id/sys_vendor"), "product": read("/sys/class/dmi/id/product_name"),
            "board": read("/sys/class/dmi/id/board_name"),
            "uefi": os.path.isdir("/sys/firmware/efi"),
            "mem_gb": int(mem.group(1)) // 1048576 if mem else 0})
    profile.update(collect_more())
    return profile


def collect_more(root=""):
    """Coleta v3, tudo legível sem root: fuso horário, modo do relógio da placa, driver do Linux por dispositivo PCI,
    portas USB com o nó ACPI de cada uma (base para um mapa de portas), aparelhos USB em detalhe e discos.
    'root' só existe para testar contra uma árvore /sys de mentira."""
    zone = read(root + "/etc/timezone")
    if not zone and os.path.islink(root + "/etc/localtime"):
        zone = os.path.realpath(root + "/etc/localtime").split("/zoneinfo/")[-1]
    adjtime = read(root + "/etc/adjtime").splitlines()
    drivers = {}
    for path in sorted(glob.glob(root + "/sys/bus/pci/devices/*")):
        if os.path.exists(path + "/driver"):
            drivers[os.path.basename(path)] = os.path.basename(os.path.realpath(path + "/driver"))
    ports = []
    for port in sorted(glob.glob(root + "/sys/bus/usb/devices/usb*/*:1.0/usb*-port*")):
        node = port + "/firmware_node"
        ports.append({"port": os.path.basename(port), "acpi_path": read(node + "/path"), "adr": read(node + "/adr"),
                      "connect_type": read(port + "/connect_type"), "location": read(port + "/location"),
                      "over_current": read(port + "/over_current_count")})
    devices = []
    for path in sorted(glob.glob(root + "/sys/bus/usb/devices/*-*")):
        if ":" in os.path.basename(path):
            continue
        ifaces = [{"class": read(i + "/bInterfaceClass"), "subclass": read(i + "/bInterfaceSubClass"),
                   "protocol": read(i + "/bInterfaceProtocol"),
                   "driver": os.path.basename(os.path.realpath(i + "/driver")) if os.path.exists(i + "/driver") else ""}
                  for i in sorted(glob.glob(path + "/*:*"))]
        devices.append({"path": os.path.basename(path), "id": read(path + "/idVendor") + ":" + read(path + "/idProduct"),
                        "bcd": read(path + "/bcdDevice"), "class": read(path + "/bDeviceClass"),
                        "manufacturer": read(path + "/manufacturer"), "product": read(path + "/product"),
                        "speed": read(path + "/speed"), "max_power": read(path + "/bMaxPower"),
                        "removable": read(path + "/removable"), "interfaces": ifaces})
    disks = []
    for path in sorted(glob.glob(root + "/sys/block/*")):
        name, real = os.path.basename(path), os.path.realpath(path)
        if name.startswith(("loop", "ram", "zram", "dm-", "md", "sr")):
            continue
        size = read(path + "/size")
        disks.append({"name": name, "model": read(path + "/device/model"), "gib": int(size) * 512 // 2 ** 30 if size.isdigit() else 0,
                      "bus": "usb" if "/usb" in real else "nvme" if "/nvme" in real else "sata" if "/ata" in real else "outro",
                      "rotational": read(path + "/queue/rotational"), "removable": read(path + "/removable")})
    return {"collector": 3, "timezone": zone, "rtc_local": len(adjtime) > 2 and adjtime[2].strip() == "LOCAL",
            "pci_drivers": drivers, "usb_ports": ports, "usb_detail": devices, "disks": disks}


def usb_summary(profile):
    """Uma linha por controladora USB, a partir do que o Linux mostra: portas, pares USB 2/USB 3 e o que é interno."""
    names = {d["addr"]: d.get("acpi_path", "") for d in profile.get("pci", [])}
    devices = {d["path"]: d for d in profile.get("usb_devices", [])}
    lines = []
    for pci in sorted(set(h["pci"] for h in profile.get("usb_hubs", []))):
        hubs = [h for h in profile["usb_hubs"] if h["pci"] == pci]
        total = sum(int(h["maxchild"] or 0) for h in hubs)
        used = sum(1 for h in hubs for port in h["ports"] if port["connect_type"] in ("hotplug", "hardwired"))
        inner = []
        for hub in hubs:
            for port in hub["ports"]:
                dev = devices.get("%s-%s" % (hub["bus"][3:], port["port"].rsplit("port", 1)[-1]))
                if port["connect_type"] == "hardwired":
                    inner.append("porta %s interna%s" % (port["port"], " (%s %s)" % (dev["id"], dev["product"]) if dev else ""))
        label = acpi_name(names[pci]) if names.get(pci) else pci
        lines.append("USB %s: portas no firmware: %d; ligadas a conector ou aparelho: %d%s%s." % (
            label, total, used, "; " + "; ".join(inner) if inner else "",
            "; acima de 15 é preciso mapear" if total > 15 else "; dentro do limite de 15 do macOS, sem mapa obrigatório"))
    return lines


# ---------------------------------------------------------------- situação por componente
# O gerador informa o que sabe e sempre deixa tentar. A máquina de referência do projeto (Lenovo 82X5, Radeon 610M)
# era classificada como inviável e instalou o Catalina. Só se recusa o que põe dados em risco (plan["refuse"]).
STATES = {"ok": "funciona", "ajuste": "funciona com ajuste", "sem_driver": "sem driver conhecido",
          "sem_registro": "ainda sem registro"}
MINIMUM = "vídeo básico pelo firmware (sem aceleração), teclado e mouse USB, rede por adaptador USB-Ethernet"


# ---------------------------------------------------------------- análise
def intel_platform(cpu):
    model, stepping = cpu["model"], cpu["stepping"]
    if cpu["family"] != 6:
        return None
    if model == 58:
        return "ivy"
    if model in (60, 69, 70):
        return "haswell"
    if model in (61, 71):
        return "broadwell"
    if model in (94, 78):
        return "skylake"
    if model == 158:
        return "kaby" if stepping <= 9 else "coffee"
    if model == 142:
        if stepping <= 10:
            return "kaby"
        return "comet" if stepping == 12 else "coffee"
    if model in (165, 166):
        return "comet"
    return None


def oc_path(dev):
    """DevicePath do OpenCore (PciRoot(..)/Pci(dev,fn)/...) a partir da cadeia coletada; None se o perfil for antigo."""
    if not dev.get("chain"):
        return None
    uid = dev.get("root_uid", "")
    parts = ["PciRoot(0x%X)" % (int(uid) if uid.isdigit() else 0)]
    for node in dev["chain"]:
        slot, function = node.split(":")[-1].split(".")
        parts.append("Pci(0x%X,0x%X)" % (int(slot, 16), int(function, 16)))
    return "/".join(parts)


def acpi_name(path):
    """\\_SB_.PLTF.C000 (sysfs) -> \\_SB.PLTF.C000 (ASL)."""
    return "\\" + ".".join(seg.rstrip("_") or seg for seg in path.lstrip("\\").split("."))


def cpur_dsl(cpus):
    """SSDT-CPUR sob medida: mesmo formato do SSDT-CPUR da Dortania (naveenkrdy), mas só para os Device(ACPI0007)
    que este firmware declara. O pré-compilado referencia \\_SB.PLTF.C000-C00B sem CondRefOf."""
    lines = ['DefinitionBlock ("", "SSDT", 2, "FZMAC", "CpuR", 0x00003000)', "{"]
    lines += ["    External (%s, DeviceObj)" % acpi_name(c["path"]) for c in cpus]
    lines += ["", "    Scope (\\_SB)", "    {"]
    for index, cpu in enumerate(cpus):
        lines += ["        Processor (PR%02d, 0x%02X, 0x00000810, 0x06)" % (index, int(cpu["uid"]) if cpu["uid"].isdigit() else index),
                  "        {", "            Return (%s)" % acpi_name(cpu["path"]), "        }"]
    lines += ["    }", "}", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- ACPI sob medida (trackpad I2C)
AML_BOXES = ((b"\x10", "scope"), (b"\x5b\x82", "device"), (b"\x5b\x83", "processor"), (b"\x5b\x84", "power"),
             (b"\x5b\x85", "thermal"))


def aml_pkglen(buf, pos):
    """PkgLength do AML: (tamanho, bytes usados)."""
    lead = buf[pos]
    extra = lead >> 6
    if not extra:
        return lead & 0x3F, 1
    value = lead & 0x0F
    for index in range(extra):
        value |= buf[pos + 1 + index] << (4 + 8 * index)
    return value, extra + 1


def aml_name(buf, pos):
    """NameString do AML: (prefixo, [segmentos de 4 letras], bytes usados) ou None se não for um nome."""
    start, prefix = pos, ""
    if buf[pos:pos + 1] == b"\\":
        prefix, pos = "\\", pos + 1
    while not prefix.startswith("\\") and buf[pos:pos + 1] == b"^":
        prefix, pos = prefix + "^", pos + 1
    lead, count = buf[pos:pos + 1], 1
    if lead == b"\x2e":
        count, pos = 2, pos + 1
    elif lead == b"\x2f":
        count, pos = buf[pos + 1], pos + 2
    segs = []
    for _ in range(count):
        seg = bytes(buf[pos:pos + 4])
        if not re.match(rb"^[A-Z_][A-Z0-9_]{3}$", seg):
            return None
        segs.append(seg.decode())
        pos += 4
    return prefix, segs, pos - start


def aml_boxes(buf):
    """Scope/Device/Processor/PowerResource/ThermalZone plausíveis: (início, fim, tipo, prefixo, segmentos, corpo)."""
    found = []
    for op, kind in AML_BOXES:
        pos = buf.find(op, 36)
        while pos != -1:
            try:
                length, used = aml_pkglen(buf, pos + len(op))
                name = aml_name(buf, pos + len(op) + used)
            except IndexError:
                name = None
            end = pos + len(op) + length
            if name and name[1] and length > used + 4 and end <= len(buf):
                found.append((pos, end, kind, name[0], name[1], pos + len(op) + used + name[2]))
            pos = buf.find(op, pos + 1)
    return sorted(found)


def aml_locate(buf, path, boxes=None):
    r"""Objetos (Device, Scope...) cujo caminho absoluto é 'path' no formato do sysfs (\_SB_.I2CA.TPDD)."""
    want = [seg.ljust(4, "_") for seg in path.lstrip("\\").split(".")]
    boxes = aml_boxes(buf) if boxes is None else boxes
    hits = []
    for box in boxes:
        if box[4][-1] != want[-1]:
            continue
        chain = []
        for outer in boxes:  # quem contém este objeto, de fora para dentro; descarta falso positivo mal aninhado
            if outer[0] < box[0] and outer[1] >= box[1] and (not chain or (outer[0] >= chain[-1][5] and outer[1] <= chain[-1][1])):
                chain.append(outer)
        for skip in [None] + list(range(len(chain))):  # tolera um falso positivo no meio da cadeia
            names = []
            for index, item in enumerate(chain + [box]):
                if index == skip:
                    continue
                names = ([] if item[3] == "\\" else names[:len(names) - len(item[3])]) + item[4]
            if names == want:
                hits.append(box)
                break
    return hits


def aml_member(buf, box, boxes, name):
    """Objeto 'name' declarado direto no dispositivo: ("method", posição do nome, fim), ("name", posição, None) ou None."""
    inner = [b for b in boxes if b[0] > box[0] and b[1] <= box[1]]
    tag = name.encode()
    pos = buf.find(tag, box[5], box[1])
    while pos != -1:
        if not any(b[0] <= pos < b[1] for b in inner):
            for back in (2, 3, 4, 5):  # MethodOp (0x14), PkgLength de 1 a 4 bytes, nome
                start = pos - back
                if start >= box[5] and buf[start] == 0x14:
                    length, used = aml_pkglen(buf, start + 1)
                    if used == back - 1 and start + 1 + length <= box[1]:
                        return "method", pos, start + 1 + length
            if buf[pos - 1] == 0x08:  # NameOp
                return "name", pos, None
        pos = buf.find(tag, pos + 1, box[1])
    return None


def aml_rename(buf, pos, end, new):
    """(Find, Replace) que troca só o nome em 'pos' e que aparece uma única vez na tabela; None se não houver."""
    stops = [pos + size for size in (12, 16, 24, 32, 48, 64) if end is None or pos + size <= end]
    stops += [end] if end is not None and end - pos <= 512 else []
    for back in (0, 4, 8, 16, 32):
        for stop in stops:
            find = bytes(buf[pos - back:stop])
            if buf.count(find) == 1:
                return find, find[:back] + new.encode() + find[back + 4:]
    return None


def acpi_tables(profile, opts):
    """{nome: bytes} das tabelas DSDT/SSDT do destino: --acpi-dir, pasta registrada no perfil ou cópia embutida no JSON."""
    for folder in (opts.get("acpi_dir"), (profile.get("acpi_dump") or {}).get("dir")):
        tables = {}
        if folder and os.path.isdir(folder):
            for path in sorted(glob.glob(os.path.join(folder, "*.aml"))):
                name = os.path.basename(path)[:-4]
                if name.upper().startswith(("DSDT", "SSDT")):
                    with open(path, "rb") as handle:
                        tables[name] = handle.read()
        if tables:
            return tables
    return {name: zlib.decompress(base64.b64decode(blob)) for name, blob in (profile.get("acpi_raw") or {}).items()}


def acpi_present(dev):
    """_STA lido pelo Linux: presente, habilitado e funcionando (bits 0, 1 e 3); sem _STA o dispositivo existe sempre."""
    status = dev.get("status", "")
    return status == "" or (status.isdigit() and int(status) & 0x0B == 0x0B)


def i2c_devices(profile):
    """Dispositivos de entrada I2C que o Linux viu presentes, com a controladora (o pai no caminho ACPI)."""
    acpi = profile.get("acpi") or []
    by_path = {d["path"]: d for d in acpi if d.get("path")}
    by_pci = {d.get("acpi_path"): d for d in profile.get("pci", []) if d.get("acpi_path")}
    found = []
    for dev in acpi:
        hid_proto = "PNP0C50" in dev.get("modalias", "").upper()
        if not (hid_proto or dev["hid"] in I2C_SATELLITE) or not acpi_present(dev) or "." not in dev.get("path", ""):
            continue
        parent = dev["path"].rsplit(".", 1)[0]
        ctrl, pci = by_path.get(parent, {}), by_pci.get(parent, {})
        found.append({"hid": dev["hid"], "path": dev["path"], "satellite": "VoodooI2CHID" if hid_proto else I2C_SATELLITE[dev["hid"]],
                      "ctrl_path": parent, "ctrl_hid": ctrl.get("hid", ""),
                      "ctrl_pci": "%s:%s" % (pci["vendor"], pci["device"]) if pci else ""})
    return found


def sta_dsl(items):
    """SSDT que devolve _STA = 0x0F no macOS (Darwin) e o valor original (XSTA) nos outros sistemas."""
    lines = ['DefinitionBlock ("", "SSDT", 2, "FZMAC", "I2cSta", 0x00001000)', "{"]
    for path, kind in items:
        lines += ["    External (%s, DeviceObj)" % acpi_name(path),
                  "    External (%s.XSTA, %s)" % (acpi_name(path), "MethodObj" if kind == "method" else "IntObj")]
    for path, kind in items:
        lines += ["", "    Scope (%s)" % acpi_name(path), "    {", "        Method (_STA, 0, NotSerialized)", "        {",
                  '            If (_OSI ("Darwin"))', "            {", "                Return (0x0F)", "            }", "",
                  "            Return (XSTA%s)" % (" ()" if kind == "method" else ""), "        }", "    }"]
    return "\n".join(lines + ["}", ""])


def aml_pkg(body):
    """PkgLength + corpo; o tamanho codificado inclui os próprios bytes do PkgLength."""
    for extra in range(4):
        total = len(body) + 1 + extra
        if not extra and total <= 0x3F:
            return bytes([total]) + body
        if extra and total < 1 << (4 + 8 * extra):
            return bytes([(extra << 6) | (total & 0x0F)] + [(total >> (4 + 8 * i)) & 0xFF for i in range(extra)]) + body
    raise ValueError("bloco AML grande demais")


def sta_aml(paths):
    """O mesmo SSDT do sta_dsl(), montado direto em AML: assim o trackpad não depende de ter o iasl instalado.
    Só cobre _STA original declarado como Method (é o único caso que o i2c_acpi() aceita)."""
    body = b""
    for path in paths:
        segs = [seg.ljust(4, "_").encode() for seg in path.lstrip("\\").split(".")]
        name = b"\\" + (b"" if len(segs) == 1 else b"\x2e" if len(segs) == 2 else bytes([0x2F, len(segs)])) + b"".join(segs)
        # Method (_STA, 0) { If (_OSI ("Darwin")) { Return (0x0F) } Return (XSTA ()) }
        method = b"_STA\x00" + b"\xa0" + aml_pkg(b"_OSI\x0dDarwin\x00" + b"\xa4\x0a\x0f") + b"\xa4XSTA"
        body += b"\x10" + aml_pkg(name + b"\x14" + aml_pkg(method))
    table = bytearray(b"SSDT" + struct.pack("<I", 36 + len(body)) + b"\x02\x00" + b"FZMAC " + b"I2cSta  "
                      + struct.pack("<I", 0x1000) + b"FZMC" + struct.pack("<I", 1) + body)
    table[9] = -sum(table) & 0xFF
    return bytes(table)


def i2c_acpi(plan, profile, opts):
    """Para cada dispositivo I2C: se o _STA dele é calculado pelo firmware (em geral só para Windows/Linux), prepara o
    rename _STA -> XSTA limitado a esse dispositivo e o SSDT que o declara presente no macOS."""
    tables = acpi_tables(profile, opts)
    if not tables:
        plan["needs"].append("Trackpad I2C: faltam as tabelas ACPI do destino (rode o collect como root ou passe --acpi-dir). "
                             "Sem elas não dá para saber se o firmware esconde o trackpad do macOS.")
        return
    items = []
    for dev in plan["i2c"]:
        where = None
        for name, raw in sorted(tables.items()):
            buf = bytes(raw)
            boxes = aml_boxes(buf)
            hits = [b for b in aml_locate(buf, dev["path"], boxes) if b[2] == "device"]
            if len(hits) == 1:
                where = (name, buf, boxes, hits[0])
                break
        if not where:
            plan["needs"].append("Trackpad I2C: não localizei %s nas tabelas ACPI; nenhum ajuste de _STA foi gerado." % dev["path"])
            continue
        name, buf, boxes, box = where
        member = aml_member(buf, box, boxes, "_STA")
        if member is None or member[0] != "method":
            plan["notes"].append("%s (%s): %s; nenhum ajuste de ACPI gerado para ele." % (dev["hid"], acpi_name(dev["path"]),
                                 "sem _STA próprio (presente para qualquer sistema)" if member is None else "_STA é um valor fixo, não um método"))
            continue
        rename = aml_rename(buf, member[1], member[2], "XSTA")
        if rename is None:
            plan["needs"].append("Trackpad I2C: não achei um padrão único para renomear o _STA de %s em %s." % (dev["path"], name))
            continue
        plan["acpi_patches"].append({"Comment": "fzmacinstall: _STA -> XSTA em %s" % acpi_name(dev["path"]),
                                     "Find": rename[0].hex(), "Replace": rename[1].hex(), "TableSignature": buf[0:4].hex(),
                                     "OemTableId": buf[16:24].hex(), "TableLength": 0 if buf[0:4] == b"DSDT" else len(buf)})
        items.append((dev["path"], member[0]))
        plan["notes"].append("%s: o _STA de %s (tabela %s) é calculado pelo firmware; no macOS ele passa a responder "
                             "presente (rename para XSTA + SSDT-I2CSTA-FZ)." % (dev["hid"], acpi_name(dev["path"]), name))
    if items:
        plan["raw_ssdt"]["SSDT-I2CSTA-FZ"] = {"aml": sta_aml([path for path, _ in items]).hex(), "dsl": sta_dsl(items)}


def pci_match(spec, ident):
    """IOPCIMatch do Info.plist ('0xDDDDVVVV' com máscara opcional '&0x...') contra 'vvvv:dddd'."""
    vendor, device = ident.split(":")
    value = (int(device, 16) << 16) | int(vendor, 16)
    for item in spec.split():
        want, _, mask = item.partition("&")
        mask = int(mask, 16) if mask else 0xFFFFFFFF
        if value & mask == int(want, 16) & mask:
            return True
    return False


def i2c_finish(plan, profile, kexts_dir, opts):
    """Depois de copiar os kexts: confere a controladora contra o Info.plist do VoodooI2C baixado e, em modo polling,
    tira do VoodooGPIO a personalidade que assumiria o GPIO AMD (ele continua carregando como biblioteca)."""
    with open(os.path.join(kexts_dir, "VoodooI2C.kext", "Contents", "Info.plist"), "rb") as handle:
        info = plistlib.load(handle)
    names, pci_specs = set(), []
    for item in info.get("IOKitPersonalities", {}).values():
        match = item.get("IONameMatch", [])
        names.update([match] if isinstance(match, str) else match)
        pci_specs.append(item.get("IOPCIMatch", ""))
    for dev in {d["ctrl_path"]: d for d in plan["i2c"]}.values():
        known = dev["ctrl_hid"] in names or (dev["ctrl_pci"] and any(pci_match(spec, dev["ctrl_pci"]) for spec in pci_specs))
        plan["notes"].append("Controladora I2C %s (%s): %s na lista do VoodooI2C %s." % (
            acpi_name(dev["ctrl_path"]), dev["ctrl_hid"] or dev["ctrl_pci"] or "sem identificação no perfil",
            "está" if known else "NÃO está", info.get("CFBundleVersion", "?")))
    gpio_plist = os.path.join(kexts_dir, "VoodooI2C.kext", "Contents", "PlugIns", "VoodooGPIO.kext", "Contents", "Info.plist")
    present = {d["hid"] for d in profile.get("acpi") or [] if acpi_present(d)}
    if opts["i2c_mode"] == "polling" and os.path.isfile(gpio_plist):
        with open(gpio_plist, "rb") as handle:
            gpio = plistlib.load(handle)
        dropped = [key for key, item in gpio.get("IOKitPersonalities", {}).items()
                   if key.endswith("AMD") and present & set(item.get("IONameMatch", []))]
        for key in dropped:
            del gpio["IOKitPersonalities"][key]
        if dropped:
            with open(gpio_plist, "wb") as handle:
                plistlib.dump(gpio, handle)
            plan["notes"].append("VoodooGPIO: personalidade %s removida nesta EFI (modo polling); o kext segue carregando só "
                                 "como biblioteca do VoodooI2C. Para testar o GPIO: --i2c-mode polling-gpio." % ", ".join(dropped))


BASIC_VIDEO_LIMITS = [
    "Vídeo sem aceleração (sem Metal): interface desenhada pela CPU, sem controle de brilho, "
    "sem saída HDMI/hot-plug, sem vídeo por hardware, sem DRM.",
    "Sleep precisa ficar desligado: sem driver de GPU a tela não volta.",
    "Apps que exigem Metal (Mapas, Fotos, parte do Safari/WebGL, editores de vídeo) falham ou não abrem."]


def basic_video(plan, reason):
    """Rede de segurança do vídeo: sem driver de GPU, o macOS desenha na tela que o firmware deixou pronta (GOP).
    Não é bloqueio: a máquina de referência (Radeon 610M) instalou e roda o Catalina assim."""
    plan["fb_only"] = True
    plan["video"] = {"modo": "basico", "confianca": "sem-driver", "motivo": reason}
    plan["notes"].append("Vídeo: %s O sistema sobe em vídeo básico (rede de segurança) e pode ser usado assim." % reason)
    plan["degraded"] += BASIC_VIDEO_LIMITS
    return "framebuffer UEFI/GOP sem aceleração (%s)" % reason.split(":")[0]


def analyze(profile, opts=None):
    opts = dict(DEFAULT_OPTS, **(opts or {}))
    cpu = profile["cpu"]
    plan = {"status": [], "refuse": [], "warnings": [], "notes": [], "unknown": [], "bios": [],
            "kexts": ["Lilu", "VirtualSMC"],
            "ssdt": [], "props": {}, "boot_args": ["-v", "keepsyms=1", "debug=0x100"], "cpu_name": cpu["name"],
            "degraded": [], "needs": [], "gen_ssdt": {}, "minimum": [],
            "raw_ssdt": {}, "acpi_patches": [], "i2c": []}

    def state(component, kind, text):
        if [component, kind, text] not in plan["status"]:  # várias placas iguais viram uma linha só
            plan["status"].append([component, kind, text])

    laptop = profile.get("chassis", 0) in LAPTOP_CHASSIS
    plan["laptop"] = laptop
    pci = profile.get("pci", [])
    if cpu.get("hypervisor"):
        plan["warnings"].append("O perfil foi coletado dentro de uma VM; ele descreve a VM, não o hardware real.")

    gpus = [d for d in pci if d["class"].startswith("03")]
    vendor = cpu["vendor"]
    igpu = amd_d = apu = None
    nvidia, unsupported_amd = [], []
    if vendor == "GenuineIntel":
        igpu = next((d for d in gpus if d["vendor"] == "8086"), None)
    elif vendor == "AuthenticAMD":
        apu = next((d for d in gpus if d["vendor"] == "1002" and (d["device"] in AMD_VEGA_APU or d["device"] in AMD_RDNA_APU)), None)
    amd_d = [d for d in gpus if d["vendor"] == "1002" and d is not apu and d["device"] in AMD_DGPU]
    for dev in gpus:
        if dev["vendor"] == "10de":
            nvidia.append(dev)
        elif dev["vendor"] == "1002" and dev is not apu and dev["device"] not in AMD_DGPU:
            unsupported_amd.append(dev)

    os_min, os_max = 10.13, 15.0
    info = None
    known = list(INTEL) + ["amd"]  # na ordem das gerações
    key = intel_platform(cpu) if vendor == "GenuineIntel" else ("amd" if vendor == "AuthenticAMD" else None)
    forced = opts["platform"]
    if forced and forced not in known:
        raise SystemExit("--platform '%s' não existe. Plataformas conhecidas: %s" % (forced, ", ".join(known)))
    if forced and forced != key:
        # Tentativa pedida por quem gera: as regras são as documentadas para a plataforma escolhida, não para esta CPU
        key = forced
        plan["platform_forced"] = True
        state("Processador", "sem_registro",
              "%s: sem regra própria no gerador. Tentativa com as regras de \"%s\", por escolha de quem gera; "
              "não há registro de que sirvam para esta CPU." % (cpu["name"], INTEL[key]["name"] if key in INTEL else "AMD Ryzen"))
    elif key in INTEL:
        state("Processador", "ok", "%s: %s, com guia próprio na Dortania." % (cpu["name"], INTEL[key]["name"]))
    elif key == "amd":
        # AMD Vanilla (README): famílias 15h (Bulldozer), 16h (Jaguar), 17h e 19h (Zen)
        if cpu["family"] in (23, 25):
            state("Processador", "ajuste", "%s: família %xh, entra com os patches de kernel do AMD Vanilla."
                  % (cpu["name"], cpu["family"]))
        elif cpu["family"] in (21, 22):
            os_max = 12.0  # Dortania AMD/fx.md: do 10.13 ao macOS 12
            plan["booter"] = "B"  # Booter/Quirks do guia FX (EnableWriteUnprotector e SetupVirtualMap ligados)
            plan["notes"].append("AMD família %Xh (FX/Jaguar): mesmos patches do AMD Vanilla; o guia vai do macOS 10.13 ao 12 e usa os "
                                 "quirks de Booter do conjunto B (aqui o --booter A também vira B)." % cpu["family"])
            state("Processador", "ajuste", "%s: família %Xh (FX/Jaguar). Patches do AMD Vanilla, limite até o macOS 12 (guia AMD FX/Jaguar) "
                  "e quirks de Booter do conjunto B." % (cpu["name"], cpu["family"]))
        else:
            plan["unknown"].append("CPU AMD família %Xh" % cpu["family"])
            state("Processador", "sem_registro", "%s: família %Xh, fora da lista do AMD Vanilla (15h, 16h, 17h, 19h). "
                  "O gerador usa as regras de Ryzen como tentativa." % (cpu["name"], cpu["family"]))
    else:
        plan["platform_needed"] = True
        other = INTEL_OTHER.get(cpu["model"]) if vendor == "GenuineIntel" and cpu["family"] == 6 else None
        if other:
            detail = "CPU Intel %s (família %d, modelo %d): %s." % (other[0], cpu["family"], cpu["model"], other[1])
        else:
            detail = "%s (%s, família %d, modelo %d)." % (cpu["name"], vendor or "fabricante não informado", cpu["family"], cpu["model"])
        state("Processador", "sem_registro",
              "%s O gerador ainda só tem as tabelas da 3ª à 10ª geração Intel e AMD; isso não diz que o macOS não roda nela. "
              "Caminhos: tentar com as regras da plataforma conhecida mais parecida (--platform), usar uma EFI própria, "
              "ou enviar este perfil ao projeto para a regra ser criada." % detail)

    if key in INTEL:
        info = INTEL[key]
        plan["platform"] = info["name"]
        os_min, os_max = info["min"], info["max"]
    elif key == "amd":
        fx = (not plan.get("platform_forced")) and cpu["family"] in (21, 22)
        plan["platform"] = "AMD %s (família %Xh)" % ("FX/Jaguar" if fx else "Ryzen", cpu["family"])
        plan["warnings"].append("AMD usa os patches de kernel do AMD Vanilla. Diferenças conhecidas (Dortania): máquinas "
                                "virtuais que dependem do AppleHV não funcionam e alguns apps feitos só para Intel "
                                "(Adobe, Intel MKL) pedem o AMDFriend.")
    if vendor == "GenuineIntel" and cpu["family"] == 6 and cpu["model"] == 167:
        # Dortania (macos-limits, tabela de CPUs Intel): "Rocket Lake - Requires Comet Lake CPUID" (CPUID 0x0A0671 / 55060A00)
        plan["notes"].append("Rocket Lake: a Dortania indica apresentar a CPU ao macOS com o CPUID do Comet Lake. "
                             "O gerador ainda não aplica esse ajuste; sem ele o boot pode parar cedo.")
    plan["key"] = key
    plan["platforms"] = [[name, INTEL[name]["name"]] for name in INTEL] + [["amd", "AMD Ryzen (17h/19h)"]]
    if not cpu.get("sse4_2"):
        # Dortania (macos-limits): SSE4.2 é exigido do 10.14 em diante; com SSE4.1 há o telemetrap.kext
        os_max = min(os_max, 10.13)
        state("Processador", "ajuste", "Sem SSE4.2: as regras deste gerador vão até o macOS 10.13. Do 10.14 em diante a "
              "Dortania indica o telemetrap.kext (para CPUs com SSE4.1), que o gerador ainda não inclui.")
    cpu_range = (os_min, os_max)

    # Gráficos
    gfx = None
    if nvidia and igpu:
        plan["warnings"].append("GPU NVIDIA sem driver no macOS moderno: será desligada com -wegnoegpu. "
                                "Kepler em macOS antigo não é automatizado aqui.")
    elif nvidia:
        plan["warnings"].append("GPU NVIDIA sem driver no macOS moderno e sem iGPU Intel ativa: vídeo básico, com nv_disable=1 "
                                "(argumento do próprio macOS). Kepler em macOS antigo não é automatizado aqui.")
    for dev in unsupported_amd:
        plan["unknown"].append("GPU AMD %s:%s" % (dev["vendor"], dev["device"]))
    if amd_d:
        dev = amd_d[0]
        name, gpu_min, navi = AMD_DGPU[dev["device"]]
        plan["gpu"] = name
        os_min = max(os_min, gpu_min)
        if navi:
            plan["boot_args"].append("agdpmod=pikera")
    if igpu and info:
        plan["kexts"].append("WhateverGreen")
        path = "PciRoot(0x0)/Pci(0x2,0x0)"
        if amd_d:
            gfx = "iGPU em modo headless + dGPU AMD"
            if info["headless"]:
                plan["props"][path] = {"AAPL,ig-platform-id": bytes.fromhex(info["headless"])}
            else:
                plan["warnings"].append("Sem framebuffer headless conhecido nesta geração: desligue a iGPU na BIOS.")
        else:
            gfx = "iGPU Intel como vídeo principal"
            source = info["lfb"] if laptop else info["fb"]
            plan["props"][path] = dict(source)
            if laptop and igpu["device"] in ("3ea0", "9b41"):
                plan["props"][path]["AAPL,ig-platform-id"] = bytes.fromhex("00009B3E")
            if laptop and igpu["device"] == "5917":
                plan["props"][path]["AAPL,ig-platform-id"] = bytes.fromhex("0000C087")
                # Dortania, config-laptop.plist/kaby-lake: toda UHD 620 de Kaby Lake-R pede este device-id
                plan["props"][path]["device-id"] = bytes.fromhex("16590000")
            if igpu["device"] in ("9bc8", "9b41") or (laptop and igpu["device"] == "3ea0"):
                # 3ea0: Dortania, config-laptop.plist/coffee-lake: UHD 620 em CPU Coffee/Whiskey Lake exige 9B3E0000
                plan["props"][path]["device-id"] = bytes.fromhex("9B3E0000")
            if igpu["device"] in ("3e93", "9ba8", "9bc5"):
                plan["warnings"].append("iGPU %s pode exigir spoof específico; conferir vídeo no primeiro boot." % igpu["device"])
            if nvidia or unsupported_amd:
                plan["boot_args"].append("-wegnoegpu")
        plan["bios"].append("DVMT Pre-Allocated em 64 MB (se o boot gráfico falhar)")
        doubt = (not amd_d) and igpu["device"] in ("3e93", "9ba8", "9bc5")
        plan["video"] = {"modo": "driver", "confianca": "incerta" if doubt else "alta", "motivo": gfx}
    elif amd_d:
        plan["kexts"].append("WhateverGreen")
        gfx = "dGPU AMD como vídeo principal"
        plan["video"] = {"modo": "driver", "confianca": "alta", "motivo": gfx}
    elif apu is not None:
        name = "APU Radeon %s" % apu["device"]
        if apu["device"] in AMD_VEGA_APU:
            # A aceleração das APUs Vega existe num kext de terceiros cuja licença proíbe uso com IA: este gerador não o usa.
            gfx = basic_video(plan, name + " (Vega): a aceleração depende de um kext de terceiros que este gerador não usa.")
        else:
            # Nenhum kext da Apple casa com este device-id: o macOS fica no framebuffer do firmware (GOP).
            # Não se injeta WhateverGreen nem device-id falso: um spoof faria um driver errado tentar assumir a GPU.
            gfx = basic_video(plan, name + " sem driver: iGPU AMD (RDNA móvel) que a Apple nunca usou.")
    if gfx is None:
        seen_gpus = ", ".join("%s:%s" % (d["vendor"], d["device"]) for d in gpus) or "nenhuma placa de vídeo no perfil"
        if nvidia:
            plan["boot_args"].append("nv_disable=1")
        gfx = basic_video(plan, "GPU sem driver conhecido por este gerador: %s." % seen_gpus)
    plan["graphics"] = gfx
    video = plan.get("video") or {}
    if video.get("modo") == "basico":
        state("Vídeo", "sem_driver" if apu is not None else "sem_registro",
              "%s Alternativa que o gerador já usa: vídeo básico pelo firmware, sem aceleração.%s"
              % (video["motivo"], " Foi assim que a máquina de referência do projeto (Radeon 610M) instalou e roda o Catalina."
                 if apu is not None and apu["device"] == "1506" else ""))
        plan["minimum"].append("vídeo básico pelo firmware")
    elif amd_d and not (igpu and info):
        state("Vídeo", "ok", "%s (%s:%s): driver da Apple a partir do macOS %s."
              % (plan["gpu"], amd_d[0]["vendor"], amd_d[0]["device"], AMD_DGPU[amd_d[0]["device"]][1]))
    else:
        state("Vídeo", "ajuste", "%s: driver da Apple com o framebuffer (ig-platform-id) da plataforma." % gfx)
    if plan.get("platform_forced") and video.get("modo") == "driver":
        video["confianca"] = "incerta"  # regras de outra plataforma: o vídeo é tentativa
    for dev in nvidia:
        if video.get("modo") != "basico":
            state("Segunda GPU", "sem_registro", "NVIDIA %s:%s: o gerador ainda não tem regra de driver para NVIDIA. "
                  "Fica desligada (-wegnoegpu) e a outra placa faz o vídeo." % (dev["vendor"], dev["device"]))

    # SMBIOS
    if key == "amd":
        plan["smbios"] = "MacPro7,1" if amd_d else "iMacPro1,1"
    elif info:
        plan["smbios"] = info["laptop"] if laptop else (info["smbios_dgpu"] if amd_d else info["smbios"])
        if key == "comet" and not laptop and cpu["cores"] >= 10:
            plan["smbios"] = "iMac20,2"

    # SSDT
    if info:
        plan["ssdt"] = list(info["lssdt"] if laptop else info["ssdt"])
        lpc = next((d for d in pci if d["addr"].endswith("00:1f.0")), None)
        if key == "coffee" and not laptop and lpc and lpc["device"] in PCH300:
            plan["ssdt"] += ["SSDT-AWAC", "SSDT-PMC"]
            plan["notes"].append("Chipset %s: AWAC e PMC incluídos." % PCH300[lpc["device"]])
        if key == "coffee" and laptop:
            plan["ssdt"].append("SSDT-AWAC")
        if key == "comet" and not laptop and "ASUS" in (profile.get("vendor", "") + profile.get("board", "")).upper():
            plan["ssdt"].append("SSDT-RHUB")
            plan["notes"].append("Placa Asus série 400: SSDT-RHUB incluído.")
    elif key == "amd":
        plan["ssdt"] = ["SSDT-EC-USBX-LAPTOP" if laptop else "SSDT-EC-USBX-DESKTOP"]
        # Firmware que declara as CPUs como Device(ACPI0007) em vez de Processor(): o macOS não as enxerga (caso B550/A520
        # da Dortania). No sysfs, Processor() aparece como LNXCPU e Device() como ACPI0007.
        acpi = profile.get("acpi")
        if acpi is None:
            plan["needs"].append("Perfil sem dados ACPI (collect antigo): recolete para decidir se precisa de SSDT-CPUR.")
        else:
            cpus = sorted((d for d in acpi if d["hid"] == "ACPI0007" and d.get("path")),
                          key=lambda d: int(d["uid"]) if d.get("uid", "").isdigit() else 0)
            if cpus and not any(d["hid"] == "LNXCPU" for d in acpi):
                plan["gen_ssdt"]["SSDT-CPUR-FZ"] = cpur_dsl(cpus)
                plan["notes"].append("%d CPUs declaradas como Device(ACPI0007): SSDT-CPUR gerado sob medida (precisa do iasl)." % len(cpus))
    if opts["xosi"]:
        plan["ssdt"].append("SSDT-XOSI")
        plan["notes"].append("SSDT-XOSI + rename _OSI -> XOSI em todas as tabelas: o firmware passa a tratar o macOS como Windows. "
                             "Ajuste amplo; use quando o ajuste por dispositivo não bastar.")
    plan["warnings"].append("SSDTs pré-compilados assumem nomes comuns de ACPI; em firmware diferente pode ser preciso gerar com SSDTTime.")

    # Rede
    wired = False
    wifi = [d for d in pci if d["class"].startswith("0280")]
    rules = net_rules()
    for dev in pci:
        if not dev["class"].startswith("0200"):
            continue
        pair = (dev["vendor"], dev["device"])
        ident = "%s:%s" % pair
        kext = next((k for k, ids in ETH_KEXTS.items() if ident in ids), None)
        if kext:
            plan["kexts"].append(kext); wired = True
        else:
            hit = net_lookup(rules, dev["class"], *pair)
            if hit:
                kind_s = "ok" if hit[0].startswith("nativo") else ("sem_driver" if "sem driver" in hit[0] else "ajuste")
                state("Rede cabeada", kind_s, "Ethernet %s: %s" % (ident, hit[1]))
            else:
                plan["unknown"].append("Ethernet %s:%s" % pair)
                state("Rede cabeada", "sem_registro", "Ethernet %s:%s: fora da tabela de placas do gerador." % pair)
    wired = net_report(plan, profile) or wired  # placa com driver da própria Apple também conta como rede
    for dev in wifi:
        hit = net_lookup(rules, dev["class"], dev["vendor"], dev["device"])
        ident = "%s:%s" % (dev["vendor"], dev["device"])
        if hit:
            kind_s = "ok" if hit[0].startswith("nativo") else ("sem_driver" if "sem driver" in hit[0] else "ajuste")
            state("Wi-Fi", kind_s, "Wi-Fi %s: %s A instalação não depende dele." % (ident, hit[1]))
        else:
            state("Wi-Fi", "sem_registro", "Wi-Fi %s: o gerador ainda não tem registro para este ID. A instalação não depende dele." % ident)
    if wired:
        eth_kexts = [k for k in plan["kexts"] if k in ETH_KEXTS]
        if eth_kexts:
            state("Rede cabeada", "ok", "Ethernet com kext conhecido: %s." % ", ".join(eth_kexts))
    if not wired:
        message = "Sem Ethernet com driver conhecido: o Reinstall macOS baixa da Apple e o recovery precisa de rede"
        if wifi:
            message += " (Wi-Fi %s:%s não é coberto aqui)" % (wifi[0]["vendor"], wifi[0]["device"])
        plan["warnings"].append(message + ". Use adaptador USB-Ethernet compatível ou instalador completo.")
        plan["no_network"] = True
        state("Rede cabeada", "sem_driver", "Nenhuma Ethernet com driver conhecido. Alternativa: adaptador USB-Ethernet "
              "ou celular Android em ancoragem USB (--tether android).")
        plan["minimum"].append("rede por adaptador USB-Ethernet ou celular Android")
        if opts["tether"] == "android":
            plan["kexts"].append("HoRNDIS")
            plan["notes"].append("HoRNDIS incluído: internet no recovery por USB tethering de Android (não testado em AMD).")

    # Armazenamento e áudio
    if any(d["class"].startswith("0108") for d in pci):
        plan["kexts"].append("NVMeFix")
        for dev in pci:
            if dev["class"].startswith("0108") and (dev["vendor"], dev["device"]) in (("144d", "a808"), ("144d", "a809"), ("1344", "5405")):
                plan["warnings"].append("NVMe %s:%s é conhecido por problemas (PM981/PM991/2200S); instalar no disco externo evita isso." % (dev["vendor"], dev["device"]))
    for dev in pci:
        if dev["class"].startswith("0104") or (dev["vendor"], dev["device"]) == ("8086", "9a0b"):
            plan["warnings"].append("Controladora de disco %s:%s em modo RAID (ou Intel RST/VMD): o macOS não tem driver para ela e os "
                                    "discos ligados nela ficam invisíveis. Se for o modo RST/VMD da placa-mãe, mude para AHCI no setup; "
                                    "se for uma placa RAID, use outro disco. O disco externo não depende disso."
                                    % (dev["vendor"], dev["device"]))
    realtek = [c for c in profile.get("codecs", []) if re.search(r"Realtek|Conexant|IDT|VIA", c)]
    if realtek:
        plan["kexts"].append("AppleALC")
        plan["boot_args"].append("alcid=1")
        plan["notes"].append("Áudio %s: alcid=1 é o ponto de partida; o layout certo depende da placa." % realtek[0])
        # O build confere o layout contra o HDAConfigDefault do AppleALC baixado: nem todo codec tem layout 1
        known_cid = next((c["vendor_id"] for c in profile.get("codec_ids", []) if c["name"] == realtek[0]), "")
        named = re.search(r"Realtek ALC(\d{3,4})$", realtek[0])
        if known_cid:
            plan["codec_id"] = int(known_cid, 16)
        elif named:
            plan["codec_id"] = 0x10EC0000 | int(named.group(1), 16)
        state("Áudio", "ajuste", "%s: AppleALC; o layout certo se descobre testando os que o kext traz." % realtek[0])
    elif any(d["class"].startswith("0403") for d in pci):
        plan["warnings"].append("Áudio sem codec identificado no perfil; AppleALC não incluído.")
        state("Áudio", "sem_registro", "Controladora de áudio sem codec identificado no perfil. Alternativa: áudio USB.")

    # Demais kexts, CPU e USB
    if key != "amd":
        plan["kexts"] += ["SMCProcessor", "SMCSuperIO"]
    if key == "amd":
        # Dortania (ktext): obrigatório em AMD a partir do 12.3 e inofensivo antes; evita panic ao atualizar o macOS depois
        plan["kexts"].append("AppleMCEReporterDisabler")
    if laptop:
        # ECEnabler: lê campos do EC com mais de 8 bits, que é o que quase sempre impede a bateria de aparecer
        plan["kexts"] += ["SMCBatteryManager", "ECEnabler", "VoodooPS2Controller"]
        plan["warnings"].append("Laptop: teclado PS/2 coberto; trackpad I2C, brilho e bateria podem exigir SSDTs próprios.")
        inputs = profile.get("input")
        ps2_kbd = inputs is None or any(i["bus"] == "0011" and "keyboard" in i["name"].lower() for i in inputs)
        if not ps2_kbd:
            plan["warnings"].append("Nenhum teclado PS/2 (i8042) no perfil: o teclado interno pode não funcionar; leve teclado USB.")
        state("Teclado", "ok" if ps2_kbd else "sem_registro",
              "Teclado interno PS/2 pelo VoodooPS2." if ps2_kbd else "Nenhum teclado PS/2 no perfil. Alternativa: teclado USB.")
        plan["i2c"] = i2c_devices(profile)
        found = "; ".join("%s em %s (controladora %s), satélite %s" % (d["hid"], acpi_name(d["path"]),
                          d["ctrl_hid"] or d["ctrl_pci"] or "não identificada", d["satellite"]) for d in plan["i2c"])
        if opts["i2c_hid"]:
            plan["kexts"] += ["VoodooI2C"] + sorted({d["satellite"] for d in plan["i2c"]} or {"VoodooI2CHID"})
            if opts["i2c_mode"] != "auto":
                # boot-arg lido pelo VoodooI2CDeviceNub: ignora a interrupção por GPIO e deixa o satélite consultar o aparelho
                plan["boot_args"].append("-vi2c-force-polling")
            plan["notes"].append("Trackpad I2C: %s. VoodooI2C incluído em modo %s." % (found or "nenhum no perfil; VoodooI2CHID por padrão",
                                 {"polling": "polling (o mais conservador)", "polling-gpio": "polling com o driver de GPIO ativo",
                                  "auto": "interrupção (GPIO ou APIC, o driver decide)"}[opts["i2c_mode"]]))
            if plan["i2c"]:
                i2c_acpi(plan, profile, opts)
        elif plan["i2c"]:
            plan["notes"].append("Trackpad I2C detectado: %s. Ainda não incluído; gere de novo com --i2c-hid para testar." % found)
        if plan["i2c"]:
            state("Trackpad", "ajuste", "Trackpad I2C (%s): %s. Alternativa: mouse USB." % (
                found, "VoodooI2C incluído" if opts["i2c_hid"] else "VoodooI2C opcional (--i2c-hid)"))
        plan["minimum"].append("teclado e mouse USB na primeira instalação")
    for hub_pci in sorted(set(h["pci"] for h in profile.get("usb_hubs", []))):
        ports = sum(int(h["maxchild"] or 0) for h in profile["usb_hubs"] if h["pci"] == hub_pci)
        if ports > 15:
            plan["warnings"].append("Controladora USB %s tem %d portas (limite do macOS: 15): mapear antes do macOS 11.3+." % (hub_pci, ports))
    plan["notes"] += usb_summary(profile)
    if profile.get("timezone"):
        plan["notes"].append("Fuso horário do Linux: %s. O macOS instalado começa no fuso da Califórnia; para acertar: "
                             "sudo systemsetup -settimezone %s" % (profile["timezone"], profile["timezone"]))
    if profile.get("rtc_local"):
        plan["warnings"].append("O relógio da placa está em hora local (costume do Windows). O macOS grava UTC nele: em dual boot a "
                                "hora de um dos sistemas vai aparecer errada até os dois usarem o mesmo padrão.")
    if opts["hide_nvme"]:
        # class-code FFFFFFFF: o IONVMeFamily casa por IOPCIClassMatch e deixa de assumir o disco interno
        for dev in pci:
            if dev["class"].startswith("0108"):
                path = oc_path(dev)
                if path:
                    plan["props"][path] = {"class-code": bytes.fromhex("FFFFFFFF")}
                    plan["notes"].append("NVMe interno %s:%s escondido do macOS em %s." % (dev["vendor"], dev["device"], path))
                else:
                    plan["refuse"].append("--hide-nvme pedido, mas o perfil não tem a cadeia PCI do NVMe (collect antigo). O gerador "
                                          "não diz que escondeu o disco interno sem ter como: recolete o perfil ou gere sem --hide-nvme.")
    if key == "amd":
        plan["bios"] += ["Desligar Secure Boot e Fast Boot (e CSM, se existir)",
                         "Se existir: desligar IOMMU e ligar Above 4G Decoding; sem a opção, o boot-arg npci=0x3000 é a alternativa",
                         "SVM pode ficar ligado; CFG Lock e VT-d não existem em AMD"]
    else:
        plan["bios"] += ["Desligar Secure Boot, Fast Boot e CSM", "Ligar XHCI Hand-off e, se existir, Above 4G Decoding",
                         "Desligar CFG Lock (se a opção existir)", "Desligar VT-d (o config usa DisableIoMapper como alternativa)"]
    if profile.get("secure_boot"):
        plan["warnings"].append("Secure Boot está LIGADO nesta máquina: o OpenCore não inicia até desligar no setup.")
    if not profile.get("uefi", True):
        plan["warnings"].append("A máquina coletada está em modo BIOS/CSM: o boot pelo OpenCore precisa de UEFI.")
    if cpu.get("avx2") is False:
        os_max = min(os_max, 12.0)
        plan["notes"].append("Sem AVX2: limite no macOS 12 Monterey.")
    plan["os_min"], plan["os_max"] = os_min, os_max
    plan["oses"] = [row for row in OS_TABLE if os_min <= row[1] <= os_max]
    if not plan["oses"]:
        # A placa de vídeo pede um macOS mais novo do que as regras da CPU cobrem: vale a faixa da CPU
        plan["oses"] = [row for row in OS_TABLE if cpu_range[0] <= row[1] <= cpu_range[1]] or [OS_TABLE[0]]
        state("Vídeo", "ajuste", "A placa tem driver a partir do macOS %s e as regras desta CPU vão até o %s: nas versões "
              "oferecidas o vídeo pode ficar sem aceleração." % (os_min, cpu_range[1]))
        plan["os_min"], plan["os_max"] = plan["oses"][0][1], plan["oses"][-1][1]
    plan["default_os"] = next((r[0] for r in plan["oses"] if r[0] == "catalina"), plan["oses"][-1][0] if plan["oses"] else "")
    seen = []
    for kext in plan["kexts"]:
        if kext not in seen:
            seen.append(kext)
    plan["kexts"] = sorted(seen, key=KEXT_ORDER.index)
    plan["mode"] = "minimo" if plan["minimum"] or plan.get("platform_needed") else "completo"
    return plan


def net_rules():
    """NET_TABLE mais as linhas de fzmac_ids.json (se existir ao lado do script); as do arquivo valem primeiro."""
    extra = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fzmac_ids.json")
    rows = []
    if os.path.isfile(extra):
        try:
            with open(extra, encoding="utf-8") as handle:
                rows = [tuple(row) for row in json.load(handle) if len(row) == 5]
        except (OSError, ValueError) as error:
            sys.stderr.write("AVISO: fzmac_ids.json ignorado (%s).\n" % error)
    return rows + NET_TABLE


def net_lookup(rules, cls, vendor, device):
    for row_cls, ids, status, text, source in rules:
        if cls.startswith(row_cls) and ("%s:%s" % (vendor, device) in ids.split() or vendor + ":*" in ids.split()):
            return status, text, FONTES.get(source, source)
    return None


def net_report(plan, profile):
    """Uma linha por placa de rede, Wi-Fi e Bluetooth: situação, o que fazer e a fonte. Nada aqui bloqueia."""
    rules = net_rules()
    lines = plan.setdefault("components", [])
    native = False
    for dev in profile.get("pci", []):
        kind = {"0200": "Ethernet", "0280": "Wi-Fi"}.get(dev["class"][:4])
        if not kind:
            continue
        ident = "%s:%s" % (dev["vendor"], dev["device"])
        if kind == "Wi-Fi" and ident in RTW88_IDS:
            plan["rtw88"] = ident  # o build inclui o AirPort_RTW88 e a pilha antiga quando o macOS é o Sonoma ou o Sequoia
        kext = next((k for k, ids in ETH_KEXTS.items() if ident in ids), None)
        hit = net_lookup(rules, dev["class"], dev["vendor"], dev["device"])
        if kext:
            lines.append("%s %s: com kext. %s incluído." % (kind, ident, kext))
        elif hit:
            lines.append("%s %s: %s. %s [fonte: %s]" % (kind, ident, hit[0], hit[1], hit[2]))
            native = native or (kind == "Ethernet" and hit[0] == "nativo")
        else:
            lines.append("%s %s: ainda sem registro. Não há driver conhecido nesta tabela; a rede do perfil mínimo é um "
                         "adaptador USB. Se funcionar ou falhar, conte para a tabela crescer." % (kind, ident))
    for dev in profile.get("usb_devices", []):
        vendor = dev.get("id", ":").split(":")[0]
        if dev.get("id") in RTWLANU:
            lines.append("Wi-Fi USB %s: %s" % (dev["id"], USB_WIFI_TEXT))
        elif dev.get("id") in RTKBT_IDS:
            plan["rtkbt"] = dev["id"]
            lines.append("Bluetooth USB %s (%s): com kext do macOS 12 em diante. RealtekBluetoothFirmware 1.0.2 e BlueToolFixup "
                         "incluídos pelo gerador. [fonte: %s]" % (dev["id"], "interno" if dev.get("removable") == "fixed"
                                                                 else "externo", RTKBT_BASE.split("/EFI/")[0]))
        elif vendor in USB_BT and (vendor in ("8087", "0a12") or "bluetooth" in dev.get("product", "").lower()):
            lines.append("Bluetooth USB %s (%s): %s. %s" % (dev["id"], "interno" if dev.get("removable") == "fixed" else "externo",
                                                           USB_BT[vendor][0], USB_BT[vendor][1]))
        elif "bluetooth" in dev.get("product", "").lower():
            lines.append("Bluetooth USB %s: ainda sem registro." % dev["id"])
    plan["components"] = ["%s%s" % (line, " (%d iguais)" % lines.count(line) if lines.count(line) > 1 else "")
                          for index, line in enumerate(lines) if line not in lines[:index]]
    return native


def net_verify(plan, profile, kexts_dir):
    """No build: confere cada placa contra o IOPCIMatch do kext de rede que foi baixado (a tabela é só um retrato)."""
    for kext in ETH_KEXTS:
        plist = os.path.join(kexts_dir, kext + ".kext", "Contents", "Info.plist")
        if kext not in plan["kexts"] or not os.path.isfile(plist):
            continue
        with open(plist, "rb") as handle:
            info = plistlib.load(handle)
        ids = set()
        for item in info.get("IOKitPersonalities", {}).values():
            for spec in (str(item.get("IOPCIMatch", "")) + " " + str(item.get("IOPCIPrimaryMatch", ""))).split():
                value = int(spec.split("&")[0], 16)
                ids.add("%04x:%04x" % (value & 0xFFFF, value >> 16))
        for dev in profile.get("pci", []):
            ident = "%s:%s" % (dev["vendor"], dev["device"])
            if dev["class"].startswith("0200") and ident in ETH_KEXTS[kext] and ident not in ids:
                print("  AVISO: %s %s não lista %s no Info.plist; a placa pode ficar sem driver." % (kext, info.get("CFBundleVersion", "?"), ident))


def print_plan(profile, plan):
    print("  Máquina:   %s %s" % (profile.get("vendor", ""), profile.get("product", "")))
    print("  CPU:       %s (%d núcleos)" % (plan["cpu_name"], profile["cpu"]["cores"]))
    print("  Plataforma: %s  |  %s" % (plan.get("platform", "ainda sem regra no gerador"), "laptop" if plan["laptop"] else "desktop"))
    print("  Vídeo:     %s" % plan["graphics"])
    print("  SMBIOS:    %s" % plan.get("smbios", "-"))
    print("  macOS:     %s" % (", ".join(r[2] for r in plan["oses"]) or "nenhum"))
    print("  Kexts:     %s" % ", ".join(plan["kexts"]))
    print("  SSDTs:     %s" % ", ".join(plan["ssdt"] + sorted(plan.get("raw_ssdt", {})) or ["-"]))
    print("  boot-args: %s" % " ".join(plan["boot_args"]))
    for item in plan.get("components", []):
        print("  Componente: %s" % item)
    print("  Situação por componente:")
    width = max(len(text) for text in STATES.values())
    for component, kind, text in plan["status"]:
        print("    [%s] %s: %s" % (STATES[kind].ljust(width), component, text))
    for title, key in (("Observação", "notes"), ("Atenção", "warnings"), ("Fora das tabelas", "unknown"),
                       ("Limite do vídeo básico", "degraded"), ("Falta coletar", "needs"), ("Proteção de dados", "refuse")):
        for item in plan[key]:
            print("  %s: %s" % (title, item))
    if plan["bios"]:
        print("  BIOS antes de bootar:")
        for item in plan["bios"]:
            print("    - %s" % item)
    print("  Perfil mínimo, sempre disponível: %s." % MINIMUM)
    if plan.get("platform_needed"):
        print("  Dá para tentar: sim. Falta uma escolha: --platform com a plataforma conhecida mais parecida (%s),"
              % ", ".join(name for name, _ in plan["platforms"]))
        print("                  uma EFI própria, ou enviar este perfil ao projeto.")
    elif any(c == "Processador" and k == "sem_registro" for c, k, _ in plan["status"]):
        print("  Dá para tentar: sim, como tentativa. O processador ainda não tem registro; o gerador usa as regras mais próximas%s."
              % ("" if not plan["minimum"] else " e o perfil mínimo: " + "; ".join(plan["minimum"])))
    elif plan["minimum"]:
        print("  Dá para tentar: sim. O gerador usa o que tem driver e cobre o resto com o perfil mínimo: %s."
              % "; ".join(plan["minimum"]))
    else:
        print("  Dá para tentar: sim. Todos os componentes principais têm caminho conhecido.")


# ---------------------------------------------------------------- componentes
def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fresh(path, ttl):
    return os.path.exists(path) and os.path.getsize(path) > 0 and (ttl is None or time.time() - os.path.getmtime(path) < ttl)


def http_get(url, timeout=60):
    headers = dict(UA)
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as response:
        return response.geturl(), response.read()


# Driver de HFS+ (usado para ler a imagem do recovery). "open" = OpenHfsPlus.efi, que vem no OpenCore.
# "apple" = HfsPlus.efi da Apple, baixado do repositório OcBinaryData do Acidanthera; o guia Dortania o lista
# como obrigatório (ktext.md). Medido em máquina virtual em 13/11/2026 com o recovery do Catalina: a leitura do
# kernel levou 3 s com o da Apple; no hardware real, com o OpenHfsPlus, levou 212 s.
HFSPLUS_URL = "https://github.com/acidanthera/OcBinaryData/raw/master/Drivers/HfsPlus.efi"
HFSPLUS_SHA256 = "a55b5fff36578864ba6792c4c6369c71f6f35b61dd5a853ddf8583cd36c31d8f"  # conferido em 13/11/2026


def driver_names(opts):
    return ["HfsPlus.efi" if d == "OpenHfsPlus.efi" and opts["hfs"] == "apple" else d for d in DRIVERS]


def fetch(url, dest, ttl=None):
    """ttl=None: arquivo versionado pelo nome (zip de release), vale para sempre. Com ttl: conteúdo que muda na mesma URL."""
    if fresh(dest, ttl):
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        request = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(request, timeout=120) as response, open(dest + ".part", "wb") as out:
            shutil.copyfileobj(response, out)
    except OSError as error:  # URLError, timeout e afins
        if fresh(dest, None):
            print("  AVISO: sem rede para atualizar %s (%s); usando a cópia em cache." % (os.path.basename(dest), error))
            return dest
        raise SystemExit("download falhou: %s (%s)" % (url, error))
    os.replace(dest + ".part", dest)
    return dest


def release_info(repo):
    """Última release: API do GitHub e, se ela negar (60 req/h por IP sem token), as páginas públicas de release."""
    try:
        data = json.loads(http_get("https://api.github.com/repos/%s/releases/latest" % repo)[1])
        return {"tag_name": data["tag_name"],
                "assets": [{"name": a["name"], "browser_download_url": a["browser_download_url"]} for a in data["assets"]]}
    except (OSError, KeyError, ValueError):
        final = http_get("https://github.com/%s/releases/latest" % repo)[0]
        match = re.search(r"github\.com/([^/]+/[^/]+)/releases/tag/([^/?#]+)", final)
        if not match:
            raise SystemExit("não achei a última release de %s" % repo)
        real, tag = match.groups()  # o repositório pode ter sido renomeado: vale o destino do redirect
        html = http_get("https://github.com/%s/releases/expanded_assets/%s" % (real, tag))[1].decode(errors="replace")
        names = re.findall(r'href="/%s/releases/download/%s/([^"]+)"' % (re.escape(real), re.escape(tag)), html)
        return {"tag_name": tag, "assets": [{"name": n, "browser_download_url": "https://github.com/%s/releases/download/%s/%s"
                                             % (real, tag, n)} for n in names]}


def latest_asset(repo, pattern, cache, debug=False):
    tag_file = os.path.join(cache, "release-%s.json" % repo.replace("/", "_"))
    if not fresh(tag_file, CACHE_TTL):
        try:
            data = release_info(repo)
            os.makedirs(cache, exist_ok=True)
            with open(tag_file, "w") as out:
                json.dump(data, out)
        except (OSError, SystemExit) as error:
            if not fresh(tag_file, None):
                raise SystemExit("sem dados da release de %s: %s" % (repo, error))
            print("  AVISO: não deu para consultar %s; usando a release em cache." % repo)
    with open(tag_file) as handle:
        data = json.load(handle)
    for asset in data["assets"]:
        name = asset["name"]
        if pattern in name and name.endswith(".zip") and "DEBUG" not in name:
            if debug and any(a["name"] == name.replace("RELEASE", "DEBUG") for a in data["assets"]):
                name = name.replace("RELEASE", "DEBUG")
                return data["tag_name"], asset["browser_download_url"].replace("RELEASE", "DEBUG"), name
            return data["tag_name"], asset["browser_download_url"], name
    raise SystemExit("release de %s sem asset '%s'" % (repo, pattern))


def extract(zip_path, dest):
    if not os.path.isdir(dest):
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(dest)
    return dest


def get_opencore(cache, debug=False):
    tag, url, name = latest_asset(OC_REPO, "RELEASE", cache, debug)
    return tag, extract(fetch(url, os.path.join(cache, name)), os.path.join(cache, "oc-" + name[9:-4]))


def find_kext(root, name):
    hits = [p for p in glob.glob(os.path.join(root, "**", name), recursive=True) if "/Debug/" not in p and "/__MACOSX" not in p]
    if not hits:
        raise SystemExit("%s não encontrado em %s" % (name, root))
    return sorted(hits, key=len)[0]


def copy_kexts(plan, kexts_dir, cache):
    done = {}
    for repo_key, (repo, pattern, names) in COMPONENTS.items():
        wanted = [n for n in names if n[:-5] in plan["kexts"]]
        if not wanted:
            continue
        tag, url, name = latest_asset(repo, pattern, cache)
        root = extract(fetch(url, os.path.join(cache, name)), os.path.join(cache, "k-" + name[:-4]))
        for kext in wanted:
            shutil.copytree(find_kext(root, kext), os.path.join(kexts_dir, kext))
            done[kext[:-5]] = tag
    for kext, (url, digest) in DIRECT.items():
        if kext in plan["kexts"]:
            zip_path = fetch(url, os.path.join(cache, kext + ".zip"))
            if sha256(zip_path) != digest:
                raise SystemExit("%s: SHA-256 diferente do esperado; download recusado." % kext)
            root = extract(zip_path, os.path.join(cache, "k-" + kext))
            shutil.copytree(find_kext(root, kext + ".kext"), os.path.join(kexts_dir, kext + ".kext"))
            done[kext] = "sha256:" + digest[:16]
    return done


def realtek_wireless(plan, version):
    """Wi-Fi AirPort_RTW88 e Bluetooth RealtekBluetoothFirmware só nas versões que os drivers cobrem."""
    added = []
    if plan.get("rtw88") and version >= RTW88_MIN_OS:
        added += RTW88_KEXTS
    elif plan.get("rtw88"):
        plan["notes"].append("Wi-Fi %s: o AirPort_RTW88 pede o Sonoma 14.4 ou mais novo; neste macOS fica de fora." % plan["rtw88"])
    if plan.get("rtkbt") and version >= RTKBT_MIN_OS:
        added += ["RealtekBluetoothFirmware", "BlueToolFixup"]
    elif plan.get("rtkbt"):
        plan["notes"].append("Bluetooth %s: o BlueToolFixup pede o macOS 12 ou mais novo; neste macOS fica de fora." % plan["rtkbt"])
    if added:
        plan["kexts"] = sorted(set(plan["kexts"]) | set(added), key=KEXT_ORDER.index)
    return added


def copy_realtek(plan, kexts_dir, cache, done):
    """AirPort_RTW88 e a pilha antiga saem da pasta "Sonoma - Tahoe" da release; o Bluetooth, da cópia fixada por SHA-256."""
    if "AirPort_RTW88" in plan["kexts"]:
        tag, url, name = latest_asset(RTW88_REPO, "Airport", cache)
        root = extract(fetch(url, os.path.join(cache, name)), os.path.join(cache, "k-" + name[:-4]))
        sonoma = [d for d in glob.glob(os.path.join(root, "**", "*Sonoma*"), recursive=True)
                  if os.path.isdir(d) and "__MACOSX" not in d]
        if not sonoma:
            raise SystemExit("release %s de %s sem a pasta do Sonoma em diante" % (tag, RTW88_REPO))
        for kext in RTW88_KEXTS:
            dest = os.path.join(kexts_dir, kext + ".kext")
            shutil.copytree(find_kext(sonoma[0], kext + ".kext"), dest)
            if kext == "IO80211FamilyLegacy":
                # o AirPortBrcmNIC de dentro é o driver Broadcom: sem uso aqui, e o OpenCore injetaria o PlugIn
                shutil.rmtree(os.path.join(dest, "Contents", "PlugIns"), ignore_errors=True)
            done[kext] = tag
    if "RealtekBluetoothFirmware" in plan["kexts"]:
        dest = os.path.join(kexts_dir, "RealtekBluetoothFirmware.kext", "Contents")
        for rel, digest in RTKBT_FILES.items():
            path = fetch(RTKBT_BASE + rel, os.path.join(cache, "rtkbt", rel.replace("/", "_")))
            if sha256(path) != digest:
                os.remove(path)
                raise SystemExit("RealtekBluetoothFirmware %s: SHA-256 diferente do esperado; download recusado." % rel)
            os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
            shutil.copy(path, os.path.join(dest, rel))
        os.chmod(os.path.join(dest, "MacOS", "RealtekBluetoothFirmware"), 0o755)
        done["RealtekBluetoothFirmware"] = "1.0.2 sha256:" + RTKBT_FILES["MacOS/RealtekBluetoothFirmware"][:16]
    return done


def realtek_config(cfg, plan):
    """Kernel/Block do IOSkywalkFamily do sistema, faixa de kernel da pilha antiga e NVRAM do Bluetooth."""
    if "AirPort_RTW88" in plan["kexts"]:
        names = [k + ".kext" for k in RTW88_KEXTS]
        for entry in cfg["Kernel"]["Add"]:
            if entry["BundlePath"] in names:
                entry["MinKernel"] = "23.0.0"
        cfg["Kernel"]["Block"].append({"Arch": "Any", "Comment": "fzmacinstall: pilha Wi-Fi antiga do AirPort_RTW88",
                                       "Enabled": True, "Identifier": "com.apple.iokit.IOSkywalkFamily",
                                       "MaxKernel": "", "MinKernel": "23.0.0", "Strategy": "Exclude"})
        # README do AirPort_RTW88 (OPENCORE_GUIDE.txt) e EFI do HarveyYasuo: SecureBootModel Disabled
        cfg["Misc"]["Security"]["SecureBootModel"] = "Disabled"
    if "RealtekBluetoothFirmware" in plan["kexts"]:
        nvram = cfg["NVRAM"]["Add"][APPLE_BOOT_GUID]
        nvram.update(RTKBT_NVRAM)
        delete = cfg["NVRAM"].setdefault("Delete", {}).setdefault(APPLE_BOOT_GUID, [])
        delete += [key for key in RTKBT_NVRAM if key not in delete]


def kext_bundles(kexts_dir, names):
    """(BundlePath, Info.plist) do kext e dos seus PlugIns. O OpenCore só injeta o que está listado em Kernel/Add:
    sem as entradas dos PlugIns, o VoodooPS2Controller carrega sem teclado nem trackpad."""
    found = []
    for name in names:
        top = name + ".kext"
        plugins = sorted(glob.glob(os.path.join(kexts_dir, top, "Contents", "PlugIns", "*.kext")))
        for rel in [top] + [os.path.relpath(p, kexts_dir) for p in plugins]:
            with open(os.path.join(kexts_dir, rel, "Contents", "Info.plist"), "rb") as handle:
                found.append((rel, plistlib.load(handle)))
    return found


def kext_entries(kexts_dir, names):
    bundles, seen = [], set()
    for rel, info in kext_bundles(kexts_dir, names):
        ident = info.get("CFBundleIdentifier", rel)
        if ident not in seen:  # o VoodooInput vem dentro do VoodooPS2 e do VoodooI2C: só uma cópia pode carregar
            seen.add(ident)
            bundles.append((rel, info, ident))
    ordered, placed = [], set()

    def place(item):  # dependências (OSBundleLibraries) antes de quem depende delas
        if item[2] in placed:
            return
        placed.add(item[2])
        for other in bundles:
            if other[2] in (item[1].get("OSBundleLibraries") or {}):
                place(other)
        ordered.append(item)

    for item in bundles:
        if "/" not in item[0]:  # Dortania (troubleshooting): VoodooInput vem antes do VoodooPS2 e do VoodooI2C
            for plugin in bundles:
                if plugin[0].startswith(item[0] + "/") and plugin[2] == "me.kishorprins.VoodooInput":
                    place(plugin)
        place(item)
    entries = []
    for rel, info, ident in ordered:
        executable = info.get("CFBundleExecutable", "")
        entries.append({"Arch": "Any", "BundlePath": rel, "Comment": "fzmacinstall", "Enabled": True,
                        "ExecutablePath": "Contents/MacOS/" + executable if executable else "",
                        "MaxKernel": "", "MinKernel": "", "PlistPath": "Contents/Info.plist"})
    return entries


def alc_layouts(kexts_dir, codec_id):
    """Layouts que o AppleALC baixado tem para o codec (lidos do HDAConfigDefault do próprio kext)."""
    with open(os.path.join(kexts_dir, "AppleALC.kext", "Contents", "Info.plist"), "rb") as handle:
        info = plistlib.load(handle)
    layouts = set()
    for personality in info.get("IOKitPersonalities", {}).values():
        for config in personality.get("HDAConfigDefault", []):
            if config.get("CodecID") == codec_id:
                layouts.add(config["LayoutID"])
    return sorted(layouts)


def compile_ssdt(name, dsl, acpi_dir, iasl):
    tool = iasl or shutil.which("iasl")
    if not tool:
        raise SystemExit("%s precisa ser compilado e o iasl não está instalado (pacote acpica-tools) nem veio em --iasl." % name)
    work = tempfile.mkdtemp(prefix="fzmac-ssdt-")
    source = os.path.join(work, name + ".dsl")
    with open(source, "w") as handle:
        handle.write(dsl)
    result = subprocess.run([tool, source], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode != 0 or not os.path.isfile(os.path.join(work, name + ".aml")):
        raise SystemExit("iasl falhou em %s:\n%s" % (name, result.stdout.decode(errors="replace")))
    shutil.copy(source, acpi_dir)  # o .dsl fica ao lado para auditoria; o OpenCore só carrega o que está em ACPI/Add
    shutil.copy(os.path.join(work, name + ".aml"), acpi_dir)
    shutil.rmtree(work)


def secure_boot_model(smbios, version):
    if version >= 14.0:
        return "Disabled"  # 14.4+: Default impede as atualizações
    if version <= 10.15:
        return "Default" if T2_MIN.get(smbios, 99) <= version else "Disabled"
    return "Default"


# ---------------------------------------------------------------- config.plist
def serials(smbios, oc_root, external):
    if external:
        tool = os.path.join(oc_root, "Utilities", "macserial", "macserial.linux")
        os.chmod(tool, 0o755)
        out = subprocess.run([tool, "--num", "1", "--model", smbios], stdout=subprocess.PIPE, check=True).stdout.decode()
        serial, mlb = [x.strip() for x in out.strip().splitlines()[-1].split("|")]
        return serial, mlb, True
    return "W00000000001", "M0000000000000001", False


def keep_identity(generic, source, smbios):
    """Copia serial, MLB, UUID e ROM de um config.plist já em uso. Gerar outra EFI não pode trocar a identidade do Mac:
    o Apple ID, o iCloud e o iMessage ficam presos a esses números."""
    with open(source, "rb") as handle:
        old = plistlib.load(handle)["PlatformInfo"]["Generic"]
    if old.get("SystemProductName") != smbios:
        print("  AVISO: a EFI em uso é %s e esta é %s; o número de série antigo não vale para outro modelo, então foi gerado um novo."
              % (old.get("SystemProductName"), smbios))
        return False
    for key in ("MLB", "ROM", "SystemSerialNumber", "SystemUUID"):
        generic[key] = old[key]
    print("  Identidade mantida de %s (serial %s)." % (source, old["SystemSerialNumber"]))
    return True


def video_tool(name, boot_args):
    """Entrada do menu do OpenCore que troca os boot-args só para o boot seguinte. Usa o shell UEFI que já vai na EFI
    (comando setvar). Vale uma vez: ao iniciar, o OpenCore apaga e regrava os boot-args do config.plist (NVRAM/Delete e Add)."""
    data = (" ".join(boot_args).encode("ascii") + b"\0").hex().upper()
    return {"Arguments": "fz -nomap -noversion -exit setvar boot-args -guid %s -bs -rt -nv =H%s" % (APPLE_BOOT_GUID, data),
            "Auxiliary": False, "Comment": "fzmacinstall: video", "Enabled": True, "Flavour": "Auto",
            "FullNvramAccess": False, "Name": name, "Path": "OpenShell.efi", "RealPath": False, "TextMode": False}


def video_menu(plan, tools, mode):
    """Driver primeiro, vídeo básico como rede de segurança, sem prender o usuário em tela preta."""
    if plan.get("fb_only"):
        return ""  # não há driver para ligar ou desligar: o vídeo já é o básico
    if mode == "auto":
        mode = "tentativa" if (plan.get("video") or {}).get("confianca") == "incerta" else "driver"
    basic = [arg for arg in BASIC_VIDEO_ARGS if arg not in plan["boot_args"]]
    if mode == "driver":
        tools.insert(0, video_tool("Video basico (so neste boot; depois escolha o macOS)", plan["boot_args"] + basic))
    else:
        with_driver = list(plan["boot_args"])
        plan["boot_args"] = plan["boot_args"] + basic
        if mode == "tentativa":
            tools.insert(0, video_tool("Tentar driver de video (so neste boot; depois escolha o macOS)", with_driver))
    return mode


def build_config(sample, plan, profile, kexts_dir, efi_oc, oc_root, os_key, external, opts=None):
    opts = dict(DEFAULT_OPTS, **(opts or {}))
    with open(sample, "rb") as handle:
        cfg = plistlib.load(handle)
    for key in [k for k in cfg if k.startswith("#")]:
        del cfg[key]
    version = next(r[1] for r in OS_TABLE if r[0] == os_key)
    # ACPI
    cfg["ACPI"]["Add"] = [{"Comment": name, "Enabled": True, "Path": name + ".aml"} for name in plan["ssdt"]]
    cfg["ACPI"]["Delete"] = []
    patch_tpl = cfg["ACPI"]["Patch"][0] if cfg["ACPI"]["Patch"] else {
        "Base": "", "BaseSkip": 0, "Comment": "", "Count": 0, "Enabled": True, "Find": b"",
        "Limit": 0, "Mask": b"", "OemTableId": b"", "Replace": b"", "ReplaceMask": b"",
        "Skip": 0, "TableLength": 0, "TableSignature": b""}
    patch_keys = dict(patch_tpl, Enabled=True, Count=1, Base="", BaseSkip=0, Limit=0, Skip=0, Mask=b"", ReplaceMask=b"")
    cfg["ACPI"]["Patch"] = [dict(patch_keys, Comment=item["Comment"], Find=bytes.fromhex(item["Find"]),
                                 Replace=bytes.fromhex(item["Replace"]), TableSignature=bytes.fromhex(item["TableSignature"]),
                                 OemTableId=bytes.fromhex(item["OemTableId"]), TableLength=item["TableLength"])
                            for item in plan.get("acpi_patches", [])]
    if opts["xosi"]:  # valores da tabela "Change _OSI to XOSI" do guia de laptop da Dortania
        cfg["ACPI"]["Patch"].append({"Base": "", "BaseSkip": 0, "Comment": "fzmacinstall: _OSI -> XOSI (Dortania)", "Count": 0,
                                     "Enabled": True, "Find": bytes.fromhex("5f4f5349"), "Limit": 0, "Mask": b"", "OemTableId": b"",
                                     "Replace": bytes.fromhex("584f5349"), "ReplaceMask": b"", "Skip": 0, "TableLength": 0,
                                     "TableSignature": b""})
    # Booter
    quirks = cfg["Booter"]["Quirks"]
    quirks.update({"AvoidRuntimeDefrag": True, "DevirtualiseMmio": False, "EnableSafeModeSlide": True,
                   "EnableWriteUnprotector": True, "ProtectUefiServices": False, "ProvideCustomSlide": True,
                   "RebuildAppleMemoryMap": False, "SetupVirtualMap": True, "SyncRuntimePermissions": False})
    if plan.get("key") == "comet":
        quirks.update({"DevirtualiseMmio": True, "EnableWriteUnprotector": False, "ProtectUefiServices": True,
                       "RebuildAppleMemoryMap": True, "SetupVirtualMap": False, "SyncRuntimePermissions": True})
    elif plan.get("key") == "coffee" and plan["laptop"]:
        quirks.update({"EnableWriteUnprotector": False, "RebuildAppleMemoryMap": True, "SyncRuntimePermissions": True})
    elif plan.get("key") == "coffee":
        quirks.update({"DevirtualiseMmio": True, "EnableWriteUnprotector": False, "ProtectUefiServices": True,
                       "RebuildAppleMemoryMap": True, "SyncRuntimePermissions": True})
    elif plan.get("key") == "amd":
        # em FX/Jaguar o padrão A (tabela Zen) dá lugar ao conjunto que o guia indica para a família; B e C seguem valendo
        quirks.update(BOOTER_AMD[plan.get("booter", "A") if opts["booter"] == "A" else opts["booter"]])
    if opts["force_exit_bs"]:
        quirks["ForceExitBootServices"] = True
    else:
        quirks["ForceExitBootServices"] = False
    if opts["max_slide"]:
        # OpenCore, Configuration (ProvideMaxSlide): corta o sorteio da posição do kernel acima deste valor.
        quirks["ProvideMaxSlide"] = opts["max_slide"]
    # DeviceProperties
    cfg["DeviceProperties"]["Add"] = plan["props"]
    cfg["DeviceProperties"]["Delete"] = {}
    # Kernel
    cfg["Kernel"]["Add"] = kext_entries(kexts_dir, plan["kexts"])
    cfg["Kernel"]["Block"] = []
    cfg["Kernel"]["Force"] = []
    cfg["Kernel"]["Patch"] = []
    kq = cfg["Kernel"]["Quirks"]
    kq.update({"AppleCpuPmCfgLock": False, "AppleXcpmCfgLock": False, "DisableIoMapper": True,
               "DisableLinkeditJettison": True, "PanicNoKextDump": True, "PowerTimeoutKernelPanic": True,
               "ProvideCurrentCpuInfo": False, "XhciPortLimit": version < 11.0})
    if plan.get("key") == "amd":
        kq["ProvideCurrentCpuInfo"] = True
        kq["DisableIoMapper"] = False
        cfg["Kernel"]["Emulate"]["DummyPowerManagement"] = True
    elif plan.get("key"):
        kq[INTEL[plan["key"]]["cfg"]] = True
    # Misc
    misc = cfg["Misc"]
    misc["Boot"].update({"HideAuxiliary": False, "PickerMode": "Builtin", "PollAppleHotKeys": True,
                         "ShowPicker": True, "Timeout": 0})
    misc["Debug"].update({"AppleDebug": True, "ApplePanic": True, "DisableWatchDog": True, "Target": 67})
    misc["Security"].update({"AllowSetDefault": True, "BlacklistAppleUpdate": True, "DmgLoading": "Signed",
                             "ExposeSensitiveData": 6, "ScanPolicy": 0, "Vault": "Optional",
                             "SecureBootModel": secure_boot_model(plan["smbios"], version)})
    realtek_config(cfg, plan)
    misc["Entries"] = []
    misc["Tools"] = [t for t in misc["Tools"] if t["Path"] == "OpenShell.efi"]
    for tool in misc["Tools"]:
        tool["Enabled"] = True
    # NVRAM
    nvram = cfg["NVRAM"]["Add"]["7C436110-AB2A-4BBB-A880-FE41995C9F82"]
    if "AppleALC" in plan["kexts"] and plan.get("codec_id"):
        plan["alc_layouts"] = alc_layouts(kexts_dir, plan["codec_id"])
        if plan["alc_layouts"] and 1 not in plan["alc_layouts"]:
            first = "alcid=%d" % plan["alc_layouts"][0]
            plan["boot_args"] = [first if arg.startswith("alcid=") else arg for arg in plan["boot_args"]]
            plan["notes"].append("AppleALC não tem layout 1 para este codec: usando %s; válidos: %s."
                                 % (first, ", ".join(str(x) for x in plan["alc_layouts"])))
    plan["video_menu"] = video_menu(plan, misc["Tools"], opts["video"])
    nvram["boot-args"] = " ".join(plan["boot_args"])
    nvram["prev-lang:kbd"] = opts["lang"].encode()
    cfg["NVRAM"]["WriteFlash"] = True
    # PlatformInfo
    serial, mlb, real_serial = serials(plan["smbios"], oc_root, external)
    mac = next((n["mac"] for n in profile.get("nics", []) if n.get("mac", "").count(":") == 5), "")
    rom = bytes.fromhex(mac.replace(":", "")) if mac else os.urandom(6)
    generic = cfg["PlatformInfo"]["Generic"]
    generic.update({"MLB": mlb, "ROM": rom, "SpoofVendor": True, "SystemProductName": plan["smbios"],
                    "SystemSerialNumber": serial, "SystemUUID": str(uuid.uuid4()).upper()})
    identity = opts.get("identity_from") or os.environ.get("FZ_IDENTITY_FROM", "")
    if identity:
        real_serial = keep_identity(generic, identity, plan["smbios"]) or real_serial
    cfg["PlatformInfo"]["Automatic"] = True
    # UEFI
    template = {"Arguments": "", "Comment": "", "Enabled": True, "LoadEarly": False, "HideVerbose": False}
    cfg["UEFI"]["Drivers"] = [dict(template, Path=d) for d in driver_names(opts)]
    cfg["UEFI"]["ConnectDrivers"] = True
    cfg["UEFI"]["Output"]["ProvideConsoleGop"] = True
    cfg["UEFI"]["Quirks"]["RequestBootVarRouting"] = True
    # guias de laptop da Dortania: firmware sem XHCI hand-off; --release-usb off serve para testar sem o quirk
    cfg["UEFI"]["Quirks"]["ReleaseUsbOwnership"] = {"on": True, "off": False}.get(opts["release_usb"], plan["laptop"])
    if version in APFS_MIN:
        cfg["UEFI"]["APFS"]["MinVersion"], cfg["UEFI"]["APFS"]["MinDate"] = APFS_MIN[version]
    # Patches AMD
    if plan.get("key") == "amd":
        amd_patches(cfg, profile, efi_oc, opts["amd_pat"])
    with open(os.path.join(efi_oc, "config.plist"), "wb") as handle:
        plistlib.dump(cfg, handle)
    return real_serial


def amd_patches(cfg, profile, efi_oc, pat="algrey"):
    cache = os.environ.get("FZ_AMD_PATCHES")
    if not cache or not os.path.exists(cache):
        raise SystemExit("patches do AMD Vanilla não disponíveis.")
    with open(cache, "rb") as handle:
        patches = plistlib.load(handle)
    entries = patches["Kernel"]["Patch"]
    cores = profile["cpu"]["cores"]
    for entry in entries:
        if "cpuid_cores_per_package" in entry.get("Comment", ""):
            data = bytearray(entry["Replace"])
            data[1] = cores
            entry["Replace"] = bytes(data)
        if "fix pat" in entry.get("Comment", "").lower():  # só um dos dois "fix PAT" fica ligado
            entry["Enabled"] = entry["Comment"].lower().startswith("shaneee") == (pat == "shaneee")
    cfg["Kernel"]["Patch"] = entries


# ---------------------------------------------------------------- build
def hide_own_loader(source, efi):
    """A release do OpenCore traz EFI/BOOT/.contentVisibility e EFI/OC/.contentVisibility com "Disabled"."""
    for sub_dir in ("BOOT", "OC"):
        for name in (".contentVisibility", ".contentFlavour"):
            origin = os.path.join(source, sub_dir, name)
            if os.path.isfile(origin):
                shutil.copy(origin, os.path.join(efi, sub_dir, name))
    target = os.path.join(efi, "BOOT", ".contentVisibility")
    if not os.path.isfile(target):
        with open(target, "w") as handle:
            handle.write("Disabled")


def own_loader_hidden(efi):
    try:
        with open(os.path.join(efi, "BOOT", ".contentVisibility")) as handle:
            return handle.read().strip() == "Disabled"
    except OSError:
        return False


def build(profile, plan, os_key, out, cache, external, opts=None):
    opts = dict(DEFAULT_OPTS, **(opts or {}))
    if plan["refuse"]:
        raise SystemExit("EFI não gerada, para proteger os seus dados:\n  " + "\n  ".join(plan["refuse"]))
    if plan.get("platform_needed"):
        raise SystemExit("Falta uma escolha para gerar a EFI: o gerador ainda não tem regra para esta CPU.\n"
                         "  Para tentar com as regras de uma plataforma conhecida: --platform %s\n"
                         "  Outros caminhos: EFI própria (opção 4 do instalador) ou enviar o perfil ao projeto."
                         % "|".join(name for name, _ in plan["platforms"]))
    if os_key not in [r[0] for r in OS_TABLE]:
        raise SystemExit("--os '%s' não existe. Opções: %s" % (os_key, ", ".join(r[0] for r in OS_TABLE)))
    if os_key not in [r[0] for r in plan["oses"]]:
        print("  AVISO: %s fica fora da faixa que as regras cobrem para este hardware (%s). Gerando mesmo assim, como tentativa."
              % (os_key, ", ".join(r[0] for r in plan["oses"])))
    version = next(r[1] for r in OS_TABLE if r[0] == os_key)
    if plan.get("key") == "amd" and plan["smbios"] == "MacPro7,1" and version < 10.15:
        plan["smbios"] = "iMacPro1,1"  # Dortania: MacPro7,1 só existe do Catalina em diante
    if opts["smbios"]:
        plan["smbios"] = opts["smbios"]  # teste A/B explícito; o padrão das regras não muda
    plan["boot_args"] += [arg for arg in opts["boot_arg"] if arg not in plan["boot_args"]]
    tag, oc_root = get_opencore(cache, opts["oc_debug"])
    if os.path.exists(out):
        # Nunca apagar pasta que não seja deste gerador: --out apontado para uma ESP montada destruiria outro bootloader
        if os.path.ismount(out) or (os.listdir(out) and not os.path.exists(os.path.join(out, MARKER))):
            raise SystemExit("--out '%s' já existe e não é uma saída deste gerador; use uma pasta nova e copie a EFI depois." % out)
        shutil.rmtree(out)
    efi = os.path.join(out, "EFI")
    source = os.path.join(oc_root, "X64", "EFI")
    os.makedirs(os.path.join(efi, "BOOT"))
    open(os.path.join(out, MARKER), "w").close()
    shutil.copy(os.path.join(source, "BOOT", "BOOTx64.efi"), os.path.join(efi, "BOOT", "BOOTx64.efi"))
    oc_dir = os.path.join(efi, "OC")
    for sub in ("ACPI", "Drivers", "Kexts", "Tools"):
        os.makedirs(os.path.join(oc_dir, sub))
    shutil.copy(os.path.join(source, "OC", "OpenCore.efi"), oc_dir)
    hide_own_loader(source, efi)
    for driver in driver_names(opts):
        if driver == "HfsPlus.efi":
            path = fetch(HFSPLUS_URL, os.path.join(cache, "drivers", driver), CACHE_TTL)
            if sha256(path) != HFSPLUS_SHA256:
                os.remove(path)
                raise SystemExit("HfsPlus.efi baixado não confere com o resumo esperado; gere de novo ou use --hfs open.")
            shutil.copy(path, os.path.join(oc_dir, "Drivers"))
            continue
        shutil.copy(os.path.join(source, "OC", "Drivers", driver), os.path.join(oc_dir, "Drivers"))
    shutil.copy(os.path.join(source, "OC", "Tools", "OpenShell.efi"), os.path.join(oc_dir, "Tools"))
    for name in plan["ssdt"]:
        shutil.copy(fetch(SSDT_URL % name, os.path.join(cache, "ssdt", name + ".aml")), os.path.join(oc_dir, "ACPI"))
    for name, dsl in plan.get("gen_ssdt", {}).items():
        compile_ssdt(name, dsl, os.path.join(oc_dir, "ACPI"), opts["iasl"])
        plan["ssdt"].append(name)
    for name, item in plan.get("raw_ssdt", {}).items():  # já montados em AML; o .dsl vai junto só para leitura
        with open(os.path.join(oc_dir, "ACPI", name + ".aml"), "wb") as handle:
            handle.write(bytes.fromhex(item["aml"]))
        with open(os.path.join(oc_dir, "ACPI", name + ".dsl"), "w") as handle:
            handle.write(item["dsl"])
        plan["ssdt"].append(name)
    realtek_wireless(plan, version)
    versions = copy_realtek(plan, os.path.join(oc_dir, "Kexts"), cache, copy_kexts(plan, os.path.join(oc_dir, "Kexts"), cache))
    if "VoodooI2C" in plan["kexts"]:
        i2c_finish(plan, profile, os.path.join(oc_dir, "Kexts"), opts)
    if plan.get("key") == "amd":
        os.environ["FZ_AMD_PATCHES"] = fetch(AMD_PATCHES_URL, os.path.join(cache, "amd-patches.plist"), CACHE_TTL)
        plan["amd_patches_sha256"] = sha256(os.environ["FZ_AMD_PATCHES"])
    net_verify(plan, profile, os.path.join(oc_dir, "Kexts"))
    sample = os.path.join(oc_root, "Docs", "Sample.plist")
    real_serial = build_config(sample, plan, profile, os.path.join(oc_dir, "Kexts"), oc_dir, oc_root, os_key, external, opts)
    issues = validate(out, sample)
    if issues:
        raise SystemExit("validação interna falhou:\n  " + "\n  ".join(issues))
    print("  OpenCore %s%s, %d kexts, %d SSDTs. Validação interna: sem problemas."
          % (tag, " DEBUG" if opts["oc_debug"] else "", len(versions), len(plan["ssdt"])))
    print("  boot-args: %s" % " ".join(plan["boot_args"]))
    if opts["max_slide"]:
        print("  ProvideMaxSlide: %d (o kernel só será colocado em posições até este valor)" % opts["max_slide"])
    if plan.get("video_menu"):
        print("  Vídeo no menu do OpenCore: modo %s (%s)." % (plan["video_menu"], {
            "driver": "padrão com driver; entrada 'Video basico (so neste boot)' para emergência",
            "tentativa": "padrão em vídeo básico; entrada 'Tentar driver de video (so neste boot)'",
            "basico": "padrão em vídeo básico"}[plan["video_menu"]]))
    if external:
        tool = os.path.join(oc_root, "Utilities", "ocvalidate", "ocvalidate.linux")
        os.chmod(tool, 0o755)
        result = subprocess.run([tool, os.path.join(oc_dir, "config.plist")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = result.stdout.decode(errors="replace").strip().splitlines()
        print("  ocvalidate: %s" % (text[-1] if text else "sem saída"))
        if result.returncode != 0:
            raise SystemExit("ocvalidate reprovou a configuração:\n" + "\n".join(text))
    else:
        print("  AVISO: ocvalidate não executado (--no-external-tools).")
    if not real_serial:
        print("  AVISO: serial provisório do Sample; sem macserial. Boota, mas gere um serial antes de usar serviços Apple.")
    with open(os.path.join(out, "fzmac-relatorio.json"), "w") as handle:
        json.dump({"os": os_key, "opencore": tag, "kexts": versions, "opts": opts,
                   "props": {path: {k: v.hex() for k, v in values.items()} for path, values in plan["props"].items()},
                   "plan": {k: v for k, v in plan.items() if k not in ("props", "oses")}}, handle, indent=1, default=str)


# ---------------------------------------------------------------- menu do OpenCore
def menu_state(cfg):
    boot, policy = cfg["Misc"]["Boot"], cfg["Misc"]["Security"]["ScanPolicy"]
    buses = sorted(name for name, bit in MENU_BUS.items() if policy & bit)
    return {"mode": "etapas" if boot["HideAuxiliary"] else "manual", "timeout": boot["Timeout"],
            "scan_policy": policy, "bus": buses}


def set_menu(root, mode, bus=("usb",), timeout=MENU_TIMEOUT):
    """Ajusta o menu de uma EFI já gerada (pasta com EFI/OC/config.plist: saída do build ou partição EFI montada)."""
    path = os.path.join(root, "EFI", "OC", "config.plist")
    with open(path, "rb") as handle:
        cfg = plistlib.load(handle)
    boot = cfg["Misc"]["Boot"]
    boot.update({"ShowPicker": True, "PickerMode": "Builtin", "PollAppleHotKeys": True})
    if mode == "etapas":
        policy = OC_SCAN_DEVICE_LOCK
        for name in bus:
            policy |= MENU_BUS[name]
        boot.update({"HideAuxiliary": True, "Timeout": int(timeout)})
        cfg["Misc"]["Security"]["ScanPolicy"] = policy
        for tool in cfg["Misc"]["Tools"]:
            tool["Auxiliary"] = True  # ferramentas só aparecem com ESPAÇO e nunca viram a entrada padrão
        with open(os.path.join(root, "EFI", "BOOT", ".contentVisibility"), "w") as handle:
            handle.write("Disabled")
    else:
        boot.update({"HideAuxiliary": False, "Timeout": 0})
        cfg["Misc"]["Security"]["ScanPolicy"] = 0
    with open(path, "wb") as handle:
        plistlib.dump(cfg, handle)
    return menu_state(cfg)


# ---------------------------------------------------------------- validação
def compare(sample, cfg, path, issues):
    for key, value in sample.items():
        if key.startswith("#"):
            continue
        where = "%s/%s" % (path, key)
        if key not in cfg:
            issues.append("falta %s" % where)
        elif type(cfg[key]) is not type(value) and not (isinstance(value, (int, bool)) and isinstance(cfg[key], (int, bool)) and type(cfg[key]) is type(value)):
            issues.append("tipo errado em %s" % where)
        elif isinstance(value, dict) and path.count("/") < 2 and key not in ("Add", "Delete", "Block", "Patch"):
            compare(value, cfg[key], where, issues)


def validate(root, sample_path):
    issues = []
    efi = os.path.join(root, "EFI")
    oc_dir = os.path.join(efi, "OC")
    for required in (os.path.join(efi, "BOOT", "BOOTx64.efi"), os.path.join(oc_dir, "OpenCore.efi"), os.path.join(oc_dir, "config.plist")):
        if not os.path.isfile(required):
            issues.append("arquivo ausente: %s" % required)
    if issues:
        return issues
    with open(os.path.join(oc_dir, "config.plist"), "rb") as handle:
        cfg = plistlib.load(handle)
    with open(sample_path, "rb") as handle:
        sample = plistlib.load(handle)
    compare(sample, cfg, "", issues)
    if os.path.exists(os.path.join(root, MARKER)) and not own_loader_hidden(efi):
        # Só para EFI gerada aqui: numa EFI própria o arquivo é escolha de quem a montou
        issues.append("falta EFI/BOOT/.contentVisibility com 'Disabled': o menu mostraria o próprio OpenCore como entrada 'EFI'")
    for entry in cfg["ACPI"]["Add"]:
        if not os.path.isfile(os.path.join(oc_dir, "ACPI", entry["Path"])):
            issues.append("SSDT ausente: %s" % entry["Path"])
    names = []
    for entry in cfg["Kernel"]["Add"]:
        bundle = os.path.join(oc_dir, "Kexts", entry["BundlePath"])
        names.append(entry["BundlePath"][:-5])
        if not os.path.isfile(os.path.join(bundle, entry["PlistPath"])):
            issues.append("Info.plist ausente: %s" % entry["BundlePath"])
        if entry["ExecutablePath"] and not os.path.isfile(os.path.join(bundle, entry["ExecutablePath"])):
            issues.append("binário ausente: %s" % entry["BundlePath"])
    if names and names[0] != "Lilu":
        issues.append("Lilu precisa ser o primeiro kext")
    if "VirtualSMC" in names:
        for plugin in ("SMCProcessor", "SMCSuperIO", "SMCBatteryManager"):
            if plugin in names and names.index(plugin) < names.index("VirtualSMC"):
                issues.append("%s antes do VirtualSMC" % plugin)
    if len(set(names)) != len(names):
        issues.append("kext repetido")
    idents = []
    for entry in cfg["Kernel"]["Add"]:
        plist = os.path.join(oc_dir, "Kexts", entry["BundlePath"], entry["PlistPath"])
        if os.path.isfile(plist):
            with open(plist, "rb") as handle:
                info = plistlib.load(handle)
            idents.append((info.get("CFBundleIdentifier", ""), set(info.get("OSBundleLibraries") or {})))
    loaded = [i for i, _ in idents]
    if len(set(loaded)) != len(loaded):
        issues.append("dois kexts com o mesmo CFBundleIdentifier")
    for index, (ident, needs) in enumerate(idents):
        for dep in needs & set(loaded):
            if loaded.index(dep) > index:
                issues.append("%s carregado antes da dependência %s" % (ident, dep))
    for top in set(n.split(".kext/")[0] for n in names):
        for plugin in glob.glob(os.path.join(oc_dir, "Kexts", top + ".kext", "Contents", "PlugIns", "*.kext")):
            with open(os.path.join(plugin, "Contents", "Info.plist"), "rb") as handle:
                if plistlib.load(handle).get("CFBundleIdentifier") not in loaded:
                    issues.append("PlugIn fora do Kernel/Add: %s" % os.path.relpath(plugin, os.path.join(oc_dir, "Kexts")))
    patches = cfg["Kernel"]["Patch"]
    if cfg["Kernel"]["Quirks"]["ProvideCurrentCpuInfo"]:  # configuração AMD
        cores = [p["Replace"][1] for p in patches if "cpuid_cores_per_package" in p.get("Comment", "")]
        if len(cores) < 4 or 0 in cores or len(set(cores)) != 1:
            issues.append("patches cpuid_cores_per_package do AMD Vanilla ausentes ou sem o número de núcleos")
        if not cfg["Kernel"]["Emulate"]["DummyPowerManagement"]:
            issues.append("AMD sem DummyPowerManagement")
    for driver in cfg["UEFI"]["Drivers"]:
        if driver["Enabled"] and not os.path.isfile(os.path.join(oc_dir, "Drivers", driver["Path"])):
            issues.append("driver ausente: %s" % driver["Path"])
    for tool in cfg["Misc"]["Tools"]:
        if tool["Enabled"] and not os.path.isfile(os.path.join(oc_dir, "Tools", tool["Path"])):
            issues.append("tool ausente: %s" % tool["Path"])
    policy = cfg["Misc"]["Security"]["ScanPolicy"]
    if policy & 1:
        issues.append("ScanPolicy com trava de sistema de arquivos (bit 0) esconde o recovery em FAT32")
    if policy and not policy & OC_SCAN_DEVICE_LOCK:
        issues.append("ScanPolicy com tipos de dispositivo, mas sem OC_SCAN_DEVICE_LOCK (bit 1)")
    if cfg["Misc"]["Security"]["Vault"] == "Secure":
        issues.append("Vault Secure sem vault assinado impede o boot")
    if cfg["Misc"]["Boot"]["HideAuxiliary"]:  # menu por etapas
        if not own_loader_hidden(efi):
            issues.append("menu por etapas sem EFI/BOOT/.contentVisibility: o OpenCore chamaria a si mesmo em laço")
        if not policy & OC_SCAN_DEVICE_LOCK:
            issues.append("menu por etapas sem trava de dispositivo no ScanPolicy: a entrada padrão poderia ser de outro disco")
        if not cfg["Misc"]["Boot"]["ShowPicker"]:
            issues.append("menu por etapas com ShowPicker desligado: ESPAÇO deixaria de funcionar como saída de emergência")
        if any(not tool["Auxiliary"] for tool in cfg["Misc"]["Tools"] if tool["Enabled"]):
            issues.append("menu por etapas com ferramenta não auxiliar: no primeiro boot o menu ficaria parado nela")
    elif cfg["Misc"]["Boot"]["Timeout"]:
        issues.append("Timeout ligado fora do menu por etapas: a entrada padrão pode ser de outro disco")
    generic = cfg["PlatformInfo"]["Generic"]
    if len(generic["ROM"]) != 6:
        issues.append("ROM precisa ter 6 bytes")
    if not re.match(r"^[0-9A-F-]{36}$", generic["SystemUUID"]):
        issues.append("SystemUUID inválido")
    return issues


# ---------------------------------------------------------------- revisão por IA (opcional)
AI_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["resumo", "riscos", "dispositivos_desconhecidos", "ajustes_sugeridos"],
    "properties": {
        "resumo": {"type": "string"},
        "riscos": {"type": "array", "items": {"type": "string"}},
        "dispositivos_desconhecidos": {"type": "array", "items": {"type": "string"}},
        "ajustes_sugeridos": {"type": "array", "items": {"type": "string"}},
    },
}
AI_SYSTEM = ("Você revisa planos de OpenCore para macOS em PC, seguindo o OpenCore Install Guide da Dortania. "
             "Recebe um perfil de hardware e o plano calculado por regras. Identifique dispositivos PCI que o plano "
             "não trata, riscos concretos e ajustes de config.plist. Não invente suporte: se não souber, diga. "
             "Responda em português do Brasil.")


def ai_review(profile, plan):
    """Só sugere: o resultado é mostrado ao usuário e nunca altera o plano sozinho."""
    try:
        import anthropic
    except ImportError:
        raise SystemExit("SDK ausente: pip install anthropic")
    client = anthropic.Anthropic()
    content = json.dumps({"perfil": profile, "plano": {k: v for k, v in plan.items() if k != "props"}},
                         ensure_ascii=False, default=str)
    response = client.beta.messages.create(
        model="claude-opus-5-5", max_tokens=16000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        system=AI_SYSTEM, output_config={"effort": "high", "format": {"type": "json_schema", "schema": AI_SCHEMA}},
        messages=[{"role": "user", "content": content}])
    if response.stop_reason == "refusal":
        raise SystemExit("o modelo recusou a revisão.")
    text = next(block.text for block in response.content if block.type == "text")
    data = json.loads(text)
    print("  Resumo: %s" % data["resumo"])
    for title, key in (("Risco", "riscos"), ("Dispositivo", "dispositivos_desconhecidos"), ("Sugestão", "ajustes_sugeridos")):
        for item in data[key]:
            print("  %s: %s" % (title, item))


# ---------------------------------------------------------------- CLI
def load(path):
    with open(path) as handle:
        return json.load(handle)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--identity-from", dest="identity_from", default="", metavar="CONFIG.plist",
                        help="(build) mantém serial, MLB, UUID e ROM do config.plist de uma EFI já em uso")
    sub = parser.add_subparsers(dest="cmd")
    c = sub.add_parser("collect"); c.add_argument("--acpi-dir")
    p = sub.add_parser("plan"); p.add_argument("--profile", required=True); p.add_argument("--json")
    b = sub.add_parser("build"); b.add_argument("--profile", required=True); b.add_argument("--os", required=True)
    b.add_argument("--out", required=True); b.add_argument("--cache", required=True)
    b.add_argument("--no-external-tools", action="store_true")
    for cmd in (p, b):
        cmd.add_argument("--allow-fb-only", dest="fb_only", action="store_true",
                         help="mantida por compatibilidade: o vídeo básico (framebuffer) já é automático")
        cmd.add_argument("--platform", default="", help="tenta com as regras de uma plataforma conhecida (%s)"
                         % ", ".join(list(INTEL) + ["amd"]))
        cmd.add_argument("--i2c-mode", dest="i2c_mode", choices=["polling", "polling-gpio", "auto"], default="polling",
                         help="com --i2c-hid. polling: sem interrupção e sem driver de GPIO AMD; polling-gpio: sem interrupção; "
                              "auto: o driver decide")
        cmd.add_argument("--acpi-dir", dest="acpi_dir", default="", help="pasta com DSDT.aml/SSDT*.aml do destino (para SSDTs sob medida)")
        cmd.add_argument("--tether", choices=["none", "android"], default="none", help="inclui HoRNDIS para o recovery")
        cmd.add_argument("--i2c-hid", dest="i2c_hid", action="store_true", help="inclui VoodooI2C + VoodooI2CHID/satélite")
        cmd.add_argument("--hide-nvme", dest="hide_nvme", action="store_true", help="esconde o NVMe interno do macOS")
        cmd.add_argument("--lang", default="en-US:0", help="prev-lang:kbd, ex.: pt-BR:128 (ABNT2)")
        cmd.add_argument("--xosi", action="store_true", help="inclui SSDT-XOSI e o rename _OSI -> XOSI (ajuste amplo de ACPI)")
    b.add_argument("--booter", choices=sorted(BOOTER_AMD), default="A", help="conjunto de quirks de Booter para AMD")
    b.add_argument("--amd-pat", dest="amd_pat", choices=["algrey", "shaneee"], default="algrey",
                   help="patch 'fix PAT' do AMD Vanilla: algrey (padrão) ou shaneee (vídeo mais rápido em AMD; teste A/B)")
    b.add_argument("--max-slide", dest="max_slide", type=int, default=0, choices=range(0, 255), metavar="0-254",
                   help="limite do sorteio de slide (ProvideMaxSlide); 0 = sem limite. Use o valor medido na máquina")
    b.add_argument("--hfs", choices=["open", "apple"], default="open",
                   help="driver de HFS+: open (OpenHfsPlus, vem no OpenCore) ou apple (HfsPlus.efi, leitura do recovery mais rápida)")
    b.add_argument("--release-usb", dest="release_usb", choices=["auto", "on", "off"], default="auto",
                   help="quirk ReleaseUsbOwnership: auto (ligado em notebook), on ou off")
    b.add_argument("--force-exit-bs", dest="force_exit_bs", action="store_true",
                   help="liga ForceExitBootServices (só se o log mostrar 'Boot failed - Aborted' logo após EXITBS:START)")
    b.add_argument("--video", choices=["auto", "driver", "tentativa", "basico"], default="auto",
                   help="entradas de vídeo no menu: driver, tentativa, basico ou auto")
    b.add_argument("--oc-debug", dest="oc_debug", action="store_true", help="usa o OpenCore DEBUG (log detalhado na ESP)")
    b.add_argument("--iasl", default="", help="caminho do iasl para SSDTs gerados")
    b.add_argument("--smbios", default="", help="força o SMBIOS (ex.: MacBookPro16,3) para teste A/B")
    b.add_argument("--boot-arg", dest="boot_arg", action="append", default=[], help="boot-arg extra (ex.: npci=0x3000)")
    v = sub.add_parser("validate"); v.add_argument("--efi", required=True); v.add_argument("--sample", required=True)
    m = sub.add_parser("menu", help="mostra ou ajusta o menu do OpenCore de uma EFI já gerada")
    m.add_argument("--efi", required=True, help="pasta que contém EFI/OC/config.plist (saída do build ou partição EFI montada)")
    m.add_argument("--mode", choices=sorted(MENU_LABEL), help="etapas: segue sozinho; manual: mostra tudo e espera")
    m.add_argument("--bus", action="append", choices=sorted(MENU_BUS), help="barramento do disco no boot (padrão: usb)")
    m.add_argument("--timeout", type=int, default=MENU_TIMEOUT, help="segundos de espera no modo por etapas")
    m.add_argument("--label", action="store_true", help="imprime só o nome do instalador para o modo atual")
    a = sub.add_parser("ai-review"); a.add_argument("--profile", required=True)
    args = parser.parse_args()
    opts = {k: getattr(args, k) for k in DEFAULT_OPTS if hasattr(args, k)}
    if args.cmd == "collect":
        profile = collect()
        if args.acpi_dir:
            profile["acpi_dump"] = {"dir": os.path.abspath(args.acpi_dir), "tables": collect_acpi(args.acpi_dir)}
        profile["acpi_raw"] = collect_acpi_raw()
        if not profile["acpi_raw"]:
            sys.stderr.write("AVISO: perfil sem as tabelas ACPI (precisa de root). Trackpad I2C e outros ajustes sob medida "
                             "dependem delas: rode de novo com sudo.\n")
        print(json.dumps(profile, indent=1))
    elif args.cmd == "plan":
        profile = load(args.profile)
        plan = analyze(profile, opts)
        print_plan(profile, plan)
        if args.json:
            with open(args.json, "w") as handle:
                json.dump({"mode": plan["mode"], "status": plan["status"], "minimum": plan["minimum"],
                           "platform_needed": bool(plan.get("platform_needed")),
                           "platforms": [{"key": k, "name": n} for k, n in plan["platforms"]],
                           "refuse": plan["refuse"], "default_os": plan["default_os"],
                           "oses": [{"key": r[0], "label": r[2], "board": r[3], "mlb": r[4]} for r in plan["oses"]],
                           "degraded": plan["degraded"], "needs": plan["needs"],
                           "kexts": plan["kexts"],
                           "ssdt": plan["ssdt"] + sorted(plan["gen_ssdt"]) + sorted(plan.get("raw_ssdt", {})),
                           "components": plan.get("components", []), "i2c": plan.get("i2c", []),
                           "smbios": plan.get("smbios", ""), "boot_args": plan["boot_args"],
                           "video": plan.get("video", {})}, handle)
    elif args.cmd == "build":
        profile = load(args.profile)
        build(profile, analyze(profile, opts), args.os, args.out, args.cache, not args.no_external_tools,
              dict(opts, identity_from=args.identity_from))
    elif args.cmd == "validate":
        issues = validate(args.efi, args.sample)
        print("\n".join(issues) if issues else "sem problemas")
        sys.exit(1 if issues else 0)
    elif args.cmd == "menu":
        if args.mode:
            if args.mode == "etapas" and args.timeout < 3:
                raise SystemExit("--timeout menor que 3 s não dá tempo de apertar ESPAÇO.")
            menu_st = set_menu(args.efi, args.mode, args.bus or ["usb"], args.timeout)
        else:
            with open(os.path.join(args.efi, "EFI", "OC", "config.plist"), "rb") as handle:
                menu_st = menu_state(plistlib.load(handle))
        if args.label:
            print(MENU_LABEL[menu_st["mode"]])
        elif menu_st["mode"] == "etapas":
            print("  Menu por etapas: segue sozinho em %d s; varre só %s (ScanPolicy 0x%X); ESPAÇO para a contagem e mostra tudo."
                  % (menu_st["timeout"], "/".join(menu_st["bus"]) or "?", menu_st["scan_policy"]))
        else:
            print("  Menu manual: mostra todas as entradas e espera a escolha (ScanPolicy 0x%X)." % menu_st["scan_policy"])
    elif args.cmd == "ai-review":
        profile = load(args.profile)
        ai_review(profile, analyze(profile))
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
