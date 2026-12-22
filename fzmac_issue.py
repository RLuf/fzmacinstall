#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""fzmac_issue.py: builds the diagnostic package and the link to a pre-filled issue. Optional.

Nothing is sent by itself. The program creates a .zip file and shows an address; the user is the one who opens
the page, attaches the file and sends it.

Usage:
  fzmac_issue.py pack [--efi DIR] [--workdir DIR] [--profile FILE] [--plan FILE] [--collect]
                      [--stage TEXT] [--note TEXT] [--mask] [--out DIR] [--repo OWNER/REPO] [--extra PATH ...]

  --efi      EFI partition of the disk, already mounted (preferably read-only). From it come the OpenCore
             logs (opencore-*.txt), the panics (panic-*.txt), config.plist and the SysReport folder.
  --workdir  fzmacinstall work folder (default: /var/tmp/fzmacinstall): profile, plan and generator report.
  --collect  collects the hardware profile of this machine now (runs fzmac_hw.py collect).
  --mask     replaces the serial numbers with marks. The default is to KEEP them: the project asks for them for the analysis.

Standard library only; Python 3.7+.
Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only
"""
import argparse
import datetime
import glob
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile

REPO = "RLuf/fzmacinstall"
MAX_LOGS = 12                    # the newest logs are enough and keep the package small
MAX_ATTACH = 25 * 1024 * 1024    # GitHub: 25 MB per attachment that is not an image or a video
MAX_URL = 6000                   # GitHub returns "414 URI Too Long" above the server limit; stays well below
TEXT_EXT = (".txt", ".json", ".plist", ".log", ".md", ".panic", ".dsl")
STAGES = ["the OpenCore menu does not appear or is empty",
          "stops after choosing the entry in OpenCore (frozen screen)",
          "kernel panic or reboot by itself",
          "macOS opens, but something does not work (video, sound, network, Wi-Fi, Bluetooth, trackpad, USB)",
          "other"]
WARNING = """ATTENTION, read before choosing:
  The package contains SERIAL NUMBERS: the serial, MLB, UUID and ROM generated for macOS (in config.plist and
  in the OpenCore logs), MAC addresses of the network cards and, in the SysReport folder, the identification
  that the manufacturer wrote in the BIOS.
  The project asks you to keep them, because they help the analysis.
  The GitHub issue is PUBLIC: anyone with the link can download what you attach."""


def read_plist(path):
    with open(path, "rb") as handle:
        return plistlib.load(handle)


def copy_if(src, dest_dir, name=None):
    if src and os.path.isfile(src):
        os.makedirs(dest_dir, exist_ok=True)
        shutil.copy(src, os.path.join(dest_dir, name or os.path.basename(src)))
        return True
    return False


def run(cmd, timeout=60):
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return result.stdout.decode(errors="replace")
    except (OSError, subprocess.TimeoutExpired) as error:
        return "did not run: %s\n" % error


def collect_efi(efi, pkg):
    """Copies from the EFI partition only what is useful for the diagnosis. Writes nothing to it."""
    found = []
    dest = os.path.join(pkg, "opencore")
    logs = sorted(glob.glob(os.path.join(efi, "opencore-*.txt")), key=os.path.getmtime, reverse=True)[:MAX_LOGS]
    for path in logs + sorted(glob.glob(os.path.join(efi, "panic-*.txt"))):
        copy_if(path, dest)
    found.append("%d OpenCore logs and %d panics written by OpenCore"
                 % (len(logs), len(glob.glob(os.path.join(efi, "panic-*.txt")))))
    if copy_if(os.path.join(efi, "EFI", "OC", "config.plist"), dest):
        found.append("OpenCore config.plist")
    if os.path.isdir(os.path.join(efi, "SysReport")):
        shutil.copytree(os.path.join(efi, "SysReport"), os.path.join(dest, "SysReport"))
        found.append("SysReport folder (tables written by OpenCore)")
    lines = []
    for root, _, files in os.walk(os.path.join(efi, "EFI")):
        for name in sorted(files):
            full = os.path.join(root, name)
            lines.append("%10d  %s" % (os.path.getsize(full), os.path.relpath(full, efi)))
    with open(os.path.join(dest, "EFI-tree.txt"), "w") as handle:
        handle.write("\n".join(sorted(lines, key=lambda l: l.split("  ", 1)[1])) + "\n")
    return found


def secrets(pkg):
    """Values to replace when the user asks: those of PlatformInfo/Generic in the package's config.plist."""
    values = []
    path = os.path.join(pkg, "opencore", "config.plist")
    if os.path.isfile(path):
        generic = read_plist(path).get("PlatformInfo", {}).get("Generic", {})
        for key in ("SystemSerialNumber", "MLB", "SystemUUID"):
            if len(str(generic.get(key, ""))) >= 8:
                values.append(str(generic[key]))
        rom = generic.get("ROM", b"")
        if isinstance(rom, bytes) and len(rom) == 6:
            values += [rom.hex(), ":".join("%02x" % b for b in rom), "-".join("%02x" % b for b in rom)]
    return values


