#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Keep Chromium for Android desktops on Google's x86_64 snapshots (docs/native-apps.md).

Chromium's snapshot builds never update themselves, and the only desktop build for x86_64 is in Google's snapshot
bucket (chromium-browser-snapshots/AndroidDesktop_x64). This fetches the newest snapshot's ChromePublic.apk, checks
it, and installs it over an existing Chromium with adb, keeping its data.

  chromium-desktop.py latest                    the newest snapshot revision
  chromium-desktop.py fetch DIR [--rev N]       download that snapshot's ChromePublic.apk into DIR and check it
  chromium-desktop.py check APK                 check a downloaded APK
  chromium-desktop.py update -s SERIAL DIR      fetch the newest, then install it over the Chromium on that device
                      [--keep] [--while-running] [--adb ADB]

Checks on the APK, all made on the host before anything is installed: the zip member's CRC, the package name, that
its only native code is x86_64, and that its signing certificate is the one Chromium's snapshot builds use. The
certificate is read from the APK's signature block, not verified; Android verifies the signature when it installs,
and refuses an APK signed by another key or older than the installed one (the tool never passes -d).

update refuses to run while Chromium is running, because the install would close it (--while-running overrides).
--keep pulls every installed APK into DIR first and compares each copy's SHA-256 with the device's file. A device
answer that fails or can't be read stops the update before the install: it is never taken for "not running" or
"nothing to keep". The tool doesn't back up Chromium's profile and doesn't watch for someone using the laptop: on
the G14, run it under scripts/g14-lock.sh with the usual idle gate and profile backup. Snapshots are development
builds of Chromium's main branch: unbranded, with no stable channel.
"""
import argparse
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

BUCKET = "https://storage.googleapis.com/chromium-browser-snapshots"
PLATFORM = "AndroidDesktop_x64"
ARCHIVE = "chrome-android-desktop.zip"
MEMBER = "chrome-android-desktop/apks/ChromePublic.apk"
PACKAGE = "org.chromium.chrome"
ABI = "x86_64"
# SHA-256 of the certificate that signs Chromium's public snapshot builds (the key is in Chromium's source tree, so
# it identifies a snapshot build, not its publisher; the download's origin is Google's bucket over HTTPS).
SIGNER = "32a2fc74d731105859e5a85df16d95f102d85b22099b8064c5d8915c61dad1e0"


class Fail(Exception):
    pass


# ------------------------------------------------------------------------------------------------- the bucket
def http(url, headers=None, tries=4):
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=120) as r:
                return r.read(), r.headers
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if n == tries - 1:
                raise Fail(f"{url}: {e}")
            time.sleep(2 * (n + 1))


def latest():
    body, _ = http(f"{BUCKET}/{PLATFORM}/LAST_CHANGE")
    rev = body.decode().strip()
    if not rev.isdigit():
        raise Fail(f"LAST_CHANGE is not a revision: {rev[:40]!r}")
    return rev


class RemoteFile(io.RawIOBase):
    """A read-only file over HTTP range requests, so one member of a large zip can be read without the rest."""

    def __init__(self, url):
        self.url, self.pos = url, 0
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=120) as r:
            self.size = int(r.headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size or not len(b):
            return 0
        end = min(self.pos + len(b), self.size) - 1
        data, _ = http(self.url, {"Range": f"bytes={self.pos}-{end}"})
        if len(data) > len(b):
            raise Fail(f"{self.url}: the server ignored a range request")
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


def fetch(rev, out_dir, progress=sys.stderr):
    """ChromePublic.apk of snapshot `rev` -> out_dir/ChromePublic-x64-REV.apk. zipfile checks the member's CRC."""
    os.makedirs(out_dir, exist_ok=True)
    dest = os.path.join(out_dir, f"ChromePublic-x64-{rev}.apk")
    if os.path.exists(dest):
        return dest
    url = f"{BUCKET}/{PLATFORM}/{rev}/{ARCHIVE}"
    part = dest + ".part"
    try:
        with zipfile.ZipFile(io.BufferedReader(RemoteFile(url), buffer_size=16 << 20)) as z:
            info = z.getinfo(MEMBER)
            print(f"snapshot {rev}: {MEMBER}, {info.compress_size >> 20} MiB to download", file=progress)
            with z.open(info) as src, open(part, "wb") as dst:
                while chunk := src.read(4 << 20):
                    dst.write(chunk)
    except BaseException as e:
        if os.path.exists(part):
            os.remove(part)
        if isinstance(e, (KeyError, zipfile.BadZipFile, OSError)):     # a missing member, a bad CRC, the network
            raise Fail(f"{url}: {e}")
        raise
    os.replace(part, dest)
    return dest


