#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""fzmac_bootdiag.py - OpenCore boot diagnosis for any machine.

Standard library only (Python 3.7+). It writes to no disk, except for the
"adjust" command with --write, which edits ONE config.plist and makes a copy first.

Commands:
  logs     reads the OpenCore DEBUG logs (opencore-*.txt on the EFI partition) and,
           if there are any, the macOS records (system.log). Tells which boot passed,
           which one hung, how long each phase took and whether the hang follows the
           value of "slide" (position of the kernel in memory, drawn at each boot).
  adjust   changes, in a config.plist already written, only what affects the handoff to the kernel:
           fixed slide, slide limit (ProvideMaxSlide), ForceExitBootServices, other
           Booter/Quirks options and the swap of a driver. Never touches serial numbers.

The OpenCore log ends at EXITBS:START (from there on the firmware is off and
there is nowhere to write), so the log alone does NOT tell if the boot hung later.
macOS tells: each boot that reaches the system leaves a BOOT_TIME line in
/private/var/log/system.log. An OpenCore boot with no BOOT_TIME right after = hung.
"""
import argparse
import calendar
import datetime
import glob
import gzip
import os
import plistlib
import re
import shutil
import sys

APPLE_GUID = "7C436110-AB2A-4BBB-A880-FE41995C9F82"
MATCH_WINDOW = 180   # seconds between EXITBS:START and the macOS BOOT_TIME to match the two
SLOW_PHASE = 30.0    # seconds from which a phase enters the list of slow phases


def stamp(text):
    minutes, millis = text.split(":")
    return int(minutes) + int(millis) / 1000.0


def epoch(text, fmt):
    return calendar.timegm(datetime.datetime.strptime(text, fmt).timetuple())


def read_text(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rb") as handle:
        return handle.read().replace(b"\0", b"").decode("utf-8", "replace").replace("\r", "")


# ---------------------------------------------------------------- OpenCore logs
def parse_oc_log(path):
    lines = []
    for raw in read_text(path).split("\n"):
        m = re.match(r"(\d+:\d+) (\d+:\d+) (.*)", raw)
        if m:
            lines.append((stamp(m.group(1)), stamp(m.group(2)), m.group(3)))
    log = {"file": os.path.basename(path), "lines": len(lines), "attempts": [], "valid_slides": "", "usb": "",
           "boot_time": "", "version": "", "quirks": ""}

    def first(pattern, group=1):
        for _, _, text in lines:
            m = re.search(pattern, text)
            if m:
                return m.group(group)
        return ""

    log["boot_time"] = first(r"Boot timestamp - (.*)")
    log["version"] = first(r"OpenCore (\S+) is loading")
    log["valid_slides"] = first(r"OCABC: (Valid slides - .*|All slides are usable.*)")
    log["quirks"] = (first(r"OCABC: (ALRBL.*)") + " " + first(r"OCABC: (FEXITBS.*)")).strip()
    for _, _, text in lines:
        if text.startswith("OCB: Adding fs") and "L:1" in text:
            log["usb"] = "/".join(re.findall(r"USB\([^)]*\)", text)) or "(not USB)"
    current = None
    for index, (when, delta, text) in enumerate(lines):
        m = re.search(r"OCB: Should boot from \d+\. (.*?) \(", text)
        if m:
            current = {"entry": m.group(1), "t_choice": when, "phases": [], "failed": "", "slide": None,
                       "kernel": "", "digest": "", "exitbs": None, "exitbs_epoch": None, "last": "",
                       "ramdisk": False}
            log["attempts"].append(current)
            continue
        if current is None:
            continue
        if delta >= SLOW_PHASE:
            current["phases"].append((round(delta, 1), text[:80]))
        if text.startswith("OCB: Perform boot") and ".dmg" in text:
            current["ramdisk"] = True   # recovery: runs from an image loaded in memory
        m = re.search(r"#MBA:OUT\] \((.*)\)", text)
        if m:
            s = re.search(r"slide=(\d+)", m.group(1))
            current["slide"] = int(s.group(1)) if s else None
            if "rootdmg" in m.group(1):
                current["ramdisk"] = True   # second stage of the installer: also runs from memory
        m = re.search(r"Result of 64-bit XNU hook on (.*?) \((\w+)\) is", text)
        if m and not current["kernel"]:
            current["kernel"], current["digest"] = m.group(1).split("\\")[-1], m.group(2)
            current["kernel_read"] = round(delta, 1)
        m = re.search(r"EXITBS:START\] (\S+)", text)
        if m:
            current["exitbs"] = when
            try:
                current["exitbs_epoch"] = epoch(m.group(1), "%Y-%m-%dT%H:%M:%S")
            except ValueError:
                pass
        if "Boot failed" in text or "StartImage failed" in text:
            current["failed"] = text[:60]
        if re.search(r"LD:LKC\] \} Err|#STOP", text):
            current["failed"] = current["failed"] or text[:60]
        current["last"] = text[:70]
    return log


def macos_boot_times(paths):
    boots, shutdowns = [], []
    for path in paths:
        for line in read_text(path).split("\n"):
            m = re.search(r"BOOT_TIME (\d+)", line)
            if m:
                boots.append(int(m.group(1)))
            m = re.search(r"SHUTDOWN_TIME: (\d+)", line)
            if m:
                shutdowns.append(int(m.group(1)))
    return sorted(set(boots)), sorted(set(shutdowns))


def classify(attempt, boots, have_macos, manual):
    """Returns (result, reason). Results: passed, hung, failed, other, unknown."""
    if attempt["key"] in manual:
        return manual[attempt["key"]], "given on the command line"
    if attempt["failed"]:
        return "failed", attempt["failed"]
    if attempt["exitbs"] is None:
        return "other", "not a macOS boot, or it did not reach EXITBS:START"
    if not have_macos:
        return "unknown", "no macOS record to compare with"
    if attempt["ramdisk"]:
        return "unknown", "recovery/installer runs from memory and leaves no record on the disk"
    start = attempt["exitbs_epoch"]
    if start is not None:
        for boot in boots:
            if 0 <= boot - start <= MATCH_WINDOW:
                return "passed", "kernel started %d s later (BOOT_TIME)" % (boot - start)
    return "hung", "no macOS BOOT_TIME within %d s" % MATCH_WINDOW


def cmd_logs(args):
    files = sorted(glob.glob(os.path.join(args.oc, "opencore-*.txt")))
    if not files:
        raise SystemExit("no opencore-*.txt in %s (the log only exists with OpenCore DEBUG)." % args.oc)
    boots, _ = macos_boot_times(args.macos_log)
    manual = {}
    for result, values in (("hung", args.hung), ("passed", args.passed)):
        for value in values:
            for key in value.split(","):
                manual[key.strip()] = result
    rows = []
    for path in files:
        log = parse_oc_log(path)
        for number, attempt in enumerate(log["attempts"], 1):
            attempt["key"] = log["file"][9:26]
            result, why = classify(attempt, boots, bool(args.macos_log), manual)
            rows.append((log, attempt, result, why))
    print("Boots recorded by OpenCore: %d in %d files. Kernel starts recorded by macOS: %d."
          % (len(rows), len(files), len(boots)))
    print()
    print("%-18s %-16s %-6s %-11s %-9s %s" % ("log", "entry", "slide", "result", "kernel(s)", "reason"))
    for log, attempt, result, why in rows:
        print("%-18s %-16s %-6s %-11s %-9s %s" % (attempt["key"], attempt["entry"][:16],
              attempt["slide"] if attempt["slide"] is not None else "-", result,
              attempt.get("kernel_read", "-"), why))
    slow = [(a["key"], p) for _, a, _, _ in rows for p in a["phases"] if "FreeHotKeys" not in p[1]]
    if slow:
        print()
        print("Slow phases before the handoff to the kernel (not a hang; the boot went on):")
        for key, (seconds, text) in slow:
            print("  %s: %.0f s at \"%s\"" % (key, seconds, text))
        print("  Reading the kernel slowly from inside the recovery image is expected in the first stage.")
    valid = sorted({log["valid_slides"] for log, _, _, _ in rows if log["valid_slides"]})
    if valid:
        print()
        print("Slide range that OpenCore considers usable: %s" % "; ".join(valid))
    good = sorted(a["slide"] for _, a, r, _ in rows if r == "passed" and a["slide"] is not None)
    bad = sorted(a["slide"] for _, a, r, _ in rows if r in ("hung", "failed") and a["slide"] is not None)
    print()
    if not bad:
        print("No boot classified as hung or failed. Nothing to conclude about slide.")
        return
    print("slide of the boots that passed: %s" % (good or "none"))
    print("slide of the boots that hung or failed: %s" % bad)
    if len(good) >= 3 and len(bad) >= 2 and max(good) < min(bad):
        print()
        print("HYPOTHESIS (the data splits the two groups with no overlap): the boot hangs when slide goes above")
        print("some value between %d and %d. Test: one boot with slide=%d (should hang) and three with slide=%d (should pass)."
              % (max(good) + 1, min(bad), min(bad), max(good)))
        print("If confirmed, limit the draw: %s adjust --config PATH/config.plist --max-slide %d --write"
              % (os.path.basename(sys.argv[0]), max(good)))
        print("Source: OpenCore documentation, ProvideMaxSlide option (\"random boot failures ... the randomized slide")
        print("falls into the unavailable range\").")
    elif len(good) >= 3 and len(bad) >= 2 and max(bad) < min(good):
        print()
        print("HYPOTHESIS: the boot hangs with a low slide (up to %d) and passes with a high one (from %d)." % (max(bad), min(good)))
        print("OpenCore has no minimum slide option; try fixing a good value: adjust --slide %d." % min(good))
    else:
        print()
        print("The slide values of the two groups overlap, or there are few boots: slide alone does not explain it.")
        print("Collect more boots (at least 3 of each kind) before concluding.")


# ---------------------------------------------------------------- config.plist adjustment
def cmd_adjust(args):
    with open(args.config, "rb") as handle:
        cfg = plistlib.load(handle)
    changes = []
    quirks = cfg["Booter"]["Quirks"]
    nvram = cfg["NVRAM"]["Add"][APPLE_GUID]
    boot_args = nvram.get("boot-args", "")
    if args.max_slide is not None:
        if not 0 <= args.max_slide <= 254:
            raise SystemExit("--max-slide accepts 0 (no limit) to 254.")
        if args.max_slide and not quirks.get("ProvideCustomSlide"):
            raise SystemExit("ProvideMaxSlide only works with ProvideCustomSlide on (ocvalidate rule).")
        changes.append("Booter/Quirks/ProvideMaxSlide: %s -> %s" % (quirks.get("ProvideMaxSlide", 0), args.max_slide))
        quirks["ProvideMaxSlide"] = args.max_slide
    if args.slide is not None:
        words = [w for w in boot_args.split() if not w.startswith("slide=")]
        if args.slide != "off":
            if not args.slide.isdigit() or not 0 <= int(args.slide) <= 255:
                raise SystemExit("--slide accepts a number from 0 to 255, or off to go back to the random draw.")
            words.append("slide=%d" % int(args.slide))
        new = " ".join(words)
        changes.append("boot-args: \"%s\" -> \"%s\"" % (boot_args, new))
        nvram["boot-args"] = new
    if args.force_exit_bs is not None:
        value = args.force_exit_bs == "on"
        changes.append("Booter/Quirks/ForceExitBootServices: %s -> %s" % (quirks.get("ForceExitBootServices", False), value))
        quirks["ForceExitBootServices"] = value
    for item in args.booter_quirk:
        name, _, value = item.partition("=")
        if name not in quirks or not isinstance(quirks[name], bool) or value not in ("on", "off"):
            raise SystemExit("--booter-quirk expects Name=on or Name=off, with a name that already exists in Booter/Quirks: %s" % item)
        changes.append("Booter/Quirks/%s: %s -> %s" % (name, quirks[name], value == "on"))
        quirks[name] = value == "on"
    for item in args.swap_driver:
        old, _, new = item.partition("=")
        entries = [d for d in cfg["UEFI"]["Drivers"] if d.get("Path") == old]
        target = os.path.join(os.path.dirname(os.path.abspath(args.config)), "Drivers", new)
        if not entries or not new:
            raise SystemExit("--swap-driver expects OLD=NEW and OLD must be in UEFI/Drivers: %s" % item)
        if not os.path.isfile(target):
            raise SystemExit("first copy the file %s to %s" % (new, os.path.dirname(target)))
        for entry in entries:
            entry["Path"] = new
        changes.append("UEFI/Drivers: %s -> %s" % (old, new))
    if not changes:
        print("Current state of %s:" % args.config)
        print("  boot-args: %s" % boot_args)
        for key in ("ProvideCustomSlide", "ProvideMaxSlide", "ForceExitBootServices", "EnableSafeModeSlide"):
            print("  %s: %s" % (key, quirks.get(key)))
        return
    print("Changes in %s:" % args.config)
    for change in changes:
        print("  " + change)
    print("  (PlatformInfo and serial numbers are not touched)")
    if not args.write:
        print("Nothing was written. Repeat with --write to apply.")
        return
    backup = "%s.fz-before-%s" % (args.config, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(args.config, backup)
    with open(args.config, "wb") as handle:
        plistlib.dump(cfg, handle)
    print("Written. Copy of the previous file: %s" % backup)
    print("To undo: copy that copy back over config.plist.")


def main():
    parser = argparse.ArgumentParser(description="OpenCore boot diagnosis (fzmacinstall).")
    sub = parser.add_subparsers(dest="cmd")
    logs = sub.add_parser("logs", help="classifies the boots and looks for a relation with slide")
    logs.add_argument("--oc", required=True, help="folder with the opencore-*.txt files (root of the EFI partition)")
    logs.add_argument("--macos-log", action="append", default=[],
                      help="macOS system.log (repeatable; accepts .gz). On macOS: /private/var/log/system.log*")
    logs.add_argument("--hung", action="append", default=[], help="logs that you saw hang, e.g. 2026-11-12-190726")
    logs.add_argument("--passed", action="append", default=[], help="logs that you saw pass")
    adj = sub.add_parser("adjust", help="adjusts slide/ProvideMaxSlide/ForceExitBootServices in a config.plist")
    adj.add_argument("--config", required=True)
    adj.add_argument("--max-slide", dest="max_slide", type=int, help="0 to 254; 0 removes the limit")
    adj.add_argument("--slide", help="fixes slide=N in the boot-args; off goes back to the random draw")
    adj.add_argument("--force-exit-bs", dest="force_exit_bs", choices=["on", "off"])
    adj.add_argument("--booter-quirk", dest="booter_quirk", action="append", default=[],
                     help="turns a Booter/Quirks option on or off, e.g. SetupVirtualMap=off (repeatable)")
    adj.add_argument("--swap-driver", dest="swap_driver", action="append", default=[],
                     help="swaps a driver in UEFI/Drivers, e.g. OpenHfsPlus.efi=HfsPlus.efi (the new one already copied to Drivers)")
    adj.add_argument("--write", action="store_true", help="applies (without this it only shows what would change)")
    args = parser.parse_args()
    if args.cmd == "logs":
        cmd_logs(args)
    elif args.cmd == "adjust":
        cmd_adjust(args)
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