def mask(pkg):
    values = secrets(pkg)
    shutil.rmtree(os.path.join(pkg, "opencore", "SysReport", "SMBIOS"), ignore_errors=True)  # manufacturer identification
    path = os.path.join(pkg, "opencore", "config.plist")
    if os.path.isfile(path):
        cfg = read_plist(path)
        generic = cfg.get("PlatformInfo", {}).get("Generic", {})
        for key in ("SystemSerialNumber", "MLB", "SystemUUID"):
            if key in generic:
                generic[key] = "<removed>"
        if "ROM" in generic:
            generic["ROM"] = bytes(6)
        with open(path, "wb") as handle:
            plistlib.dump(cfg, handle)
    mac = re.compile(r"\b((?:[0-9A-Fa-f]{2}[:-]){3})(?:[0-9A-Fa-f]{2}[:-]){2}[0-9A-Fa-f]{2}\b")
    for root, _, files in os.walk(pkg):
        for name in files:
            if not name.lower().endswith(TEXT_EXT):
                continue
            full = os.path.join(root, name)
            with open(full, "rb") as handle:
                raw = handle.read()
            # Real UTF-16 has a zero every two bytes from the start. The OpenCore log is plain text padded with
            # zeros at the end: that one is still read byte by byte.
            wide = raw[:2] in (b"\xff\xfe", b"\xfe\xff") or (len(raw) >= 64 and raw[1:64:2] == bytes(32))
            text = raw.decode("utf-16" if wide else "latin1", errors="replace")
            for value in values:
                text = re.sub(re.escape(value), "<removed>", text, flags=re.I)
            text = mac.sub(lambda m: m.group(1) + "xx:xx:xx", text)  # only the card manufacturer stays
            with open(full, "wb") as handle:
                handle.write(text.encode("utf-16" if wide else "latin1", errors="replace"))
    return len(values)


