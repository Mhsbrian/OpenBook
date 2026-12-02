#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""scripts/ui/themes-vm-check.py reads the crash buffer after every apply and Undo of its repeat step (ANAL-534: the
launcher and SystemUI crashed during theme applies, and the step's own log clearing hid it). This checks:
- the reader, on a made-up crash buffer: two Java crashes whose lines interleave, a crash in the system process and a
  native one;
- the step's verdict, on a device that isn't one: a crash before the step doesn't count, one during it names its
  operation, and one after the last operation's reading counts too;
- the run's own verdict (ANAL-491): any process that crashed while the steps ran fails it, SystemUI and the system
  process included, also when a reboot has emptied the buffer since, and a crash that stays in the buffer is counted
  once;
- that verdict through `main()` itself, with a crash that first shows at each reading of the buffer in turn: the run
  exits 1 and lists it every time, the last reading included."""
import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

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

SYSTEMUI_CRASH = """01-02 03:08:00.000   951   951 E AndroidRuntime: FATAL EXCEPTION: main
01-02 03:08:00.000   951   951 E AndroidRuntime: Process: com.android.systemui, PID: 951
01-02 03:08:00.000   951   951 E AndroidRuntime: java.lang.IllegalStateException: made up
"""
SYSTEMUI = "com.android.systemui (main): java.lang.IllegalStateException"


class BufferOnly:
    """A device that is only its crash buffer: `text` is what `logcat -b crash` would print now."""
    serial = "none"
    text = ""

    def crash_buffer(self):
        return "--------- beginning of crash\n" + self.text


def run_verdict(readings, reboots=()):
    """The run's crash check after `readings`, a list of (step, what the crash buffer holds when the step ends). A
    step in `reboots` ends with a reboot: the device calls its hook first, as Device.reboot does, and the buffer is
    empty afterwards. Returns the check's line and the crashes it listed."""
    with tempfile.TemporaryDirectory() as d:
        dev = BufferOnly()
        run = vmcheck.Run(dev, Path(d))
        with contextlib.redirect_stdout(io.StringIO()):
            for step, text in readings:
                run.step, dev.text = step, text
                if step in reboots:
                    dev.before_reboot()
                    dev.text = ""
                run.collect_crashes()  # main() does this after every step
            run.step = ""
            listed = run.crash_check()
        return run.lines[-1], listed


class WholeDevice:
    """Everything `main()` and the `denials` step ask of a device, with no adb behind it: a Themes that is installed
    as it should be, no SELinux denial, and a crash buffer that holds SYSTEMUI_CRASH from its `first`-th reading on
    (0: never)."""
    serial, user = "none", 0

    def __init__(self, first):
        self.first, self.reads = first, 0

    def sh(self, cmd, check=False, timeout=60):
        if cmd.startswith("dumpsys package"):
            return "\n".join(f"android.permission.{p}: granted=true" for p in (
                "CHANGE_OVERLAY_PACKAGES", "WRITE_SECURE_SETTINGS", "BIND_WALLPAPER", "MODIFY_DAY_NIGHT_MODE",
                "READ_WALLPAPER_INTERNAL"))
        return ""

    def debuggable(self):
        return True

    def logcat_clear(self):
        pass

    def results(self):
        return ["identity uid=10100 user=0 selinux=u:r:priv_app:s0:c512,c768 privileged=true platformSigned=false"]

    def crash_buffer(self):
        self.reads += 1
        return "--------- beginning of crash\n" + (SYSTEMUI_CRASH if self.first and self.reads >= self.first else "")


def main_verdict(first, steps="denials"):
    """`themes-vm-check.py none OUT --only STEPS` through its own main(), on a WholeDevice. Returns the exit status,
    how often the crash buffer was read, OUT/crashes.txt and OUT/summary.txt."""
    dev = WholeDevice(first)
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
        with mock.patch.object(vmcheck, "Device", return_value=dev), \
                mock.patch.object(vmcheck.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")), \
                mock.patch.object(sys, "argv", ["themes-vm-check.py", "none", d, "--only", steps]):
            try:
                vmcheck.main()
                code = None
            except SystemExit as e:
                code = e.code
        return code, dev.reads, (Path(d) / "crashes.txt").read_text(), (Path(d) / "summary.txt").read_text()


# name, readings, steps that reboot, verdict, what the line has to say, how many crashes it lists
RUNS = [
    ("no crash", [("builtins", ""), ("undo", "")], (), "PASS", "", 0),
    # The gap: the step looked for Themes and the launcher by name, and SystemUI wasn't either.
    ("a SystemUI crash", [("builtins", SYSTEMUI_CRASH), ("undo", SYSTEMUI_CRASH)], (), "FAIL",
     f"1: in builtins: {SYSTEMUI}", 1),
    ("a crash in the system process and a native one", [("builtins", ""), ("users", BUFFER)], (), "FAIL",
     "in users: system_server (android.ui): java.lang.NullPointerException; in users: example.app (native): SIGSEGV", 4),
    ("a crash before a reboot, gone from the buffer since", [("persist", ONE_CRASH), ("elsewhere", "")], ("persist",),
     "FAIL", f"1: in persist: {LAUNCHER}", 1),
    ("a crash that stays in the buffer", [("builtins", ONE_CRASH), ("undo", ONE_CRASH), ("users", ONE_CRASH)], (),
     "FAIL", f"1: in builtins: {LAUNCHER}", 1),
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
# The SystemUI case is the gap only if the check it replaces would have passed it.
checks.append(("the SystemUI crash names neither Themes nor the launcher",
               vmcheck.PKG not in SYSTEMUI_CRASH and "com.android.launcher3" not in SYSTEMUI_CRASH, SYSTEMUI_CRASH))
for name, readings, reboots, verdict, detail, count in RUNS:
    line, listed = run_verdict(readings, reboots)
    ok = line.startswith(verdict + " no process crashed during the run") and detail in line and len(listed) == count
    checks.append((f"the run with {name}", ok, f"{line!r}, {len(listed)} listed; expected {verdict} with {detail!r} "
                   f"and {count} listed"))
# Through main(): first with no crash, which also says how often a run reads the buffer; then with the crash first
# showing at each of those readings. The last one is the reading after the last step, which nothing may follow.
code, reads, listed, summary = main_verdict(0)
checks.append(("main() with no crash", code == 0 and listed == "" and "PASS no process crashed during the run" in summary
               and reads >= 3, f"exit {code}, {reads} readings, crashes.txt {listed!r}"))
for first in range(1, reads + 1):
    code, n, listed, summary = main_verdict(first)
    ok = code == 1 and SYSTEMUI in listed and len(listed.splitlines()) == 1 and \
        f"FAIL no process crashed during the run: 1: " in summary and SYSTEMUI in summary
    checks.append((f"main() with a SystemUI crash first in reading {first} of {reads}", ok,
                   f"exit {code}, {n} readings, crashes.txt {listed!r}"))
failed = [c for c in checks if not c[1]]
for name, _, detail in failed:
    print(f"FAIL {name}: {detail}")
print(f"{len(checks) - len(failed)}/{len(checks)} passed")
sys.exit(1 if failed else 0)