# ---------------------------------------------------------------------------------------------- reading an APK
def apk_abis(z):
    return sorted({m.group(1) for n in z.namelist() if (m := re.match(r"lib/([^/]+)/[^/]+\.so$", n))})


def _pool_string(data, base, strings_start, offsets, utf8, i):
    p = base + strings_start + offsets[i]
    if utf8:
        for _ in range(2):                      # the length in characters, then the length in bytes
            n = data[p]
            p += 1
            if n & 0x80:
                n = ((n & 0x7F) << 8) | data[p]
                p += 1
        return data[p:p + n].decode("utf-8", "replace")
    n, = struct.unpack_from("<H", data, p)
    p += 2
    if n & 0x8000:
        n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
        p += 2
    return data[p:p + 2 * n].decode("utf-16-le", "replace")


def manifest_facts(data):
    """package, versionCode and versionName from a binary AndroidManifest.xml (the <manifest> element only)."""
    VERSION_CODE, VERSION_NAME = 0x0101021B, 0x0101021C
    kind, _, size = struct.unpack_from("<HHI", data, 0)
    if kind != 0x0003:
        raise Fail("AndroidManifest.xml is not binary XML")
    strings, resmap, p = None, [], 8
    while p + 8 <= min(size, len(data)):
        kind, head, length = struct.unpack_from("<HHI", data, p)
        if length < 8:
            break
        if kind == 0x0001:                      # the string pool
            count, _, flags, start, _ = struct.unpack_from("<IIIII", data, p + 8)
            offsets = struct.unpack_from(f"<{count}I", data, p + head)
            strings = lambda i, b=p, s=start, o=offsets, u=bool(flags & 0x100): (
                _pool_string(data, b, s, o, u, i) if 0 <= i < len(o) else None)
        elif kind == 0x0180:                    # attribute name index -> resource id
            resmap = struct.unpack_from(f"<{(length - head) // 4}I", data, p + head)
        elif kind == 0x0102 and strings:        # a start tag
            name, = struct.unpack_from("<I", data, p + 20)
            if strings(name) == "manifest":
                start, asize, count = struct.unpack_from("<HHH", data, p + 24)
                r = {}
                for k in range(count):
                    a = p + 16 + start + k * asize
                    _, aname, raw, _, _, dtype, value = struct.unpack_from("<IIIHBBI", data, a)
                    rid = resmap[aname] if aname < len(resmap) else None
                    text = strings(raw) if raw != 0xFFFFFFFF else strings(value) if dtype == 0x03 else None
                    if rid == VERSION_CODE or (rid is None and strings(aname) == "versionCode"):
                        r["versionCode"] = value
                    elif rid == VERSION_NAME or (rid is None and strings(aname) == "versionName"):
                        r["versionName"] = text
                    elif strings(aname) == "package":
                        r["package"] = text
                return r
        p += length
    raise Fail("no <manifest> element in AndroidManifest.xml")


def _lp(buf, p):
    """One u32-length-prefixed item of an APK signature block -> (bytes, next offset)."""
    n, = struct.unpack_from("<I", buf, p)
    if p + 4 + n > len(buf):
        raise Fail("malformed APK signature block")
    return buf[p + 4:p + 4 + n], p + 4 + n


