#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""fzmac_hw.py: detects the hardware and generates the native OpenCore EFI folder.

Subcommands:
  collect [--acpi-dir DIR]        prints the JSON profile of this machine (as root and with --acpi-dir, copies the ACPI tables)
  plan  --profile P [--json F]    analyzes the profile and shows the state of each component (informs, never blocks)
  build --profile P --os KEY --out DIR --cache DIR [--no-external-tools]
  Options of plan/build: --allow-fb-only  --platform KEY  --tether android  --i2c-hid  --i2c-mode polling|polling-gpio|auto
                        --acpi-dir FOLDER  --hide-nvme  --lang pt-BR:128  --xosi
  Options of build only:   --booter A|B|C  --amd-pat algrey|shaneee  --max-slide 0-254  --hfs open|apple
                        --release-usb auto|on|off  --force-exit-bs  --video auto|driver|try|basic
                        --oc-debug  --iasl PATH  --smbios MODEL  --boot-arg ARG (repeatable)
  validate --efi DIR --sample PLIST   checks the generated EFI against Sample.plist
  menu --efi DIR [--mode staged|manual] [--bus usb] [--timeout N] [--label]   shows or changes the OpenCore menu
  ai-review --profile P           optional review by Claude (needs the SDK and a credential)
General option, before the subcommand:  --identity-from CONFIG.plist   (build) keeps serial, MLB, UUID and ROM of an EFI already in use

The rules follow Dortania's OpenCore Install Guide. Compatible with Python 3.7+.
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

# (key, version, name, board-id, MLB): table from recovery_urls.txt of OpenCorePkg 1.0.8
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

# Intel platforms: desktop SMBIOS with iGPU, with dGPU, laptop; framebuffer; SSDTs; min/max macOS
INTEL = {
    "ivy": dict(name="3rd generation (Ivy Bridge)", smbios="iMac13,1", smbios_dgpu="iMac13,2", laptop="MacBookPro10,1",
                fb={"AAPL,ig-platform-id": bytes.fromhex("0A006601")}, headless="07006201",
                lfb={"AAPL,ig-platform-id": bytes.fromhex("03006601")},
                ssdt=["SSDT-EC-DESKTOP"], lssdt=["SSDT-EC-LAPTOP", "SSDT-PNLF"], cfg="AppleCpuPmCfgLock", min=10.13, max=10.15),
    "haswell": dict(name="4th generation (Haswell)", smbios="iMac14,4", smbios_dgpu="iMac15,1", laptop="MacBookPro11,1",
                    fb={"AAPL,ig-platform-id": bytes.fromhex("0300220D")}, headless="04001204",
                    lfb={"AAPL,ig-platform-id": bytes.fromhex("0600260A"), "device-id": bytes.fromhex("12040000")},
                    ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-LAPTOP", "SSDT-PNLF"],
                    cfg="AppleXcpmCfgLock", min=10.13, max=11.0),
    "broadwell": dict(name="5th generation (Broadwell)", smbios="iMac16,2", smbios_dgpu="iMac17,1", laptop="MacBookPro12,1",
                      fb={"AAPL,ig-platform-id": bytes.fromhex("07002216")}, headless=None,
                      lfb={"AAPL,ig-platform-id": bytes.fromhex("06002616")},
                      ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-LAPTOP", "SSDT-PNLF"],
                      cfg="AppleXcpmCfgLock", min=10.13, max=12.0),
    "skylake": dict(name="6th generation (Skylake)", smbios="iMac17,1", smbios_dgpu="iMac17,1", laptop="MacBookPro13,1",
                    fb={"AAPL,ig-platform-id": bytes.fromhex("00001219")}, headless="01001219",
                    lfb={"AAPL,ig-platform-id": bytes.fromhex("00001619")},
                    ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF"],
                    cfg="AppleXcpmCfgLock", min=10.13, max=12.0),
    "kaby": dict(name="7th generation (Kaby Lake)", smbios="iMac18,1", smbios_dgpu="iMac18,3", laptop="MacBookPro14,1",
                 fb={"AAPL,ig-platform-id": bytes.fromhex("00001259")}, headless="03001259",
                 lfb={"AAPL,ig-platform-id": bytes.fromhex("00001B59")},
                 ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF"],
                 cfg="AppleXcpmCfgLock", min=10.13, max=13.0),
    "coffee": dict(name="8th/9th generation (Coffee Lake)", smbios="iMac19,1", smbios_dgpu="iMac19,1", laptop="MacBookPro15,2",
                   fb=COFFEE_FB, headless="0300913E",
                   lfb={"AAPL,ig-platform-id": bytes.fromhex("0900A53E")},
                   ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP"], lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF"],
                   cfg="AppleXcpmCfgLock", min=10.14, max=15.0),
    "comet": dict(name="10th generation (Comet Lake)", smbios="iMac20,1", smbios_dgpu="iMac20,1", laptop="MacBookPro16,1",
                  fb=COFFEE_FB, headless="0300C89B",
                  lfb={"AAPL,ig-platform-id": bytes.fromhex("0900A53E")},
                  ssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-DESKTOP", "SSDT-AWAC"],
                  lssdt=["SSDT-PLUG-DRTNIA", "SSDT-EC-USBX-LAPTOP", "SSDT-PNLF", "SSDT-AWAC"],
                  cfg="AppleXcpmCfgLock", min=10.15, max=15.0),
}

# Intel generations that the Dortania guide covers (or that the OpenCore documentation mentions) and that this generator does not have yet.
# Model (family 6) -> (name, where the missing part is). Models: arch/x86/include/asm/intel-family.h of Linux 6.6.
GUIDE = "dortania.github.io/OpenCore-Install-Guide/"
INTEL_OTHER = {
    15: ("Core 2 (Conroe/Merom)", GUIDE + "config.plist/penryn"), 22: ("Core 2 (Merom-L)", GUIDE + "config.plist/penryn"),
    23: ("Core 2 (Penryn)", GUIDE + "config.plist/penryn"),
    30: ("1st generation (Lynnfield/Clarksfield)", GUIDE + "config.plist/clarkdale"),
    37: ("1st generation (Clarkdale/Arrandale)", GUIDE + "config.plist/clarkdale and config-laptop.plist/arrandale"),
    26: ("Nehalem (HEDT/server)", GUIDE + "config-HEDT/nehalem"), 44: ("Westmere (HEDT/server)", GUIDE + "config-HEDT/nehalem"),
    46: ("Nehalem-EX", GUIDE + "config-HEDT/nehalem"), 47: ("Westmere-EX", GUIDE + "config-HEDT/nehalem"),
    42: ("2nd generation (Sandy Bridge)", GUIDE + "config.plist/sandy-bridge and config-laptop.plist/sandy-bridge"),
    45: ("Sandy Bridge-E", GUIDE + "config-HEDT/ivy-bridge-e"), 62: ("Ivy Bridge-E", GUIDE + "config-HEDT/ivy-bridge-e"),
    63: ("Haswell-E", GUIDE + "config-HEDT/haswell-e"), 79: ("Broadwell-E", GUIDE + "config-HEDT/broadwell-e"),
    85: ("Skylake-X/W or Cascade Lake-X", GUIDE + "config-HEDT/skylake-x"),
    125: ("10th generation (Ice Lake)", GUIDE + "config-laptop.plist/icelake"), 126: ("10th generation (Ice Lake)", GUIDE + "config-laptop.plist/icelake"),
    167: ("11th generation (Rocket Lake)", "no page in the guide; the OpenCore documentation (Kernel/Emulate/Cpuid1Data) gives the "
          "Comet Lake CPUID for it: 55060A00"),
    151: ("12th generation (Alder Lake)", "no page in the guide; the OpenCore documentation (Kernel/Emulate/Cpuid1Data) gives the "
          "Comet Lake CPUID for it: 55060A00"),
    154: ("12th generation (mobile Alder Lake)", "no page in the guide; the OpenCore documentation mentions the Comet Lake CPUID for Alder Lake"),
    140: ("11th generation (Tiger Lake)", "no page in the guide and no record here"), 141: ("11th generation (Tiger Lake)", "no page in the guide and no record here"),
    183: ("13th/14th generation (Raptor Lake)", "no page in the guide and no record here"), 186: ("13th generation (mobile Raptor Lake)", "no page in the guide and no record here"),
    191: ("13th/14th generation (Raptor Lake)", "no page in the guide and no record here"),
}

# 300-series chipsets (except Z370) need AWAC and PMC
PCH300 = {"a303": "H310", "a304": "H370", "a305": "Z390", "a306": "Q370", "a308": "B360", "a2cc": "B365"}

AMD_DGPU = {  # device: (name, minimum macOS, navi)
    "67df": ("Polaris RX 470/480/570/580", 10.13, False), "67ef": ("Polaris RX 460/560", 10.13, False),
    "67ff": ("Polaris RX 550/560", 10.13, False),
    "687f": ("Vega 56/64", 10.13, False), "66af": ("Radeon VII", 10.14, False),
    "731f": ("Navi RX 5600/5700", 10.15, True), "7340": ("Navi RX 5500", 10.15, True),
    "73bf": ("Navi RX 6800/6900", 11.0, True), "73ff": ("Navi RX 6600", 12.0, True),
}
AMD_VEGA_APU = {"15d8", "15dd", "1636", "1638", "164c", "15e7"}
AMD_RDNA_APU = {"1506", "1681", "15bf", "164e", "1900", "1901", "150e"}  # Mendocino, Rembrandt, Phoenix, Raphael and similar

# Ethernet with a kext: IDs read from the IOPCIMatch of each kext's Info.plist (releases checked on 2026-11-13: IntelMausi 1.0.8,
# RealtekRTL8111 3.0.0, LucyRTL8125Ethernet 1.2.4, AtherosE2200Ethernet 2.4.0). The build checks again against the downloaded kext.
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

# Open table: what is known per network ID. Row = (PCI class, IDs "vvvv:dddd" or "vvvv:*", state, text, source).
# An ID that is not here comes out as "no record yet": nothing blocks, and the network of the minimum profile is a USB adapter.
# To add an ID without touching the code: file fzmac_ids.json next to this one, in the same format (list of lists).
SOURCES = {"ktext": "https://dortania.github.io/OpenCore-Install-Guide/ktext.html",
          "wifi": "https://dortania.github.io/Wireless-Buyers-Guide/unsupported.html",
          "wifi-kext": "https://dortania.github.io/Wireless-Buyers-Guide/Kext.html",
          "feixiao": "https://github.com/thegwchr/Feixiao (Info.plist of v1.0.2) and https://github.com/xnoah222/Airport_RTW88",
          "rtw88": "https://github.com/xnoah222/Realtek-AirPort-Family (release 1.0.1, AirPort_RTW88 2.0.1)"}
