#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""OpenBook Themes's VM checks (ANAL-488, docs/theme-engine.md): drive Themes over adb and read every part back.

usage: themes-vm-check.py SERIAL OUT [--only STEP,...] [--user N] [--rounds N]

Themes is driven the way a person drives it, from the keyboard: an intent names a theme (`theme_id`, as Wallpaper &
style's chip does), the editor opens with Apply focused, Enter applies; after an apply the bar's Undo has focus, Enter
undoes. No root is needed, so the same steps run on a `user` build. Steps that inject a failure or a pause use the
debug-only properties debug.openbook.themes.{fail_at,pause_after,pause_ms}, which a `user` build ignores; they are
skipped there and say so.

Each part is read back twice: by the platform's own tools from the shell (settings, cmd overlay, dumpsys wallpaper,
cmd uimode) and by Themes itself (its `RESULT look` and `RESULT apply` log lines, which read the launcher's provider
with Themes's permission). Writes OUT/<step>/*.txt and *.png and OUT/summary.txt; exit 1 if any check failed.

Steps: baseline, builtins, undo, rollback, kill, reboot, persist, elsewhere, undo-ends, preview, palettes, recording,
cards, users, denials. `palettes` writes OUT/palettes/device-palettes.json and scores it with themes-contrast.py
--device; `users` creates, uses and removes a second user; `cards` clears Themes's data (pm clear) between rounds.
The run fails when any process crashed while its steps ran, whichever steps they were: the crash buffer is read after
every step and before every reboot, which empties it, and the verdict is the run's last check, given after the last
reading. OUT/crashes.txt lists them (ANAL-491).
Not in the default list: `repeat`, which applies and undoes each built-in theme for --rounds rounds and counts colour
timeouts (ANAL-533), failed operations and the processes that crashed meanwhile (ANAL-534), and `deferred`, which
undoes a seedless colour with SystemUI deferring the wallpaper's colours, --rounds times (ANAL-533).
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

PKG = "dev.openbook.themes"
ACT = f"{PKG}/.app.ThemesActivity"
BUILTINS = ["bloom", "strata", "tide", "folio"]
STEPS = ["baseline", "builtins", "undo", "rollback", "kill", "reboot", "persist", "elsewhere", "undo-ends", "preview",
         "palettes", "recording", "cards", "users", "layer2", "hooks-inert", "inside", "wallpaper-owner",
         "undo-restart", "preview-edits", "denials"]
STYLE_KEYS = {"folio": "tonal-spot", "bloom": "vibrant", "strata": "spritz", "tide": "expressive"}


class Device:
    def __init__(self, serial, user):
        self.serial = serial
        self.user = user
        # Called before a reboot, which empties logd's buffers: the run reads the crash buffer there.
        self.before_reboot = None

    def sh(self, cmd, check=False, timeout=60):
        r = subprocess.run(["adb", "-s", self.serial, "shell", cmd], capture_output=True, text=True, timeout=timeout)
        if check and r.returncode != 0:
            raise RuntimeError(f"{cmd}: {r.stderr.strip()}")
        return r.stdout.strip()

    def screenshot(self, path):
        with open(path, "wb") as f:
            subprocess.run(["adb", "-s", self.serial, "exec-out", "screencap", "-p"], stdout=f, timeout=60)

    def logcat_clear(self):
        # A big buffer, so a step's RESULT lines aren't rotated out by the window manager's chatter.
        subprocess.run(["adb", "-s", self.serial, "logcat", "-G", "16M"], timeout=30)
        subprocess.run(["adb", "-s", self.serial, "logcat", "-c"], timeout=30)

    def results(self):
        out = subprocess.run(["adb", "-s", self.serial, "logcat", "-d", "-s", "Themes:I"], capture_output=True,
                             text=True, timeout=60).stdout
        return [l.split("RESULT ", 1)[1] for l in out.splitlines() if "RESULT " in l]

    def crash_buffer(self):
        return subprocess.run(["adb", "-s", self.serial, "logcat", "-d", "-b", "crash", "-v", "threadtime"],
                              capture_output=True, text=True, timeout=60).stdout

    def wait_result(self, prefix, timeout=30, after=0):
        end = time.time() + timeout
        while time.time() < end:
            rs = [r for r in self.results() if r.startswith(prefix)]
            if len(rs) > after:
                return rs[-1]
            time.sleep(0.5)
        return None

    def debuggable(self):
        return self.sh("getprop ro.debuggable") == "1"

    def platform_look(self):
        """Every part, as the platform's own tools read it from the shell."""
        u = f"--user {self.user}"
        return {
            "theme_setting": self.sh(f"settings {u} get secure theme_customization_overlay_packages"),
            "overlay": self.sh(f"cmd overlay list {u} android | grep -i '{PKG}' || true"),
            "mask": self.sh(f"cmd overlay lookup {u} android android:string/config_icon_mask"),
            "headline_font": self.sh(f"cmd overlay lookup {u} android android:string/config_headlineFontFamily"),
            "wallpaper": self.sh("dumpsys wallpaper | grep -m4 -E 'mWallpaperId|id=|mWhich|wallpaper file' || true"),
            "night": self.sh("cmd uimode night"),
            "contrast": self.sh(f"settings {u} get secure contrast_level"),
            "pointer": " ".join(self.sh(f"settings {u} get system {k}") for k in
                                ("pointer_fill_style", "pointer_stroke_style", "pointer_scale")),
            "sounds": " ".join(self.sh(f"settings {u} get system {k}") for k in
                               ("ringtone", "notification_sound", "alarm_alert")),
            "systemui_colours": self.sh(f"cmd overlay list {u} android | grep -i systemui || true"),
        }

    def themes_look(self):
        """Themes's own readback of every part (it holds the launcher provider's permission)."""
        n = len([r for r in self.results() if r.startswith("look ")])
        self.sh(f"am start -W --user {self.user} -n {ACT}")
        r = self.wait_result("look ", 20, after=n)
        self.home()
        return r

    def tap_text(self, text):
        """Taps the first on-screen node whose text is exactly [text] (uiautomator reads Compose's semantics)."""
        self.sh("uiautomator dump /sdcard/themes-ui.xml >/dev/null 2>&1")
        xml = self.sh("cat /sdcard/themes-ui.xml")
        m = re.search(r'(?:text|content-desc)="%s"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"' % re.escape(text), xml)
        if not m:
            return False
        x1, y1, x2, y2 = map(int, m.groups())
        self.sh(f"input tap {(x1 + x2) // 2} {(y1 + y2) // 2}")
        return True

    def reboot(self):
        if self.before_reboot:
            self.before_reboot()
        subprocess.run(["adb", "-s", self.serial, "reboot"], timeout=60)
        time.sleep(20)
        subprocess.run(["adb", "disconnect", self.serial], capture_output=True, timeout=60)
        subprocess.run(["adb", "connect", self.serial], capture_output=True, timeout=60)
        subprocess.run(["adb", "-s", self.serial, "wait-for-device"], timeout=300)
        end = time.time() + 240
        while time.time() < end and self.sh("getprop sys.boot_completed") != "1":
            time.sleep(3)
        time.sleep(5)
        subprocess.run(["adb", "-s", self.serial, "logcat", "-G", "16M"], timeout=30)

    def wallpaper_by_hand(self, tile=3):
        """Sets a wallpaper the way a person does in Wallpaper & style: a tile, Next, Apply."""
        self.sh("am force-stop com.android.wallpaper")  # from its first screen, not where a last run left it
        self.sh("am start -a android.intent.action.SET_WALLPAPER")
        time.sleep(3)
        # The chooser lists the apps, or, once it remembers Wallpaper & style, only offers it: either way, Just once.
        if self.tap_text("Wallpaper &amp; style"):
            time.sleep(1)
        self.tap_text("Just once")
        time.sleep(5)
        ok = self.tap_text(f"Default wallpaper {tile} of 9")
        time.sleep(4)
        ok = ok and self.tap_text("Next")
        time.sleep(3)
        ok = ok and self.tap_text("Apply")
        time.sleep(4)
        self.home()
        return ok

    def home(self):
        self.sh("input keyevent KEYCODE_HOME")
        time.sleep(1)

    def stop(self):
        self.sh(f"am force-stop --user {self.user} {PKG}")

    def open_editor(self, theme_id):
        """Opens a theme in the editor; returns once Themes says where focus went (Apply, unless it's on the desk)."""
        n = len([r for r in self.results() if r.startswith("editor ")])
        self.stop()
        self.sh(f"am start -W --user {self.user} -n {ACT} --es theme_id {theme_id}")
        r = self.wait_result("editor ", 20, after=n)
        if r and "deferred" in r:
            # The window is in touch mode. The first arrow key takes it to keyboard mode and is consumed by doing so,
            # as for a person who reaches for the keyboard; Themes then puts focus on Apply.
            n = len([x for x in self.results() if x.startswith("editor ")])
            self.sh("input keyevent KEYCODE_DPAD_DOWN")
            r = self.wait_result("editor ", 10, after=n)
        time.sleep(0.5)
        return r

    def apply(self, theme_id, timeout=30):
        n = len([r for r in self.results() if r.startswith("apply ")])
        e = self.open_editor(theme_id)
        if not e or "focus=apply held=true" not in e:
            return f"apply NOT-STARTED {theme_id}: {e}"
        self.sh("input keyevent KEYCODE_ENTER")
        return self.wait_result("apply ", timeout, after=n)

    def undo(self, timeout=30):
        n = len([r for r in self.results() if r.startswith("undo ")])
        time.sleep(1)  # the bar's Undo takes focus when it arrives
        self.sh("input keyevent KEYCODE_ENTER")
        return self.wait_result("undo ", timeout, after=n)


def parts(result):
    """`apply OK ... readback=wallpaper=... mode=...` -> {part: value}."""
    if not result or "readback=" not in result and " wallpaper=" not in result:
        return {}
    text = result.split("readback=", 1)[1] if "readback=" in result else result
    out = {}
    for m in re.finditer(r"(\w+)=(.*?)(?= (?:wallpaper|mode|contrast|colour|overlay|launcher|pointer|sound|undo)=|$)", text):
        out[m.group(1)] = m.group(2)
    return out


class Run:
    def __init__(self, dev, out, rounds=5):
        self.dev = dev
        self.out = out
        self.rounds = rounds
        self.lines = []
        self.failed = 0
        # Every crash since the run began, with the step it was read in (collect_crashes).
        self.step = ""
        self.crashes = []
        self.crash_keys = set()
        dev.before_reboot = self.collect_crashes

    def step_dir(self, name):
        d = self.out / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def check(self, name, ok, detail=""):
        self.lines.append(f"{'PASS' if ok else 'FAIL'} {name}" + (f": {detail}" if detail else ""))
        print(self.lines[-1], flush=True)
        if not ok:
            self.failed += 1

    def note(self, text):
        self.lines.append(f"NOTE {text}")
        print(self.lines[-1], flush=True)

    def save(self, d, name, obj):
        (d / name).write_text(obj if isinstance(obj, str) else json.dumps(obj, indent=2) + "\n")

    def collect_crashes(self):
        """Keeps what is new in the crash buffer, with the step it was read in. The buffer is logd's, so a reboot
        empties it: the device calls this before each one, and main() after each step. A crash is known by its time,
        pid and thread, so one that is still in the buffer at a later reading isn't counted again."""
        for c in parse_crashes(self.dev.crash_buffer()):
            if crash_key(c) not in self.crash_keys:
                self.crash_keys.add(crash_key(c))
                self.crashes.append((self.step, c))

    def crash_check(self):
        """The run's last check: no process crashed while the steps ran. Any process counts: a theme reaches SystemUI's
        and the launcher's resources, and a crash there is the fault this check is for (ANAL-534, ANAL-491). It reads
        the buffer once more itself and nothing reads it afterwards, so no crash can be collected and left out of the
        verdict. main() empties the buffer before the first step, so a crash from before the run doesn't count.
        Writes OUT/crashes.txt."""
        self.collect_crashes()
        listed = [f"{'in ' + step if step else 'after the last step'}: {c['process']} ({c['thread']}): "
                  f"{c['cause'] or c['exception']}" for step, c in self.crashes]
        self.save(self.out, "crashes.txt", "".join(line + "\n" for line in listed))
        self.check("no process crashed during the run", not listed,
                   f"{len(listed)}: " + "; ".join(listed[:12]) if listed else "")
        return listed

    # ----- steps -----

    def baseline(self):
        d = self.step_dir("baseline")
        look = self.dev.platform_look()
        self.save(d, "platform.json", look)
        self.check("fresh: theme setting gives the default colours (unset, or as SystemUI writes it before setup)",
                   default_colour(look["theme_setting"]), look["theme_setting"])
        self.check("fresh: no Themes overlay", look["overlay"] == "", look["overlay"])
        own = self.dev.themes_look()
        self.save(d, "themes-look.txt", own or "")
        self.check("fresh: Themes reads Folio on the desk", bool(own) and "on_desk=folio" in own, own or "no RESULT look")
        self.dev.screenshot(d / "desktop.png")
        self.dev.sh(f"am start -W --user {self.dev.user} -n {ACT}")
        time.sleep(3)
        self.dev.screenshot(d / "gallery.png")
        self.dev.home()

    def builtins(self):
        self.dev.apply("folio")  # so the first theme below isn't already on the desk (Folio's own turn comes last)
        self.dev.apply("tide")
        for t in BUILTINS:
            d = self.step_dir(f"builtin-{t}")
            r = self.dev.apply(t)
            self.save(d, "result.txt", r or "")
            ok = bool(r) and r.startswith(f"apply OK {t}")
            total = int(re.search(r"total_ms=(\d+)", r).group(1)) if r and "total_ms=" in r else None
            self.check(f"{t}: applied, every part read back", ok, (r or "no RESULT apply")[:200])
            if total is not None:
                wall = "wallpaper@" in r
                budget = 2000 if wall else 1000
                self.check(f"{t}: apply time within {budget} ms", total <= budget, f"{total} ms")
            look = self.dev.platform_look()
            self.save(d, "platform.json", look)
            p = parts(r)
            if t == "folio":
                self.check("folio: no Themes overlay (the static circle and Google Sans)", look["overlay"] == "",
                           look["overlay"])
            else:
                self.check(f"{t}: Themes overlay enabled for user {self.dev.user}",
                           f"theme_u{self.dev.user}" in look["overlay"] and "[x]" in look["overlay"], look["overlay"])
            self.check(f"{t}: theme setting has the seed explicit", '"android.theme.customization.system_palette"'
                       in look["theme_setting"], look["theme_setting"][:160])
            self.check(f"{t}: launcher read back by Themes", "launcher=" in (r or ""), p.get("launcher", ""))
            time.sleep(1)
            self.dev.screenshot(d / "themes-after-apply.png")
            self.dev.home()
            time.sleep(1.5)
            self.dev.screenshot(d / "desktop.png")

    def undo(self):
        for t in ["bloom", "strata", "tide", "folio"]:
            if t == "folio":
                self.dev.apply("tide")  # Folio's Undo needs another theme on the desk first
            d = self.step_dir(f"undo-{t}")
            before = self.dev.platform_look()
            r = self.dev.apply(t)
            self.check(f"undo {t}: applied", bool(r) and r.startswith("apply OK"), (r or "")[:120])
            u = self.dev.undo()
            self.save(d, "results.txt", f"{r}\n{u}\n")
            after = self.dev.platform_look()
            self.save(d, "before.json", before)
            self.save(d, "after.json", after)
            self.check(f"undo {t}: done", bool(u) and u.startswith("undo OK"), (u or "no RESULT undo")[:160])
            for k in ("theme_setting", "overlay", "mask", "pointer", "night", "contrast", "sounds"):
                b, a = before[k], after[k]
                if k == "theme_setting":
                    b, a = canon(b), canon(a)
                self.check(f"undo {t}: {k} back as before", a == b, f"before={b[:80]} after={a[:80]}")
            self.dev.screenshot(d / "after-undo.png")
            self.dev.home()

    def rollback(self):
        d = self.step_dir("rollback")
        if not self.dev.debuggable():
            self.note("rollback: needs the debug-only failure property; skipped on a user build")
            return
        self.dev.apply("folio")
        before = self.dev.platform_look()
        self.dev.sh("setprop debug.openbook.themes.fail_at launcher")
        try:
            r = self.dev.apply("strata")
        finally:
            self.dev.sh("setprop debug.openbook.themes.fail_at ''")
        after = self.dev.platform_look()
        self.save(d, "result.txt", r or "")
        self.save(d, "before.json", before)
        self.save(d, "after.json", after)
        self.check("rollback: the launcher part failed after earlier parts applied",
                   bool(r) and "FAIL strata part=launcher" in r and "rolled_back=true" in r, (r or "")[:200])
        for k in ("theme_setting", "overlay", "mask", "pointer"):
            b, a = before[k], after[k]
            if k == "theme_setting":
                b, a = canon(b), canon(a)
            self.check(f"rollback: {k} as before", a == b, f"before={b[:80]} after={a[:80]}")
        time.sleep(1)
        self.dev.screenshot(d / "themes-failed.png")
        self.dev.home()

    def _interrupt(self, name, how):
        d = self.step_dir(name)
        if not self.dev.debuggable():
            self.note(f"{name}: needs the debug-only pause property; skipped on a user build")
            return
        self.dev.apply("folio")
        before = self.dev.platform_look()
        self.dev.sh("setprop debug.openbook.themes.pause_after overlay; setprop debug.openbook.themes.pause_ms 20000")
        n = len([r for r in self.dev.results() if r.startswith("recover ")])
        self.dev.open_editor("tide")
        self.dev.sh("input keyevent KEYCODE_ENTER")
        time.sleep(4)  # wallpaper, colour and the overlay are on; the pause holds the launcher, pointer and sound
        mid = self.dev.platform_look()
        self.dev.sh("setprop debug.openbook.themes.pause_after ''; setprop debug.openbook.themes.pause_ms 0")
        if how == "kill":
            self.dev.sh(f"am force-stop --user {self.dev.user} {PKG}")
            time.sleep(1)
            self.dev.sh(f"am start -W --user {self.dev.user} -n {ACT}")
        else:
            self.dev.reboot()
        r = self.dev.wait_result("recover ", 60, after=0 if how == "reboot" else n)
        after = self.dev.platform_look()
        self.save(d, "before.json", before)
        self.save(d, "mid.json", mid)
        self.save(d, "after.json", after)
        self.save(d, "result.txt", r or "")
        self.check(f"{name}: the apply was interrupted mid-way", mid["overlay"] != before["overlay"],
                   f"mid overlay={mid['overlay']}")
        self.check(f"{name}: recovery ran", bool(r), r or "no RESULT recover")
        for k in ("theme_setting", "overlay", "mask", "pointer"):
            b, a = before[k], after[k]
            if k == "theme_setting":
                b, a = canon(b), canon(a)
            self.check(f"{name}: {k} back as before", a == b, f"before={b[:80]} after={a[:80]}")
        self.dev.screenshot(d / "after.png")
        self.dev.home()

    def kill(self):
        self._interrupt("kill", "kill")

    def reboot(self):
        self._interrupt("reboot", "reboot")

    def elsewhere(self):
        d = self.step_dir("elsewhere")
        self.dev.apply("bloom")
        # A change made elsewhere: the colour as Wallpaper & style writes it (a preset), from the shell.
        hand = '{"android.theme.customization.color_source":"preset","android.theme.customization.system_palette":' \
               '"1F9E96","android.theme.customization.accent_color":"1F9E96",' \
               '"android.theme.customization.theme_style":"TONAL_SPOT"}'
        self.dev.sh(f"settings --user {self.dev.user} put secure theme_customization_overlay_packages '{hand}'")
        time.sleep(2)
        own = self.dev.themes_look()
        self.save(d, "themes-look.txt", own or "")
        self.check("elsewhere: Themes shows the current, unsaved look", bool(own) and "on_desk=-" in own and
                   "colour" in own.split("changed=", 1)[1].split(" ", 1)[0], (own or "")[:200])
        self.dev.sh(f"am start -W --user {self.dev.user} -n {ACT}")
        time.sleep(3)
        self.dev.screenshot(d / "gallery-banner.png")
        self.dev.home()
        look = self.dev.platform_look()
        self.check("elsewhere: Themes didn't overwrite it", canon(look["theme_setting"]) == canon(hand),
                   look["theme_setting"][:120])
        r = self.dev.apply("tide")
        self.check("elsewhere: a later apply works", bool(r) and r.startswith("apply OK"), (r or "")[:120])

    def undo_ends(self):
        d = self.step_dir("undo-ends")
        self.dev.apply("folio")
        r = self.dev.apply("strata")
        self.check("undo-ends: applied", bool(r) and r.startswith("apply OK"), (r or "no RESULT apply")[:100])
        # A setting of the look changed by hand: the pointer, as Settings writes it.
        self.dev.sh(f"settings --user {self.dev.user} put system pointer_fill_style 2")
        own = self.dev.themes_look()
        self.save(d, "themes-look.txt", own or "")
        self.check("undo-ends: Undo is gone after a change by hand", bool(own) and own.endswith("undo=false"),
                   (own or "")[-60:])
        self.check("undo-ends: the change by hand is kept",
                   self.dev.sh(f"settings --user {self.dev.user} get system pointer_fill_style") == "2")
        # A wallpaper changed by hand, as Wallpaper & style sets one: the image's default, through the shell.
        r3 = self.dev.apply("bloom")
        self.check("undo-ends: applied before the wallpaper change", bool(r3) and r3.startswith("apply OK"))
        self.check("undo-ends: wallpaper set by hand in Wallpaper & style", self.dev.wallpaper_by_hand(3))
        wall = self.dev.sh("dumpsys wallpaper | grep -m2 -E 'mWallpaperId|id=' || true")
        own3 = self.dev.themes_look()
        self.save(d, "after-wallpaper-by-hand.txt", f"{wall}\n{own3}\n")
        self.check("undo-ends: Undo is gone after the wallpaper changed by hand", bool(own3) and own3.endswith("undo=false")
                   and "wallpaper" in own3.split("changed=", 1)[1].split(" ", 1)[0], (own3 or "")[:80])
        self.dev.apply("bloom")
        r2 = self.dev.apply("tide")
        own2 = self.dev.themes_look()
        self.check("undo-ends: a second apply's Undo is offered", bool(own2) and own2.endswith("undo=true"),
                   (own2 or "")[-60:])
        self.save(d, "second.txt", f"{r2}\n{own2}\n")

    def preview(self):
        d = self.step_dir("preview")
        before = self.dev.platform_look()
        own_before = self.dev.themes_look()
        self.dev.open_editor("strata")
        time.sleep(1.5)
        self.dev.screenshot(d / "editor-live.png")
        # Edit on the desk: open Icons, choose App icons and the circle (Strata is Minimal on squares), then leave
        # with Esc, which drops the changes at once.
        for label in ("Icons", "App icons", "Circle"):
            self.check(f"preview: tapped {label}", self.dev.tap_text(label))
            time.sleep(1)
        self.dev.screenshot(d / "editor-edited.png")
        self.dev.sh("input keyevent KEYCODE_ESCAPE")
        time.sleep(1)
        self.dev.screenshot(d / "dropped-bar.png")
        self.dev.home()
        after = self.dev.platform_look()
        own_after = self.dev.themes_look()
        self.save(d, "before.json", before)
        self.save(d, "after.json", after)
        self.save(d, "themes-look.txt", f"{own_before}\n{own_after}\n")
        self.check("preview: platform unchanged after preview, edit and cancel", before == after)
        lb = re.search(r"launcher=(\S+)", own_before or "")
        la = re.search(r"launcher=(\S+)", own_after or "")
        self.check("preview: launcher choices unchanged", bool(lb and la) and lb.group(1) == la.group(1),
                   f"{lb and lb.group(1)} -> {la and la.group(1)}")

    def persist(self):
        d = self.step_dir("persist")
        r = self.dev.apply("bloom")
        self.check("persist: applied", bool(r) and r.startswith("apply OK"), (r or "")[:80])
        before = self.dev.platform_look()
        self.dev.reboot()
        after = self.dev.platform_look()
        own = self.dev.themes_look()
        self.save(d, "before.json", before)
        self.save(d, "after.json", after)
        self.save(d, "themes-look.txt", own or "")
        for k in ("theme_setting", "overlay", "mask", "pointer", "night", "sounds"):
            self.check(f"persist: {k} the same after a reboot", canon(before[k]) == canon(after[k]))
        self.check("persist: Themes reads Bloom on the desk after a reboot", bool(own) and "on_desk=bloom" in own,
                   (own or "")[:80])
        self.dev.screenshot(d / "desktop-after-reboot.png")

    ROLES = None

    def palettes(self):
        """Every role of the device's own palette, light and dark, for each built-in theme, scored by themes-contrast."""
        d = self.step_dir("palettes")
        js = (Path(__file__).resolve().parents[2] / "docs/themes-design/palettes.js").read_text()
        roles = json.loads(js[js.index("{"):js.rindex("}") + 1])["roles"]
        out = {"roles": roles, "p": {}, "source": f"{self.dev.serial}: cmd overlay lookup after each apply"}
        for t, style in STYLE_KEYS.items():
            r = self.dev.apply(t)
            self.check(f"palettes: {t} applied", bool(r) and r.startswith("apply OK"), (r or "")[:60])
            time.sleep(1)
            packed = []
            for variant in ("light", "dark"):
                cmds = []
                for role in roles:
                    if role.startswith("accent"):
                        res = f"system_{role}"
                    else:
                        snake = re.sub(r"([A-Z])", r"_\1", role).lower()
                        res = f"system_{snake}_{variant}"
                    cmds.append(f"cmd overlay lookup --user {self.dev.user} android android:color/{res}")
                vals = self.dev.sh(" ; ".join(cmds), timeout=120).splitlines()
                # "#ff006a70", or "@17171403 -> #ff79f5ff" for a reference: the last colour on the line, RGB.
                hexes = [(re.findall(r"#([0-9a-f]{8})", v.lower()) or ["--------"])[-1][2:] for v in vals]
                bad = [roles[i] for i, h in enumerate(hexes) if not re.fullmatch(r"[0-9a-f]{6}", h)]
                self.check(f"palettes: {t} {variant}: every role read", not bad and len(hexes) == len(roles),
                           f"unread: {bad}" if bad else "")
                packed.append("".join(h.upper() for h in hexes))
            out["p"][t] = {style: packed}
        f = d / "device-palettes.json"
        self.save(d, "device-palettes.json", out)
        res = subprocess.run([sys.executable, str(Path(__file__).with_name("themes-contrast.py")), "--device", str(f)],
                             capture_output=True, text=True)
        self.save(d, "themes-contrast.txt", res.stdout + res.stderr)
        self.check("palettes: every contrast pair passes on the device's own palettes", res.returncode == 0,
                   res.stderr.strip().splitlines()[-1] if res.stderr.strip() else "")

    def recording(self):
        """What a person sees during an apply: the screen recorded, then cut into frames."""
        d = self.step_dir("recording")
        self.dev.apply("folio")
        self.dev.open_editor("tide")
        self.dev.sh("rm -f /sdcard/themes-apply.mp4")
        rec = subprocess.Popen(["adb", "-s", self.dev.serial, "shell", "screenrecord", "--time-limit", "6",
                                "--bit-rate", "8000000", "/sdcard/themes-apply.mp4"])
        time.sleep(1)
        n = len([r for r in self.dev.results() if r.startswith("apply ")])
        self.dev.sh("input keyevent KEYCODE_ENTER")
        r = self.dev.wait_result("apply ", 30, after=n)
        rec.wait(timeout=30)
        subprocess.run(["adb", "-s", self.dev.serial, "pull", "/sdcard/themes-apply.mp4", str(d / "apply.mp4")],
                       capture_output=True, timeout=60)
        self.save(d, "result.txt", r or "")
        self.check("recording: applied while recording", bool(r) and r.startswith("apply OK"), (r or "")[:100])
        (d / "frames").mkdir(exist_ok=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(d / "apply.mp4"), "-vf", "fps=20,scale=640:-1",
                        str(d / "frames" / "f%03d.png")], timeout=120)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(d / "apply.mp4"), "-vf",
                        "fps=10,scale=480:-1,tile=6x5", "-frames:v", "1", str(d / "contact-sheet.png")], timeout=120)
        self.check("recording: frames extracted", any((d / "frames").iterdir()))

    def cards(self, rounds=10):
        """Saved cards made again and again: the launcher must not keep a renderer per card."""
        d = self.step_dir("cards")
        def launcher_pss():
            m = re.search(r"TOTAL PSS:\s*(\d+)", self.dev.sh("dumpsys meminfo com.android.launcher3"))
            return int(m.group(1)) if m else -1
        def layers():
            return len(self.dev.sh("dumpsys SurfaceFlinger --list").splitlines())
        rows = [("before", launcher_pss(), layers())]
        for i in range(rounds):
            self.dev.sh(f"pm clear --user {self.dev.user} {PKG}")
            self.dev.sh(f"am start -W --user {self.dev.user} -n {ACT}")
            time.sleep(6)  # four cards, one at a time
            self.dev.home()
            rows.append((f"round {i + 1}", launcher_pss(), layers()))
        self.dev.screenshot(d / "gallery-last-round.png")
        self.save(d, "cards.txt", "\n".join(f"{a}\tlauncher PSS {b} kB\tlayers {c}" for a, b, c in rows) + "\n")
        growth = rows[-1][1] - rows[1][1]
        self.check(f"cards: {rounds * 4} cards made; launcher PSS from round 1 to {rounds} grew {growth} kB (< 20 MB)",
                   growth < 20 * 1024, f"{rows[1][1]} -> {rows[-1][1]} kB; layers {rows[1][2]} -> {rows[-1][2]}")
        self.check("cards: no surface layers left behind", rows[-1][2] <= rows[1][2] + 2,
                   f"layers {rows[1][2]} -> {rows[-1][2]}")

    def users(self):
        """Two users with different masks; one user's apply, Undo and recovery leave the other's alone (§4.9)."""
        d = self.step_dir("users")
        dev0 = self.dev
        dev0.apply("bloom")
        out = dev0.sh("pm create-user themes-second")
        m = re.search(r"id (\d+)", out)
        self.check("users: second user created", bool(m), out)
        if not m:
            return
        u = int(m.group(1))
        dev0.sh(f"am start-user -w {u}")
        dev0.sh(f"am switch-user {u}")
        time.sleep(15)
        dev1 = Device(dev0.serial, u)
        def masks():
            return {x: dev0.sh(f"cmd overlay lookup --user {x} android android:string/config_icon_mask") for x in (0, u)}
        def lists():
            return {x: dev0.sh(f"cmd overlay list --user {x} android | grep -i '{PKG}' || true") for x in (0, u)}
        before = masks()
        r = dev1.apply("strata")
        self.check(f"users: user {u} applied Strata", bool(r) and r.startswith("apply OK"), (r or "")[:100])
        mid, ov = masks(), lists()
        self.save(d, "masks.json", {"before": before, "after-user1-apply": mid, "overlays": ov})
        self.check("users: user 0's mask unchanged by user 1's apply", mid[0] == before[0], f"{before[0][:30]} -> {mid[0][:30]}")
        self.check("users: user 1's mask is Strata's square", mid[u] != mid[0], mid[u][:40])
        self.check("users: each user's overlay enabled only for itself",
                   f"[x] {PKG}:theme_u{u}" in ov[u] and f"[x] {PKG}:theme_u0" in ov[0] and
                   f"[x] {PKG}:theme_u0" not in ov[u] and f"[x] {PKG}:theme_u{u}" not in ov[0], json.dumps(ov))
        dev0.screenshot(d / f"user{u}-desktop.png")
        dev1.sh(f"am start -W --user {u} -n {ACT}")
        time.sleep(3)
        dev0.screenshot(d / f"user{u}-themes.png")
        un = dev1.undo()
        after_undo = masks()
        self.check(f"users: user {u}'s Undo", bool(un) and un.startswith("undo OK"), (un or "")[:80])
        self.check("users: user 0's mask unchanged by user 1's Undo", after_undo[0] == before[0])
        if dev1.debuggable():
            dev1.sh("setprop debug.openbook.themes.pause_after overlay; setprop debug.openbook.themes.pause_ms 20000")
            dev1.open_editor("tide")
            dev1.sh("input keyevent KEYCODE_ENTER")
            time.sleep(4)
            dev1.sh("setprop debug.openbook.themes.pause_after ''; setprop debug.openbook.themes.pause_ms 0")
            dev1.sh(f"am force-stop --user {u} {PKG}")
            dev1.sh(f"am start -W --user {u} -n {ACT}")
            rr = dev1.wait_result("recover ", 30)
            after_rec = masks()
            self.check(f"users: user {u}'s recovery", bool(rr), rr or "no RESULT recover")
            self.check("users: user 0's mask unchanged by user 1's recovery", after_rec[0] == before[0])
            self.check(f"users: user {u}'s mask back after recovery", after_rec[u] == after_undo[u])
        dev0.sh("am switch-user 0")
        time.sleep(10)
        dev0.sh(f"pm remove-user {u}")
        time.sleep(3)
        dev0.stop()
        dev0.sh(f"am start -W -n {ACT}")
        time.sleep(4)
        left = dev0.sh(f"cmd overlay list android | grep -i 'theme_u{u}' || true")
        self.check("users: the removed user's overlay is unregistered by user 0's Themes", left == "", left)
        dev0.home()

    def layer2(self):
        """Layer 2 is the launcher's: put an app on the desktop, then look at the editor's live desk and a card."""
        d = self.step_dir("layer2")
        self.dev.home()
        self.dev.sh("input keyevent KEYCODE_META_LEFT")  # All Apps
        time.sleep(2)
        self.dev.sh("uiautomator dump /sdcard/themes-ui.xml >/dev/null 2>&1")
        xml = self.dev.sh("cat /sdcard/themes-ui.xml")
        m = re.search(r'text="Files"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml) or \
            re.search(r'content-desc="Files"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml)
        if not m:
            self.check("layer2: Files found in All Apps", False)
            self.dev.home()
            return
        x1, y1, x2, y2 = map(int, m.groups())
        self.dev.sh(f"input draganddrop {(x1 + x2) // 2} {(y1 + y2) // 2} 400 300 1500")
        time.sleep(2)
        self.dev.home()
        self.dev.screenshot(d / "desktop-with-item.png")
        self.dev.open_editor("bloom")
        time.sleep(2)
        self.dev.screenshot(d / "editor-live-desk.png")
        self.dev.stop()
        self.dev.sh(f"am start -W --user {self.dev.user} -n {ACT}")
        time.sleep(6)
        self.dev.screenshot(d / "gallery-cards.png")
        self.dev.home()
        self.note("layer2: see the screenshots: the desktop item drawn by the launcher in the editor's desk and cards")

    def hooks_inert(self):
        """On a `user` build the debug-only failure property must do nothing."""
        d = self.step_dir("hooks-inert")
        if self.dev.debuggable():
            self.note("hooks-inert: a debuggable build honours the hooks; this step is for a user build")
            return
        self.dev.apply("folio")
        set_ok = self.dev.sh("setprop debug.openbook.themes.fail_at launcher; getprop debug.openbook.themes.fail_at")
        r = self.dev.apply("strata")
        self.dev.sh("setprop debug.openbook.themes.fail_at ''")
        self.save(d, "result.txt", f"property={set_ok}\n{r}\n")
        self.check("hooks-inert: the failure property is ignored on a user build", bool(r) and r.startswith("apply OK"),
                   f"property={set_ok!r}; {(r or '')[:80]}")

    # ----- the Checker's focused checks (ANAL-488 review, 2026-12-01) -----

    def _die(self, prop, part, theme):
        """Applies [theme] with a debug kill point set; returns once Themes has died."""
        self.dev.sh(f"setprop debug.openbook.themes.{prop} {part}")
        self.dev.open_editor(theme)
        self.dev.sh("input keyevent KEYCODE_ENTER")
        time.sleep(3)
        self.dev.sh(f"setprop debug.openbook.themes.{prop} ''")
        return self.dev.sh(f"pidof {PKG} || true") == ""

    def _recover(self):
        n = len([r for r in self.dev.results() if r.startswith("recover ")])
        self.dev.sh(f"am start -W --user {self.dev.user} -n {ACT}")
        r = self.dev.wait_result("recover ", 30, after=n)
        self.dev.home()
        return r or ""

    def inside(self):
        """Killed between two writes inside a part: recovery puts back the fields the apply wrote, and only those."""
        d = self.step_dir("inside")
        if not self.dev.debuggable():
            self.note("inside: needs the debug kill point; skipped on a user build")
            return
        self.dev.apply("folio")
        before = self.dev.platform_look()
        own_before = self.dev.themes_look()
        died = self._die("die_inside", "launcher", "strata")
        r = self._recover()
        after = self.dev.platform_look()
        own_after = self.dev.themes_look()
        self.save(d, "launcher.txt", f"died={died}\n{r}\n{own_before}\n{own_after}\n")
        self.check("inside: Themes died inside the launcher part", died)
        self.check("inside: recovery put the launcher's written field back", "launcher=RESTORED_FIELDS" in r, r)
        lb = re.search(r"launcher=(\S+)", own_before or "")
        la = re.search(r"launcher=(\S+)", own_after or "")
        self.check("inside: the launcher reads as before", bool(lb and la) and lb.group(1) == la.group(1),
                   f"{lb and lb.group(1)} -> {la and la.group(1)}")
        for k in ("theme_setting", "overlay", "mask"):
            self.check(f"inside: {k} back as before", canon(before[k]) == canon(after[k]))
        # The pointer: killed after its fill, then the size is changed in Settings before Themes starts again.
        self.dev.apply("folio")
        died = self._die("die_inside", "pointer", "bloom")
        u = self.dev.user
        fill_mid = self.dev.sh(f"settings --user {u} get system pointer_fill_style")
        self.dev.sh(f"settings --user {u} put system pointer_scale 2.0")
        r2 = self._recover()
        got = [self.dev.sh(f"settings --user {u} get system {k}") for k in
               ("pointer_fill_style", "pointer_stroke_style", "pointer_scale")]
        self.save(d, "pointer.txt", f"died={died} fill_mid={fill_mid}\n{r2}\n{got}\n")
        self.check("inside: the pointer's fill was written before the kill", died and fill_mid == "3", fill_mid)
        self.check("inside: recovery put the fill back and kept the size set by hand",
                   "pointer=RESTORED_FIELDS" in r2 and got[0] == "0" and got[2] in ("2.0", "2"), f"{r2} {got}")
        self.dev.apply("folio")

    def wallpaper_owner(self):
        """Killed after the wallpaper write and before the journal recorded it, then a wallpaper set by hand."""
        d = self.step_dir("wallpaper-owner")
        if not self.dev.debuggable():
            self.note("wallpaper-owner: needs the debug kill point; skipped on a user build")
            return
        self.dev.apply("folio")
        died = self._die("die_after_write", "wallpaper", "strata")
        mid = self.dev.sh("dumpsys wallpaper | grep -m1 -o 'User [0-9]*: id=[0-9]*' || true")
        self.check("wallpaper-owner: Themes set the wallpaper and died", died)
        self.check("wallpaper-owner: wallpaper set by hand afterwards", self.dev.wallpaper_by_hand(5))
        hand = self.dev.sh("dumpsys wallpaper | grep -m1 -o 'User [0-9]*: id=[0-9]*' || true")
        r = self._recover()
        after = self.dev.sh("dumpsys wallpaper | grep -m1 -o 'User [0-9]*: id=[0-9]*' || true")
        self.save(d, "by-hand.txt", f"mid={mid} hand={hand} after={after}\n{r}\n")
        self.check("wallpaper-owner: the wallpaper set by hand is left", "wallpaper=LEFT_CHANGED_ELSEWHERE" in r and
                   after == hand and hand != mid, f"{mid} {hand} {after}; {r}")
        self.dev.screenshot(d / "after-by-hand.png")
        # Without the change by hand, Themes's unrecorded write is recognised by its bytes and put back.
        self.dev.apply("folio")
        before = self.dev.platform_look()
        died = self._die("die_after_write", "wallpaper", "strata")
        r2 = self._recover()
        after2 = self.dev.platform_look()
        self.save(d, "own.txt", f"died={died}\n{r2}\n")
        self.check("wallpaper-owner: Themes's own unrecorded write is put back", died and "wallpaper=RESTORED" in r2, r2)
        self.check("wallpaper-owner: colour the same look as before (Plan.sameColour)",
                   same_colour(before["theme_setting"], after2["theme_setting"]),
                   f"{canon(before['theme_setting'])[:90]} / {canon(after2['theme_setting'])[:90]}")

    def undo_restart(self):
        """Undo is offered again after Themes restarts and after a reboot, and not once something changed since."""
        d = self.step_dir("undo-restart")
        self.dev.apply("folio")
        r = self.dev.apply("bloom")
        self.check("undo-restart: applied", bool(r) and r.startswith("apply OK"), (r or "")[:60])
        for how in ("restart", "reboot"):
            if how == "reboot":
                self.dev.reboot()
            n = len([x for x in self.dev.results() if x.startswith("bar ")])
            self.dev.stop()
            self.dev.sh(f"am start -W --user {self.dev.user} -n {ACT}")
            b = self.dev.wait_result("bar ", 15, after=n)
            time.sleep(1)
            self.dev.screenshot(d / f"bar-after-{how}.png")
            self.check(f"undo-restart: Undo offered again after a {how}", bool(b), b or "no RESULT bar")
            self.dev.sh("input keyevent KEYCODE_DPAD_DOWN")
            time.sleep(1)
            u = self.dev.undo()
            self.check(f"undo-restart: Undo after a {how}", bool(u) and u.startswith("undo OK"), (u or "")[:60])
            self.dev.home()
            if how == "restart":
                self.dev.apply("tide")
        # Stale: changed by hand, then restarted: no offer.
        self.dev.apply("strata")
        self.dev.sh(f"settings --user {self.dev.user} put system pointer_fill_style 1")
        n = len([x for x in self.dev.results() if x.startswith("bar ")])
        self.dev.stop()
        own = self.dev.themes_look()
        b = self.dev.wait_result("bar ", 3, after=n)
        self.save(d, "stale.txt", f"{own}\n{b}\n")
        self.check("undo-restart: a stale record isn't offered", b is None and bool(own) and own.endswith("undo=false"),
                   (own or "")[-40:])
        self.dev.apply("folio")

    def preview_edits(self):
        """A desktop item in the live desk; names and a new wallpaper reach the preview; cancel leaves the desk as is."""
        d = self.step_dir("preview-edits")
        if not self.dev.debuggable():
            self.note("preview-edits: places a temporary desktop item with root; skipped on a user build")
            return
        sub = subprocess.run(["adb", "-s", self.dev.serial, "root"], capture_output=True, text=True, timeout=60)
        time.sleep(3)
        subprocess.run(["adb", "connect", self.dev.serial], capture_output=True, timeout=60)
        db = self.dev.sh("ls /data/data/com.android.launcher3/databases/ | grep -E '^launcher.*\\.db$' | head -1")
        intent = ("#Intent;action=android.intent.action.MAIN;category=android.intent.category.LAUNCHER;"
                  "component=com.android.documentsui/.LauncherActivity;launchFlags=0x10200000;end")
        sql = (f"INSERT INTO favorites (_id,title,intent,container,screen,cellX,cellY,spanX,spanY,itemType,profileId) "
               f"VALUES (9001,'Files','{intent}',-100,0,0,0,1,1,0,0);")
        self.dev.sh(f"sqlite3 /data/data/com.android.launcher3/databases/{db} \"{sql}\"; am force-stop com.android.launcher3")
        time.sleep(6)
        self.dev.home()
        self.dev.screenshot(d / "desktop-with-item.png")
        before = self.dev.platform_look()
        own_before = self.dev.themes_look()
        self.dev.open_editor("bloom")
        time.sleep(2)
        self.dev.screenshot(d / "editor-with-item.png")
        n = len([x for x in self.dev.results() if x.startswith("preview told")])
        ok = self.dev.tap_text("Icons") and self.dev.tap_text("Show app names")
        time.sleep(1)
        names = [x for x in self.dev.results() if x.startswith("preview told")][n:]
        self.dev.screenshot(d / "editor-names-off.png")
        m = len(names) + n
        ok2 = self.dev.tap_text("Wallpaper") and self.dev.tap_text("Tide")
        time.sleep(3)
        wall = [x for x in self.dev.results() if x.startswith("preview told")][m:]
        self.dev.screenshot(d / "editor-tide-wallpaper.png")
        self.save(d, "told.txt", f"names: {names}\nwallpaper: {wall}\nroot: {sub.stdout.strip()} db={db}\n")
        self.check("preview-edits: a names change reaches the preview", ok and any("names" in x for x in names), str(names))
        self.check("preview-edits: a new wallpaper's seed reaches the preview", ok2 and any("colour" in x for x in wall),
                   str(wall))
        self.dev.sh("input keyevent KEYCODE_ESCAPE")
        time.sleep(1)
        self.dev.home()
        self.dev.screenshot(d / "desktop-after-cancel.png")
        after = self.dev.platform_look()
        own_after = self.dev.themes_look()
        lb = re.search(r"launcher=(\S+)", own_before or "")
        la = re.search(r"launcher=(\S+)", own_after or "")
        self.check("preview-edits: the real desktop unchanged after cancel", before == after and bool(lb and la) and
                   lb.group(1) == la.group(1), f"{lb and lb.group(1)} -> {la and la.group(1)}")
        self.dev.sh(f"sqlite3 /data/data/com.android.launcher3/databases/{db} \"DELETE FROM favorites WHERE _id=9001;\"; "
                    "am force-stop com.android.launcher3")
        subprocess.run(["adb", "-s", self.dev.serial, "unroot"], capture_output=True, timeout=60)
        time.sleep(5)
        subprocess.run(["adb", "connect", self.dev.serial], capture_output=True, timeout=60)

    def colour_log(self):
        """The colour trace since the last call (Themes's `colour` lines, its results, SystemUI's ThemeOverlayController
        lines); clears the main and system logs. The crash buffer is kept: a plain `logcat -c` empties it too, and a
        crash check after the step then finds nothing (ANAL-534)."""
        lc = subprocess.run(["adb", "-s", self.dev.serial, "logcat", "-d", "-v", "threadtime", "-s", "ThemesParts:I",
                             "Themes:I", "ThemeOverlayController:*"], capture_output=True, text=True,
                            timeout=60).stdout
        subprocess.run(["adb", "-s", self.dev.serial, "logcat", "-b", "main,system", "-c"], timeout=30)
        return [l for l in lc.splitlines() if "colour" in l or "RESULT apply" in l or "RESULT undo" in l or
                "ThemeOverlayController" in l]

    def deferred(self):
        """ANAL-533: Undo puts back a colour that follows the wallpaper without a seed while SystemUI defers the restored
        wallpaper's colours. SystemUI defers a wallpaper set by an app not in the foreground and, when its broadcast loses
        a race with the colours callback, sometimes one set in the foreground (r2-before #199). Here Themes goes to the
        background during a debug-only pause before the wallpaper part, so SystemUI defers every time. The colour must
        read back within 5 s, with the restored wallpaper's seed written out in the style put back. --rounds tries."""
        d = self.step_dir("deferred")
        if not self.dev.debuggable():
            self.note("deferred: skipped, it needs the debug-only pause (user build)")
            return
        u = f"--user {self.dev.user}"
        seedless = '{"android.theme.customization.color_source":"home_wallpaper",' \
                   '"android.theme.customization.theme_style":"VIBRANT"}'
        tries, trace = [], []
        for i in range(1, self.rounds + 1):
            self.dev.apply("bloom")  # so Tide's apply, and its Undo, change the wallpaper
            # The colour as SystemUI's rewrite after a wallpaper change leaves it: the wallpaper's, Vibrant, no seed.
            self.dev.sh(f"settings {u} put secure theme_customization_overlay_packages '{seedless}'")
            time.sleep(2)
            a = self.dev.apply("tide")
            self.colour_log()
            rec = {"try": i, "apply": (a or "")[:160]}
            if not a or not a.startswith("apply OK"):
                rec["skipped"] = "the apply before the Undo didn't complete"
                tries.append(rec)
                continue
            self.dev.sh("setprop debug.openbook.themes.pause_before wallpaper; setprop debug.openbook.themes.pause_ms 3000")
            time.sleep(1)  # the bar's Undo takes focus when it arrives
            self.dev.sh("input keyevent KEYCODE_ENTER")
            time.sleep(1)
            self.dev.sh("input keyevent KEYCODE_HOME")  # Themes is in the background when the pause ends
            r = self.dev.wait_result("undo ", 30)
            self.dev.sh("setprop debug.openbook.themes.pause_before ''; setprop debug.openbook.themes.pause_ms 0")
            lines = self.colour_log()
            setting = self.dev.sh(f"settings {u} get secure theme_customization_overlay_packages")
            pals = [l.split("the palette is now ", 1)[1] for l in lines if "the palette is now" in l]
            rec.update({
                "undo": (r or "")[:240],
                "ok": bool(r) and r.startswith("undo OK"),
                "background": any("Wallpaper changed from background app" in l for l in lines),
                "deferred": any("processing deferred until screen off" in l for l in lines),
                "written": [l.split("writing ", 1)[1].split(" over ")[0] for l in lines if "colour trace: writing " in l],
                "setting": setting,
                "palette": pals[-1] if pals else "",
                "seed_explicit": "system_palette" in setting and '"VIBRANT"' in setting,
                "colour_ms": int(m.group(1)) if r and (m := re.search(r"colour@(\d+)", r)) else None,
            })
            tries.append(rec)
            trace.append(f"== try {i}: {(r or 'no RESULT undo')[:160]}")
            trace.extend(lines)
            self.dev.home()
        self.save(d, "tries.jsonl", "".join(json.dumps(t) + "\n" for t in tries))
        self.save(d, "trace.txt", "\n".join(trace) + "\n")
        ran = [t for t in tries if "skipped" not in t]
        hit = [t for t in ran if t["deferred"]]
        self.note(f"deferred: {len(ran)} Undos of a seedless Vibrant colour from the background; SystemUI deferred the "
                  f"restored wallpaper's colours in {len(hit)}; colour read back at "
                  f"{[t['colour_ms'] for t in hit]} ms")
        self.check("deferred: SystemUI deferred the restored wallpaper's colours in at least one try", bool(hit),
                   f"{len(hit)} of {len(ran)}; a try it didn't defer in doesn't exercise the case")
        bad = [t for t in hit if not t["ok"]]
        self.check("deferred: each Undo SystemUI deferred for completed, its colour read back within 5 s",
                   bool(hit) and not bad, "; ".join(f"try {t['try']}: {t['undo'][:120]}" for t in bad))
        done = [t for t in hit if t["ok"]]
        self.check("deferred: each of those put the colour back with the restored wallpaper's seed written out, "
                   "in Vibrant", bool(done) and all(t["seed_explicit"] for t in done),
                   "; ".join(f"try {t['try']}: {t['setting'][:120]}" for t in done if not t["seed_explicit"]))

    def repeat(self):
        """ANAL-533: apply each built-in theme and Undo it, round after round, and count colour timeouts. Every apply and
        Undo changes the wallpaper, and SystemUI rewrites the theme setting after a wallpaper change on its own thread;
        when its rewrite lands after Themes's colour write it replaces it. Each operation's colour trace (Themes's
        `colour trace` lines and SystemUI's wallpaper lines) goes to OUT/repeat/trace.txt, one record per operation to
        ops.jsonl, and a colour timeout adds the setting's last writer from `dumpsys settings`.

        ANAL-534: every apply and Undo also changes the overlays on `android` several times within a fraction of a
        second, and each change swaps the resources of every process. A process that builds views on a second thread
        meanwhile could crash (the launcher, SystemUI); a launcher that dies fails the launcher part. Each operation's
        record lists the processes that crashed since the one before it, read from the crash buffer, which is also
        saved to OUT/repeat/crash.txt. A crash can follow the last operation's result, so the buffer is read once more
        at the end and that reading counts too. Crashes from before the step don't."""
        d = self.step_dir("repeat")
        ops, trace = [], []
        desk = None
        # A crash is known by its time, pid and thread, not by its place in the buffer, which loses its oldest lines.
        seen = {crash_key(c) for c in parse_crashes(self.dev.crash_buffer())}

        def new_crashes(buffer):
            new = [c for c in parse_crashes(buffer) if crash_key(c) not in seen]
            seen.update(crash_key(c) for c in new)
            return [f"{c['process']} ({c['thread']}): {c['cause'] or c['exception']}" for c in new]

        capture = self.colour_log

        def run(kind, theme):
            nonlocal desk
            r = self.dev.apply(theme) if kind == "apply" else self.dev.undo()
            lines = capture()
            ok = bool(r) and r.startswith(f"{kind} OK")
            writes = [l.split(" over ", 1)[-1] for l in lines if "colour trace: writing" in l]
            palettes = [l.split("the palette is now ", 1)[-1] for l in lines if "the palette is now" in l]
            rec = {"n": len(ops) + 1, "round": rnd, "op": kind, "theme": theme, "ok": ok, "result": (r or "")[:240],
                   "colour_timeout": bool(r) and "part=colour" in r and "not read back" in r,
                   # SystemUI's rewrite landed before Themes's write: the order that never failed.
                   "written_over_rewrite": bool(writes) and is_rewrite(writes[0]),
                   "written_again": [l.split("writing again (", 1)[1].split(",")[0] for l in lines
                                     if "colour: writing again (" in l],
                   "palettes": palettes,
                   # Since the operation before: a crash just after a result is listed with the next one.
                   "crashes": new_crashes(self.dev.crash_buffer())}
            if r is None or "NOT-STARTED" in r:
                # Nothing was applied. A lock screen in front of Themes is the usual reason; say so.
                rec["not_started"] = True
                rec["keyguard"] = "isKeyguardShowing=true" in self.dev.sh("dumpsys window | grep -m1 isKeyguardShowing")
            if rec["colour_timeout"] or rec["written_again"]:
                rec["cause"] = colour_cause(lines)
            if rec["colour_timeout"]:
                rec["last_writer"] = self.dev.sh("dumpsys settings | grep -E "
                                                 "'name:theme_customization_overlay_packages' || true")
            ops.append(rec)
            trace.append(f"== {rec['n']} round {rnd} {kind} {theme}: {(r or 'no RESULT')[:160]}")
            trace.extend(lines)
            if ok:
                back = r.split()[2] if kind == "undo" else theme
                desk = back if back in BUILTINS else None
            elif kind == "apply" and not r:
                self.dev.home()
            return ok

        for rnd in range(1, self.rounds + 1):
            for t in BUILTINS:
                if desk == t or desk is None:
                    # Applying the theme on the desk writes nothing and leaves no Undo: put another one there first.
                    run("apply", BUILTINS[(BUILTINS.index(t) + 1) % len(BUILTINS)])
                if run("apply", t):
                    run("undo", t)
                self.dev.home()
        self.save(d, "ops.jsonl", "".join(json.dumps(o) + "\n" for o in ops))
        self.save(d, "trace.txt", "\n".join(trace) + "\n")
        # The last operation's reading came before the last Home key. What crashed since is in this one only.
        final = self.dev.crash_buffer()
        late = new_crashes(final)
        self.save(d, "crash.txt", final)
        timeouts = [o for o in ops if o["colour_timeout"]]
        again = [w for o in ops for w in o["written_again"]]
        before = [o for o in ops if o["written_over_rewrite"]]
        unstarted = [o for o in ops if o.get("not_started")]
        failed = [o for o in ops if not o["ok"] and not o.get("not_started")]
        n = len(ops) - len(unstarted)
        def causes(rows):
            out = {}
            for o in rows:
                out[o["cause"]] = out.get(o["cause"], 0) + 1
            return out
        self.note(f"repeat: {self.rounds} rounds, {n} applies and Undos; colour timeouts {len(timeouts)} "
                  f"{causes(timeouts)}; SystemUI's rewrite landed before Themes's write in {len(before)}; colour "
                  f"written again {len(again)} times (REPLACED {again.count('REPLACED')}, PALETTE "
                  f"{again.count('PALETTE')}) {causes([o for o in ops if o['written_again']])}")
        self.check(f"repeat: no colour timeout in {n} applies and Undos", not timeouts,
                   "; ".join(f"#{o['n']} {o['op']} {o['theme']}" for o in timeouts))
        crashed = [(f"by #{o['n']}", c) for o in ops for c in o["crashes"]]
        crashed += [("after the last operation", c) for c in late]
        self.check(f"repeat: no process crashed during {n} applies and Undos", not crashed,
                   f"{len(crashed)}: " + "; ".join(f"{k} {c}" for k, c in crashed[:12]) if crashed else "")
        at_launcher = [o for o in failed if "part=launcher" in o["result"]]
        self.check("repeat: no apply or Undo failed at the launcher part", not at_launcher,
                   "; ".join(f"#{o['n']} {o['op']} {o['theme']}: " + o["result"].split("reason=", 1)[-1].split(
                       " rolled_back")[0] for o in at_launcher))
        self.check(f"repeat: every apply and Undo that started completed", not failed,
                   "; ".join(f"#{o['n']} {o['op']} {o['theme']}: {o['result'][:100]}" for o in failed))
        self.check(f"repeat: every apply and Undo started", not unstarted,
                   f"{len(unstarted)} didn't ({sum(o['keyguard'] for o in unstarted)} with the lock screen showing): "
                   + ", ".join(f"#{o['n']}" for o in unstarted[:20]))

    def denials(self):
        d = self.step_dir("denials")
        dm = self.dev.sh("dmesg 2>/dev/null | grep -i 'avc: *denied' || true")
        lc = subprocess.run(["adb", "-s", self.dev.serial, "logcat", "-d", "-b", "all"], capture_output=True,
                            text=True, timeout=120).stdout
        avc = [l for l in lc.splitlines() if "avc:" in l and "denied" in l]
        mine = [l for l in avc if PKG in l or "priv_app" in l]
        self.save(d, "avc-all.txt", "\n".join(avc) + "\n" + dm + "\n")
        self.save(d, "avc-themes.txt", "\n".join(mine) + "\n")
        self.check("denials: none for Themes (priv_app / dev.openbook.themes)", not mine, f"{len(mine)} lines")
        # The buffer as it is now, which is since the last reboot. The verdict on crashes is the run's, not this
        # step's: main() gives it after its last reading (crash_check), and OUT/crashes.txt lists the whole run's.
        self.save(d, "crash.txt", self.dev.crash_buffer())
        ident = [r for r in self.dev.results() if r.startswith("identity ")]
        self.save(d, "identity.txt", "\n".join(ident) + "\n")
        self.check("identity: priv_app, privileged, not platform-signed", bool(ident) and "u:r:priv_app:s0" in
                   ident[-1] and "privileged=true" in ident[-1] and "platformSigned=false" in ident[-1],
                   ident[-1] if ident else "no RESULT identity")
        perms = self.dev.sh(f"dumpsys package {PKG} | grep -E 'granted=true|granted=false' || true")
        self.save(d, "permissions.txt", perms + "\n")
        for p in ("CHANGE_OVERLAY_PACKAGES", "WRITE_SECURE_SETTINGS", "BIND_WALLPAPER", "MODIFY_DAY_NIGHT_MODE",
                  "READ_WALLPAPER_INTERNAL"):
            self.check(f"permission {p} granted", f"android.permission.{p}: granted=true" in perms)
        for p in ("QUERY_ALL_PACKAGES", "UPDATE_FONTS", "INTERACT_ACROSS_USERS"):
            self.check(f"permission {p} not held", f"android.permission.{p}" not in perms)


