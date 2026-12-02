#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""scripts/ui/themes-vm-check.py reads the crash buffer after every apply and Undo of its repeat step (ANAL-534: the
launcher and SystemUI crashed during theme applies, and the step's own log clearing hid it). This checks the reader
on a made-up crash buffer: two Java crashes whose lines interleave, a crash in the system process and a native one."""
import importlib.util
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("vmcheck", R / "scripts/ui/themes-vm-check.py")
vmcheck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vmcheck)

BUFFER = """--------- beginning of crash
01-02 03:04:05.006  1241  1260 E AndroidRuntime: FATAL EXCEPTION: TASKBAR_UI_THREAD
01-02 03:04:05.006  1241  1260 E AndroidRuntime: Process: com.android.launcher3, PID: 1241
01-02 03:04:05.006  1241  1260 E AndroidRuntime: android.view.InflateException: Binary XML file line #17 in com.android.launcher3:layout/taskbar_app_icon: Error inflating class <unknown>
01-02 03:04:05.006  1241  1260 E AndroidRuntime: Caused by: java.lang.reflect.InvocationTargetException
01-02 03:04:05.007   951   951 E AndroidRuntime: FATAL EXCEPTION: main
01-02 03:04:05.007   951   951 E AndroidRuntime: Process: com.android.systemui, PID: 951
01-02 03:04:05.006  1241  1260 E AndroidRuntime: 	at java.lang.reflect.Constructor.newInstance0(Native Method)
01-02 03:04:05.007   951   951 E AndroidRuntime: java.lang.IllegalStateException: no window
01-02 03:04:05.007   951   951 E AndroidRuntime: 	at com.example.Sample.run(Sample.java:1)
01-02 03:04:05.006  1241  1260 E AndroidRuntime: Caused by: java.lang.IndexOutOfBoundsException
01-02 03:04:05.006  1241  1260 E AndroidRuntime: 	at android.content.res.StringBlock.nativeGetString(Native Method)
01-02 03:04:05.006  1241  1260 E AndroidRuntime: 	... 33 more
01-02 03:05:00.100   700   733 E AndroidRuntime: *** FATAL EXCEPTION IN SYSTEM PROCESS: android.ui
01-02 03:05:00.100   700   733 E AndroidRuntime: java.lang.NullPointerException: Attempt to read from null
01-02 03:06:00.200  2001  2010 F libc    : Fatal signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x0 in tid 2010 (RenderThread), pid 2001 (example.app)
01-02 03:06:00.300  2020  2020 F DEBUG   : *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** ***
"""

EXPECTED = [
    ("com.android.launcher3", "TASKBAR_UI_THREAD", "android.view.InflateException", "java.lang.IndexOutOfBoundsException"),
    ("com.android.systemui", "main", "java.lang.IllegalStateException", ""),
    ("system_server", "android.ui", "java.lang.NullPointerException", ""),
    ("example.app", "native", "SIGSEGV", ""),
]

got = [(c["process"], c["thread"], c["exception"], c["cause"]) for c in vmcheck.parse_crashes(BUFFER)]
failed = 0
for i, want in enumerate(EXPECTED):
    have = got[i] if i < len(got) else None
    if have != want:
        failed += 1
        print(f"FAIL crash {i + 1}: expected {want}, got {have}")
if len(got) != len(EXPECTED):
    failed += 1
    print(f"FAIL {len(got)} crashes read, expected {len(EXPECTED)}")
if vmcheck.parse_crashes("--------- beginning of crash\n"):
    failed += 1
    print("FAIL an empty crash buffer reads as a crash")
print(f"{len(EXPECTED) + 2 - failed}/{len(EXPECTED) + 2} passed")
sys.exit(1 if failed else 0)