NET_TABLE = [
    ("0200", "8086:1533 8086:1096 8086:100f 8086:105e 8086:104b 8086:10f6", "native",
     "Intel I210, 80003ES2LAN, 82545EM, 82571, 82566DC or 82574L: Apple driver.", "ktext"),
    ("0200", "8086:15f2", "native", "Intel I225-LM: Apple driver from macOS 10.15 on.", "ktext"),
    ("0200", "8086:15f3", "manual adjustment", "Intel I225-V: needs the DeviceProperties of the Comet Lake guide (10.15+); from macOS 13 on, "
     "the old AppleIntelI210Ethernet or AppleIGC. Not automated yet.", "ktext"),
    ("0200", "8086:125b 8086:125c", "manual kext", "Intel I226: AppleIGC. Not automated yet.", "ktext"),
    ("0200", "8086:1539", "manual kext", "Intel I211: SmallTreeIntel82576 up to macOS 11; AppleIGB from macOS 12 on. "
     "Not automated yet.", "ktext"),
    ("0200", "10ec:8136", "manual kext", "Realtek RTL810x (10/100): RealtekRTL8100, macOS 10.12 on. Not automated yet.", "ktext"),
    ("0200", "1d6a:0001 1d6a:d107 1d6a:07b1 1d6a:80b1 1d6a:87b1 1d6a:88b1 1d6a:89b1 1d6a:91b1 1d6a:92b1 1d6a:00c0 1d6a:04c0", "native",
     "Aquantia AQC107/AQC113: Apple driver; an old firmware on the card may need an update.", "ktext"),
    ("0200", "14e4:1684 14e4:16b0 14e4:16b4 14e4:1682 14e4:1686", "native",
     "Broadcom BCM5764M/57761/57762/57765/57766: Apple driver.", "ktext"),
    ("0200", "14e4:165a", "manual kext", "Broadcom BCM5722: BCM5722D. Not automated yet.", "ktext"),
    ("0280", "8086:*", "manual kext", "Intel Wi-Fi: AirportItlwm (one file per version, from macOS 10.13 to 14; works in the recovery and needs "
     "SecureBootModel on) or itlwm with the HeliPort app (does not work in the recovery). Not automated yet.", "ktext"),
    ("0280", "14e4:43a0 14e4:43ba 14e4:43b1 14e4:43a3", "native", "Broadcom BCM4360/43602/4352/4350: Apple driver up to macOS 12, "
     "according to the guide; a card that is neither Apple nor Fenvi needs AirportBrcmFixup.", "wifi"),
    ("0280", "14e4:4353 14e4:4331", "native up to 10.15", "Broadcom BCM43224/BCM4331: Apple driver up to macOS 10.15.", "wifi"),
    ("0280", "14e4:432b", "native up to 10.14", "Broadcom BCM4322: Apple driver up to macOS 10.14.", "wifi"),
    ("0280", "168c:002a 168c:002b 168c:002e 168c:0030 168c:0023 168c:0024 168c:001c", "native up to 10.13",
     "Atheros AR928x/AR9285/AR9287/AR9380/AR5416/AR5418/AR242x: Apple driver up to macOS 10.13; after that, the "
     "IO80211HighSierra kext given in the guide.", "wifi-kext"),
    ("0280", "168c:0034 168c:0032 168c:0036", "manual kext", "Atheros AR946x/AR9485/AR9565: ATH9KFixup. Not automated yet.", "wifi-kext"),
    ("0280", "14e4:4315 14e4:4727 14e4:43ec 14e4:4365 14e4:4359", "no known driver",
     "Broadcom BCM4312/4313/4356/43142/43228: the guide lists them as unsupported. Alternative: a USB adapter or replacing the card.", "wifi"),
    ("0280", "10ec:c822 10ec:c82f 10ec:b822 10ec:c821 10ec:b821", "with a kext from Sonoma 14.4 on",
     "Realtek RTL8822CE/8822BE/8821CE: AirPort_RTW88 with the old Wi-Fi stack (IOSkywalkFamily, IO80211FamilyLegacy and "
     "AMFIPass) and the system IOSkywalkFamily blocked, included by the generator on Sonoma and Sequoia. From Ventura "
     "back: a USB adapter (Ventura 13.7.7 has its own configuration in the driver package, which the generator does not build yet).",
     "rtw88"),
    ("0280", "10ec:8812 10ec:8813", "experimental",
     "Realtek RTL8812AE/8814AE: no Apple driver. Experimental port: Feixiao (rtw88.kext + rtw88ctl, macOS 11 on). "
     "On 10.15 or older: a USB adapter.", "feixiao"),
    ("0280", "10ec:*", "no known driver", "Realtek PCIe Wi-Fi: no Apple driver and no known port for this ID. "
     "Alternative: a USB adapter.", "wifi"),
]
# USB Wi-Fi adapters: IDs from the Info.plist of RtWlanU.kext 1830.32.b13 (Realtek driver; official TP-Link package
# "Archer T2U_Plus_Nano_200105_Mac10.15.zip", SHA-256 42b59b0b...4714, read on 2026-11-13).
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
USB_WIFI_TEXT = ("covered by the Realtek driver RtWlanU 1830.32.b13: vendor package up to macOS 10.15; from 11 on only "
                 "the community package (chris1111/Wireless-USB-Big-Sur-Adapter, no source code, needs SIP off). "
                 "It installs to /Library/Extensions after the system is ready: it gives no network in the recovery.")
# USB Bluetooth per vendor. Sources: acidanthera/BrcmPatchRAM (README), OpenIntelWireless/IntelBluetoothFirmware,
# apple.stackexchange.com/questions/94402 and kb.parallels.com/en/124812 (switch to the external adapter on 10.15).
USB_BT = {
    "8087": ("manual kext", "Intel Bluetooth: IntelBluetoothFirmware + IntelBTPatcher (plus IntelBluetoothInjector from 10.13 to 11 and "
             "BlueToolFixup from 12 on). Not automated yet."),
    "0bda": ("no known driver", "Realtek Bluetooth outside the RealtekBluetoothFirmware list. Alternative: a USB "
             "adapter; on 10.15 the system switches to the external adapter by itself (if it does not: "
             "sudo nvram bluetoothHostControllerSwitchBehavior=always)."),
    "0a12": ("to be tested", "CSR Bluetooth: standard HCI controller; mixed reports on 10.15 (some work when plugged in, cheap clones "
             "do not). From macOS 12 on it needs BlueToolFixup."),
    "0a5c": ("manual kext", "Broadcom Bluetooth: BrcmPatchRAM + BrcmFirmwareData (plus BrcmBluetoothInjector up to 11 and BlueToolFixup "
             "from 12 on), if the ID is in the BrcmPatchRAM Info.plist. Not automated yet."),
}

# Realtek Wi-Fi RTL8822CE/8822BE/8821CE: AirPort_RTW88 (xnoah222). From Sonoma 14.4 on it runs on the old Wi-Fi stack
# that comes in the same package (folder "Sonoma - Tahoe"): IOSkywalkFamily, IO80211FamilyLegacy and AMFIPass, with the
# system IOSkywalkFamily blocked (Kernel/Block, Exclude, MinKernel 23.0.0, as in the pictures of the driver's README).
# The same combination, with AirPort_RTW89, runs on Sequoia 15.8.3 on the HP 14-em0021la (HarveyYasuo/hp-14-em0021la-sequoia).
RTW88_REPO = "xnoah222/Realtek-AirPort-Family"
RTW88_IDS = "10ec:c822 10ec:c82f 10ec:b822 10ec:c821 10ec:b821".split()  # IOPCIMatch of AirPort_RTW88 2.0.1
RTW88_KEXTS = ["IOSkywalkFamily", "IO80211FamilyLegacy", "AMFIPass", "AirPort_RTW88"]
RTW88_MIN_OS = 14.0
# Realtek USB Bluetooth: RealtekBluetoothFirmware 1.0.2 (thegwchr; the original repository left GitHub). Copy
# pinned to the HarveyYasuo commit in which it runs on Sequoia 15.8.3, with BlueToolFixup (acidanthera) and the NVRAM
# variables of its docs/BLUETOOTH.md. IDs: IOKitPersonalities of the Info.plist of that copy.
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
RTKBT_MIN_OS = 12.0  # BlueToolFixup: macOS 12 on (BrcmPatchRAM README)
RTKBT_NVRAM = {"bluetoothExternalDongleFailed": bytes.fromhex("00"),
               "bluetoothInternalControllerInfo": bytes(14),
               "bluetoothHostControllerSwitchBehavior": "always"}  # String, as in HarveyYasuo's EFI

