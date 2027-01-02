#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026-2027 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""Checks amd_tahoe_patches: the two AMD Vanilla patches that changed in macOS 26 Tahoe.

python3 tests/amd-tahoe.py [patches.plist]   # with a file, the same checks run on that list too
"""
import copy
import os
import plistlib
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fzmac_hw as hw  # noqa: E402

PCI = "com.apple.iokit.IOPCIFamily"
BASE = "__ZN11IOPCIBridge13probeBusGatedEP14probeBusParams"
checks = 0


def ok(condition, text):
    global checks
    checks += 1
    if not condition:
        raise SystemExit("FAILED: " + text)


def patch(comment, ident, find, mask, replace, rmask, count, low, high, base=""):
    return {"Arch": "x86_64", "Base": base, "Comment": comment, "Count": count, "Enabled": True,
            "Find": bytes.fromhex(find), "Identifier": ident, "Limit": 0, "Mask": bytes.fromhex(mask),
            "MaxKernel": high, "MinKernel": low, "Replace": bytes.fromhex(replace),
            "ReplaceMask": bytes.fromhex(rmask), "Skip": 0}


def old_list():
    """The three entries as AMD Vanilla master brings them, plus one that must stay as it is."""
    return [
        patch("algrey | _commpage_populate | Remove rdmsr | 10.13+", "kernel", "b9a00100000f32", "",
              "66906690669090", "", 1, "17.0.0", "25.99.99"),
        patch("CaseySJ | probeBusGated | Disable 10 bit tags | 12.0+", PCI, "e0117200", "f0fffff0", "00000300",
              "00000f00", 1, "21.0.0", "25.99.99", BASE),
        patch("Visual | thread_quantum_expire, thread_unblock, thread_invoke | Remove non-monotonic time panic | 12.0+",
              "kernel", "48000000020000480000580000000f0000000000", "ff00000fffffffff0000ff000000ff0000000000",
              "0000000000000000000000000000669066906690", "0000000000000000000000000000ffffffffffff", 3, "21.0.0",
              "25.99.99"),
        patch("Visual | thread_invoke, thread_dispatch | Remove non-monotonic time panic | 12.0+", "kernel",
              "480000800400000f0000000000", "480000f0ffffffff0000000000", "00000000000000669066906690",
              "00000000000000ffffffffffff", 2, "21.0.0", "25.99.99"),
    ]


def matches(entry, data):
    """True when the bytes are what the patch searches, with its mask."""
    find, mask = entry["Find"], entry["Mask"] or b"\xff" * len(entry["Find"])
    return len(data) == len(find) and all(d & m == f & m for d, f, m in zip(data, find, mask))


def patched(entry, data):
    mask = entry["ReplaceMask"] or b"\xff" * len(data)
    return bytes((d & ~m & 0xff) | (r & m) for d, r, m in zip(data, entry["Replace"], mask))


def serves(entry, kernel):
    low, high = hw.kernel_tuple(entry["MinKernel"]), hw.kernel_tuple(entry["MaxKernel"])
    return (not low or low <= kernel) and (not high or kernel <= high)


def check(entries, name):
    before = copy.deepcopy(entries)
    out = hw.amd_tahoe_patches(entries)
    pci = [e for e in out if e["Identifier"] == PCI and "10 bit tags" in e["Comment"]]
    tsc = [e for e in out if e["Comment"].startswith("Visual | thread_invoke, thread_dispatch")]
    ok(len(pci) == 2 and len(tsc) == 2, name + ": one old and one new entry for each patch")
    ok(len(before) <= len(out) <= len(before) + 2, name + ": nothing removed, at most two added")
    # kernels: Sequoia 15.8.5, Tahoe 26.0, 26.3, 26.4 and 26.7.5
    for kernel, want_pci, want_tsc in (((24, 6, 0), 0, 0), ((25, 0, 0), 1, 0), ((25, 3, 0), 1, 0), ((25, 4, 0), 1, 1),
                                       ((25, 6, 0), 1, 1)):
        on_pci = [i for i, e in enumerate(pci) if serves(e, kernel)]
        on_tsc = [i for i, e in enumerate(tsc) if serves(e, kernel)]
        ok(on_pci == [want_pci], "%s: Darwin %s takes one form of the PCI patch" % (name, kernel))
        ok(on_tsc == [want_tsc], "%s: Darwin %s takes one form of the time patch" % (name, kernel))
    # probeBusGated as read in the two systems: bt esi,0x11 / jb (15.8.5) and bt ebx,0x11 / jae (26.7.5)
    sequoia, tahoe = bytes.fromhex("e6117206"), bytes.fromhex("e311734a")
    ok(matches(pci[0], sequoia) and not matches(pci[0], tahoe), name + ": old PCI form only on the old bytes")
    ok(matches(pci[1], tahoe) and not matches(pci[1], sequoia), name + ": new PCI form only on the new bytes")
    ok(patched(pci[0], sequoia) == bytes.fromhex("e6117306"), name + ": old PCI form turns jb into jae")
    ok(patched(pci[1], tahoe) == bytes.fromhex("e311724a"), name + ": new PCI form turns jae into jb")
    ok(pci[1]["Base"] == pci[0]["Base"] and pci[1]["Count"] == 1, name + ": new PCI form keeps base and count")
    # thread field at 0x488 (Darwin 24.6.0) and 0x490 (Darwin 25.6.0); bytes built here in the form the patch
    # searches: cmp with a 32-bit displacement, then jcc rel32
    at488 = bytes.fromhex("483b8e88040000" + "0f82aabbccdd")
    at490 = bytes.fromhex("483b8e90040000" + "0f82aabbccdd")
    ok(matches(tsc[0], at488) and not matches(tsc[0], at490), name + ": old time form only on 0x48x")
    ok(matches(tsc[1], at490) and not matches(tsc[1], at488), name + ": new time form only on 0x49x")
    ok(patched(tsc[1], at490)[7:] == bytes.fromhex("669066906690"), name + ": new time form removes the jump")
    ok(tsc[1]["Mask"] == tsc[0]["Mask"] and tsc[1]["Replace"] == tsc[0]["Replace"] and tsc[1]["Count"] == 2,
       name + ": new time form keeps mask, replacement and count")
    ok("26.0+" in pci[1]["Comment"] and "26.4+" in tsc[1]["Comment"] and pci[1]["Comment"].startswith("CaseySJ")
       and tsc[1]["Comment"].startswith("Visual"), name + ": comments keep the author and say the version")
    # every other entry is untouched, and in the same order
    rest = [e for e in out if e not in pci and e not in tsc]
    ok(rest == [e for e in before if "10 bit tags" not in e["Comment"]
                and not e["Comment"].startswith("Visual | thread_invoke, thread_dispatch")],
       name + ": the other entries are the same")
    again = hw.amd_tahoe_patches(copy.deepcopy(out))
    ok(again == out, name + ": a second pass changes nothing")
    plistlib.dumps({"Kernel": {"Patch": out}})
    return out


first = check(old_list(), "list without the Tahoe forms")
ok([e["Comment"].split(" | ")[1] for e in first] == ["_commpage_populate", "probeBusGated", "probeBusGated",
   "thread_quantum_expire, thread_unblock, thread_invoke", "thread_invoke, thread_dispatch",
   "thread_invoke, thread_dispatch"], "each new form comes right after the old one")

# a list that already brings the PCI form of Tahoe, as the beta branch of AMD Vanilla does
beta = old_list()
beta[1]["MaxKernel"] = "24.99.99"
beta[1]["Comment"] = "CaseySJ | probeBusGated | Disable 10 bit tags | 12.0-15.x"
beta.insert(2, patch("CaseySJ | probeBusGated | Disable 10 bit tags | 26.0+", PCI, "e0117340", "f0fffff0", "00000200",
                     "00000f00", 1, "25.0.0", "25.99.99", BASE))
second = check(beta, "list that already has the PCI form")
ok(len(second) == 6, "the PCI form is not added twice")

# a list that already has both
ok(hw.amd_tahoe_patches(copy.deepcopy(first)) == first, "a complete list stays as it is")

# amd_patches, the function build calls, writes the list with the Tahoe forms into the configuration
import tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as folder:
    source = os.path.join(folder, "patches.plist")
    with open(source, "wb") as handle:
        plistlib.dump({"Kernel": {"Patch": old_list()}}, handle)
    os.environ["FZ_AMD_PATCHES"] = source
    config = {"Kernel": {"Patch": []}}
    hw.amd_patches(config, {"cpu": {"cores": 4}}, folder)
    ok(config["Kernel"]["Patch"] == first, "amd_patches writes the same list")

if len(sys.argv) > 1:
    with open(sys.argv[1], "rb") as handle:
        check(plistlib.load(handle)["Kernel"]["Patch"], os.path.basename(sys.argv[1]))

print("amd-tahoe: %d checks passed" % checks)
