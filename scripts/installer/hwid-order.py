#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The two module loaders' order in a boot's kernel log (docs/kernel.md, "Loading by hardware ID").

usage: hwid-order.py AFTER.log [--before BEFORE.log]

Reads kernel log lines (a serial console capture, or `dmesg`, plain or gzip). In AFTER.log:
  - the fixed list: the `modprobe: Loaded kernel module` lines between init's "starting service
    'vendor.openbook.dlkm'" and that service's exit, in order;
  - the hardware-ID loader's first line must come after that exit;
  - what each modalias asked for, what loaded and what failed, and the cold pass's summary line.
With --before, a boot of an image without the hardware-ID loader: its fixed list must be the same lines in the same
order. Prints a report; exits 1 when the order is broken or the lists differ.
"""
import argparse
import gzip
import re
import sys

START = re.compile(r"init: starting service 'vendor\.openbook\.dlkm'")
EXIT = re.compile(r"init: Service 'vendor\.openbook\.dlkm' \(pid \d+\) exited with status (\d+)")
LOADED = re.compile(r"modprobe: Loaded kernel module (\S+)")
HWID = re.compile(r"openbook-hwid: (.*)")
STAMP = re.compile(r"^\[\s*(\d+\.\d+)\]")


def lines(path):
    data = (gzip.open(path) if path.endswith(".gz") else open(path, "rb")).read()
    return data.decode("utf-8", "replace").replace("\r", "").split("\n")


def fixed_list(log):
    """(modules the fixed-list service loaded, index of its exit line, exit status) for the first boot in `log`."""
    start = next((i for i, l in enumerate(log) if START.search(l)), None)
    if start is None:
        sys.exit("no \"starting service 'vendor.openbook.dlkm'\" line: is this a boot's kernel log?")
    end, status = next(((i, m.group(1)) for i, l in enumerate(log[start:], start) for m in [EXIT.search(l)] if m),
                       (None, None))
    if end is None:
        sys.exit("the fixed-list service never exited in this log")
    return [m.group(1) for l in log[start:end] for m in [LOADED.search(l)] if m], end, status


def stamp(line):
    m = STAMP.search(line)
    return float(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("after")
    ap.add_argument("--before")
    a = ap.parse_args()
    log = lines(a.after)
    mods, end, status = fixed_list(log)
    bad = []
    print(f"fixed list: {len(mods)} modules loaded, service exit status {status}, at {stamp(log[end])} s")
    first = next((i for i, l in enumerate(log) if HWID.search(l)), None)
    if first is None:
        bad.append("no openbook-hwid line in this log")
    else:
        print(f"hardware-ID loader: first line at {stamp(log[first])} s, "
              f"{'after' if first > end else 'BEFORE'} the fixed list's exit")
        if first < end:
            bad.append("the hardware-ID loader wrote a line before the fixed list was done")
        stop = next((i for i, l in enumerate(log[first:], first) if "watch pass:" in l), len(log) - 1)
        for l in log[first:stop + 1]:
            m = HWID.search(l)
            if m:
                print(f"  [{stamp(l)}] {m.group(1)}")
            elif re.search(r"openbook-hwid.*Loaded kernel module|Failed to insmod|finit_module", l):
                print("  " + l.strip()[:200])
    if a.before:
        old, _, old_status = fixed_list(lines(a.before))
        same = old == mods
        print(f"before: {len(old)} modules, exit status {old_status}; the same lines in the same order: "
              f"{'yes' if same else 'NO'}")
        if not same:
            for i, (x, y) in enumerate(zip(old, mods)):
                if x != y:
                    print(f"  first difference at line {i + 1}: before {x}, after {y}")
                    break
            else:
                print(f"  one list is a prefix of the other ({len(old)} and {len(mods)} lines)")
            bad.append("the fixed list differs from the boot before")
    for b in bad:
        print("PROBLEM:", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