def parse_crashes(text):
    """The crashes in a crash-buffer dump (`logcat -b crash -v threadtime`), in order: a Java FATAL EXCEPTION with its
    process, thread, exception and innermost cause, or a native fatal signal with its process. Two processes that
    crash together write interleaved lines, so a line belongs to the open crash of its pid."""
    out, by_pid = [], {}
    for line in text.splitlines():
        m = re.match(r"(\d\d-\d\d [\d:.]+)\s+(\d+)\s+\d+ \w (\S+)\s*: (.*)", line)
        if not m:
            continue
        when, pid, tag, msg = m.groups()
        cur = by_pid.get(pid)
        if tag == "AndroidRuntime" and "FATAL EXCEPTION" in msg:
            system = "IN SYSTEM PROCESS" in msg
            by_pid[pid] = {"time": when, "pid": pid, "process": "system_server" if system else "?",
                           "thread": msg.split(": ", 1)[-1], "exception": "", "cause": ""}
            out.append(by_pid[pid])
        elif "Fatal signal" in msg:
            sig = re.search(r"Fatal signal \d+ \((\w+)\)", msg)
            proc = re.search(r"pid \d+ \((.*?)\)", msg)
            out.append({"time": when, "pid": pid, "process": proc.group(1) if proc else "?", "thread": "native",
                        "exception": sig.group(1) if sig else "fatal signal", "cause": ""})
        elif cur is not None and tag == "AndroidRuntime":
            if msg.startswith("Process: "):
                cur["process"] = msg[len("Process: "):].split(",")[0]
            elif msg.startswith("Caused by: "):
                cur["cause"] = msg[len("Caused by: "):].split(":")[0]
            elif not cur["exception"] and not msg.lstrip().startswith(("at ", "...", "PID: ")):
                cur["exception"] = msg.split(":")[0]
    return out