COMPONENTS = {  # kext/file: (repository, asset pattern, name of the .kext inside the zip)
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
# Kexts outside GitHub releases: fixed URL (the same as in Dortania's ktext.md) and checked SHA-256
DIRECT = {
    "AppleMCEReporterDisabler": ("https://github.com/acidanthera/bugtracker/files/3703498/AppleMCEReporterDisabler.kext.zip",
                                 "470417c4958dd6ecb982182140a6b76cf85f847c15f1b0f6f59617d5abcc5f76"),
}
# Load order: dependencies before plugins
KEXT_ORDER = ["Lilu", "VirtualSMC", "WhateverGreen", "AppleALC", "SMCProcessor", "SMCSuperIO", "SMCBatteryManager",
              "ECEnabler", "AppleMCEReporterDisabler", "IntelMausi", "RealtekRTL8111", "LucyRTL8125Ethernet",
              "AtherosE2200Ethernet", "HoRNDIS", "IOSkywalkFamily", "IO80211FamilyLegacy", "AMFIPass", "AirPort_RTW88",
              "RealtekBluetoothFirmware", "BlueToolFixup", "NVMeFix", "VoodooPS2Controller", "VoodooI2C", "VoodooI2CHID",
              "VoodooI2CELAN", "VoodooI2CFTE", "VoodooI2CAtmelMXT", "VoodooI2CSynaptics"]
SSDT_URL = "https://github.com/dortania/Getting-Started-With-ACPI/raw/master/extra-files/compiled/%s.aml"
AMD_PATCHES_URL = "https://raw.githubusercontent.com/AMD-OSX/AMD_Vanilla/master/patches.plist"
OC_REPO = "acidanthera/OpenCorePkg"
DRIVERS = ["OpenRuntime.efi", "OpenHfsPlus.efi", "ResetNvramEntry.efi"]
CACHE_TTL = 86400  # releases and the AMD Vanilla patches change: 24 h cache, not eternal
MARKER = ".fzmac-build"
DEFAULT_OPTS = {"fb_only": False, "tether": "none", "i2c_hid": False, "hide_nvme": False, "lang": "en-US:0",
                "booter": "A", "oc_debug": False, "iasl": "", "smbios": "", "boot_arg": [],
                "max_slide": 0, "hfs": "open", "video": "auto", "amd_pat": "algrey",
                "platform": "", "i2c_mode": "polling", "acpi_dir": "", "xosi": False,
                "release_usb": "auto", "force_exit_bs": False}
# Arguments that keep macOS on basic video, without acceleration. Each one is only read by the driver of its family; the others
# ignore it. -radvesa and -igfxvesa: WhateverGreen (README). nv_disable=1 and -amd_no_dgpu_accel: from macOS itself
# (Dortania, GPU Buyers Guide, misc/bootflag.md).
BASIC_VIDEO_ARGS = ["-radvesa", "-igfxvesa", "nv_disable=1", "-amd_no_dgpu_accel"]
APPLE_BOOT_GUID = "7C436110-AB2A-4BBB-A880-FE41995C9F82"
# VoodooI2C satellites that match by the ACPI name of the device (IOPropertyMatch "name" of the Info.plist files of release 2.9.1).
# Every device with _CID PNP0C50 (HID over I2C, Microsoft's protocol) uses VoodooI2CHID.
I2C_SATELLITE = {"ELAN0000": "VoodooI2CELAN", "FTE1001": "VoodooI2CFTE", "ATML0001": "VoodooI2CAtmelMXT",
                 "SYNA2B33": "VoodooI2CSynaptics"}

# Dortania, config.plist/security.md: on 10.13-10.15 only SMBIOS with T2 (and at the minimum version) accept SecureBootModel=Default
T2_MIN = {"iMacPro1,1": 10.13, "MacBookPro15,1": 10.13, "MacBookPro15,2": 10.13, "Macmini8,1": 10.14,
          "MacBookAir8,1": 10.14, "MacBookPro15,3": 10.14, "MacBookPro15,4": 10.14, "MacBookAir8,2": 10.14,
          "MacBookPro16,1": 10.15, "MacPro7,1": 10.15, "MacBookAir9,1": 10.15, "MacBookPro16,2": 10.15,
          "MacBookPro16,3": 10.15, "MacBookPro16,4": 10.15, "iMac20,1": 10.15, "iMac20,2": 10.15}
# Dortania, UEFI -> APFS: without this OpenCore only loads the APFS driver from Big Sur on
APFS_MIN = {10.13: (748077008000000, 20180621), 10.14: (945275007000000, 20190820), 10.15: (1412101001000000, 20200306)}
# Dortania, AMD/zen.md (Booter -> Quirks). A = table; B = alternative from the same page for when the OEM firmware fails
# with RebuildAppleMemoryMap; C = SetupVirtualMap off (recent AMD firmware)
BOOTER_AMD = {
    "A": {"EnableWriteUnprotector": False, "RebuildAppleMemoryMap": True, "SyncRuntimePermissions": True, "SetupVirtualMap": True},
    "B": {"EnableWriteUnprotector": True, "RebuildAppleMemoryMap": False, "SyncRuntimePermissions": False, "SetupVirtualMap": True},
    "C": {"EnableWriteUnprotector": False, "RebuildAppleMemoryMap": True, "SyncRuntimePermissions": True, "SetupVirtualMap": False},
}
# Staged menu. Sources: OpenCorePkg 1.0.8, Docs/Configuration.tex (Boot Algorithm, HideAuxiliary, Timeout, ScanPolicy)
# and Library/OcBootManagementLib (BootEntryManagement.c, OcBootManagementLib.c, BuiltinPicker.c).
OC_SCAN_DEVICE_LOCK = 0x00000002
MENU_BUS = {"usb": 0x00200000, "sata": 0x00010000, "nvme": 0x00080000}
MENU_TIMEOUT = 10
# Name of the installer in the menu (.contentDetails): ASCII only and at most 64 bytes (OC_MAX_VOLUME_LABEL_SIZE).
MENU_LABEL = {"staged": "Install macOS: stage 1 (SPACE = stop and show everything)",
              "manual": "Install macOS (Apple recovery)"}


# ---------------------------------------------------------------- collection
def read(path, default=""):
    try:
        with open(path, errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return default


def pci_chain(path):
    """Chain of bridges up to the device (e.g. ["00:08.1", "04:00.0"]) and _UID of the PCI root, to build the DevicePath."""
    real = os.path.realpath(path)
    parts = [p for p in real.split("/") if re.match(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-9a-f]$", p)]
    if not parts:
        return [], ""
    root = real[:real.index("/" + parts[0])]
    return [p[5:] for p in parts], read(root + "/firmware_node/uid")


def collect_extra():
    """Data that the AMD/laptop rules need and that Linux exposes without root."""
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
    """Copies the raw ACPI tables (needs root): SSDT-HPET, XOSI, battery and trackpad come from them."""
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
        raise SystemExit("no ACPI table copied: run it as root (sudo).")
    return copied


def collect_acpi_raw():
    """DSDT and SSDTs embedded in the profile (zlib + base64), so that the JSON is enough when the EFI is generated on another machine.
    Only root reads /sys/firmware/acpi/tables; without root it returns {}."""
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
    """Collection v3, all of it readable without root: time zone, clock mode of the board, Linux driver per PCI device,
    USB ports with the ACPI node of each one (base for a port map), USB devices in detail and disks.
    'root' only exists to test against a fake /sys tree."""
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
                      "bus": "usb" if "/usb" in real else "nvme" if "/nvme" in real else "sata" if "/ata" in real else "other",
                      "rotational": read(path + "/queue/rotational"), "removable": read(path + "/removable")})
    return {"collector": 3, "timezone": zone, "rtc_local": len(adjtime) > 2 and adjtime[2].strip() == "LOCAL",
            "pci_drivers": drivers, "usb_ports": ports, "usb_detail": devices, "disks": disks}


def usb_summary(profile):
    """One line per USB controller, from what Linux shows: ports, USB 2/USB 3 pairs and what is internal."""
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
                    inner.append("port %s internal%s" % (port["port"], " (%s %s)" % (dev["id"], dev["product"]) if dev else ""))
        label = acpi_name(names[pci]) if names.get(pci) else pci
        lines.append("USB %s: ports in the firmware: %d; wired to a connector or device: %d%s%s." % (
            label, total, used, "; " + "; ".join(inner) if inner else "",
            "; above 15 they have to be mapped" if total > 15 else "; within the macOS limit of 15, no map required"))
    return lines


# ---------------------------------------------------------------- state per component
# The generator tells what it knows and always lets the user try. The project's reference machine (Lenovo 82X5, Radeon 610M)
# was classified as unfeasible and it installed Catalina. Only what puts data at risk is refused (plan["refuse"]).
STATES = {"ok": "works", "adjustment": "works with an adjustment", "no_driver": "no known driver",
          "no_record": "no record yet"}
MINIMUM = "basic video from the firmware (no acceleration), USB keyboard and mouse, network through a USB-Ethernet adapter"


# ---------------------------------------------------------------- analysis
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
    """OpenCore DevicePath (PciRoot(..)/Pci(dev,fn)/...) from the collected chain; None if the profile is old."""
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
    """Custom SSDT-CPUR: same format as Dortania's SSDT-CPUR (naveenkrdy), but only for the Device(ACPI0007)
    that this firmware declares. The precompiled one references \\_SB.PLTF.C000-C00B without CondRefOf."""
    lines = ['DefinitionBlock ("", "SSDT", 2, "FZMAC", "CpuR", 0x00003000)', "{"]
    lines += ["    External (%s, DeviceObj)" % acpi_name(c["path"]) for c in cpus]
    lines += ["", "    Scope (\\_SB)", "    {"]
    for index, cpu in enumerate(cpus):
        lines += ["        Processor (PR%02d, 0x%02X, 0x00000810, 0x06)" % (index, int(cpu["uid"]) if cpu["uid"].isdigit() else index),
                  "        {", "            Return (%s)" % acpi_name(cpu["path"]), "        }"]
    lines += ["    }", "}", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- custom ACPI (I2C trackpad)
AML_BOXES = ((b"\x10", "scope"), (b"\x5b\x82", "device"), (b"\x5b\x83", "processor"), (b"\x5b\x84", "power"),
             (b"\x5b\x85", "thermal"))


def aml_pkglen(buf, pos):
    """AML PkgLength: (size, bytes used)."""
    lead = buf[pos]
    extra = lead >> 6
    if not extra:
        return lead & 0x3F, 1
    value = lead & 0x0F
    for index in range(extra):
        value |= buf[pos + 1 + index] << (4 + 8 * index)
    return value, extra + 1


def aml_name(buf, pos):
    """AML NameString: (prefix, [4-letter segments], bytes used) or None if it is not a name."""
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
    """Scope/Device/Processor/PowerResource/ThermalZone that look plausible: (start, end, type, prefix, segments, body)."""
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
    r"""Objects (Device, Scope...) whose absolute path is 'path' in the sysfs format (\_SB_.I2CA.TPDD)."""
    want = [seg.ljust(4, "_") for seg in path.lstrip("\\").split(".")]
    boxes = aml_boxes(buf) if boxes is None else boxes
    hits = []
    for box in boxes:
        if box[4][-1] != want[-1]:
            continue
        chain = []
        for outer in boxes:  # what contains this object, from the outside in; drops badly nested false positives
            if outer[0] < box[0] and outer[1] >= box[1] and (not chain or (outer[0] >= chain[-1][5] and outer[1] <= chain[-1][1])):
                chain.append(outer)
        for skip in [None] + list(range(len(chain))):  # tolerates one false positive in the middle of the chain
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
    """Object 'name' declared directly in the device: ("method", position of the name, end), ("name", position, None) or None."""
    inner = [b for b in boxes if b[0] > box[0] and b[1] <= box[1]]
    tag = name.encode()
    pos = buf.find(tag, box[5], box[1])
    while pos != -1:
        if not any(b[0] <= pos < b[1] for b in inner):
            for back in (2, 3, 4, 5):  # MethodOp (0x14), PkgLength of 1 to 4 bytes, name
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
    """(Find, Replace) that changes only the name at 'pos' and that appears only once in the table; None if there is none."""
    stops = [pos + size for size in (12, 16, 24, 32, 48, 64) if end is None or pos + size <= end]
    stops += [end] if end is not None and end - pos <= 512 else []
    for back in (0, 4, 8, 16, 32):
        for stop in stops:
            find = bytes(buf[pos - back:stop])
            if buf.count(find) == 1:
                return find, find[:back] + new.encode() + find[back + 4:]
    return None


def acpi_tables(profile, opts):
    """{name: bytes} of the target's DSDT/SSDT tables: --acpi-dir, folder recorded in the profile or copy embedded in the JSON."""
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
    """_STA read by Linux: present, enabled and working (bits 0, 1 and 3); without _STA the device always exists."""
    status = dev.get("status", "")
    return status == "" or (status.isdigit() and int(status) & 0x0B == 0x0B)


def i2c_devices(profile):
    """I2C input devices that Linux saw as present, with their controller (the parent in the ACPI path)."""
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
    """SSDT that returns _STA = 0x0F on macOS (Darwin) and the original value (XSTA) on the other systems."""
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
    """PkgLength + body; the encoded size includes the bytes of PkgLength itself."""
    for extra in range(4):
        total = len(body) + 1 + extra
        if not extra and total <= 0x3F:
            return bytes([total]) + body
        if extra and total < 1 << (4 + 8 * extra):
            return bytes([(extra << 6) | (total & 0x0F)] + [(total >> (4 + 8 * i)) & 0xFF for i in range(extra)]) + body
    raise ValueError("AML block too large")


def sta_aml(paths):
    """The same SSDT as sta_dsl(), built directly in AML: this way the trackpad does not depend on having iasl installed.
    It only covers an original _STA declared as a Method (the only case that i2c_acpi() accepts)."""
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
    """For each I2C device: if its _STA is computed by the firmware (usually only for Windows/Linux), prepares the
    _STA -> XSTA rename limited to that device and the SSDT that declares it present on macOS."""
    tables = acpi_tables(profile, opts)
    if not tables:
        plan["needs"].append("I2C trackpad: the target's ACPI tables are missing (run collect as root or pass --acpi-dir). "
                             "Without them there is no way to know whether the firmware hides the trackpad from macOS.")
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
            plan["needs"].append("I2C trackpad: %s was not found in the ACPI tables; no _STA adjustment was generated." % dev["path"])
            continue
        name, buf, boxes, box = where
        member = aml_member(buf, box, boxes, "_STA")
        if member is None or member[0] != "method":
            plan["notes"].append("%s (%s): %s; no ACPI adjustment generated for it." % (dev["hid"], acpi_name(dev["path"]),
                                 "no _STA of its own (present for any system)" if member is None else "_STA is a fixed value, not a method"))
            continue
        rename = aml_rename(buf, member[1], member[2], "XSTA")
        if rename is None:
            plan["needs"].append("I2C trackpad: no unique pattern was found to rename the _STA of %s in %s." % (dev["path"], name))
            continue
        plan["acpi_patches"].append({"Comment": "fzmacinstall: _STA -> XSTA in %s" % acpi_name(dev["path"]),
                                     "Find": rename[0].hex(), "Replace": rename[1].hex(), "TableSignature": buf[0:4].hex(),
                                     "OemTableId": buf[16:24].hex(), "TableLength": 0 if buf[0:4] == b"DSDT" else len(buf)})
        items.append((dev["path"], member[0]))
        plan["notes"].append("%s: the _STA of %s (table %s) is computed by the firmware; on macOS it now answers "
                             "present (rename to XSTA + SSDT-I2CSTA-FZ)." % (dev["hid"], acpi_name(dev["path"]), name))
    if items:
        plan["raw_ssdt"]["SSDT-I2CSTA-FZ"] = {"aml": sta_aml([path for path, _ in items]).hex(), "dsl": sta_dsl(items)}


def pci_match(spec, ident):
    """IOPCIMatch of the Info.plist ('0xDDDDVVVV' with optional mask '&0x...') against 'vvvv:dddd'."""
    vendor, device = ident.split(":")
    value = (int(device, 16) << 16) | int(vendor, 16)
    for item in spec.split():
        want, _, mask = item.partition("&")
        mask = int(mask, 16) if mask else 0xFFFFFFFF
        if value & mask == int(want, 16) & mask:
            return True
    return False


def i2c_finish(plan, profile, kexts_dir, opts):
    """After copying the kexts: checks the controller against the Info.plist of the downloaded VoodooI2C and, in polling mode,
    removes from VoodooGPIO the personality that would take over the AMD GPIO (it still loads as a library)."""
    with open(os.path.join(kexts_dir, "VoodooI2C.kext", "Contents", "Info.plist"), "rb") as handle:
        info = plistlib.load(handle)
    names, pci_specs = set(), []
    for item in info.get("IOKitPersonalities", {}).values():
        match = item.get("IONameMatch", [])
        names.update([match] if isinstance(match, str) else match)
        pci_specs.append(item.get("IOPCIMatch", ""))
    for dev in {d["ctrl_path"]: d for d in plan["i2c"]}.values():
        known = dev["ctrl_hid"] in names or (dev["ctrl_pci"] and any(pci_match(spec, dev["ctrl_pci"]) for spec in pci_specs))
        plan["notes"].append("I2C controller %s (%s): %s in the list of VoodooI2C %s." % (
            acpi_name(dev["ctrl_path"]), dev["ctrl_hid"] or dev["ctrl_pci"] or "not identified in the profile",
            "it is" if known else "it is NOT", info.get("CFBundleVersion", "?")))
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
            plan["notes"].append("VoodooGPIO: personality %s removed in this EFI (polling mode); the kext still loads only "
                                 "as a library of VoodooI2C. To test the GPIO: --i2c-mode polling-gpio." % ", ".join(dropped))


BASIC_VIDEO_LIMITS = [
    "Video without acceleration (no Metal): interface drawn by the CPU, no brightness control, "
    "no HDMI output/hot-plug, no hardware video, no DRM.",
    "Sleep has to stay off: without a GPU driver the screen does not come back.",
    "Apps that require Metal (Maps, Photos, part of Safari/WebGL, video editors) fail or do not open."]


def basic_video(plan, reason):
    """Video safety net: without a GPU driver, macOS draws on the screen that the firmware left ready (GOP).
    It is not a block: the reference machine (Radeon 610M) installed and runs Catalina this way."""
    plan["fb_only"] = True
    plan["video"] = {"mode": "basic", "confidence": "no-driver", "reason": reason}
    plan["notes"].append("Video: %s The system starts on basic video (safety net) and can be used that way." % reason)
    plan["degraded"] += BASIC_VIDEO_LIMITS
    return "framebuffer UEFI/GOP without acceleration (%s)" % reason.split(":")[0]


def analyze(profile, opts=None):
    opts = dict(DEFAULT_OPTS, **(opts or {}))
    cpu = profile["cpu"]
    plan = {"status": [], "refuse": [], "warnings": [], "notes": [], "unknown": [], "bios": [],
            "kexts": ["Lilu", "VirtualSMC"],
            "ssdt": [], "props": {}, "boot_args": ["-v", "keepsyms=1", "debug=0x100"], "cpu_name": cpu["name"],
            "degraded": [], "needs": [], "gen_ssdt": {}, "minimum": [],
            "raw_ssdt": {}, "acpi_patches": [], "i2c": []}

    def state(component, kind, text):
        if [component, kind, text] not in plan["status"]:  # several identical cards become a single line
            plan["status"].append([component, kind, text])

    laptop = profile.get("chassis", 0) in LAPTOP_CHASSIS
    plan["laptop"] = laptop
    pci = profile.get("pci", [])
    if cpu.get("hypervisor"):
        plan["warnings"].append("The profile was collected inside a VM; it describes the VM, not the real hardware.")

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
    known = list(INTEL) + ["amd"]  # in the order of the generations
    key = intel_platform(cpu) if vendor == "GenuineIntel" else ("amd" if vendor == "AuthenticAMD" else None)
    forced = opts["platform"]
    if forced and forced not in known:
        raise SystemExit("--platform '%s' does not exist. Known platforms: %s" % (forced, ", ".join(known)))
    if forced and forced != key:
        # Attempt requested by whoever generates: the rules are the documented ones for the chosen platform, not for this CPU
        key = forced
        plan["platform_forced"] = True
        state("Processor", "no_record",
              "%s: no rule of its own in the generator. Attempt with the rules of \"%s\", chosen by whoever generates; "
              "there is no record that they fit this CPU." % (cpu["name"], INTEL[key]["name"] if key in INTEL else "AMD Ryzen"))
    elif key in INTEL:
        state("Processor", "ok", "%s: %s, with its own Dortania guide." % (cpu["name"], INTEL[key]["name"]))
    elif key == "amd":
        # AMD Vanilla (README): families 15h (Bulldozer), 16h (Jaguar), 17h and 19h (Zen)
        if cpu["family"] in (23, 25):
            state("Processor", "adjustment", "%s: family %xh, runs with the AMD Vanilla kernel patches."
                  % (cpu["name"], cpu["family"]))
        elif cpu["family"] in (21, 22):
            os_max = 12.0  # Dortania AMD/fx.md: from 10.13 to macOS 12
            plan["booter"] = "B"  # Booter/Quirks of the FX guide (EnableWriteUnprotector and SetupVirtualMap on)
            plan["notes"].append("AMD family %Xh (FX/Jaguar): same AMD Vanilla patches; the guide goes from macOS 10.13 to 12 and uses the "
                                 "Booter quirks of set B (here --booter A also becomes B)." % cpu["family"])
            state("Processor", "adjustment", "%s: family %Xh (FX/Jaguar). AMD Vanilla patches, limit at macOS 12 (AMD FX/Jaguar guide) "
                  "and Booter quirks of set B." % (cpu["name"], cpu["family"]))
        else:
            plan["unknown"].append("AMD CPU family %Xh" % cpu["family"])
            state("Processor", "no_record", "%s: family %Xh, outside the AMD Vanilla list (15h, 16h, 17h, 19h). "
                  "The generator uses the Ryzen rules as an attempt." % (cpu["name"], cpu["family"]))
    else:
        plan["platform_needed"] = True
        other = INTEL_OTHER.get(cpu["model"]) if vendor == "GenuineIntel" and cpu["family"] == 6 else None
        if other:
            detail = "Intel CPU %s (family %d, model %d): %s." % (other[0], cpu["family"], cpu["model"], other[1])
        else:
            detail = "%s (%s, family %d, model %d)." % (cpu["name"], vendor or "vendor not given", cpu["family"], cpu["model"])
        state("Processor", "no_record",
              "%s The generator only has the tables from the 3rd to the 10th Intel generation and AMD; this does not say that macOS does not run on it. "
              "Ways: try with the rules of the most similar known platform (--platform), use your own EFI, "
              "or send this profile to the project so that the rule is created." % detail)

    if key in INTEL:
        info = INTEL[key]
        plan["platform"] = info["name"]
        os_min, os_max = info["min"], info["max"]
    elif key == "amd":
        fx = (not plan.get("platform_forced")) and cpu["family"] in (21, 22)
        plan["platform"] = "AMD %s (family %Xh)" % ("FX/Jaguar" if fx else "Ryzen", cpu["family"])
        plan["warnings"].append("AMD uses the AMD Vanilla kernel patches. Known differences (Dortania): virtual "
                                "machines that depend on AppleHV do not work and some apps made only for Intel "
                                "(Adobe, Intel MKL) need AMDFriend.")
    if vendor == "GenuineIntel" and cpu["family"] == 6 and cpu["model"] == 167:
        # Dortania (macos-limits, Intel CPU table): "Rocket Lake - Requires Comet Lake CPUID" (CPUID 0x0A0671 / 55060A00)
        plan["notes"].append("Rocket Lake: Dortania recommends presenting the CPU to macOS with the Comet Lake CPUID. "
                             "The generator does not apply that adjustment yet; without it the boot may stop early.")
    plan["key"] = key
    plan["platforms"] = [[name, INTEL[name]["name"]] for name in INTEL] + [["amd", "AMD Ryzen (17h/19h)"]]
    if not cpu.get("sse4_2"):
        # Dortania (macos-limits): SSE4.2 is required from 10.14 on; with SSE4.1 there is telemetrap.kext
        os_max = min(os_max, 10.13)
        state("Processor", "adjustment", "No SSE4.2: the rules of this generator go up to macOS 10.13. From 10.14 on "
              "Dortania recommends telemetrap.kext (for CPUs with SSE4.1), which the generator does not include yet.")
    cpu_range = (os_min, os_max)

    # Graphics
    gfx = None
    if nvidia and igpu:
        plan["warnings"].append("NVIDIA GPU without a driver on modern macOS: it will be turned off with -wegnoegpu. "
                                "Kepler on an old macOS is not automated here.")
    elif nvidia:
        plan["warnings"].append("NVIDIA GPU without a driver on modern macOS and no active Intel iGPU: basic video, with nv_disable=1 "
                                "(an argument of macOS itself). Kepler on an old macOS is not automated here.")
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
            gfx = "iGPU in headless mode + AMD dGPU"
            if info["headless"]:
                plan["props"][path] = {"AAPL,ig-platform-id": bytes.fromhex(info["headless"])}
            else:
                plan["warnings"].append("No known headless framebuffer for this generation: turn the iGPU off in the BIOS.")
        else:
            gfx = "Intel iGPU as the main video"
            source = info["lfb"] if laptop else info["fb"]
            plan["props"][path] = dict(source)
            if laptop and igpu["device"] in ("3ea0", "9b41"):
                plan["props"][path]["AAPL,ig-platform-id"] = bytes.fromhex("00009B3E")
            if laptop and igpu["device"] == "5917":
                plan["props"][path]["AAPL,ig-platform-id"] = bytes.fromhex("0000C087")
                # Dortania, config-laptop.plist/kaby-lake: every Kaby Lake-R UHD 620 needs this device-id
                plan["props"][path]["device-id"] = bytes.fromhex("16590000")
            if igpu["device"] in ("9bc8", "9b41") or (laptop and igpu["device"] == "3ea0"):
                # 3ea0: Dortania, config-laptop.plist/coffee-lake: UHD 620 on a Coffee/Whiskey Lake CPU requires 9B3E0000
                plan["props"][path]["device-id"] = bytes.fromhex("9B3E0000")
            if igpu["device"] in ("3e93", "9ba8", "9bc5"):
                plan["warnings"].append("iGPU %s may require a specific spoof; check the video on the first boot." % igpu["device"])
            if nvidia or unsupported_amd:
                plan["boot_args"].append("-wegnoegpu")
        plan["bios"].append("DVMT Pre-Allocated at 64 MB (if the graphical boot fails)")
        doubt = (not amd_d) and igpu["device"] in ("3e93", "9ba8", "9bc5")
        plan["video"] = {"mode": "driver", "confidence": "uncertain" if doubt else "high", "reason": gfx}
    elif amd_d:
        plan["kexts"].append("WhateverGreen")
        gfx = "AMD dGPU as the main video"
        plan["video"] = {"mode": "driver", "confidence": "high", "reason": gfx}
    elif apu is not None:
        name = "APU Radeon %s" % apu["device"]
        if apu["device"] in AMD_VEGA_APU:
            # Acceleration of the Vega APUs exists in a third-party kext whose license forbids use with AI: this generator does not use it.
            gfx = basic_video(plan, name + " (Vega): acceleration depends on a third-party kext that this generator does not use.")
        else:
            # No Apple kext matches this device-id: macOS stays on the firmware framebuffer (GOP).
            # Neither WhateverGreen nor a fake device-id is injected: a spoof would make a wrong driver try to take over the GPU.
            gfx = basic_video(plan, name + " has no driver: AMD iGPU (mobile RDNA) that Apple never used.")
    if gfx is None:
        seen_gpus = ", ".join("%s:%s" % (d["vendor"], d["device"]) for d in gpus) or "no graphics card in the profile"
        if nvidia:
            plan["boot_args"].append("nv_disable=1")
        gfx = basic_video(plan, "GPU without a driver known to this generator: %s." % seen_gpus)
    plan["graphics"] = gfx
    video = plan.get("video") or {}
    if video.get("mode") == "basic":
        state("Video", "no_driver" if apu is not None else "no_record",
              "%s Alternative that the generator already uses: basic video from the firmware, without acceleration.%s"
              % (video["reason"], " This is how the project's reference machine (Radeon 610M) installed and runs Catalina."
                 if apu is not None and apu["device"] == "1506" else ""))
        plan["minimum"].append("basic video from the firmware")
    elif amd_d and not (igpu and info):
        state("Video", "ok", "%s (%s:%s): Apple driver from macOS %s on."
              % (plan["gpu"], amd_d[0]["vendor"], amd_d[0]["device"], AMD_DGPU[amd_d[0]["device"]][1]))
    else:
        state("Video", "adjustment", "%s: Apple driver with the framebuffer (ig-platform-id) of the platform." % gfx)
    if plan.get("platform_forced") and video.get("mode") == "driver":
        video["confidence"] = "uncertain"  # rules of another platform: the video is an attempt
    for dev in nvidia:
        if video.get("mode") != "basic":
            state("Second GPU", "no_record", "NVIDIA %s:%s: the generator has no driver rule for NVIDIA yet. "
                  "It stays off (-wegnoegpu) and the other card does the video." % (dev["vendor"], dev["device"]))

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
            plan["notes"].append("Chipset %s: AWAC and PMC included." % PCH300[lpc["device"]])
        if key == "coffee" and laptop:
            plan["ssdt"].append("SSDT-AWAC")
        if key == "comet" and not laptop and "ASUS" in (profile.get("vendor", "") + profile.get("board", "")).upper():
            plan["ssdt"].append("SSDT-RHUB")
            plan["notes"].append("Asus 400-series board: SSDT-RHUB included.")
    elif key == "amd":
        plan["ssdt"] = ["SSDT-EC-USBX-LAPTOP" if laptop else "SSDT-EC-USBX-DESKTOP"]
        # Firmware that declares the CPUs as Device(ACPI0007) instead of Processor(): macOS does not see them (Dortania's B550/A520
        # case). In sysfs, Processor() shows up as LNXCPU and Device() as ACPI0007.
        acpi = profile.get("acpi")
        if acpi is None:
            plan["needs"].append("Profile without ACPI data (old collect): collect again to decide whether SSDT-CPUR is needed.")
        else:
            cpus = sorted((d for d in acpi if d["hid"] == "ACPI0007" and d.get("path")),
                          key=lambda d: int(d["uid"]) if d.get("uid", "").isdigit() else 0)
            if cpus and not any(d["hid"] == "LNXCPU" for d in acpi):
                plan["gen_ssdt"]["SSDT-CPUR-FZ"] = cpur_dsl(cpus)
                plan["notes"].append("%d CPUs declared as Device(ACPI0007): custom SSDT-CPUR generated (needs iasl)." % len(cpus))
    if opts["xosi"]:
        plan["ssdt"].append("SSDT-XOSI")
        plan["notes"].append("SSDT-XOSI + rename _OSI -> XOSI  in all the tables: the firmware now treats macOS as Windows. "
                             "Broad adjustment; use it when the per-device adjustment is not enough.")
    plan["warnings"].append("Precompiled SSDTs assume common ACPI names; on different firmware they may have to be generated with SSDTTime.")

    # Network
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
                kind_s = "ok" if hit[0].startswith("native") else ("no_driver" if "no known driver" in hit[0] else "adjustment")
                state("Wired network", kind_s, "Ethernet %s: %s" % (ident, hit[1]))
            else:
                plan["unknown"].append("Ethernet %s:%s" % pair)
                state("Wired network", "no_record", "Ethernet %s:%s: outside the generator's card table." % pair)
    wired = net_report(plan, profile) or wired  # a card with Apple's own driver also counts as network
    for dev in wifi:
        hit = net_lookup(rules, dev["class"], dev["vendor"], dev["device"])
        ident = "%s:%s" % (dev["vendor"], dev["device"])
        if hit:
            kind_s = "ok" if hit[0].startswith("native") else ("no_driver" if "no known driver" in hit[0] else "adjustment")
            state("Wi-Fi", kind_s, "Wi-Fi %s: %s The installation does not depend on it." % (ident, hit[1]))
        else:
            state("Wi-Fi", "no_record", "Wi-Fi %s: the generator has no record for this ID yet. The installation does not depend on it." % ident)
    if wired:
        eth_kexts = [k for k in plan["kexts"] if k in ETH_KEXTS]
        if eth_kexts:
            state("Wired network", "ok", "Ethernet with a known kext: %s." % ", ".join(eth_kexts))
    if not wired:
        message = "No Ethernet with a known driver: Reinstall macOS downloads from Apple and the recovery needs a network"
        if wifi:
            message += " (Wi-Fi %s:%s is not covered here)" % (wifi[0]["vendor"], wifi[0]["device"])
        plan["warnings"].append(message + ". Use a compatible USB-Ethernet adapter or a full installer.")
        plan["no_network"] = True
        state("Wired network", "no_driver", "No Ethernet with a known driver. Alternative: a USB-Ethernet adapter "
              "or an Android phone with USB tethering (--tether android).")
        plan["minimum"].append("network through a USB-Ethernet adapter or an Android phone")
        if opts["tether"] == "android":
            plan["kexts"].append("HoRNDIS")
            plan["notes"].append("HoRNDIS included: internet in the recovery through Android USB tethering (not tested on AMD).")

    # Storage and audio
    if any(d["class"].startswith("0108") for d in pci):
        plan["kexts"].append("NVMeFix")
        for dev in pci:
            if dev["class"].startswith("0108") and (dev["vendor"], dev["device"]) in (("144d", "a808"), ("144d", "a809"), ("1344", "5405")):
                plan["warnings"].append("NVMe %s:%s is known for problems (PM981/PM991/2200S); installing to the external disk avoids them." % (dev["vendor"], dev["device"]))
    for dev in pci:
        if dev["class"].startswith("0104") or (dev["vendor"], dev["device"]) == ("8086", "9a0b"):
            plan["warnings"].append("Disk controller %s:%s in RAID mode (or Intel RST/VMD): macOS has no driver for it and the "
                                    "disks connected to it are invisible. If it is the motherboard's RST/VMD mode, change it to AHCI in the setup; "
                                    "if it is a RAID card, use another disk. The external disk does not depend on this."
                                    % (dev["vendor"], dev["device"]))
    realtek = [c for c in profile.get("codecs", []) if re.search(r"Realtek|Conexant|IDT|VIA", c)]
    if realtek:
        plan["kexts"].append("AppleALC")
        plan["boot_args"].append("alcid=1")
        plan["notes"].append("Audio %s: alcid=1 is the starting point; the right layout depends on the board." % realtek[0])
        # The build checks the layout against the HDAConfigDefault of the downloaded AppleALC: not every codec has layout 1
        known_cid = next((c["vendor_id"] for c in profile.get("codec_ids", []) if c["name"] == realtek[0]), "")
        named = re.search(r"Realtek ALC(\d{3,4})$", realtek[0])
        if known_cid:
            plan["codec_id"] = int(known_cid, 16)
        elif named:
            plan["codec_id"] = 0x10EC0000 | int(named.group(1), 16)
        state("Audio", "adjustment", "%s: AppleALC; the right layout is found by testing the ones that the kext brings." % realtek[0])
    elif any(d["class"].startswith("0403") for d in pci):
        plan["warnings"].append("Audio without a codec identified in the profile; AppleALC not included.")
        state("Audio", "no_record", "Audio controller without a codec identified in the profile. Alternative: USB audio.")

    # Other kexts, CPU and USB
    if key != "amd":
        plan["kexts"] += ["SMCProcessor", "SMCSuperIO"]
    if key == "amd":
        # Dortania (ktext): required on AMD from 12.3 on and harmless before; avoids a panic when macOS is updated later
        plan["kexts"].append("AppleMCEReporterDisabler")
    if laptop:
        # ECEnabler: reads EC fields wider than 8 bits, which is what almost always keeps the battery from showing up
        plan["kexts"] += ["SMCBatteryManager", "ECEnabler", "VoodooPS2Controller"]
        plan["warnings"].append("Laptop: PS/2 keyboard covered; I2C trackpad, brightness and battery may require SSDTs of their own.")
        inputs = profile.get("input")
        ps2_kbd = inputs is None or any(i["bus"] == "0011" and "keyboard" in i["name"].lower() for i in inputs)
        if not ps2_kbd:
            plan["warnings"].append("No PS/2 keyboard (i8042) in the profile: the internal keyboard may not work; have a USB keyboard at hand.")
        state("Keyboard", "ok" if ps2_kbd else "no_record",
              "Internal PS/2 keyboard through VoodooPS2." if ps2_kbd else "No PS/2 keyboard in the profile. Alternative: a USB keyboard.")
        plan["i2c"] = i2c_devices(profile)
        found = "; ".join("%s at %s (controller %s), satellite %s" % (d["hid"], acpi_name(d["path"]),
                          d["ctrl_hid"] or d["ctrl_pci"] or "not identified", d["satellite"]) for d in plan["i2c"])
        if opts["i2c_hid"]:
            plan["kexts"] += ["VoodooI2C"] + sorted({d["satellite"] for d in plan["i2c"]} or {"VoodooI2CHID"})
            if opts["i2c_mode"] != "auto":
                # boot-arg read by VoodooI2CDeviceNub: ignores the GPIO interrupt and lets the satellite poll the device
                plan["boot_args"].append("-vi2c-force-polling")
            plan["notes"].append("I2C trackpad: %s. VoodooI2C included in %s mode." % (found or "none in the profile; VoodooI2CHID by default",
                                 {"polling": "polling (the most conservative)", "polling-gpio": "polling (GPIO driver active)",
                                  "auto": "interrupt (GPIO or APIC, the driver decides)"}[opts["i2c_mode"]]))
            if plan["i2c"]:
                i2c_acpi(plan, profile, opts)
        elif plan["i2c"]:
            plan["notes"].append("I2C trackpad detected: %s. Not included yet; generate again with --i2c-hid to test it." % found)
        if plan["i2c"]:
            state("Trackpad", "adjustment", "I2C trackpad (%s): %s. Alternative: a USB mouse." % (
                found, "VoodooI2C included" if opts["i2c_hid"] else "VoodooI2C optional (--i2c-hid)"))
        plan["minimum"].append("USB keyboard and mouse for the first installation")
    for hub_pci in sorted(set(h["pci"] for h in profile.get("usb_hubs", []))):
        ports = sum(int(h["maxchild"] or 0) for h in profile["usb_hubs"] if h["pci"] == hub_pci)
        if ports > 15:
            plan["warnings"].append("USB controller %s has %d ports (macOS limit: 15): map them before macOS 11.3+." % (hub_pci, ports))
    plan["notes"] += usb_summary(profile)
    if profile.get("timezone"):
        plan["notes"].append("Linux time zone: %s. The installed macOS starts in the California time zone; to set it: "
                             "sudo systemsetup -settimezone %s" % (profile["timezone"], profile["timezone"]))
    if profile.get("rtc_local"):
        plan["warnings"].append("The board clock is in local time (a Windows habit). macOS writes UTC to it: in dual boot the "
                                "time of one of the systems will look wrong until both use the same standard.")
    if opts["hide_nvme"]:
        # class-code FFFFFFFF: IONVMeFamily matches by IOPCIClassMatch and stops taking the internal disk
        for dev in pci:
            if dev["class"].startswith("0108"):
                path = oc_path(dev)
                if path:
                    plan["props"][path] = {"class-code": bytes.fromhex("FFFFFFFF")}
                    plan["notes"].append("Internal NVMe %s:%s hidden from macOS at %s." % (dev["vendor"], dev["device"], path))
                else:
                    plan["refuse"].append("--hide-nvme requested, but the profile does not have the PCI chain of the NVMe (old collect). The generator "
                                          "does not say it hid the internal disk when it cannot: collect the profile again or generate without --hide-nvme.")
    if key == "amd":
        plan["bios"] += ["Turn off Secure Boot and Fast Boot (and CSM, if there is one)",
                         "If present: turn IOMMU off and Above 4G Decoding on; without the option, the boot-arg npci=0x3000 is the alternative",
                         "SVM can stay on; CFG Lock and VT-d do not exist on AMD"]
    else:
        plan["bios"] += ["Turn off Secure Boot, Fast Boot and CSM", "Turn on XHCI Hand-off and, if present, Above 4G Decoding",
                         "Turn off CFG Lock (if the option exists)", "Turn off VT-d (the config uses DisableIoMapper as an alternative)"]
    if profile.get("secure_boot"):
        plan["warnings"].append("Secure Boot is ON on this machine: OpenCore does not start until it is turned off in the setup.")
    if not profile.get("uefi", True):
        plan["warnings"].append("The collected machine is in BIOS/CSM mode: booting through OpenCore needs UEFI.")
    if cpu.get("avx2") is False:
        os_max = min(os_max, 12.0)
        plan["notes"].append("No AVX2: limit at macOS 12 Monterey.")
    plan["os_min"], plan["os_max"] = os_min, os_max
    plan["oses"] = [row for row in OS_TABLE if os_min <= row[1] <= os_max]
    if not plan["oses"]:
        # The graphics card needs a newer macOS than the CPU rules cover: the CPU range applies
        plan["oses"] = [row for row in OS_TABLE if cpu_range[0] <= row[1] <= cpu_range[1]] or [OS_TABLE[0]]
        state("Video", "adjustment", "The card has a driver from macOS %s on and the rules of this CPU go up to %s: on the versions "
              "offered the video may stay without acceleration." % (os_min, cpu_range[1]))
        plan["os_min"], plan["os_max"] = plan["oses"][0][1], plan["oses"][-1][1]
    plan["default_os"] = next((r[0] for r in plan["oses"] if r[0] == "catalina"), plan["oses"][-1][0] if plan["oses"] else "")
    seen = []
    for kext in plan["kexts"]:
        if kext not in seen:
            seen.append(kext)
    plan["kexts"] = sorted(seen, key=KEXT_ORDER.index)
    plan["mode"] = "minimal" if plan["minimum"] or plan.get("platform_needed") else "full"
    return plan


def net_rules():
    """NET_TABLE plus the rows of fzmac_ids.json (if it exists next to the script); the ones in the file come first."""
    extra = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fzmac_ids.json")
    rows = []
    if os.path.isfile(extra):
        try:
            with open(extra, encoding="utf-8") as handle:
                rows = [tuple(row) for row in json.load(handle) if len(row) == 5]
        except (OSError, ValueError) as error:
            sys.stderr.write("WARNING: fzmac_ids.json ignored (%s).\n" % error)
    return rows + NET_TABLE


def net_lookup(rules, cls, vendor, device):
    for row_cls, ids, status, text, source in rules:
        if cls.startswith(row_cls) and ("%s:%s" % (vendor, device) in ids.split() or vendor + ":*" in ids.split()):
            return status, text, SOURCES.get(source, source)
    return None


def net_report(plan, profile):
    """One line per network card, Wi-Fi and Bluetooth: state, what to do and the source. Nothing here blocks."""
    rules = net_rules()
    lines = plan.setdefault("components", [])
    native = False
    for dev in profile.get("pci", []):
        kind = {"0200": "Ethernet", "0280": "Wi-Fi"}.get(dev["class"][:4])
        if not kind:
            continue
        ident = "%s:%s" % (dev["vendor"], dev["device"])
        if kind == "Wi-Fi" and ident in RTW88_IDS:
            plan["rtw88"] = ident  # the build includes AirPort_RTW88 and the old stack when the macOS is Sonoma or Sequoia
        kext = next((k for k, ids in ETH_KEXTS.items() if ident in ids), None)
        hit = net_lookup(rules, dev["class"], dev["vendor"], dev["device"])
        if kext:
            lines.append("%s %s: has a kext. %s included." % (kind, ident, kext))
        elif hit:
            lines.append("%s %s: %s. %s [source: %s]" % (kind, ident, hit[0], hit[1], hit[2]))
            native = native or (kind == "Ethernet" and hit[0] == "native")
        else:
            lines.append("%s %s: no record yet. There is no known driver in this table; the network of the minimum profile is a "
                         "USB adapter. If it works or fails, tell the project so that the table grows." % (kind, ident))
    for dev in profile.get("usb_devices", []):
        vendor = dev.get("id", ":").split(":")[0]
        if dev.get("id") in RTWLANU:
            lines.append("USB Wi-Fi %s: %s" % (dev["id"], USB_WIFI_TEXT))
        elif dev.get("id") in RTKBT_IDS:
            plan["rtkbt"] = dev["id"]
            lines.append("USB Bluetooth %s (%s): with a kext from macOS 12 on. RealtekBluetoothFirmware 1.0.2 and BlueToolFixup "
                         "included by the generator. [source: %s]" % (dev["id"], "internal" if dev.get("removable") == "fixed"
                                                                 else "external", RTKBT_BASE.split("/EFI/")[0]))
        elif vendor in USB_BT and (vendor in ("8087", "0a12") or "bluetooth" in dev.get("product", "").lower()):
            lines.append("USB Bluetooth %s (%s): %s. %s" % (dev["id"], "internal" if dev.get("removable") == "fixed" else "external",
                                                           USB_BT[vendor][0], USB_BT[vendor][1]))
        elif "bluetooth" in dev.get("product", "").lower():
            lines.append("USB Bluetooth %s: no record yet." % dev["id"])
    plan["components"] = ["%s%s" % (line, " (%d identical)" % lines.count(line) if lines.count(line) > 1 else "")
                          for index, line in enumerate(lines) if line not in lines[:index]]
    return native


def net_verify(plan, profile, kexts_dir):
    """In the build: checks each card against the IOPCIMatch of the network kext that was downloaded (the table is only a snapshot)."""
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
                print("  WARNING: %s %s does not list %s in its Info.plist; the card may be left without a driver." % (kext, info.get("CFBundleVersion", "?"), ident))


def print_plan(profile, plan):
    print("  Machine:   %s %s" % (profile.get("vendor", ""), profile.get("product", "")))
    print("  CPU:       %s (%d cores)" % (plan["cpu_name"], profile["cpu"]["cores"]))
    print("  Platform:  %s  |  %s" % (plan.get("platform", "no rule in the generator yet"), "laptop" if plan["laptop"] else "desktop"))
    print("  Video:     %s" % plan["graphics"])
    print("  SMBIOS:    %s" % plan.get("smbios", "-"))
    print("  macOS:     %s" % (", ".join(r[2] for r in plan["oses"]) or "none"))
    print("  Kexts:     %s" % ", ".join(plan["kexts"]))
    print("  SSDTs:     %s" % ", ".join(plan["ssdt"] + sorted(plan.get("raw_ssdt", {})) or ["-"]))
    print("  boot-args: %s" % " ".join(plan["boot_args"]))
    for item in plan.get("components", []):
        print("  Component: %s" % item)
    print("  State per component:")
    width = max(len(text) for text in STATES.values())
    for component, kind, text in plan["status"]:
        print("    [%s] %s: %s" % (STATES[kind].ljust(width), component, text))
    for title, key in (("Note", "notes"), ("Attention", "warnings"), ("Outside the tables", "unknown"),
                       ("Limit of basic video", "degraded"), ("Still to collect", "needs"), ("Data protection", "refuse")):
        for item in plan[key]:
            print("  %s: %s" % (title, item))
    if plan["bios"]:
        print("  BIOS before booting:")
        for item in plan["bios"]:
            print("    - %s" % item)
    print("  Minimum profile, always available: %s." % MINIMUM)
    if plan.get("platform_needed"):
        print("  Can it be tried: yes. One choice is missing: --platform with the most similar known platform (%s),"
              % ", ".join(name for name, _ in plan["platforms"]))
        print("                  your own EFI, or sending this profile to the project.")
    elif any(c == "Processor" and k == "no_record" for c, k, _ in plan["status"]):
        print("  Can it be tried: yes, as an attempt. The processor has no record yet; the generator uses the closest rules%s."
              % ("" if not plan["minimum"] else " and the minimum profile: " + "; ".join(plan["minimum"])))
    elif plan["minimum"]:
        print("  Can it be tried: yes. The generator uses what has a driver and covers the rest with the minimum profile: %s."
              % "; ".join(plan["minimum"]))
    else:
        print("  Can it be tried: yes. All the main components have a known way.")


# ---------------------------------------------------------------- components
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


# HFS+ driver (used to read the recovery image). "open" = OpenHfsPlus.efi, which comes with OpenCore.
# "apple" = Apple's HfsPlus.efi, downloaded from Acidanthera's OcBinaryData repository; the Dortania guide lists it
# as required (ktext.md). Measured in a virtual machine on 2026-11-13 with the Catalina recovery: reading the
# kernel took 3 s with Apple's; on the real hardware, with OpenHfsPlus, it took 212 s.
HFSPLUS_URL = "https://github.com/acidanthera/OcBinaryData/raw/master/Drivers/HfsPlus.efi"
HFSPLUS_SHA256 = "a55b5fff36578864ba6792c4c6369c71f6f35b61dd5a853ddf8583cd36c31d8f"  # checked on 2026-11-13


def driver_names(opts):
    return ["HfsPlus.efi" if d == "OpenHfsPlus.efi" and opts["hfs"] == "apple" else d for d in DRIVERS]


def fetch(url, dest, ttl=None):
    """ttl=None: file versioned by its name (release zip), valid forever. With ttl: content that changes at the same URL."""
    if fresh(dest, ttl):
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        request = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(request, timeout=120) as response, open(dest + ".part", "wb") as out:
            shutil.copyfileobj(response, out)
    except OSError as error:  # URLError, timeout and similar
        if fresh(dest, None):
            print("  WARNING: no network to update %s (%s); using the cached copy." % (os.path.basename(dest), error))
            return dest
        raise SystemExit("download failed: %s (%s)" % (url, error))
    os.replace(dest + ".part", dest)
    return dest


def release_info(repo):
    """Latest release: GitHub API and, if it refuses (60 req/h per IP without a token), the public release pages."""
    try:
        data = json.loads(http_get("https://api.github.com/repos/%s/releases/latest" % repo)[1])
        return {"tag_name": data["tag_name"],
                "assets": [{"name": a["name"], "browser_download_url": a["browser_download_url"]} for a in data["assets"]]}
    except (OSError, KeyError, ValueError):
        final = http_get("https://github.com/%s/releases/latest" % repo)[0]
        match = re.search(r"github\.com/([^/]+/[^/]+)/releases/tag/([^/?#]+)", final)
        if not match:
            raise SystemExit("could not find the latest release of %s" % repo)
        real, tag = match.groups()  # the repository may have been renamed: the redirect target counts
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
                raise SystemExit("no data for the release of %s: %s" % (repo, error))
            print("  WARNING: could not query %s; using the cached release." % repo)
    with open(tag_file) as handle:
        data = json.load(handle)
    for asset in data["assets"]:
        name = asset["name"]
        if pattern in name and name.endswith(".zip") and "DEBUG" not in name:
            if debug and any(a["name"] == name.replace("RELEASE", "DEBUG") for a in data["assets"]):
                name = name.replace("RELEASE", "DEBUG")
                return data["tag_name"], asset["browser_download_url"].replace("RELEASE", "DEBUG"), name
            return data["tag_name"], asset["browser_download_url"], name
    raise SystemExit("release of %s without asset '%s'" % (repo, pattern))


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
        raise SystemExit("%s not found in %s" % (name, root))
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
                raise SystemExit("%s: SHA-256 different from the expected one; download refused." % kext)
            root = extract(zip_path, os.path.join(cache, "k-" + kext))
            shutil.copytree(find_kext(root, kext + ".kext"), os.path.join(kexts_dir, kext + ".kext"))
            done[kext] = "sha256:" + digest[:16]
    return done


def realtek_wireless(plan, version):
    """AirPort_RTW88 Wi-Fi and RealtekBluetoothFirmware Bluetooth only on the versions that the drivers cover."""
    added = []
    if plan.get("rtw88") and version >= RTW88_MIN_OS:
        added += RTW88_KEXTS
    elif plan.get("rtw88"):
        plan["notes"].append("Wi-Fi %s: AirPort_RTW88 needs Sonoma 14.4 or newer; it is left out on this macOS." % plan["rtw88"])
    if plan.get("rtkbt") and version >= RTKBT_MIN_OS:
        added += ["RealtekBluetoothFirmware", "BlueToolFixup"]
    elif plan.get("rtkbt"):
        plan["notes"].append("Bluetooth %s: BlueToolFixup needs macOS 12 or newer; it is left out on this macOS." % plan["rtkbt"])
    if added:
        plan["kexts"] = sorted(set(plan["kexts"]) | set(added), key=KEXT_ORDER.index)
    return added


def copy_realtek(plan, kexts_dir, cache, done):
    """AirPort_RTW88 and the old stack come from the "Sonoma - Tahoe" folder of the release; Bluetooth, from the copy pinned by SHA-256."""
    if "AirPort_RTW88" in plan["kexts"]:
        tag, url, name = latest_asset(RTW88_REPO, "Airport", cache)
        root = extract(fetch(url, os.path.join(cache, name)), os.path.join(cache, "k-" + name[:-4]))
        sonoma = [d for d in glob.glob(os.path.join(root, "**", "*Sonoma*"), recursive=True)
                  if os.path.isdir(d) and "__MACOSX" not in d]
        if not sonoma:
            raise SystemExit("release %s of %s without the folder for Sonoma and newer" % (tag, RTW88_REPO))
        for kext in RTW88_KEXTS:
            dest = os.path.join(kexts_dir, kext + ".kext")
            shutil.copytree(find_kext(sonoma[0], kext + ".kext"), dest)
            if kext == "IO80211FamilyLegacy":
                # the AirPortBrcmNIC inside is the Broadcom driver: not used here, and OpenCore would inject the PlugIn
                shutil.rmtree(os.path.join(dest, "Contents", "PlugIns"), ignore_errors=True)
            done[kext] = tag
    if "RealtekBluetoothFirmware" in plan["kexts"]:
        dest = os.path.join(kexts_dir, "RealtekBluetoothFirmware.kext", "Contents")
        for rel, digest in RTKBT_FILES.items():
            path = fetch(RTKBT_BASE + rel, os.path.join(cache, "rtkbt", rel.replace("/", "_")))
            if sha256(path) != digest:
                os.remove(path)
                raise SystemExit("RealtekBluetoothFirmware %s: SHA-256 different from the expected one; download refused." % rel)
            os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
            shutil.copy(path, os.path.join(dest, rel))
        os.chmod(os.path.join(dest, "MacOS", "RealtekBluetoothFirmware"), 0o755)
        done["RealtekBluetoothFirmware"] = "1.0.2 sha256:" + RTKBT_FILES["MacOS/RealtekBluetoothFirmware"][:16]
    return done


def realtek_config(cfg, plan):
    """Kernel/Block of the system IOSkywalkFamily, kernel range of the old stack and Bluetooth NVRAM."""
    if "AirPort_RTW88" in plan["kexts"]:
        names = [k + ".kext" for k in RTW88_KEXTS]
        for entry in cfg["Kernel"]["Add"]:
            if entry["BundlePath"] in names:
                entry["MinKernel"] = "23.0.0"
        cfg["Kernel"]["Block"].append({"Arch": "Any", "Comment": "fzmacinstall: old Wi-Fi stack of AirPort_RTW88",
                                       "Enabled": True, "Identifier": "com.apple.iokit.IOSkywalkFamily",
                                       "MaxKernel": "", "MinKernel": "23.0.0", "Strategy": "Exclude"})
        # AirPort_RTW88 README (OPENCORE_GUIDE.txt) and HarveyYasuo's EFI: SecureBootModel Disabled
        cfg["Misc"]["Security"]["SecureBootModel"] = "Disabled"
    if "RealtekBluetoothFirmware" in plan["kexts"]:
        nvram = cfg["NVRAM"]["Add"][APPLE_BOOT_GUID]
        nvram.update(RTKBT_NVRAM)
        delete = cfg["NVRAM"].setdefault("Delete", {}).setdefault(APPLE_BOOT_GUID, [])
        delete += [key for key in RTKBT_NVRAM if key not in delete]


def kext_bundles(kexts_dir, names):
    """(BundlePath, Info.plist) of the kext and of its PlugIns. OpenCore only injects what is listed in Kernel/Add:
    without the PlugIns entries, VoodooPS2Controller loads without keyboard or trackpad."""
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
        if ident not in seen:  # VoodooInput comes inside VoodooPS2 and VoodooI2C: only one copy can load
            seen.add(ident)
            bundles.append((rel, info, ident))
    ordered, placed = [], set()

    def place(item):  # dependencies (OSBundleLibraries) before what depends on them
        if item[2] in placed:
            return
        placed.add(item[2])
        for other in bundles:
            if other[2] in (item[1].get("OSBundleLibraries") or {}):
                place(other)
        ordered.append(item)

    for item in bundles:
        if "/" not in item[0]:  # Dortania (troubleshooting): VoodooInput comes before VoodooPS2 and VoodooI2C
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
    """Layouts that the downloaded AppleALC has for the codec (read from the HDAConfigDefault of the kext itself)."""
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
        raise SystemExit("%s has to be compiled and iasl is neither installed (acpica-tools package) nor given in --iasl." % name)
    work = tempfile.mkdtemp(prefix="fzmac-ssdt-")
    source = os.path.join(work, name + ".dsl")
    with open(source, "w") as handle:
        handle.write(dsl)
    result = subprocess.run([tool, source], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode != 0 or not os.path.isfile(os.path.join(work, name + ".aml")):
        raise SystemExit("iasl failed on %s:\n%s" % (name, result.stdout.decode(errors="replace")))
    shutil.copy(source, acpi_dir)  # the .dsl stays next to it for auditing; OpenCore only loads what is in ACPI/Add
    shutil.copy(os.path.join(work, name + ".aml"), acpi_dir)
    shutil.rmtree(work)


def secure_boot_model(smbios, version):
    if version >= 14.0:
        return "Disabled"  # 14.4+: Default prevents the updates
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
    """Copies serial, MLB, UUID and ROM of a config.plist already in use. Generating another EFI must not change the Mac's identity:
    the Apple ID, iCloud and iMessage are tied to those numbers."""
    with open(source, "rb") as handle:
        old = plistlib.load(handle)["PlatformInfo"]["Generic"]
    if old.get("SystemProductName") != smbios:
        print("  WARNING: the EFI in use is %s and this one is %s; the old serial number is not valid for another model, so a new one was generated."
              % (old.get("SystemProductName"), smbios))
        return False
    for key in ("MLB", "ROM", "SystemSerialNumber", "SystemUUID"):
        generic[key] = old[key]
    print("  Identity kept from %s (serial %s)." % (source, old["SystemSerialNumber"]))
    return True


def video_tool(name, boot_args):
    """OpenCore menu entry that changes the boot-args only for the next boot. Uses the UEFI shell that already goes in the EFI
    (setvar command). Valid once: when it starts, OpenCore deletes and rewrites the boot-args of config.plist (NVRAM/Delete and Add)."""
    data = (" ".join(boot_args).encode("ascii") + b"\0").hex().upper()
    return {"Arguments": "fz -nomap -noversion -exit setvar boot-args -guid %s -bs -rt -nv =H%s" % (APPLE_BOOT_GUID, data),
            "Auxiliary": False, "Comment": "fzmacinstall: video", "Enabled": True, "Flavour": "Auto",
            "FullNvramAccess": False, "Name": name, "Path": "OpenShell.efi", "RealPath": False, "TextMode": False}


def video_menu(plan, tools, mode):
    """Driver first, basic video as a safety net, without leaving the user stuck on a black screen."""
    if plan.get("fb_only"):
        return ""  # there is no driver to turn on or off: the video is already the basic one
    if mode == "auto":
        mode = "try" if (plan.get("video") or {}).get("confidence") == "uncertain" else "driver"
    basic = [arg for arg in BASIC_VIDEO_ARGS if arg not in plan["boot_args"]]
    if mode == "driver":
        tools.insert(0, video_tool("Basic video (this boot only; then choose macOS)", plan["boot_args"] + basic))
    else:
        with_driver = list(plan["boot_args"])
        plan["boot_args"] = plan["boot_args"] + basic
        if mode == "try":
            tools.insert(0, video_tool("Try the video driver (this boot only; then choose macOS)", with_driver))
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
    if opts["xosi"]:  # values from the "Change _OSI to XOSI" table of Dortania's laptop guide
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
        # on FX/Jaguar the default A (Zen table) gives way to the set that the guide gives for the family; B and C still apply
        quirks.update(BOOTER_AMD[plan.get("booter", "A") if opts["booter"] == "A" else opts["booter"]])
    if opts["force_exit_bs"]:
        quirks["ForceExitBootServices"] = True
    else:
        quirks["ForceExitBootServices"] = False
    if opts["max_slide"]:
        # OpenCore, Configuration (ProvideMaxSlide): cuts the random kernel position above this value.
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
            plan["notes"].append("AppleALC has no layout 1 for this codec: using %s; valid ones: %s."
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
    # Dortania's laptop guides: firmware without XHCI hand-off; --release-usb off is for testing without the quirk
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
        raise SystemExit("AMD Vanilla patches not available.")
    with open(cache, "rb") as handle:
        patches = plistlib.load(handle)
    entries = patches["Kernel"]["Patch"]
    cores = profile["cpu"]["cores"]
    for entry in entries:
        if "cpuid_cores_per_package" in entry.get("Comment", ""):
            data = bytearray(entry["Replace"])
            data[1] = cores
            entry["Replace"] = bytes(data)
        if "fix pat" in entry.get("Comment", "").lower():  # only one of the two "fix PAT" stays on
            entry["Enabled"] = entry["Comment"].lower().startswith("shaneee") == (pat == "shaneee")
    cfg["Kernel"]["Patch"] = amd_tahoe_patches(entries)


# Two AMD Vanilla patches whose bytes changed in macOS 26 Tahoe. Each row: identifier, bytes searched up to the last
# kernel of the old form, that last kernel, bytes searched from the first kernel of the new form, that first kernel,
# replacement in the new form (None keeps the one of the old patch) and the version text for the comment.
# 1. IOPCIFamily, probeBusGated, "Disable 10 bit tags": the branch after the bit test is inverted in Darwin 25
#    (jb became jae). Find and Replace of ExtremeXT, AMD-OSX/AMD_Vanilla pull request 212, with thanks there to
#    Penguin766; the patch is by CaseySJ.
# 2. kernel, thread_invoke and thread_dispatch, "Remove non-monotonic time panic": the field of the thread moved from
#    0x48x to 0x49x in Darwin 25.4.0. Find of laobamac, AMD-OSX/AMD_Vanilla pull request 215; the patch is by Visual.
# Measured on an IdeaPad 1 82X5 (Ryzen 5 7520U) with macOS 26.7.5, Darwin 25.6.0: the old bytes of both are absent from
# the places they name and are found in other functions, where OpenCore applies them and reports success.
AMD_TAHOE = (
    ("com.apple.iokit.IOPCIFamily", "e0117200", "24.99.99", "e0117340", "25.0.0", "00000200", "26.0+"),
    ("kernel", "480000800400000f0000000000", "25.3.99", "480000900400000f0000000000", "25.4.0", None, "26.4+"),
)


def kernel_tuple(text):
    return tuple(int(part) for part in text.split(".")) if text else ()


def amd_tahoe_patches(entries):
    """The list with the Tahoe form of the two patches after the old one, which stops at the last kernel it serves."""
    out = []
    finds = {(e.get("Identifier"), bytes(e.get("Find", b"")).hex()) for e in entries}
    for entry in entries:
        out.append(entry)
        for ident, old, last, new, first, replace, label in AMD_TAHOE:
            if entry.get("Identifier") != ident or bytes(entry.get("Find", b"")).hex() != old:
                continue
            top = entry.get("MaxKernel", "")
            if top and kernel_tuple(top) < kernel_tuple(first):
                continue  # the list already limits the old form
            entry["MaxKernel"] = last
            if (ident, new) in finds:
                continue  # the list already brings the new form
            added = dict(entry, Find=bytes.fromhex(new), MinKernel=first, MaxKernel=top)
            if replace:
                added["Replace"] = bytes.fromhex(replace)
            comment = entry.get("Comment", "")
            head, sep, _ = comment.rpartition(" | ")
            added["Comment"] = (head + sep if sep else comment + " | ") + label
            out.append(added)
    return out


# ---------------------------------------------------------------- build
def hide_own_loader(source, efi):
    """The OpenCore release brings EFI/BOOT/.contentVisibility and EFI/OC/.contentVisibility with "Disabled"."""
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
        raise SystemExit("EFI not generated, to protect your data:\n  " + "\n  ".join(plan["refuse"]))
    if plan.get("platform_needed"):
        raise SystemExit("One choice is missing to generate the EFI: the generator has no rule for this CPU yet.\n"
                         "  To try with the rules of a known platform: --platform %s\n"
                         "  Other ways: your own EFI (option 4 of the installer) or sending the profile to the project."
                         % "|".join(name for name, _ in plan["platforms"]))
    if os_key not in [r[0] for r in OS_TABLE]:
        raise SystemExit("--os '%s' does not exist. Options: %s" % (os_key, ", ".join(r[0] for r in OS_TABLE)))
    if os_key not in [r[0] for r in plan["oses"]]:
        print("  WARNING: %s is outside the range that the rules cover for this hardware (%s). Generating anyway, as an attempt."
              % (os_key, ", ".join(r[0] for r in plan["oses"])))
    version = next(r[1] for r in OS_TABLE if r[0] == os_key)
    if plan.get("key") == "amd" and plan["smbios"] == "MacPro7,1" and version < 10.15:
        plan["smbios"] = "iMacPro1,1"  # Dortania: MacPro7,1 only exists from Catalina on
    if opts["smbios"]:
        plan["smbios"] = opts["smbios"]  # explicit A/B test; the default of the rules does not change
    plan["boot_args"] += [arg for arg in opts["boot_arg"] if arg not in plan["boot_args"]]
    tag, oc_root = get_opencore(cache, opts["oc_debug"])
    if os.path.exists(out):
        # Never delete a folder that is not from this generator: --out pointed at a mounted ESP would destroy another bootloader
        if os.path.ismount(out) or (os.listdir(out) and not os.path.exists(os.path.join(out, MARKER))):
            raise SystemExit("--out '%s' already exists and is not an output of this generator; use a new folder and copy the EFI afterwards." % out)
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
                raise SystemExit("the downloaded HfsPlus.efi does not match the expected digest; generate again or use --hfs open.")
            shutil.copy(path, os.path.join(oc_dir, "Drivers"))
            continue
        shutil.copy(os.path.join(source, "OC", "Drivers", driver), os.path.join(oc_dir, "Drivers"))
    shutil.copy(os.path.join(source, "OC", "Tools", "OpenShell.efi"), os.path.join(oc_dir, "Tools"))
    for name in plan["ssdt"]:
        shutil.copy(fetch(SSDT_URL % name, os.path.join(cache, "ssdt", name + ".aml")), os.path.join(oc_dir, "ACPI"))
    for name, dsl in plan.get("gen_ssdt", {}).items():
        compile_ssdt(name, dsl, os.path.join(oc_dir, "ACPI"), opts["iasl"])
        plan["ssdt"].append(name)
    for name, item in plan.get("raw_ssdt", {}).items():  # already built in AML; the .dsl goes along only for reading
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
        raise SystemExit("internal validation failed:\n  " + "\n  ".join(issues))
    print("  OpenCore %s%s, %d kexts, %d SSDTs. Internal validation: no problems."
          % (tag, " DEBUG" if opts["oc_debug"] else "", len(versions), len(plan["ssdt"])))
    print("  boot-args: %s" % " ".join(plan["boot_args"]))
    if opts["max_slide"]:
        print("  ProvideMaxSlide: %d (the kernel will only be placed at positions up to this value)" % opts["max_slide"])
    if plan.get("video_menu"):
        print("  Video in the OpenCore menu: mode %s (%s)." % (plan["video_menu"], {
            "driver": "default with the driver; entry 'Basic video (this boot only)' for emergencies",
            "try": "default on basic video; entry 'Try the video driver (this boot only)'",
            "basic": "default on basic video"}[plan["video_menu"]]))
    if external:
        tool = os.path.join(oc_root, "Utilities", "ocvalidate", "ocvalidate.linux")
        os.chmod(tool, 0o755)
        result = subprocess.run([tool, os.path.join(oc_dir, "config.plist")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = result.stdout.decode(errors="replace").strip().splitlines()
        print("  ocvalidate: %s" % (text[-1] if text else "no output"))
        if result.returncode != 0:
            raise SystemExit("ocvalidate rejected the configuration:\n" + "\n".join(text))
    else:
        print("  WARNING: ocvalidate not run (--no-external-tools).")
    if not real_serial:
        print("  WARNING: temporary serial from the Sample; no macserial. It boots, but generate a serial before using Apple services.")
    with open(os.path.join(out, "fzmac-report.json"), "w") as handle:
        json.dump({"os": os_key, "opencore": tag, "kexts": versions, "opts": opts,
                   "props": {path: {k: v.hex() for k, v in values.items()} for path, values in plan["props"].items()},
                   "plan": {k: v for k, v in plan.items() if k not in ("props", "oses")}}, handle, indent=1, default=str)


# ---------------------------------------------------------------- OpenCore menu
def menu_state(cfg):
    boot, policy = cfg["Misc"]["Boot"], cfg["Misc"]["Security"]["ScanPolicy"]
    buses = sorted(name for name, bit in MENU_BUS.items() if policy & bit)
    return {"mode": "staged" if boot["HideAuxiliary"] else "manual", "timeout": boot["Timeout"],
            "scan_policy": policy, "bus": buses}


def set_menu(root, mode, bus=("usb",), timeout=MENU_TIMEOUT):
    """Changes the menu of an EFI already generated (folder with EFI/OC/config.plist: output of the build or mounted EFI partition)."""
    path = os.path.join(root, "EFI", "OC", "config.plist")
    with open(path, "rb") as handle:
        cfg = plistlib.load(handle)
    boot = cfg["Misc"]["Boot"]
    boot.update({"ShowPicker": True, "PickerMode": "Builtin", "PollAppleHotKeys": True})
    if mode == "staged":
        policy = OC_SCAN_DEVICE_LOCK
        for name in bus:
            policy |= MENU_BUS[name]
        boot.update({"HideAuxiliary": True, "Timeout": int(timeout)})
        cfg["Misc"]["Security"]["ScanPolicy"] = policy
        for tool in cfg["Misc"]["Tools"]:
            tool["Auxiliary"] = True  # tools only appear with SPACE and never become the default entry
        with open(os.path.join(root, "EFI", "BOOT", ".contentVisibility"), "w") as handle:
            handle.write("Disabled")
    else:
        boot.update({"HideAuxiliary": False, "Timeout": 0})
        cfg["Misc"]["Security"]["ScanPolicy"] = 0
    with open(path, "wb") as handle:
        plistlib.dump(cfg, handle)
    return menu_state(cfg)


# ---------------------------------------------------------------- validation
def compare(sample, cfg, path, issues):
    for key, value in sample.items():
        if key.startswith("#"):
            continue
        where = "%s/%s" % (path, key)
        if key not in cfg:
            issues.append("%s is missing" % where)
        elif type(cfg[key]) is not type(value) and not (isinstance(value, (int, bool)) and isinstance(cfg[key], (int, bool)) and type(cfg[key]) is type(value)):
            issues.append("wrong type at %s" % where)
        elif isinstance(value, dict) and path.count("/") < 2 and key not in ("Add", "Delete", "Block", "Patch"):
            compare(value, cfg[key], where, issues)


def validate(root, sample_path):
    issues = []
    efi = os.path.join(root, "EFI")
    oc_dir = os.path.join(efi, "OC")
    for required in (os.path.join(efi, "BOOT", "BOOTx64.efi"), os.path.join(oc_dir, "OpenCore.efi"), os.path.join(oc_dir, "config.plist")):
        if not os.path.isfile(required):
            issues.append("missing file: %s" % required)
    if issues:
        return issues
    with open(os.path.join(oc_dir, "config.plist"), "rb") as handle:
        cfg = plistlib.load(handle)
    with open(sample_path, "rb") as handle:
        sample = plistlib.load(handle)
    compare(sample, cfg, "", issues)
    if os.path.exists(os.path.join(root, MARKER)) and not own_loader_hidden(efi):
        # Only for an EFI generated here: on your own EFI the file is the choice of whoever built it
        issues.append("EFI/BOOT/.contentVisibility with 'Disabled' is missing: the menu would show OpenCore itself as an 'EFI' entry")
    for entry in cfg["ACPI"]["Add"]:
        if not os.path.isfile(os.path.join(oc_dir, "ACPI", entry["Path"])):
            issues.append("missing SSDT: %s" % entry["Path"])
    names = []
    for entry in cfg["Kernel"]["Add"]:
        bundle = os.path.join(oc_dir, "Kexts", entry["BundlePath"])
        names.append(entry["BundlePath"][:-5])
        if not os.path.isfile(os.path.join(bundle, entry["PlistPath"])):
            issues.append("missing Info.plist: %s" % entry["BundlePath"])
        if entry["ExecutablePath"] and not os.path.isfile(os.path.join(bundle, entry["ExecutablePath"])):
            issues.append("missing binary: %s" % entry["BundlePath"])
    if names and names[0] != "Lilu":
        issues.append("Lilu has to be the first kext")
    if "VirtualSMC" in names:
        for plugin in ("SMCProcessor", "SMCSuperIO", "SMCBatteryManager"):
            if plugin in names and names.index(plugin) < names.index("VirtualSMC"):
                issues.append("%s before VirtualSMC" % plugin)
    if len(set(names)) != len(names):
        issues.append("repeated kext")
    idents = []
    for entry in cfg["Kernel"]["Add"]:
        plist = os.path.join(oc_dir, "Kexts", entry["BundlePath"], entry["PlistPath"])
        if os.path.isfile(plist):
            with open(plist, "rb") as handle:
                info = plistlib.load(handle)
            idents.append((info.get("CFBundleIdentifier", ""), set(info.get("OSBundleLibraries") or {})))
    loaded = [i for i, _ in idents]
    if len(set(loaded)) != len(loaded):
        issues.append("two kexts with the same CFBundleIdentifier")
    for index, (ident, needs) in enumerate(idents):
        for dep in needs & set(loaded):
            if loaded.index(dep) > index:
                issues.append("%s loaded before its dependency %s" % (ident, dep))
    for top in set(n.split(".kext/")[0] for n in names):
        for plugin in glob.glob(os.path.join(oc_dir, "Kexts", top + ".kext", "Contents", "PlugIns", "*.kext")):
            with open(os.path.join(plugin, "Contents", "Info.plist"), "rb") as handle:
                if plistlib.load(handle).get("CFBundleIdentifier") not in loaded:
                    issues.append("PlugIn outside Kernel/Add: %s" % os.path.relpath(plugin, os.path.join(oc_dir, "Kexts")))
    patches = cfg["Kernel"]["Patch"]
    if cfg["Kernel"]["Quirks"]["ProvideCurrentCpuInfo"]:  # AMD configuration
        cores = [p["Replace"][1] for p in patches if "cpuid_cores_per_package" in p.get("Comment", "")]
        if len(cores) < 4 or 0 in cores or len(set(cores)) != 1:
            issues.append("AMD Vanilla cpuid_cores_per_package patches missing or without the number of cores")
        if not cfg["Kernel"]["Emulate"]["DummyPowerManagement"]:
            issues.append("AMD without DummyPowerManagement")
    for driver in cfg["UEFI"]["Drivers"]:
        if driver["Enabled"] and not os.path.isfile(os.path.join(oc_dir, "Drivers", driver["Path"])):
            issues.append("missing driver: %s" % driver["Path"])
    for tool in cfg["Misc"]["Tools"]:
        if tool["Enabled"] and not os.path.isfile(os.path.join(oc_dir, "Tools", tool["Path"])):
            issues.append("missing tool: %s" % tool["Path"])
    policy = cfg["Misc"]["Security"]["ScanPolicy"]
    if policy & 1:
        issues.append("ScanPolicy with the file system lock (bit 0) hides the recovery on FAT32")
    if policy and not policy & OC_SCAN_DEVICE_LOCK:
        issues.append("ScanPolicy with device types, but without OC_SCAN_DEVICE_LOCK (bit 1)")
    if cfg["Misc"]["Security"]["Vault"] == "Secure":
        issues.append("Vault Secure without a signed vault prevents the boot")
    if cfg["Misc"]["Boot"]["HideAuxiliary"]:  # staged menu
        if not own_loader_hidden(efi):
            issues.append("staged menu without EFI/BOOT/.contentVisibility: OpenCore would call itself in a loop")
        if not policy & OC_SCAN_DEVICE_LOCK:
            issues.append("staged menu without the device lock in ScanPolicy: the default entry could be on another disk")
        if not cfg["Misc"]["Boot"]["ShowPicker"]:
            issues.append("staged menu with ShowPicker off: SPACE would stop working as the emergency exit")
        if any(not tool["Auxiliary"] for tool in cfg["Misc"]["Tools"] if tool["Enabled"]):
            issues.append("staged menu with a non-auxiliary tool: on the first boot the menu would stay on it")
    elif cfg["Misc"]["Boot"]["Timeout"]:
        issues.append("Timeout on outside the staged menu: the default entry may be on another disk")
    generic = cfg["PlatformInfo"]["Generic"]
    if len(generic["ROM"]) != 6:
        issues.append("ROM must have 6 bytes")
    if not re.match(r"^[0-9A-F-]{36}$", generic["SystemUUID"]):
        issues.append("invalid SystemUUID")
    return issues


# ---------------------------------------------------------------- AI review (optional)
AI_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "risks", "unknown_devices", "suggested_adjustments"],
    "properties": {
        "summary": {"type": "string"},
        "risks": {"type": "array", "items": {"type": "string"}},
        "unknown_devices": {"type": "array", "items": {"type": "string"}},
        "suggested_adjustments": {"type": "array", "items": {"type": "string"}},
    },
}
AI_SYSTEM = ("You review OpenCore plans for macOS on a PC, following Dortania's OpenCore Install Guide. "
             "You receive a hardware profile and the plan computed by rules. Identify PCI devices that the plan "
             "does not handle, concrete risks and config.plist adjustments. Do not make up support: if you do not know, say so. "
             "Answer in English.")


def ai_review(profile, plan):
    """It only suggests: the result is shown to the user and never changes the plan by itself."""
    try:
        import anthropic
    except ImportError:
        raise SystemExit("SDK missing: pip install anthropic")
    client = anthropic.Anthropic()
    content = json.dumps({"profile": profile, "plan": {k: v for k, v in plan.items() if k != "props"}},
                         ensure_ascii=False, default=str)
    response = client.beta.messages.create(
        model="claude-opus-5-5", max_tokens=16000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        system=AI_SYSTEM, output_config={"effort": "high", "format": {"type": "json_schema", "schema": AI_SCHEMA}},
        messages=[{"role": "user", "content": content}])
    if response.stop_reason == "refusal":
        raise SystemExit("the model refused the review.")
    text = next(block.text for block in response.content if block.type == "text")
    data = json.loads(text)
    print("  Summary: %s" % data["summary"])
    for title, key in (("Risk", "risks"), ("Device", "unknown_devices"), ("Suggestion", "suggested_adjustments")):
        for item in data[key]:
            print("  %s: %s" % (title, item))


# ---------------------------------------------------------------- CLI
def load(path):
    with open(path) as handle:
        return json.load(handle)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--identity-from", dest="identity_from", default="", metavar="CONFIG.plist",
                        help="(build) keeps serial, MLB, UUID and ROM of the config.plist of an EFI already in use")
    sub = parser.add_subparsers(dest="cmd")
    c = sub.add_parser("collect"); c.add_argument("--acpi-dir")
    p = sub.add_parser("plan"); p.add_argument("--profile", required=True); p.add_argument("--json")
    b = sub.add_parser("build"); b.add_argument("--profile", required=True); b.add_argument("--os", required=True)
    b.add_argument("--out", required=True); b.add_argument("--cache", required=True)
    b.add_argument("--no-external-tools", action="store_true")
    for cmd in (p, b):
        cmd.add_argument("--allow-fb-only", dest="fb_only", action="store_true",
                         help="kept for compatibility: basic video (framebuffer) is already automatic")
        cmd.add_argument("--platform", default="", help="tries with the rules of a known platform (%s)"
                         % ", ".join(list(INTEL) + ["amd"]))
        cmd.add_argument("--i2c-mode", dest="i2c_mode", choices=["polling", "polling-gpio", "auto"], default="polling",
                         help="with --i2c-hid. polling: no interrupt and no AMD GPIO driver; polling-gpio: no interrupt; "
                              "auto: the driver decides")
        cmd.add_argument("--acpi-dir", dest="acpi_dir", default="", help="folder with the target's DSDT.aml/SSDT*.aml (for custom SSDTs)")
        cmd.add_argument("--tether", choices=["none", "android"], default="none", help="includes HoRNDIS for the recovery")
        cmd.add_argument("--i2c-hid", dest="i2c_hid", action="store_true", help="includes VoodooI2C + VoodooI2CHID/satellite")
        cmd.add_argument("--hide-nvme", dest="hide_nvme", action="store_true", help="hides the internal NVMe from macOS")
        cmd.add_argument("--lang", default="en-US:0", help="prev-lang:kbd, e.g. pt-BR:128 (ABNT2)")
        cmd.add_argument("--xosi", action="store_true", help="includes SSDT-XOSI and the _OSI -> XOSI rename (broad ACPI adjustment)")
    b.add_argument("--booter", choices=sorted(BOOTER_AMD), default="A", help="set of Booter quirks for AMD")
    b.add_argument("--amd-pat", dest="amd_pat", choices=["algrey", "shaneee"], default="algrey",
                   help="AMD Vanilla 'fix PAT' patch: algrey (default) or shaneee (faster video on AMD; A/B test)")
    b.add_argument("--max-slide", dest="max_slide", type=int, default=0, choices=range(0, 255), metavar="0-254",
                   help="limit of the random slide (ProvideMaxSlide); 0 = no limit. Use the value measured on the machine")
    b.add_argument("--hfs", choices=["open", "apple"], default="open",
                   help="HFS+ driver: open (OpenHfsPlus, comes with OpenCore) or apple (HfsPlus.efi, reads the recovery faster)")
    b.add_argument("--release-usb", dest="release_usb", choices=["auto", "on", "off"], default="auto",
                   help="ReleaseUsbOwnership quirk: auto (on for laptops), on or off")
    b.add_argument("--force-exit-bs", dest="force_exit_bs", action="store_true",
                   help="turns on ForceExitBootServices (only if the log shows 'Boot failed - Aborted' right after EXITBS:START)")
    b.add_argument("--video", choices=["auto", "driver", "try", "basic"], default="auto",
                   help="video entries in the menu: driver, try, basic or auto")
    b.add_argument("--oc-debug", dest="oc_debug", action="store_true", help="uses OpenCore DEBUG (detailed log on the ESP)")
    b.add_argument("--iasl", default="", help="path of iasl for generated SSDTs")
    b.add_argument("--smbios", default="", help="forces the SMBIOS (e.g. MacBookPro16,3) for an A/B test")
    b.add_argument("--boot-arg", dest="boot_arg", action="append", default=[], help="extra boot-arg (e.g. npci=0x3000)")
    v = sub.add_parser("validate"); v.add_argument("--efi", required=True); v.add_argument("--sample", required=True)
    m = sub.add_parser("menu", help="shows or changes the OpenCore menu of an EFI already generated")
    m.add_argument("--efi", required=True, help="folder that contains EFI/OC/config.plist (output of the build or mounted EFI partition)")
    m.add_argument("--mode", choices=sorted(MENU_LABEL), help="staged: goes on by itself; manual: shows everything and waits")
    m.add_argument("--bus", action="append", choices=sorted(MENU_BUS), help="bus of the disk at boot (default: usb)")
    m.add_argument("--timeout", type=int, default=MENU_TIMEOUT, help="seconds to wait in the staged mode")
    m.add_argument("--label", action="store_true", help="prints only the name of the installer for the current mode")
    a = sub.add_parser("ai-review"); a.add_argument("--profile", required=True)
    args = parser.parse_args()
    opts = {k: getattr(args, k) for k in DEFAULT_OPTS if hasattr(args, k)}
    if args.cmd == "collect":
        profile = collect()
        if args.acpi_dir:
            profile["acpi_dump"] = {"dir": os.path.abspath(args.acpi_dir), "tables": collect_acpi(args.acpi_dir)}
        profile["acpi_raw"] = collect_acpi_raw()
        if not profile["acpi_raw"]:
            sys.stderr.write("WARNING: profile without the ACPI tables (needs root). I2C trackpad and other custom adjustments "
                             "depend on them: run it again with sudo.\n")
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
        print("\n".join(issues) if issues else "no problems")
        sys.exit(1 if issues else 0)
    elif args.cmd == "menu":
        if args.mode:
            if args.mode == "staged" and args.timeout < 3:
                raise SystemExit("--timeout below 3 s leaves no time to press SPACE.")
            menu_st = set_menu(args.efi, args.mode, args.bus or ["usb"], args.timeout)
        else:
            with open(os.path.join(args.efi, "EFI", "OC", "config.plist"), "rb") as handle:
                menu_st = menu_state(plistlib.load(handle))
        if args.label:
            print(MENU_LABEL[menu_st["mode"]])
        elif menu_st["mode"] == "staged":
            print("  Staged menu: goes on by itself after %d s; scans only %s (ScanPolicy 0x%X); SPACE stops the countdown and shows everything."
                  % (menu_st["timeout"], "/".join(menu_st["bus"]) or "?", menu_st["scan_policy"]))
        else:
            print("  Manual menu: shows all the entries and waits for the choice (ScanPolicy 0x%X)." % menu_st["scan_policy"])
    elif args.cmd == "ai-review":
        profile = load(args.profile)
        ai_review(profile, analyze(profile))
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
