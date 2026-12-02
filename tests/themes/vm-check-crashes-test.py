#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""scripts/ui/themes-vm-check.py reads the crash buffer after every apply and Undo of its repeat step (ANAL-534: the
launcher and SystemUI crashed during theme applies, and the step's own log clearing hid it). This checks:
- the reader, on a made-up crash buffer: two Java crashes whose lines interleave, a crash in the system process and a
  native one;
- the step's verdict, on a device that isn't one: a crash before the step doesn't count, one during it names its
  operation, and one after the last operation's reading counts too."""
import contextlib
import importlib.util
import io
import sys
import tempfile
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

ONE_CRASH = """01-02 03:07:00.000  1234  1234 E AndroidRuntime: FATAL EXCEPTION: main
01-02 03:07:00.000  1234  1234 E AndroidRuntime: Process: com.android.launcher3, PID: 1234
01-02 03:07:00.000  1234  1234 E AndroidRuntime: java.lang.IllegalStateException: made up
"""


class FakeDevice:
    """Applies and undoes at once, with no device. `crashed(operations, homes)` says whether the crash buffer holds
    ONE_CRASH yet, given how many applies and Undos and how many Home keys there have been."""
    serial = "none"

    def __init__(self, crashed):
        self.crashed = crashed
        self.operations = self.homes = 0
        self.desk = self.before = "folio"

    def apply(self, theme):
        self.operations += 1
        self.before, self.desk = self.desk, theme
        return f"apply OK {theme}"

    def undo(self):
        self.operations += 1
        self.desk = self.before
        return f"undo OK {self.desk}"

    def home(self):
        self.homes += 1

    def sh(self, cmd, check=False, timeout=60):
        return ""

    def crash_buffer(self):
        return "--------- beginning of crash\n" + (ONE_CRASH if self.crashed(self.operations, self.homes) else "")


def repeat_verdict(crashed):
    """One round of the repeat step on a FakeDevice: its crash check's line, and the crashes in the buffer it saved."""
    with tempfile.TemporaryDirectory() as d:
        run = vmcheck.Run(FakeDevice(crashed), Path(d), rounds=1)
        run.colour_log = lambda: []
        with contextlib.redirect_stdout(io.StringIO()):
            run.repeat()
        line = next(l for l in run.lines if "no process crashed" in l)
        return line, len(vmcheck.parse_crashes((Path(d) / "repeat" / "crash.txt").read_text()))


LAUNCHER = "com.android.launcher3 (main): java.lang.IllegalStateException"
VERDICTS = [
    ("no crash", lambda operations, homes: False, "PASS", "", 0),
    ("a crash from before the step", lambda operations, homes: True, "PASS", "", 1),
    ("a crash during the fifth operation", lambda operations, homes: operations >= 5, "FAIL", f"by #5 {LAUNCHER}", 1),
    # The last reading of an operation comes before the last Home key: this crash is in the final buffer only.
    ("a crash after the last operation's reading", lambda operations, homes: homes >= len(vmcheck.BUILTINS), "FAIL",
     f"after the last operation {LAUNCHER}", 1),
]

checks = []
got = [(c["process"], c["thread"], c["exception"], c["cause"]) for c in vmcheck.parse_crashes(BUFFER)]
for i, want in enumerate(EXPECTED):
    have = got[i] if i < len(got) else None
    checks.append((f"crash {i + 1}", have == want, f"expected {want}, got {have}"))
checks.append(("the number of crashes read", len(got) == len(EXPECTED), f"{len(got)}, expected {len(EXPECTED)}"))
checks.append(("an empty crash buffer", not vmcheck.parse_crashes("--------- beginning of crash\n"), "reads as a crash"))
for name, crashed, verdict, detail, saved in VERDICTS:
    line, in_buffer = repeat_verdict(crashed)
    ok = line.startswith(verdict + " ") and detail in line and in_buffer == saved
    checks.append((f"the repeat step with {name}", ok, f"{line!r}, {in_buffer} crash(es) saved; expected {verdict} "
                   f"with {detail!r} and {saved} saved"))
failed = [c for c in checks if not c[1]]
for name, _, detail in failed:
    print(f"FAIL {name}: {detail}")
print(f"{len(checks) - len(failed)}/{len(checks)} passed")
sys.exit(1 if failed else 0)