def crash_key(crash):
    return crash["time"], crash["pid"], crash["thread"]


def same_colour(a, b):
    """Plan.sameColour: equal, or both following the home wallpaper in one style and one without a seed (SystemUI drops
    the seed when the wallpaper changes, and the wallpaper part shows that change)."""
    if canon(a) == canon(b):
        return True
    try:
        ma, mb = json.loads(a or "{}"), json.loads(b or "{}")
    except Exception:
        return False
    src = "android.theme.customization.color_source"
    sty = "android.theme.customization.theme_style"
    pal = "android.theme.customization.system_palette"
    if ma.get(src, "home_wallpaper") != "home_wallpaper" or mb.get(src, "home_wallpaper") != "home_wallpaper":
        return False
    if ma.get(sty, "TONAL_SPOT") != mb.get(sty, "TONAL_SPOT"):
        return False
    return pal not in ma or pal not in mb


def default_colour(setting):
    """Plan.isDefaultColour without a seed: unset, or only the home wallpaper and Tonal spot written out, which SystemUI
    writes while a user's setup is unfinished (ANAL-532). A fresh desk has no seed of its own."""
    if setting in ("null", "", None):
        return True
    try:
        m = json.loads(canon(setting))
    except Exception:
        return False
    return (isinstance(m, dict)
            and set(m) <= {"android.theme.customization.color_source", "android.theme.customization.theme_style"}
            and m.get("android.theme.customization.color_source", "home_wallpaper") == "home_wallpaper"
            and m.get("android.theme.customization.theme_style", "TONAL_SPOT") == "TONAL_SPOT")