def build_url(repo, title, body):
    """Only title and body: labels and assignees need permission on the repository; without it GitHub shows the 404 page."""
    base = "https://github.com/%s/issues/new?" % repo
    while True:
        url = base + urllib.parse.urlencode({"title": title, "body": body})
        if len(url) <= MAX_URL or len(body) < 200:
            return url
        body = body[:len(body) * 3 // 4].rstrip() + "\n\n(text shortened; the rest is in SUMMARY.txt inside the attachment)"


def pack(args):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    work = tempfile.mkdtemp(prefix="fzmac-issue-")
    pkg = os.path.join(work, "pkg")
    os.makedirs(pkg)
    here = os.path.dirname(os.path.abspath(__file__))
    found = []
    if args.efi:
        if not os.path.isdir(os.path.join(args.efi, "EFI")):
            raise SystemExit("%s has no EFI folder: mount the EFI partition of the disk and pass the mount point." % args.efi)
        found += collect_efi(args.efi, pkg)
    gen = os.path.join(pkg, "generator")
    for label, path in (("hardware profile", args.profile or os.path.join(args.workdir, "profile.json")),
                        ("generator plan", args.plan or os.path.join(args.workdir, "plan.json")),
                        ("generator report", os.path.join(args.workdir, "EFI-staged", "fzmac-report.json"))):
        if copy_if(path, gen):
            found.append(label)
    if args.collect:
        os.makedirs(gen, exist_ok=True)
        with open(os.path.join(gen, "profile-collected-now.json"), "w") as handle:
            handle.write(run([sys.executable, os.path.join(here, "fzmac_hw.py"), "collect"]))
        found.append("hardware profile collected now")
    diag = os.path.join(here, "fzmac_bootdiag.py")
    if args.efi and os.path.isfile(diag):  # boot diagnosis, when it is installed
        with open(os.path.join(pkg, "opencore", "boot-diagnosis.txt"), "w") as handle:
            handle.write(run([sys.executable, diag, "logs", "--oc", args.efi]))
        found.append("boot diagnosis")
    host = os.path.join(pkg, "linux")
    os.makedirs(host)
    with open(os.path.join(host, "system.txt"), "w") as handle:
        handle.write(run(["uname", "-a"]) + run(["sh", "-c", "cat /etc/os-release 2>/dev/null | head -4"]))
    for extra in args.extra:
        if os.path.isdir(extra):
            shutil.copytree(extra, os.path.join(pkg, "extra", os.path.basename(os.path.normpath(extra))))
        else:
            copy_if(extra, os.path.join(pkg, "extra"))
    masked = mask(pkg) if args.mask else 0
    stage = args.stage or "not given"
    summary = ["fzmacinstall: diagnostic package created on Linux at %s" % stamp,
               "Where the problem appears: %s" % stage,
               "Description: %s" % (args.note or "(not given)"),
               "Serial numbers: %s" % ("replaced with marks at the user's request" if args.mask else "kept"),
               "Contents: %s" % ("; ".join(found) or "only the summary")]
    with open(os.path.join(pkg, "SUMMARY.txt"), "w") as handle:
        handle.write("\n".join(summary) + "\n")
    out_dir = args.out or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    zip_path = os.path.join(out_dir, "fzmac-issue-%s.zip" % stamp)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, _, files in os.walk(pkg):
            for name in sorted(files):
                full = os.path.join(root, name)
                archive.write(full, os.path.relpath(full, pkg))
    shutil.rmtree(work)
    user = os.environ.get("SUDO_UID")
    if user and os.geteuid() == 0:  # ran with sudo: the file belongs to the user, not to root
        os.chown(zip_path, int(user), int(os.environ.get("SUDO_GID", user)))
    size = os.path.getsize(zip_path)
    machine = ""
    for candidate in (os.path.join(args.workdir, "profile.json"), args.profile or ""):
        try:
            with open(candidate) as handle:
                data = json.load(handle)
            machine = ("%s %s" % (data.get("vendor", ""), data.get("product", ""))).strip()
            break
        except (OSError, ValueError):
            pass
    title = "[%s] %s" % (machine or "machine not given", stage)
    body = "\n".join(["**Where the problem appears:** %s" % stage,
                      "**What happens:** %s" % (args.note or "(describe it here)"),
                      "",
                      "**Machine:** %s" % (machine or "(give brand and model)"),
                      "**Package:** %s" % "; ".join(found),
                      "**Serial numbers in the package:** %s" % ("replaced with marks" if args.mask else "kept"),
                      "",
                      "**Attachment:** drag the file `%s` into this box." % os.path.basename(zip_path),
                      "",
                      "_Opened by fzmac_issue.py._"])
    url = build_url(args.repo, title, body)
    print("  Package: %s (%d KB)%s" % (zip_path, size // 1024, "; %d values replaced with marks" % masked if args.mask else ""))
    if size > MAX_ATTACH:
        print("  WARNING: GitHub accepts attachments up to 25 MB. Take the larger files out of the .zip before attaching.")
    print("  Now:")
    print("    1. Open the address below in the browser (you need a GitHub account).")
    print("    2. Drag the .zip file into the text box of the issue.")
    print("    3. Check the text and send it. If you do not want to send it, close the page and delete the .zip.")
    print("  " + url)
    opener = shutil.which("xdg-open") or shutil.which("open")
    if opener and not args.no_open and os.geteuid() != 0:  # never opens a browser as root
        subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return zip_path


def main():
    parser = argparse.ArgumentParser(description="Diagnostic package and issue link (optional)")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("pack")
    p.add_argument("--efi", default="", help="EFI partition of the disk, already mounted")
    p.add_argument("--workdir", default=os.environ.get("FZ_WORKDIR", "/var/tmp/fzmacinstall"))
    p.add_argument("--profile", default="")
    p.add_argument("--plan", default="")
    p.add_argument("--collect", action="store_true", help="collects the profile of this machine now")
    p.add_argument("--stage", default="", help="where the problem appears")
    p.add_argument("--note", default="", help="description in one line")
    p.add_argument("--mask", action="store_true", help="replaces the serial numbers with marks (default: keep them)")
    p.add_argument("--out", default="", help="folder for the .zip (default: the current folder)")
    p.add_argument("--repo", default=os.environ.get("FZ_ISSUE_REPO", REPO))
    p.add_argument("--extra", action="append", default=[], help="file or folder to include (repeatable)")
    p.add_argument("--no-open", action="store_true", default=os.environ.get("FZ_ISSUE_NO_OPEN") == "1",
                   help="only shows the address; does not open the browser (or FZ_ISSUE_NO_OPEN=1)")
    sub.add_parser("stages")
    sub.add_parser("warning")
    args = parser.parse_args()
    if args.cmd == "pack":
        pack(args)
    elif args.cmd == "stages":
        print("\n".join(STAGES))
    elif args.cmd == "warning":
        print(WARNING)
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
