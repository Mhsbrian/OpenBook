#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The icon a person chose, outside the launcher: VM checks (ANAL-490, docs/theme-engine.md §6.2).

usage: icons-outside-check.py SERIAL OUT --fixture APK [--pack APK] [--bio-overlay APK] [--only STEP,...]
                              [--compare BASE_OUT] [--label NAME]

Drives a userdebug Cuttlefish copy (1920x1200 at 240 dpi) over adb root: the launcher's choices are written as root
through its provider, the way Themes writes them with its permission, and ChosenIcons logs every lookup
(log.tag.ChosenIcons=DEBUG). OpenBookChosenIconsFixture (device/anybook/common/icons) is the app under test: two
launcher activities (Main draws the app's teal icon, Second its orange one), a deep link (Deep, the app's icon), an
activity with an icon of its own (Own, purple), a share target, a notification, a biometric prompt,
picture-in-picture and a device admin receiver. The pictures it is given are stars on a transparent square, so a
plate, a mask or a tint would show.

Writes OUT/<step>/*.png and *.txt, OUT/checks.json and OUT/summary.txt; exit 1 if any check failed. A check compares
the colours of an icon's crop, or reads the helper's log; every one names what it compared.

Steps (the default run is setup to transient, in this order; a step leaves nothing chosen unless it says so):
  setup      install the fixture (and pack, overlay); notifications granted; logging on
  none       nothing chosen: each surface's crop (headers, handle menu, resize veil, splash screen, notification
             row, Settings' App info and list, share sheet), and no /icon call in the helper's log
  picture    a picture for Main and "own" for Second: each surface (left chosen for `exempt` and `bio`)
  exempt     uninstall dialog, device-admin activation, permission dialog: the app's real icon, or none
  bio        the biometric prompt with the allow-list empty and with the fixture on it: getOriginalIcon's trace
  live       a new picture while a window, a notification and Settings' App info are open: each follows
  slow       the launcher held back: a surface that draws at once shows the app's icon within 50 ms and the chosen
             one after; one that loads in the background waits for it; A then B never leaves A
  pack       the fixture pack picked while a window is open: its header follows; Settings' list, no row timed out
  default    back to Default: chosen=0, no /icon call, each surface's colours as in `none`
  users      a work profile and a second user, each with its own choice
  transient  picture-in-picture's enter animation and the split veil
  lookups    the helper's lookup times from every log the steps kept (run after them)
  compare    `none`'s icon crops against --compare's (the same step on the image without this change), pixel by
             pixel
  frames     SystemUI's frame times while 10 windows open; --label names the record
"""
import argparse
import json
import math
import re
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

FIX = "dev.openbook.test.chosenicons"
MAIN = f"{FIX}/.MainActivity"
SECOND = f"{FIX}/.SecondActivity"
DEEP = f"{FIX}/.DeepActivity"
OWN = f"{FIX}/.OwnActivity"
BIO = f"{FIX}/.BioActivity"
PIP = f"{FIX}/.PipActivity"
AUTH = "content://com.android.launcher3.grid_control"
PACK = "dev.openbook.fixture.iconpack"
SETTINGS = "com.android.settings/.Settings"
STEPS = ["setup", "none", "picture", "exempt", "bio", "live", "slow", "pack", "default", "users", "transient",
         "lookups", "compare", "frames"]
DEFAULT_STEPS = STEPS[:STEPS.index("lookups") + 1]
# The fixture's icons (its AndroidManifest.xml) and the pictures' colours (star_png).
COLOURS = {"teal": (0x00, 0x89, 0x7B), "orange": (0xEF, 0x6C, 0x00), "purple": (0x6A, 0x1B, 0x9A),
           "magenta": (0xE0, 0x10, 0xC0), "cyan": (0x10, 0xB0, 0xE0), "yellow": (0xF0, 0xD0, 0x10)}
# Where things are on the copy's screen, so neither the taskbar's icon nor a header behind a surface counts.
WINDOW = (160, 160, 1000, 760)          # where open_window puts a window
HEADER_BOX = (160, 160, 280, 240)       # its header's icon and the start of its name
HEADER_ICON = (176, 172, 232, 228)      # the icon alone
HANDLE_BOX = (160, 160, 300, 260)       # the handle menu's icon, opened from the header
VEIL_BOX = (430, 280, 930, 780)         # the middle of the window while its corner is dragged out
SPLASH_BOX = (760, 380, 1160, 780)      # the centre of a window at its default bounds
SHADE_BOX = (1300, 30, 1900, 600)       # the notification panel
SHARE_BOX = (480, 290, 1440, 880)       # the share sheet's dialog
ABOVE_TASKBAR = (0, 0, 1920, 1100)
BELOW_HEADERS = (0, 210, 1920, 1100)    # a screen opened in the asking app's window, without that window's header
DIALOG_BOX = (600, 360, 1320, 800)      # the permission dialog
SPLIT_RIGHT = (1000, 60, 1920, 1100)    # the side stage while the divider is dragged left


def star_png(colour, side=256):
    """A five-pointed star in [colour] on a transparent square: a picture that is neither round nor opaque."""
    pts = []
    for i in range(10):
        r = side * (0.48 if i % 2 == 0 else 0.2)
        a = math.pi / 2 + i * math.pi / 5
        pts.append((side / 2 + r * math.cos(a), side / 2 - r * math.sin(a)))

    def inside(x, y):
        c = False
        for i in range(10):
            (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % 10]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                c = not c
        return c

    rows = []
    for y in range(side):
        row = bytearray([0])
        for x in range(side):
            row += bytes(colour + (255,)) if inside(x + 0.5, y + 0.5) else b"\0\0\0\0"
        rows.append(bytes(row))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def pixels(image):
    return list(image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata())


def crop(path, box, out):
    from PIL import Image
    Image.open(path).convert("RGBA").crop(box).save(out)
    return out


def colours(path):
    """The share of [path]'s pixels near each of the fixture's and the pictures' colours."""
    from PIL import Image
    px = pixels(Image.open(path).convert("RGB"))
    return {name: round(sum(1 for p in px if sum((a - b) ** 2 for a, b in zip(p, ref)) < 50 ** 2) / max(1, len(px)), 4)
            for name, ref in COLOURS.items()}


def shows(c, colour):
    """Whether a crop shows [colour] (a small icon on a large crop) and none of the app's other possible icons."""
    return c.get(colour, 0) > 0.0003 and all(c[k] < 0.0001 for k in ("teal", "magenta", "cyan", "yellow") if k != colour)


def dominant(c, min_share=0.01):
    name, share = max(c.items(), key=lambda kv: kv[1])
    return name if share >= min_share else "none"


class Device:
    def __init__(self, serial):
        self.serial = serial

    def adb(self, *args, timeout=120, **kw):
        return subprocess.run(["adb", "-s", self.serial, *args], capture_output=True, timeout=timeout, **kw)

    def sh(self, cmd, timeout=120):
        return self.adb("shell", cmd, timeout=timeout).stdout.decode(errors="replace").strip()

    def spawn(self, cmd):
        """Runs [cmd] on the device without waiting for it."""
        return subprocess.Popen(["adb", "-s", self.serial, "shell", cmd], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)

    def screenshot(self, path):
        Path(path).write_bytes(self.adb("exec-out", "screencap", "-p").stdout)
        return path

    def log(self, *tags):
        return self.adb("logcat", "-d", "-v", "time", "-s", *tags, timeout=60).stdout.decode(errors="replace")

    def clear_log(self):
        self.adb("logcat", "-G", "16M")
        self.adb("logcat", "-c")

    def shell_cmd(self, cmd):
        """A WM Shell command (`dumpsys activity service SystemUIService WMShell help`)."""
        return self.sh(f"dumpsys activity service SystemUIService WMShell {cmd}")

    def clean(self, user=0):
        """Closes every window and the apps a surface used, so the next one starts on the bare desktop. A
        force-stop alone leaves a desktop task behind, which comes back in front of the next window. (HOME is
        not used anywhere here: it minimizes the desk.)"""
        self.shell_cmd("desktopmode removeAllDesks >/dev/null")
        self.shell_cmd("desktopmode clearAllRememberedBounds >/dev/null")   # a window opens where it first did
        for p in ("com.android.settings", "com.android.intentresolver", "com.android.packageinstaller",
                  "com.android.permissioncontroller", FIX):
            self.sh(f"am force-stop --user {user} {p}")
        time.sleep(0.5)

    def task_of(self, component, user=0):
        """The id of the newest task of [component]'s package."""
        out = self.sh("dumpsys activity activities")
        pkg = component.split("/")[0]
        ids = [int(m.group(1)) for m in
               re.finditer(r"\* Task\{[0-9a-f]+ #(\d+) type=standard[^\n]*?(?:A=|I=)(?:\d+:)?([^\s}]+)", out)
               if m.group(2).startswith(pkg)]
        return max(ids) if ids else None

    def open_window(self, component, user=0, extra="", deep=None, mode=5):
        """Starts [component] (or the deep link [deep]) as a window at WINDOW; returns its task id."""
        target = f"-a android.intent.action.VIEW -d '{deep}'" if deep else f"-n {component} {extra}"
        self.sh(f"am start -W --user {user} --windowingMode {mode} {target}")
        time.sleep(1.5)
        tid = self.task_of(component, user)
        if tid is not None and mode == 5:
            self.sh(f"am task resize {tid} {' '.join(map(str, WINDOW))}")
            time.sleep(1.5)
        return tid

    def set_picture(self, component, png, user=None, launcher_user=0, wait=1.5):
        """Makes [png] [component]'s icon, by writing it to the launcher's provider as Themes does."""
        u = f"&user={user}" if user is not None else ""
        r = subprocess.run(["adb", "-s", self.serial, "shell",
                            f"content write --user {launcher_user} --uri '{AUTH}/app_icons?component={component}{u}'"],
                           input=png, capture_output=True, timeout=60)
        time.sleep(wait)
        return r.returncode == 0

    def set_app_icon(self, component, value, user=None):
        """One app's icon as a value (`own`), or cleared with an empty one; [user] is a profile of the launcher's."""
        u = f" --bind user:i:{user}" if user is not None else ""
        self.sh(f"content update --uri {AUTH}/app_icons --bind component:s:{component}{u} --bind icon:s:{value}")
        time.sleep(1)

    def set_style(self, value):
        # `content` splits a binding on ':', so the one inside pack:<package> is escaped.
        v = value.replace(":", "\\:")
        self.sh(f"content update --uri {AUTH}/icon_theme --bind 'value:s:{v}'")
        time.sleep(1.5)

    def icons_version(self, user=0):
        return self.sh(f"content query --user {user} --uri {AUTH}/icons_version")

    def open_shade(self, path):
        self.sh("cmd statusbar expand-notifications")
        time.sleep(2)
        shot = self.screenshot(path)
        self.sh("cmd statusbar collapse")
        return shot


class Run:
    def __init__(self, dev, out, args):
        self.d, self.out, self.args = dev, Path(out), args
        self.checks = []

    def check(self, step, name, ok, detail):
        self.checks.append({"step": step, "check": name, "ok": bool(ok), "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {step}: {name}: {detail}", flush=True)

    def dir(self, step):
        p = self.out / step
        p.mkdir(parents=True, exist_ok=True)
        return p

    def keep_log(self, d, name="chosenicons-log.txt"):
        """Keeps the helper's log since the last clear_log in [d]; returns its lines."""
        text = self.d.log("ChosenIcons:*")
        (d / name).write_text(text)
        return text.splitlines()

    def reset(self):
        """Nothing chosen: the launcher's Default, and no app's icon."""
        self.d.set_style("default")
        for comp in (MAIN, SECOND):
            self.d.set_app_icon(comp, "")

    # ---- surfaces ----------------------------------------------------------------------------------------------

    def header(self, d, name, component=MAIN, deep=None, user=0):
        """Opens a window; returns the colours of its header's icon."""
        self.d.clean(user)
        self.d.open_window(component, user=user, deep=deep)
        return colours(crop(self.d.screenshot(d / f"{name}.png"), HEADER_BOX, d / f"{name}-header.png"))

    def splash(self, d, name):
        """Main, started with its first frame held back, so the splash screen stays up for the screenshot."""
        self.d.clean()
        self.d.spawn(f"am start --windowingMode 5 -n {MAIN} --el slow 5000")
        time.sleep(1.8)
        shot = self.d.screenshot(d / f"{name}.png")
        time.sleep(4)
        return colours(crop(shot, SPLASH_BOX, d / f"{name}-crop.png"))

    def notification(self, d, name, user=0):
        self.d.clean(user)
        self.d.sh(f"am start -W --user {user} -n {MAIN} --ez notify true")
        time.sleep(1.5)
        return colours(crop(self.d.open_shade(d / f"{name}.png"), SHADE_BOX, d / f"{name}-crop.png"))

    def settings_info(self, d, name, close=True):
        self.d.clean()
        self.d.sh(f"am start -W -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:{FIX}")
        time.sleep(2.5)
        shot = self.d.screenshot(d / f"{name}.png")
        if close:
            self.d.clean()
        return colours(crop(shot, ABOVE_TASKBAR, d / f"{name}-crop.png"))

    def settings_list(self, d, name):
        """Settings' All apps, scrolled to the fixture's row; the colours are the row's."""
        self.d.clean()
        self.d.sh("am start -W -a android.settings.MANAGE_ALL_APPLICATIONS_SETTINGS")
        time.sleep(3)
        row = None
        for _ in range(8):
            self.d.sh("uiautomator dump /sdcard/icons-ui.xml >/dev/null 2>&1")
            m = re.search(r'text="Icon Fixture"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
                          self.d.sh("cat /sdcard/icons-ui.xml"))
            if m:
                x1, y1, x2, y2 = map(int, m.groups())
                row = (max(0, x1 - 140), max(0, y1 - 40), x2 + 40, min(1100, y2 + 60))
                break
            self.d.sh("input swipe 960 850 960 450 400")
            time.sleep(1.2)
        time.sleep(1)
        shot = self.d.screenshot(d / f"{name}.png")
        self.d.clean()
        return colours(crop(shot, row, d / f"{name}-crop.png")) if row else {k: 0.0 for k in COLOURS}

    def share(self, d, name):
        self.d.clean()
        self.d.sh(f"am start -W -n {MAIN} --ez share true")
        time.sleep(3)
        shot = self.d.screenshot(d / f"{name}.png")
        self.d.clean()
        return colours(crop(shot, SHARE_BOX, d / f"{name}-crop.png"))

    def surfaces(self, step, main, app):
        """Every surface once. [main] is the colour Main's header shows, [app] the one the app as a whole shows."""
        d = self.dir(step)
        res = {}
        res["header-main"] = c = self.header(d, "header-main")
        self.check(step, "window header (Main)", dominant(c) == main, c)
        # The same window: its handle menu, then the veil that covers it while it is resized.
        self.d.sh("input tap 270 195")
        time.sleep(2)
        res["handle-menu"] = c = colours(crop(self.d.screenshot(d / "handle-menu.png"), HANDLE_BOX,
                                              d / "handle-menu-crop.png"))
        self.d.sh("input keyevent KEYCODE_ESCAPE")
        self.check(step, "handle menu", dominant(c) == main, c)
        self.d.spawn("input swipe 1000 760 1400 1050 4000")
        time.sleep(2)
        res["resize-veil"] = c = colours(crop(self.d.screenshot(d / "resize-veil.png"), VEIL_BOX,
                                              d / "resize-veil-crop.png"))
        time.sleep(3)
        self.check(step, "resize veil", dominant(c) == main, c)
        for key, name, comp, deep, want in (
                ("header-second", "window header (Second, a launcher activity with an icon of its own)", SECOND, None,
                 "orange"),
                ("header-deep", "window header (Deep, not a launcher activity, draws the app's icon)", DEEP,
                 "openbook-fixture://x", main),
                ("header-own", "window header (Own, not a launcher activity, an icon of its own)", OWN, None,
                 "purple")):
            res[key] = c = self.header(d, key, comp, deep)
            self.check(step, name, dominant(c) == want, c)
        res["splash"] = c = self.splash(d, "splash")
        self.check(step, "splash screen", dominant(c) == main, c)
        for key, name, fn in (("notification", "notification row", self.notification),
                              ("settings-app-info", "Settings App info", self.settings_info),
                              ("settings-app-list", "Settings app list", self.settings_list),
                              ("share-sheet", "share sheet", self.share)):
            res[key] = c = fn(d, key)
            self.check(step, name, shows(c, app), c)
        (d / "colours.json").write_text(json.dumps(res, indent=1))
        return res

    # ---- steps -------------------------------------------------------------------------------------------------

    def setup(self):
        d = self.dir("setup")
        self.d.adb("root")
        time.sleep(2)
        self.d.adb("wait-for-device")
        self.d.sh("wm dismiss-keyguard")
        for apk in filter(None, [self.args.fixture, self.args.pack, self.args.bio_overlay]):
            r = self.d.adb("install", "-r", "-g", apk)
            self.check("setup", f"install {Path(apk).name}", r.returncode == 0, r.stdout.decode().strip())
        self.d.sh(f"pm grant {FIX} android.permission.POST_NOTIFICATIONS")
        self.d.sh("setprop log.tag.ChosenIcons DEBUG")
        (d / "build.txt").write_text(self.d.sh("getprop ro.build.fingerprint") + "\n" +
                                      self.d.sh("getprop ro.build.date.utc") + "\n")
        (d / "icons_version.txt").write_text(self.d.icons_version() + "\n")

    def no_icon_call(self, step, lines):
        """A worker line that reads nothing-chosen returned on the launcher's chosen=0, before any /icon call; a
        caller that already knows chosen=0 returns before the worker and logs nothing."""
        workers = [l for l in lines if " worker " in l]
        ok = all(" nothing-chosen " in l for l in workers)
        self.check(step, "no /icon call while nothing is chosen", ok,
                   f"{len(workers)} worker lines, all nothing-chosen" if ok else workers[:6])

    def none(self):
        d = self.dir("none")
        self.reset()
        (d / "icons_version.txt").write_text(self.d.icons_version() + "\n")
        self.d.clear_log()
        res = self.surfaces("none", "teal", "teal")
        self.no_icon_call("none", self.keep_log(d))
        return res

    def picture(self):
        d = self.dir("picture")
        self.d.set_picture(MAIN, star_png(COLOURS["magenta"]))
        self.d.set_app_icon(SECOND, "own")
        (d / "icons_version.txt").write_text(self.d.icons_version() + "\n")
        self.d.clear_log()
        self.surfaces("picture", "magenta", "magenta")
        self.keep_log(d)

    def exempt(self):
        """The screens that keep an app's real icon, with a picture chosen for the app (step `picture`)."""
        d = self.dir("exempt")
        for name, extra, check in (("uninstall", "uninstall", "package installer"),
                                   ("device-admin", "admin", "device-admin activation")):
            self.d.clean()
            self.d.sh(f"am start -W -n {MAIN} --ez {extra} true")
            time.sleep(2.5)
            shot = self.d.screenshot(d / f"{name}.png")
            focus = self.d.sh("dumpsys window | grep mCurrentFocus")
            # The screen opens in the asking app's window, whose header shows the app's chosen icon as the
            # taskbar does. What is checked is the screen itself, below that header.
            c = colours(crop(shot, BELOW_HEADERS, d / f"{name}-crop.png"))
            self.check("exempt", f"{check} keeps the real icon", c["teal"] > 0.0003 and c["magenta"] < 0.0001,
                       {"colours": c, "focus": focus})
        self.d.clean()
        self.d.sh(f"pm revoke {FIX} android.permission.POST_NOTIFICATIONS; pm clear-permission-flags {FIX} "
                  "android.permission.POST_NOTIFICATIONS user-set user-fixed")
        self.d.open_window(MAIN, extra="--ez ask true")
        time.sleep(2)
        shot = self.d.screenshot(d / "permission-dialog.png")
        focus = self.d.sh("dumpsys window | grep mCurrentFocus")
        c = colours(crop(shot, DIALOG_BOX, d / "permission-dialog-crop.png"))
        self.check("exempt", "permission dialog draws no app icon",
                   "GrantPermissionsActivity" in focus and c["magenta"] < 0.0001 and c["teal"] < 0.0001,
                   {"colours": c, "focus": focus})
        self.d.clean()
        self.d.sh(f"pm grant {FIX} android.permission.POST_NOTIFICATIONS")

    def bio(self):
        """The prompt's window is secure, so there is no screenshot of it: the evidence is getOriginalIcon's trace,
        which hashes the icon it returned, the app's own and the one chosen for it."""
        d = self.dir("bio")
        self.d.sh("locksettings set-pin 1234 >/dev/null 2>&1 || true")
        for name, listed in (("empty-list", False), ("fixture-listed", True)):
            self.d.sh(f"cmd overlay {'enable' if listed else 'disable'} --user 0 {FIX}.biooverlay")
            time.sleep(3)
            self.d.clear_log()
            self.d.clean()
            self.d.sh(f"am start -W -n {BIO}")
            time.sleep(4)
            self.d.screenshot(d / f"prompt-{name}.png")
            up = "BiometricPrompt" in self.d.sh("dumpsys window windows | grep -E 'Window\\{.*BiometricPrompt'")
            log = self.d.log("ChosenIcons:D", "ChosenIconsFixture:I")
            (d / f"log-{name}.txt").write_text(log + f"\nprompt window up: {up}\n")
            traces = [l for l in log.splitlines() if " original " in l]
            if listed:
                ok = up and any("returnedIsOwn=true" in l and "returnedIsChosen=false" in l and "chosen=none" not in l
                                for l in traces)
                self.check("bio", "on the allow-list: the prompt took getOriginalIcon, which returned the app's own "
                           "icon while a chosen one existed", ok, traces[-1] if traces else "no trace")
            else:
                self.check("bio", "allow-list empty (today's build): the prompt is up and made no IconProvider call",
                           up and not traces, f"prompt up: {up}, {len(traces)} traces")
            self.d.sh("input keyevent KEYCODE_BACK")
            time.sleep(1)
        self.d.sh("locksettings clear --old 1234 >/dev/null 2>&1 || true")
        self.d.sh(f"cmd overlay disable --user 0 {FIX}.biooverlay")
        self.d.clean()

    def live(self):
        """A choice changes while surfaces are open: none of them is restarted, each follows."""
        d = self.dir("live")
        self.d.set_picture(MAIN, star_png(COLOURS["magenta"]))
        self.d.clean()
        # The notification first: a force-stop cancels an app's notifications, and a running task skips onCreate.
        self.d.open_window(MAIN, extra="--ez notify true")
        time.sleep(2)
        pids = self.d.sh("pidof com.android.systemui")
        before = colours(crop(self.d.screenshot(d / "before.png"), HEADER_BOX, d / "before-header.png"))
        self.d.set_picture(MAIN, star_png(COLOURS["cyan"]), wait=2.5)
        after = colours(crop(self.d.screenshot(d / "after.png"), HEADER_BOX, d / "after-header.png"))
        self.check("live", "an open window's header follows a new picture",
                   dominant(before) == "magenta" and dominant(after) == "cyan", {"before": before, "after": after})
        c = colours(crop(self.d.open_shade(d / "notification-after.png"), SHADE_BOX, d / "notification-after-crop.png"))
        self.check("live", "a posted notification's row follows", shows(c, "cyan"), c)
        self.check("live", "SystemUI wasn't restarted", pids == self.d.sh("pidof com.android.systemui"), pids)
        before = self.settings_info(d, "settings-before", close=False)
        pids = self.d.sh("pidof com.android.settings")
        self.d.set_picture(MAIN, star_png(COLOURS["yellow"]), wait=2.5)
        after = colours(crop(self.d.screenshot(d / "settings-after.png"), ABOVE_TASKBAR, d / "settings-after-crop.png"))
        self.check("live", "Settings' open App info follows a new picture",
                   shows(before, "cyan") and shows(after, "yellow") and pids == self.d.sh("pidof com.android.settings"),
                   {"before": before, "after": after, "settings pid": pids})
        self.d.clean()
        self.reset()

    def slow(self):
        """The launcher's /icon held back by debug.openbook.icons.delay_ms (a debuggable build only)."""
        d = self.dir("slow")
        # 1. A surface that draws at once: 300 ms is past its 50 ms.
        self.d.sh("setprop debug.openbook.icons.delay_ms 300")
        self.d.set_picture(MAIN, star_png(COLOURS["magenta"]))
        self.d.clean()
        self.d.clear_log()
        self.d.spawn(f"am start --windowingMode 5 -n {MAIN}")
        for i in range(8):
            time.sleep(0.25)
            self.d.screenshot(d / f"open-{i}.png")
        lines = self.keep_log(d, "log-open.txt")
        callers = [l for l in lines if " caller com.android.systemui" in l and "component=" in l]
        waits = [int(m.group(1)) for l in callers for m in [re.search(r" (\d+) ms via ", l)] if m]
        self.check("slow", "a window's callers gave up within 50 ms and drew the app's own icon",
                   any(" timeout " in l for l in callers) and max(waits, default=99) <= 50,
                   {"outcomes": [re.search(r"user=\d+ (.*?) via (\S+)", l).groups() for l in callers[:4]]})
        self.check("slow", "the icon that arrived late redrew the surface",
                   any("arrived after its caller drew" in l for l in lines),
                   [l.split("): ", 1)[-1][-60:] for l in lines if "arrived after" in l][:2])
        tid = self.d.task_of(MAIN)
        if tid is not None:
            self.d.sh(f"am task resize {tid} {' '.join(map(str, WINDOW))}")
        time.sleep(2)
        final = colours(crop(self.d.screenshot(d / "open-final.png"), HEADER_BOX, d / "open-final-header.png"))
        self.check("slow", "the header ends on the chosen icon", dominant(final) == "magenta", final)
        # 2. From magenta, A (cyan) then B (yellow) while A's answer is still held back (2 s): the header never
        #    shows A after B, and ends on B.
        self.d.sh("setprop debug.openbook.icons.delay_ms 2000")
        for name, colour in (("a", "cyan"), ("b", "yellow")):
            subprocess.run(["adb", "-s", self.d.serial, "shell", f"cat > /data/local/tmp/chosen-{name}.png"],
                           input=star_png(COLOURS[colour]), timeout=60)
        self.d.clear_log()
        uri = f"{AUTH}/app_icons?component={MAIN}"
        self.d.spawn(f"content write --uri '{uri}' < /data/local/tmp/chosen-a.png; sleep 0.3; "
                     f"content write --uri '{uri}' < /data/local/tmp/chosen-b.png")
        frames = []
        t0 = time.time()
        for i in range(24):
            time.sleep(0.25)
            shot = self.d.screenshot(d / f"switch-{i:02d}.png")
            frames.append((round(time.time() - t0, 2),
                           dominant(colours(crop(shot, HEADER_BOX, d / f"switch-{i:02d}-header.png")))))
        self.keep_log(d, "log-switch.txt")
        (d / "switch-frames.json").write_text(json.dumps(frames))
        seq = [f for _, f in frames]
        first_b = seq.index("yellow") if "yellow" in seq else None
        self.check("slow", "after A then B, the header never shows A after B and ends on B",
                   first_b is not None and "cyan" not in seq[first_b:] and seq[-1] == "yellow",
                   " ".join(f"{t}:{f}" for t, f in frames))
        self.d.sh(f"rm -f /data/local/tmp/chosen-a.png /data/local/tmp/chosen-b.png")
        # 3. A surface that loads its icons in the background and draws each once waits for the launcher: 150 ms
        #    is past 50 ms and inside its 500 ms. A new picture each time, so nothing is cached.
        self.d.sh("setprop debug.openbook.icons.delay_ms 150")
        for name, colour, fn in (("share sheet", "cyan", self.share), ("Settings App info", "magenta",
                                                                        self.settings_info)):
            self.d.set_picture(MAIN, star_png(COLOURS[colour]))
            self.d.clear_log()
            c = fn(d, "patient-" + name.split()[0].lower())
            lines = self.keep_log(d, f"log-patient-{name.split()[0].lower()}.txt")
            mine = [l for l in lines if " caller " in l and f"package={FIX} " in l and "com.android.systemui" not in l]
            self.check("slow", f"{name} waited for the launcher and drew the chosen icon",
                       shows(c, colour) and any(" chosen " in l for l in mine),
                       {"colours": c, "lookup": [re.search(r"user=\d+ (.*?) via", l).group(1) for l in mine[:2]]})
        self.d.sh("setprop debug.openbook.icons.delay_ms 0")
        self.reset()

    def pack(self):
        """The fixture pack (ANAL-489's) picked while a window is open: its header follows. Then Settings' list."""
        from PIL import Image, ImageChops
        d = self.dir("pack")
        # Settings is an app the pack draws; the fixture isn't, so it goes on the pack's backdrop.
        for name, comp in (("settings", SETTINGS), ("fixture", MAIN)):
            self.reset()
            self.d.clean()
            self.d.open_window(comp)
            pids = self.d.sh("pidof com.android.systemui")
            crop(self.d.screenshot(d / f"header-{name}-own.png"), HEADER_ICON, d / f"header-{name}-own-icon.png")
            self.d.set_style(f"pack:{PACK}")
            time.sleep(1.5)
            crop(self.d.screenshot(d / f"header-{name}-pack.png"), HEADER_ICON, d / f"header-{name}-pack-icon.png")
            a = Image.open(d / f"header-{name}-own-icon.png").convert("RGB")
            b = Image.open(d / f"header-{name}-pack-icon.png").convert("RGB")
            px = pixels(ImageChops.difference(a, b))
            changed = sum(1 for p in px if max(p) > 24) / len(px)
            self.check("pack", f"{name}'s open window draws the pack's icon once the pack is picked",
                       changed > 0.05 and pids == self.d.sh("pidof com.android.systemui"),
                       f"{changed:.0%} of the header icon's pixels changed, SystemUI not restarted")
        (d / "icon_theme.txt").write_text(self.d.sh(f"content query --uri {AUTH}/icon_theme") + "\n")
        # The list right after the pack is picked again: nothing of it is cached, in Settings or in the launcher.
        self.reset()
        self.d.clean()
        self.d.set_style(f"pack:{PACK}")
        self.d.clear_log()
        self.d.sh("am start -W -a android.settings.MANAGE_ALL_APPLICATIONS_SETTINGS")
        time.sleep(4)
        self.d.screenshot(d / "settings-list-pack.png")
        lines = self.keep_log(d)
        rows = [l for l in lines if " caller com.android.settings " in l]
        gave_up = [l for l in rows if re.search(r" (timeout|stalled|busy) ", l)]
        self.check("pack", "Settings' list, nothing cached: every row's lookup was answered",
                   bool(rows) and not gave_up, f"{len(rows)} rows, {len(gave_up)} gave up")
        self.d.clean()
        self.reset()

    def default(self, none_res):
        d = self.dir("default")
        self.reset()
        v = self.d.icons_version()
        (d / "icons_version.txt").write_text(v + "\n")
        self.check("default", "chosen is 0 again after Default, with the version past 0",
                   "chosen=0" in v and "version=0," not in v, v)
        self.d.clear_log()
        res = self.surfaces("default", "teal", "teal")
        self.no_icon_call("default", self.keep_log(d))
        if none_res:
            diffs = {k: max(abs(res[k][c] - none_res[k][c]) for c in res[k]) for k in res if k in none_res}
            self.check("default", "every surface's colours as in `none`", all(v < 0.01 for v in diffs.values()), diffs)

    def users(self):
        """SystemUI runs as user 0 and draws every user's windows; nothing here grants it anything."""
        d = self.dir("users")
        self.d.clear_log()
        notes = [self.d.sh("pm create-user --profileOf 0 --managed work")]
        m = re.search(r"id (\d+)", notes[-1])
        if m:
            w = int(m.group(1))
            self.d.sh(f"am start-user -w {w}; pm install-existing --user {w} {FIX}; "
                      f"pm grant --user {w} {FIX} android.permission.POST_NOTIFICATIONS")
            time.sleep(3)
            self.d.set_picture(MAIN, star_png(COLOURS["magenta"]))              # the personal app
            self.d.set_picture(MAIN, star_png(COLOURS["cyan"]), user=w)         # the work app: the parent's launcher
            c = self.header(d, "work-header", user=w)
            self.check("users", "a work app's header shows the work choice", dominant(c) == "cyan", c)
            c = self.header(d, "personal-header")
            self.check("users", "the personal app's header shows the personal choice", dominant(c) == "magenta", c)
            c = self.notification(d, "work-notification", user=w)
            self.check("users", "a work app's notification row shows the work choice", shows(c, "cyan"), c)
            self.d.clean(w)
            # While the profile still exists: the launcher keeps a removed user's choice, and can't be asked
            # to drop it afterwards.
            self.d.set_app_icon(MAIN, "", user=w)
            notes.append(self.d.sh(f"pm remove-user {w}"))
        notes.append(self.d.sh("pm create-user second"))
        m = re.search(r"id (\d+)", notes[-1])
        if m:
            s = int(m.group(1))
            self.d.sh(f"settings put --user {s} secure user_setup_complete 1; pm install-existing --user {s} {FIX}; "
                      f"am switch-user {s}")
            time.sleep(15)
            self.d.sh("wm dismiss-keyguard")
            self.d.set_picture(MAIN, star_png(COLOURS["cyan"]), launcher_user=s, wait=2)   # user 0 still has magenta
            c = self.header(d, "second-user-header", user=s)
            self.check("users", "a second user's window shows that user's choice, not user 0's",
                       dominant(c) == "cyan", c)
            self.d.clean(s)
            self.d.sh("am switch-user 0")
            time.sleep(10)
            notes.append(self.d.sh(f"pm remove-user {s}"))
        self.reset()
        v = self.d.icons_version()
        self.check("users", "nothing is left chosen once the profile's choice is cleared and the users removed",
                   "chosen=0" in v, v)
        (d / "notes.txt").write_text("\n".join(notes) + "\n")
        lines = self.keep_log(d)
        self.check("users", "no lookup was refused across users",
                   not any("SecurityException" in l for l in lines),
                   [l[-120:] for l in lines if "SecurityException" in l][:2])

    def transient(self):
        """Two surfaces that only show while something moves, with a picture chosen for Main."""
        d = self.dir("transient")
        self.d.set_picture(MAIN, star_png(COLOURS["magenta"]))
        # Picture-in-picture: the icon over the window while it shrinks.
        self.d.clean()
        self.d.clear_log()
        self.d.spawn(f"am start -n {PIP}")
        time.sleep(0.9)
        # The animation lasts a few hundred milliseconds: the frames are taken on the device, back to back.
        n = 16
        self.d.sh("for i in $(seq 0 %d); do screencap -p /data/local/tmp/pip-$i.png; done" % (n - 1))
        seen = []
        for i in range(n):
            self.d.adb("pull", f"/data/local/tmp/pip-{i}.png", str(d / f"pip-{i:02d}.png"))
            seen.append(colours(crop(d / f"pip-{i:02d}.png", (1000, 300, 1920, 1100), d / f"pip-{i:02d}-crop.png"))["magenta"])
        self.d.sh("rm -f /data/local/tmp/pip-*.png")
        lines = self.keep_log(d, "log-pip.txt")
        asked = [l for l in lines if " caller " in l and "PipEnterAnimator" in l]
        self.check("transient", "picture-in-picture's enter animation draws the chosen icon",
                   bool(asked) and all(re.search(r" (chosen|cached) ", l) for l in asked) and max(seen) > 0.0005,
                   {"lookups": [re.search(r"user=\d+ (.*)", l).group(1) for l in asked[:2]], "magenta by frame": seen})
        # The split veil: Settings and the fixture side by side, the divider dragged towards Settings.
        self.d.clean()
        self.d.open_window(SETTINGS, mode=1)
        tid = self.d.open_window(MAIN, mode=1)
        self.d.shell_cmd(f"splitscreen moveToSideStage {tid} 1 >/dev/null")
        time.sleep(2)
        self.d.clear_log()
        self.d.spawn("input swipe 960 600 420 600 3000")
        time.sleep(1.5)
        c = colours(crop(self.d.screenshot(d / "split-veil.png"), SPLIT_RIGHT, d / "split-veil-crop.png"))
        time.sleep(2.5)
        lines = self.keep_log(d, "log-split.txt")
        asked = [l for l in lines if " caller " in l and "StageTaskListener" in l and f"component={FIX}" in l]
        self.check("transient", "the split veil draws the chosen icon",
                   bool(asked) and all(re.search(r" (chosen|cached) ", l) for l in asked) and c["magenta"] > 0.001,
                   {"lookups": [re.search(r"user=\d+ (.*)", l).group(1) for l in asked[:2]], "colours": c})
        self.d.shell_cmd(f"splitscreen exitSplitScreen {tid} >/dev/null")
        self.d.clean()
        self.reset()

    def lookups(self):
        """Every lookup the steps logged. A caller line is what a surface waited; a worker line is one answer of
        the launcher's. `slow`'s logs are left out of the times: there the launcher is held back on purpose."""
        d = self.dir("lookups")
        callers, workers = {}, {}
        longest = {"at once": 0, "patient": 0}
        for f in sorted(self.out.glob("*/*.txt")):
            for l in f.read_text(errors="replace").splitlines():
                m = re.search(r"ChosenIcons\(\s*\d+\): (caller|worker) (.*?) user=\d+ (.+?) (\d+) ms(?: via (\S+))?", l)
                if not m:
                    continue
                kind, _, outcome, ms, via = m.groups()
                ms = int(ms)
                if kind == "caller":
                    patient = bool(via) and ("AppRepositoryImpl" in via or "TargetPresentationGetter" in via)
                    key = "patient" if patient else "at once"
                    longest[key] = max(longest[key], ms)
                if f.parent.name != "slow":
                    (callers if kind == "caller" else workers).setdefault(outcome, []).append(ms)

        def stats(v):
            v = sorted(v)
            return {"n": len(v), "p50": v[len(v) // 2], "p95": v[min(len(v) - 1, int(len(v) * 0.95))], "max": v[-1]}

        res = {"callers": {k: stats(v) for k, v in callers.items()}, "workers": {k: stats(v) for k, v in workers.items()},
               "longest wait of a surface that draws at once, ms": longest["at once"],
               "longest wait of a patient caller, ms": longest["patient"]}
        (d / "lookups.json").write_text(json.dumps(res, indent=1))
        self.check("lookups", "no surface that draws at once waited more than 50 ms, no patient caller more than 500",
                   longest["at once"] <= 50 and longest["patient"] <= 500,
                   {k: v for k, v in res.items() if k.startswith("longest")})
        cached = res["callers"].get("cached")
        self.check("lookups", "an icon this process already has is returned within 10 ms",
                   cached is not None and cached["max"] <= 10, cached)
        self.check("lookups", "lookup times recorded", bool(workers), res["workers"])

    def compare(self):
        """`none` here against `none` in --compare (the same step on the image without this change), pixel by
        pixel: the crops whose place doesn't move (the four headers, the handle menu, the splash screen's centre,
        the share sheet), and the icon alone where the rest of the crop holds a clock or other notifications (the
        notification row, Settings' App info). Left out: the resize veil, caught mid-drag, and Settings' list,
        whose scroll position depends on what else is installed."""
        from PIL import Image, ImageChops
        base, mine = Path(self.args.compare) / "none", self.out / "none"
        res = {}

        def differing(a, b):
            return sum(1 for p in pixels(ImageChops.difference(a, b)) if max(p) > 0)

        for name in ("header-main-header", "header-second-header", "header-deep-header", "header-own-header",
                     "handle-menu-crop", "splash-crop", "share-sheet-crop"):
            a, b = mine / f"{name}.png", base / f"{name}.png"
            if not (a.exists() and b.exists()):
                res[name] = "missing"
                continue
            ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
            res[name] = {"pixels": ia.width * ia.height, "differing": differing(ia, ib)}

        def icon_box(im, box):
            """The box around the app's own (teal) icon inside [box]."""
            c = im.crop(box)
            px = c.load()
            hit = [(x, y) for y in range(c.height) for x in range(c.width)
                   if sum((u - v) ** 2 for u, v in zip(px[x, y], COLOURS["teal"])) < 50 ** 2]
            if not hit:
                return None
            xs, ys = [x for x, _ in hit], [y for _, y in hit]
            return (box[0] + min(xs) - 6, box[1] + min(ys) - 6, box[0] + max(xs) + 7, box[1] + max(ys) + 7)

        for name, box in (("notification", SHADE_BOX), ("settings-app-info", ABOVE_TASKBAR)):
            a, b = mine / f"{name}.png", base / f"{name}.png"
            if not (a.exists() and b.exists()):
                res[name + " icon"] = "missing"
                continue
            ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
            ba, bb = icon_box(ia, box), icon_box(ib, box)
            if ba is None or ba != bb:
                res[name + " icon"] = {"here": ba, "there": bb, "differing": -1}
                continue
            res[name + " icon"] = {"pixels": (ba[2] - ba[0]) * (ba[3] - ba[1]),
                                   "differing": differing(ia.crop(ba), ib.crop(bb))}
        (self.dir("compare") / "compare.json").write_text(json.dumps(res, indent=1))
        self.check("compare", "nothing chosen: nine icon crops are pixel for pixel those of the image without this "
                   "change", all(isinstance(v, dict) and v["differing"] == 0 for v in res.values()), res)

    def frames(self):
        d = self.dir("frames")
        label = self.args.label or "run"
        self.d.clean()
        self.d.sh("dumpsys gfxinfo com.android.systemui reset >/dev/null")
        for i in range(10):
            self.d.sh(f"am force-stop {FIX}")
            self.d.sh(f"am start -W --windowingMode 5 -n {[MAIN, SECOND, OWN][i % 3]}")
            time.sleep(1.2)
        out = self.d.sh("dumpsys gfxinfo com.android.systemui")
        (d / f"gfxinfo-{label}.txt").write_text(out)
        summary = dict(re.findall(r"^(Total frames rendered|Janky frames|50th percentile|90th percentile|"
                                  r"95th percentile|99th percentile): ([^\n]+)", out, re.M))
        (d / f"summary-{label}.json").write_text(json.dumps(summary, indent=1))
        self.check("frames", f"frame times recorded ({label})", bool(summary), summary)
        self.d.clean()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("serial")
    ap.add_argument("out")
    ap.add_argument("--fixture", help="OpenBookChosenIconsFixture.apk")
    ap.add_argument("--pack", help="OpenBookIconPackFixture.apk (OpenBook Launcher's openbook/fixtures)")
    ap.add_argument("--bio-overlay", help="OpenBookChosenIconsBiometricOverlay.apk")
    ap.add_argument("--only", default=",".join(DEFAULT_STEPS))
    ap.add_argument("--compare", help="the OUT of `setup,none` on the image without this change (step compare)")
    ap.add_argument("--label", help="names a frames record (base-1, patched-none-1, ...)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    run = Run(Device(args.serial), out, args)
    steps = args.only.split(",")
    none_res = None
    for s in steps:
        if s not in STEPS:
            sys.exit(f"unknown step {s}")
        print(f"### {s}", flush=True)
        if s == "none":
            none_res = run.none()
        elif s == "default":
            if none_res is None and (out / "none" / "colours.json").exists():
                none_res = json.loads((out / "none" / "colours.json").read_text())
            run.default(none_res)
        else:
            getattr(run, s)()
    # A step run again replaces its earlier checks; frames records are kept per label.
    old = json.loads((out / "checks.json").read_text()) if (out / "checks.json").exists() else []
    mine = {(c["step"], c["check"]) for c in run.checks}
    old = [c for c in old if (c["step"] not in steps or c["step"] == "frames") and (c["step"], c["check"]) not in mine]
    old += run.checks
    (out / "checks.json").write_text(json.dumps(old, indent=1))
    failed = [c for c in old if not c["ok"]]
    (out / "summary.txt").write_text(f"{len(old) - len(failed)} passed, {len(failed)} failed\n" +
                                     "".join(f"FAIL {c['step']}: {c['check']}: {c['detail']}\n" for c in failed))
    print((out / "summary.txt").read_text())
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