def colour_cause(lines):
    """What happened to Themes's first colour write in one operation's trace (ANAL-533). Only the first attempt counts:
    from that write to the next write (Themes writing again, or the rollback's) or the result.
    lost-update       the setting turned into a SystemUI rewrite that wasn't there before the write: SystemUI read
                      before Themes's write and wrote after it;
    stale-read        after its write Themes read back exactly the value the write replaced (a stale settings cache);
    deferred-colours  a seedless colour written while SystemUI deferred the new wallpaper's colours: the palette keeps
                      the old wallpaper's seed;
    mixed-palette     Themes's value in place, and the palette the attempt ended with is its seed in another style."""
    writes = [i for i, l in enumerate(lines) if "colour trace: writing " in l]
    if not writes:
        return "no colour write"
    first = writes[0]
    ours, over = lines[first].split("colour trace: writing ", 1)[1].split(" over ", 1)
    end = next((i for i in range(first + 1, len(lines)) if "colour: writing again" in lines[i] or
                "colour trace: writing " in lines[i] or "RESULT " in lines[i]), len(lines))
    window = lines[first + 1:end]
    for l in window:
        if "the setting is now" in l:
            seen = l.split("the setting is now ", 1)[1].strip()
            if is_rewrite(seen):
                return "stale-read" if seen == over.strip() else "lost-update"
    seed = re.search(r'system_palette":"(\w+)"', ours)
    style = re.search(r'theme_style":"(\w+)"', ours)
    deferred = any("processing deferred until screen off" in l for l in lines[:end])
    if deferred and not seed:
        return "deferred-colours"
    pals = [l.split("the palette is now ", 1)[1] for l in window if "the palette is now" in l]
    last = pals[-1] if pals else ""
    if seed and style and f"seed={seed[1]}" in last and f"style={style[1]}" not in last:
        return "mixed-palette"
    return "other"