def signer_sha256(path):
    """SHA-256 of the first signer's certificate in the APK Signing Block (scheme v3, else v2). Read, not verified."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        tail = min(size, 65557)
        f.seek(size - tail)
        end = f.read(tail)
        e = end.rfind(b"PK\x05\x06")
        if e < 0:
            raise Fail("not a zip: no end-of-central-directory record")
        cd_offset, = struct.unpack_from("<I", end, e + 16)
        if cd_offset < 32:
            raise Fail("no APK signature block")
        f.seek(cd_offset - 24)
        foot = f.read(24)
        if foot[8:] != b"APK Sig Block 42":
            raise Fail("no APK signature block (a v1-only signature isn't supported)")
        block_size, = struct.unpack_from("<Q", foot, 0)
        if not 24 <= block_size <= cd_offset:
            raise Fail("malformed APK signature block")
        f.seek(cd_offset - block_size)
        block = f.read(block_size - 24)
    found, p = {}, 0
    while p + 12 <= len(block):
        n, key = struct.unpack_from("<QI", block, p)
        if n < 4 or p + 8 + n > len(block):
            break
        found[key] = block[p + 12:p + 8 + n]
        p += 8 + n
    for key in (0xF05368C0, 0x7109871A):        # v3, then v2
        if key in found:
            signers, _ = _lp(found[key], 0)
            signer, _ = _lp(signers, 0)
            signed, _ = _lp(signer, 0)
            _, q = _lp(signed, 0)               # digests
            certs, _ = _lp(signed, q)
            cert, _ = _lp(certs, 0)
            return hashlib.sha256(cert).hexdigest()
    raise Fail("no v2 or v3 signer in the APK signature block")


def check_apk(path):
    """The facts of a downloaded APK; raises Fail unless it is an x86_64-only Chromium snapshot build."""
    with zipfile.ZipFile(path) as z:
        abis = apk_abis(z)
        facts = manifest_facts(z.read("AndroidManifest.xml"))
    facts.update(abis=abis, signer=signer_sha256(path), file=os.path.basename(path))
    if facts.get("package") != PACKAGE:
        raise Fail(f"{path}: package {facts.get('package')!r}, expected {PACKAGE}")
    if abis != [ABI]:
        raise Fail(f"{path}: native code for {abis or 'no ABI'}, expected only {ABI}")
    if facts["signer"] != SIGNER:
        raise Fail(f"{path}: signed by {facts['signer']}, not by Chromium's snapshot key")
    if not isinstance(facts.get("versionCode"), int):
        raise Fail(f"{path}: no version code")
    return facts


# ------------------------------------------------------------------------------------------------- the device
def parse_package(text):
    """versionCode, versionName and primaryCpuAbi of the first package block of `dumpsys package PKG`."""
    r = {}
    for key, pat in (("versionCode", r"versionCode=(\d+)"), ("versionName", r"versionName=(\S+)"),
                     ("primaryCpuAbi", r"primaryCpuAbi=(\S+)")):
        m = re.search(pat, text)
        if m:
            r[key] = int(m.group(1)) if key == "versionCode" else m.group(1)
    return r


def decide(installed, apk):
    """What update does with this APK: 'install', or 'current' when the device already has it or something newer."""
    if not installed.get("versionCode"):
        raise Fail(f"{PACKAGE} isn't installed on the device; install it by hand first")
    return "install" if apk["versionCode"] > installed["versionCode"] else "current"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(4 << 20):
            h.update(chunk)
    return h.hexdigest()


class Device:
    """The device, through adb. A query that didn't clearly succeed raises Fail: an answer that can't be read is
    never taken for "no", because the update's safeguards rest on these answers."""

    def __init__(self, adb, serial):
        self.cmd = [adb, "-s", serial]

    def run(self, *args, timeout=900):
        r = subprocess.run(self.cmd + list(args), capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()

    def query(self, what, command):
        rc, text = self.run("shell", command)
        if rc:
            raise Fail(f"could not read {what} (adb exit {rc}): {text[-200:] or 'no output'}")
        return text

    def package(self):
        return parse_package(self.query("the installed package", f"dumpsys package {PACKAGE}"))

    def running(self):
        """True or False only when the device's own pidof said so; its exit status comes back in the output, so a
        dropped connection or a missing tool can't pass for "not running"."""
        text = self.query("whether Chromium is running", f"pidof {PACKAGE}; echo pidof=$?")
        lines = text.split()
        status, pids = (lines[-1] if lines else ""), lines[:-1]
        if status == "pidof=0" and pids and all(p.isdigit() for p in pids):
            return True
        if status == "pidof=1" and not pids:
            return False
        raise Fail(f"could not tell whether Chromium is running: {text[-200:] or 'no output'}")

    def paths(self):
        """Every installed APK of the package: at least one, or Fail."""
        lines = self.query("the installed APK paths", f"pm path {PACKAGE}").split()
        paths = [l.split(":", 1)[1] for l in lines if l.startswith("package:/")]
        if not paths or len(paths) != len(lines):
            raise Fail(f"could not read the installed APK paths: {' '.join(lines)[-200:] or 'no output'}")
        return paths

    def sha256(self, path):
        text = self.query(f"the SHA-256 of {path}", f"sha256sum '{path}'")
        digest = text.split()[0] if text.split() else ""
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise Fail(f"could not read the SHA-256 of {path}: {text[-200:] or 'no output'}")
        return digest

    def keep(self, out_dir, version_code, log=print):
        """Pull every installed APK into out_dir and prove each copy: the pull succeeded and the copy's SHA-256 is
        the device file's. Returns what was kept; raises Fail if any part of that is missing."""
        kept = []
        for n, path in enumerate(self.paths()):
            name = os.path.join(out_dir, f"installed-{version_code}-{n}.apk")
            want = self.sha256(path)
            if os.path.exists(name):
                os.remove(name)
            rc, text = self.run("pull", path, name)
            if rc or not os.path.isfile(name):
                raise Fail(f"could not keep {path}: {text[-200:] or 'no file arrived'}")
            got = sha256_file(name)
            if got != want:
                raise Fail(f"the kept copy of {path} differs from the device's file ({got} != {want})")
            log(f"kept {name} sha256 {got}")
            kept.append({"device_path": path, "file": name, "sha256": got})
        return kept


def update(dev, out_dir, keep=False, while_running=False, rev=None, log=print):
    state = dev.run("get-state")[1]
    if state != "device":
        raise Fail(f"no device: {state or 'adb said nothing'}")
    before = dev.package()
    if not before.get("versionCode"):
        raise Fail(f"{PACKAGE} isn't installed on the device; install it by hand first")
    log(f"installed: {before.get('versionName')} ({before['versionCode']}), {before.get('primaryCpuAbi')}")
    rev = rev or latest()
    facts = check_apk(fetch(rev, out_dir))
    log(f"snapshot {rev}: {facts['versionName']} ({facts['versionCode']}), {', '.join(facts['abis'])}, checks passed")
    if decide(before, facts) == "current":
        log("nothing to do: the device has this build or a newer one"
            + ("" if before.get("primaryCpuAbi") == ABI else f"; but it runs as {before.get('primaryCpuAbi')}: "
               "Android won't replace it with an older or equal x86_64 build without removing the app"))
        return {"result": "current", "before": before, "snapshot": rev, "apk": facts}
    # Everything from here to the install must succeed, or nothing is installed.
    busy = "Chromium is running; close it first (the install would close it), or pass --while-running"
    if not while_running and dev.running():
        raise Fail(busy)
    kept = dev.keep(out_dir, before["versionCode"], log) if keep else []
    if not while_running and dev.running():     # asked again: keeping the APKs takes a while
        raise Fail(busy)
    rc, text = dev.run("install", "-r", os.path.join(out_dir, facts["file"]))
    if rc or "Success" not in text:
        raise Fail(f"install refused, nothing changed: {text[-300:]}")
    after = dev.package()
    log(f"now: {after.get('versionName')} ({after.get('versionCode')}), {after.get('primaryCpuAbi')}")
    if after.get("versionCode") != facts["versionCode"] or after.get("primaryCpuAbi") != ABI:
        raise Fail(f"installed, but the device reports {after}")
    return {"result": "updated", "before": before, "after": after, "snapshot": rev, "apk": facts, "kept": kept}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("latest")
    f = sub.add_parser("fetch")
    f.add_argument("dir")
    f.add_argument("--rev")
    c = sub.add_parser("check")
    c.add_argument("apk")
    u = sub.add_parser("update")
    u.add_argument("-s", "--serial", required=True)
    u.add_argument("dir")
    u.add_argument("--rev")
    u.add_argument("--keep", action="store_true", help="pull the installed APKs into DIR first, checked by SHA-256")
    u.add_argument("--while-running", action="store_true", help="install even if Chromium is running")
    u.add_argument("--adb", default=os.environ.get("ADB", "adb"))
    a = ap.parse_args()
    try:
        if a.command == "latest":
            print(latest())
        elif a.command == "fetch":
            print(json.dumps(check_apk(fetch(a.rev or latest(), a.dir)), indent=1))
        elif a.command == "check":
            print(json.dumps(check_apk(a.apk), indent=1))
        else:
            r = update(Device(a.adb, a.serial), a.dir, a.keep, a.while_running, a.rev)
            print(json.dumps(r, indent=1))
    except Fail as e:
        print(f"chromium-desktop: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
