#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""fzmac_video_exp.py: video experiment in a second OpenCore instance, with automatic return.

What it is for: testing a risky video configuration (for example, presenting a GPU with no driver as if it were a
model that Apple supports) without touching the configuration that already works.

How it works:
  - The EFI that works stays in EFI/OC and does not change (it only gains a menu entry).
  - "make" creates EFI/OCX: a copy of EFI/OC with the experiment's properties in config.plist.
  - "arm" writes the script of the menu entry "Video EXPERIMENT". When chosen, it creates a firmware boot option
    pointing to EFI\\OCX\\OpenCore.efi, marks that option in BootNext (valid for ONE boot) and reboots.
  - If the experiment hangs, crashes or gives a black screen: power off and on. The firmware has already erased
    BootNext and the boot goes back to EFI/OC by itself.
  - "remove" deletes EFI/OCX and the menu entry.

Subcommands:
  make   --efi DIR --gpu-path PATH --device-id HEX [--model TEXT] [--rom FILE] [--weg FOLDER.kext]
         [--boot-arg ARG ...] [--drop-arg ARG ...]
  arm    --efi DIR (--disk DISK_OR_IMAGE --part N | --part-guid GUID --part-start LBA --part-size LBAS)
  remove --efi DIR

DIR is the folder that contains EFI/OC (the mounted EFI partition, or the folder made by fzmac_hw.py build).
Standard library only; Python 3.7+. Writes to no disk other than the files inside DIR.
Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only
"""
import argparse
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import uuid

EFI_GLOBAL = "8BE4DF61-93CA-11D2-AA0D-00E098032B8C"
APPLE_BOOT = "7C436110-AB2A-4BBB-A880-FE41995C9F82"
BOOT_NUM = 0x0F2A          # fixed number of the experiment's boot option (Boot0F2A)
MARKER = ".fzexp"
TOOL_DIR = "fzexp"
TOOL_NAME = "Video EXPERIMENT (one boot; if it fails, power off and on)"
INSTANCE = "FZEXP"


def load_plist(path):
    with open(path, "rb") as handle:
        return plistlib.load(handle)


def save_plist(data, path):
    with open(path, "wb") as handle:
        plistlib.dump(data, handle)


def paths(root):
    oc = os.path.join(root, "EFI", "OC")
    if not os.path.isfile(os.path.join(oc, "config.plist")) or not os.path.isfile(os.path.join(oc, "OpenCore.efi")):
        raise SystemExit("%s has no EFI/OC/config.plist and EFI/OC/OpenCore.efi." % root)
    return oc, os.path.join(root, "EFI", "OCX")


def remove(root):
    oc, ocx = paths(root)
    if os.path.isdir(ocx):
        if not os.path.exists(os.path.join(ocx, MARKER)):
            raise SystemExit("%s exists and was not created by this tool; not deleting it." % ocx)
        shutil.rmtree(ocx)
    shutil.rmtree(os.path.join(oc, "Tools", TOOL_DIR), ignore_errors=True)
    cfg = load_plist(os.path.join(oc, "config.plist"))
    cfg["Misc"]["Tools"] = [t for t in cfg["Misc"]["Tools"] if not t.get("Path", "").startswith(TOOL_DIR + "/")]
    save_plist(cfg, os.path.join(oc, "config.plist"))
    print("  Experiment removed: EFI/OCX deleted and menu entry taken out.")


def nsh(lines):
    return "\r\n".join(lines) + "\r\n"


def unarmed_script():
    return nsh(["@echo -off",
                'echo "fzmacinstall: the experiment has not been armed for this disk yet."',
                'echo "On Linux, run: fzmac_video_exp.py arm --efi FOLDER --disk DISK --part 1"',
                "pause", "exit"])


def make(root, args):
    oc, ocx = paths(root)
    if not re.match(r"^PciRoot\(0x[0-9A-Fa-f]+\)(/Pci\(0x[0-9A-Fa-f]+,0x[0-9A-Fa-f]+\))+$", args.gpu_path):
        raise SystemExit("--gpu-path must have the form PciRoot(0x1)/Pci(0x8,0x1)/Pci(0x0,0x0).")
    if not re.match(r"^[0-9A-Fa-f]{4}$", args.device_id):
        raise SystemExit("--device-id must have 4 hexadecimal digits, e.g. 73ff.")
    remove(root)
    shutil.copytree(oc, ocx)
    open(os.path.join(ocx, MARKER), "w").close()
    cfg = load_plist(os.path.join(ocx, "config.plist"))
    cfg["Misc"]["Boot"]["InstanceIdentifier"] = INSTANCE
    props = dict(cfg["DeviceProperties"]["Add"].get(args.gpu_path, {}))
    props["device-id"] = struct.pack("<I", int(args.device_id, 16))   # 73ff -> FF 73 00 00
    if args.model:
        props["model"] = args.model
    if args.rom:
        with open(args.rom, "rb") as handle:
            props["ATY,bin_image"] = handle.read()
    cfg["DeviceProperties"]["Add"][args.gpu_path] = props
    if args.weg:
        info_path = os.path.join(args.weg, "Contents", "Info.plist")
        if not os.path.isfile(info_path):
            raise SystemExit("--weg must point to the WhateverGreen.kext folder.")
        name = os.path.basename(os.path.normpath(args.weg))
        dest = os.path.join(ocx, "Kexts", name)
        if not os.path.isdir(dest):
            shutil.copytree(args.weg, dest)
        entries = cfg["Kernel"]["Add"]
        if not any(e["BundlePath"] == name for e in entries):
            executable = load_plist(info_path).get("CFBundleExecutable", "")
            entry = {"Arch": "Any", "BundlePath": name, "Comment": "fzmacinstall: experiment", "Enabled": True,
                     "ExecutablePath": "Contents/MacOS/" + executable if executable else "",
                     "MaxKernel": "", "MinKernel": "", "PlistPath": "Contents/Info.plist"}
            after = next((i for i, e in enumerate(entries) if e["BundlePath"] == "Lilu.kext"), -1)
            if after < 0:
                raise SystemExit("the config has no Lilu.kext; WhateverGreen depends on it.")
            entries.insert(after + 1, entry)
    nvram = cfg["NVRAM"]["Add"][APPLE_BOOT]
    current = [a for a in nvram.get("boot-args", "").split() if a not in args.drop_arg]
    nvram["boot-args"] = " ".join(current + [a for a in args.boot_arg if a not in current])
    cfg["Misc"]["Tools"] = [t for t in cfg["Misc"]["Tools"] if not t.get("Path", "").startswith(TOOL_DIR + "/")]
    save_plist(cfg, os.path.join(ocx, "config.plist"))

    # Menu entry in the normal instance: its own UEFI shell, with the startup.nsh script next to it
    tool_dir = os.path.join(oc, "Tools", TOOL_DIR)
    os.makedirs(tool_dir)
    shell = os.path.join(oc, "Tools", "OpenShell.efi")
    if not os.path.isfile(shell):
        raise SystemExit("EFI/OC/Tools/OpenShell.efi does not exist; the menu entry needs it.")
    shutil.copy(shell, tool_dir)
    with open(os.path.join(tool_dir, "startup.nsh"), "w", newline="") as handle:
        handle.write(unarmed_script())
    main = load_plist(os.path.join(oc, "config.plist"))
    main["Misc"]["Tools"].insert(0, {
        "Arguments": "fz -nointerrupt -noversion", "Auxiliary": False, "Comment": "fzmacinstall: video experiment",
        "Enabled": True, "Flavour": "Auto", "FullNvramAccess": True, "Name": TOOL_NAME,
        "Path": TOOL_DIR + "/OpenShell.efi", "RealPath": True, "TextMode": False})
    save_plist(main, os.path.join(oc, "config.plist"))
    print("  EFI/OCX created (instance %s)." % INSTANCE)
    print("  %s: device-id=%s%s%s" % (args.gpu_path, props["device-id"].hex().upper(),
                                      ", model=" + args.model if args.model else "",
                                      ", ATY,bin_image=%d bytes" % len(props["ATY,bin_image"]) if args.rom else ""))
    print("  boot-args of the experiment: %s" % nvram["boot-args"])
    print("  Next, arm it: fzmac_video_exp.py arm --efi %s --disk DISK --part 1" % root)


def part_info(disk, number):
    """GUID, first sector and size of the partition, read with sgdisk -i (read-only)."""
    result = subprocess.run(["sgdisk", "-i", str(number), disk], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = result.stdout.decode(errors="replace")
    guid = re.search(r"Partition unique GUID: (\S+)", text)
    first = re.search(r"First sector: (\d+)", text)
    last = re.search(r"Last sector: (\d+)", text)
    if result.returncode != 0 or not (guid and first and last):
        raise SystemExit("could not read partition %s of %s:\n%s" % (number, disk, text))
    return guid.group(1), int(first.group(1)), int(last.group(1)) - int(first.group(1)) + 1


def load_option(description, number, guid, start, size, path):
    """EFI_LOAD_OPTION with short path HD(...)/file (UEFI 2.x, sections 3.1.3 and 10.3.5.1)."""
    hd = struct.pack("<BBHIQQ", 4, 1, 42, number, start, size) + uuid.UUID(guid).bytes_le + bytes([2, 2])
    name = path.encode("utf-16-le") + b"\0\0"
    file_node = struct.pack("<BBH", 4, 4, 4 + len(name)) + name
    device_path = hd + file_node + bytes([0x7F, 0xFF, 4, 0])
    return struct.pack("<IH", 1, len(device_path)) + description.encode("utf-16-le") + b"\0\0" + device_path


def arm(root, args):
    oc, ocx = paths(root)
    tool_dir = os.path.join(oc, "Tools", TOOL_DIR)
    if not os.path.isdir(ocx) or not os.path.isdir(tool_dir):
        raise SystemExit("run the make subcommand first.")
    if args.disk:
        guid, start, size = part_info(args.disk, args.part)
    elif args.part_guid and args.part_start is not None and args.part_size is not None:
        guid, start, size = args.part_guid, args.part_start, args.part_size
    else:
        raise SystemExit("give --disk and --part, or --part-guid, --part-start and --part-size.")
    option = load_option("fzmac video experiment", args.part, guid, start, size, "\\EFI\\OCX\\OpenCore.efi")
    script = nsh([
        "@echo -off",
        'echo "fzmacinstall: video EXPERIMENT."',
        'echo "The next boot uses the EFI\\OCX folder, only once."',
        'echo "If the screen goes black, hangs or crashes: hold the power button, then power on again."',
        'echo "The following boot goes back to the normal configuration by itself."',
        "setvar Boot%04X -guid %s -bs -rt -nv =H%s" % (BOOT_NUM, EFI_GLOBAL, option.hex().upper()),
        "if %lasterror% ne 0 then",
        '  echo "ERROR writing the boot option. Nothing was changed. Use the normal configuration."',
        "  pause", "  exit", "endif",
        "setvar BootNext -guid %s -bs -rt -nv =H%s" % (EFI_GLOBAL, struct.pack("<H", BOOT_NUM).hex().upper()),
        "if %lasterror% ne 0 then",
        '  echo "ERROR writing BootNext. Nothing was changed. Use the normal configuration."',
        "  pause", "  exit", "endif",
        'echo "Done. Rebooting in 3 seconds..."',
        "stall 3000000", "reset"])
    with open(os.path.join(tool_dir, "startup.nsh"), "w", newline="") as handle:
        handle.write(script)
    print("  Experiment armed for partition %d (GUID %s, start %d, %d sectors)." % (args.part, guid, start, size))
    print("  In the OpenCore menu, choose: %s" % TOOL_NAME)


def main():
    parser = argparse.ArgumentParser(description="Video experiment in a separate OpenCore instance")
    sub = parser.add_subparsers(dest="cmd")
    m = sub.add_parser("make")
    m.add_argument("--efi", required=True)
    m.add_argument("--gpu-path", required=True, help="path of the GPU, e.g. PciRoot(0x1)/Pci(0x8,0x1)/Pci(0x0,0x0)")
    m.add_argument("--device-id", required=True, help="device-id to present, 4 hex digits, e.g. 73ff")
    m.add_argument("--model", default="", help="name to show in the system")
    m.add_argument("--rom", default="", help="video BIOS file for ATY,bin_image")
    m.add_argument("--weg", default="", help="WhateverGreen.kext folder to include only in the experiment")
    m.add_argument("--boot-arg", action="append", default=[], help="extra argument only for the experiment (repeatable)")
    m.add_argument("--drop-arg", action="append", default=[], help="argument to take out in the experiment (repeatable)")
    a = sub.add_parser("arm")
    a.add_argument("--efi", required=True)
    a.add_argument("--disk", default="", help="disk or image where the EFI is written (read with sgdisk -i)")
    a.add_argument("--part", type=int, default=1, help="number of the EFI partition")
    a.add_argument("--part-guid", default="")
    a.add_argument("--part-start", type=int)
    a.add_argument("--part-size", type=int)
    r = sub.add_parser("remove")
    r.add_argument("--efi", required=True)
    args = parser.parse_args()
    if args.cmd == "make":
        make(args.efi, args)
    elif args.cmd == "arm":
        arm(args.efi, args)
    elif args.cmd == "remove":
        remove(args.efi)
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