def is_rewrite(setting):
    """The shape of SystemUI's rewrite of the theme setting after a wallpaper change (Plan.isWallpaperRewrite without
    the comparison): the home wallpaper as source, no seed, `color_both` set."""
    try:
        m = json.loads(setting.strip())
    except Exception:
        return False
    return (isinstance(m, dict) and "android.theme.customization.color_both" in m
            and m.get("android.theme.customization.color_source") == "home_wallpaper"
            and "android.theme.customization.system_palette" not in m
            and "android.theme.customization.accent_color" not in m)


def canon(s):
    try:
        m = json.loads(s)
    except Exception:
        return s
    for k in ("_applied_timestamp", "android.theme.customization.color_both", "android.theme.customization.color_index"):
        m.pop(k, None)
    return json.dumps(m, sort_keys=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("serial")
    ap.add_argument("out")
    ap.add_argument("--only", default=",".join(STEPS))
    ap.add_argument("--user", type=int, default=0)
    ap.add_argument("--rounds", type=int, default=5, help="rounds of the repeat step")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dev = Device(a.serial, a.user)
    run = Run(dev, out, a.rounds)
    build = dev.sh("getprop ro.build.fingerprint")
    run.note(f"build {build}; debuggable={dev.debuggable()}; selinux={dev.sh('getenforce')}; user={a.user}")
    dev.logcat_clear()
    for step in a.only.split(","):
        run.step = step
        getattr(run, step.replace("-", "_"))()
        run.collect_crashes()
    # Last, after every step and with its own final reading, so the summary and the exit status include it.
    run.step = ""
    run.crash_check()
    (out / "summary.txt").write_text("\n".join(run.lines) + "\n")
    print(f"{len([l for l in run.lines if l.startswith('PASS')])} passed, {run.failed} failed")
    sys.exit(1 if run.failed else 0)


if __name__ == "__main__":
    main()
