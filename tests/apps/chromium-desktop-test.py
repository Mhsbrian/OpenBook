#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for scripts/apps/chromium-desktop.py: reading an APK (manifest, ABIs, signing certificate), the
checks, and the update's decisions against a fake device. Synthetic APKs; no device, no network.
python3 tests/apps/chromium-desktop-test.py (tests/run.sh runs it)"""
import hashlib
import importlib.util
import io
import os
import struct
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("chromium_desktop", os.path.join(HERE, "..", "..", "scripts", "apps",
                                                                                "chromium-desktop.py"))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)

CERT = b"not a real certificate, only bytes to hash"
CERT_SHA = hashlib.sha256(CERT).hexdigest()


def axml(package="org.chromium.chrome", code=819200079, name="160.0.8192.0", utf8=True, named_only=False):
    """A minimal binary AndroidManifest.xml: <manifest android:versionCode android:versionName package>."""
    strings = ["versionCode", "versionName", "package", "manifest", name, package]
    blobs = []
    for s in strings:
        if utf8:
            raw = s.encode()
            blobs.append(bytes([len(s), len(raw)]) + raw + b"\0")
        else:
            blobs.append(struct.pack("<H", len(s)) + s.encode("utf-16-le") + b"\0\0")
    offsets, pos = [], 0
    for b in blobs:
        offsets.append(pos)
        pos += len(b)
    body = b"".join(blobs)
    body += b"\0" * (-len(body) % 4)
    head = 28
    start = head + 4 * len(strings)
    pool = struct.pack("<HHIIIIII", 0x0001, head, start + len(body), len(strings), 0, 0x100 if utf8 else 0, start,
                       0) + struct.pack(f"<{len(strings)}I", *offsets) + body
    ids = [] if named_only else [0x0101021B, 0x0101021C]
    resmap = struct.pack("<HHI", 0x0180, 8, 8 + 4 * len(ids)) + struct.pack(f"<{len(ids)}I", *ids)
    attrs = (struct.pack("<IIIHBBI", 0, 0, 0xFFFFFFFF, 8, 0, 0x10, code)
             + struct.pack("<IIIHBBI", 0, 1, 4, 8, 0, 0x03, 4)
             + struct.pack("<IIIHBBI", 0xFFFFFFFF, 2, 5, 8, 0, 0x03, 5))
    tag = struct.pack("<HHIIIIIHHHHHH", 0x0102, 16, 36 + len(attrs), 1, 0xFFFFFFFF, 0xFFFFFFFF, 3, 20, 20, 3, 0, 0,
                      0) + attrs
    chunks = pool + resmap + tag
    return struct.pack("<HHI", 0x0003, 8, 8 + len(chunks)) + chunks


def read(path):
    with open(path, "rb") as f:
        return f.read()


def lp(b):
    return struct.pack("<I", len(b)) + b


def signing_block(cert=CERT, scheme=0x7109871A):
    signed = lp(b"") + lp(lp(cert)) + lp(b"")            # digests, certificates, attributes
    value = lp(lp(lp(signed) + lp(b"") + lp(b"")))        # signers -> signer -> signed data, signatures, key
    pairs = struct.pack("<QI", 4 + len(value), scheme) + value
    size = len(pairs) + 24
    return struct.pack("<Q", size) + pairs + struct.pack("<Q", size) + b"APK Sig Block 42"


def make_apk(path, abis=("x86_64",), manifest=None, block=True, **sig):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("AndroidManifest.xml", manifest or axml())
        z.writestr("classes.dex", b"dex")
        for abi in abis:
            z.writestr(f"lib/{abi}/libchrome.so", b"\x7fELF")
    data = buf.getvalue()
    if block:
        eocd = data.rfind(b"PK\x05\x06")
        cd, = struct.unpack_from("<I", data, eocd + 16)
        blk = signing_block(**sig)
        data = data[:cd] + blk + data[cd:eocd + 16] + struct.pack("<I", cd + len(blk)) + data[eocd + 20:]
    with open(path, "wb") as f:
        f.write(data)
    return path


class Manifest(unittest.TestCase):
    def test_utf8_and_utf16_pools(self):
        want = {"versionCode": 819200079, "versionName": "160.0.8192.0", "package": "org.chromium.chrome"}
        self.assertEqual(C.manifest_facts(axml()), want)
        self.assertEqual(C.manifest_facts(axml(utf8=False)), want)

    def test_attribute_names_without_resource_ids(self):
        self.assertEqual(C.manifest_facts(axml(code=7, named_only=True))["versionCode"], 7)

    def test_not_binary_xml(self):
        with self.assertRaises(C.Fail):
            C.manifest_facts(b"<?xml version='1.0'?><manifest/>")


class Apk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.apk = os.path.join(self.tmp.name, "ChromePublic-x64-1.apk")
        patch = mock.patch.object(C, "SIGNER", CERT_SHA)
        patch.start()
        self.addCleanup(patch.stop)

    def test_good_apk(self):
        facts = C.check_apk(make_apk(self.apk))
        self.assertEqual((facts["package"], facts["versionCode"], facts["abis"], facts["signer"]),
                         ("org.chromium.chrome", 819200079, ["x86_64"], CERT_SHA))

    def test_v3_signer_is_read_too(self):
        self.assertEqual(C.signer_sha256(make_apk(self.apk, scheme=0xF05368C0)), CERT_SHA)

    def test_arm_or_fat_apk_is_refused(self):
        for abis in (("arm64-v8a",), ("arm64-v8a", "x86_64"), ()):
            with self.assertRaisesRegex(C.Fail, "expected only x86_64"):
                C.check_apk(make_apk(self.apk, abis=abis))

    def test_other_package_is_refused(self):
        with self.assertRaisesRegex(C.Fail, "package 'org.example'"):
            C.check_apk(make_apk(self.apk, manifest=axml(package="org.example")))

    def test_other_signer_is_refused(self):
        with self.assertRaisesRegex(C.Fail, "not by Chromium's snapshot key"):
            C.check_apk(make_apk(self.apk, cert=b"someone else"))

    def test_unsigned_or_v1_only_is_refused(self):
        with self.assertRaisesRegex(C.Fail, "no APK signature block"):
            C.check_apk(make_apk(self.apk, block=False))

    def test_a_block_with_an_impossible_size_is_refused(self):
        make_apk(self.apk)
        data = read(self.apk)
        at = data.index(b"APK Sig Block 42") - 8
        with open(self.apk, "wb") as f:
            f.write(data[:at] + struct.pack("<Q", 1 << 40) + data[at + 8:])
        with self.assertRaisesRegex(C.Fail, "malformed APK signature block"):
            C.signer_sha256(self.apk)


DUMPSYS = """Packages:
  Package [org.chromium.chrome] (1a2b3c):
    appId=10123
    primaryCpuAbi={abi}
    versionCode={code} minSdk=29 targetSdk=37
    versionName={name}
"""
APKS = {"/data/app/a/base.apk": b"the installed base apk", "/data/app/a/split_config.x86_64.apk": b"its split"}


class FakeAdb(C.Device):
    """A device below C.Device's own methods: only run() is replaced, so package(), running(), paths(), sha256()
    and keep() are the real ones. `fail` names the query that goes wrong, and how."""

    def __init__(self, code=814200079, abi="x86_64", running=False, accept=True, online=True, fail=None):
        self.code, self.abi, self.is_running, self.accept, self.online = code, abi, running, accept, online
        self.fail, self.calls, self.pidof_queries = fail, [], 0

    def did(self, what):
        return [c for c in self.calls if c[0] == what]

    def run(self, *args, timeout=900):
        if args[0] == "get-state":
            return (0, "device") if self.online else (1, "error: device offline")
        if args[0] == "shell":
            return self.shell(args[1])
        self.calls.append(args)
        if args[0] == "pull":
            if self.fail == "pull" and args[1].endswith("split_config.x86_64.apk"):
                return 1, "adb: error: failed to copy: remote No such file or directory"
            if self.fail != "pull leaves no file":
                with open(args[2], "wb") as f:
                    f.write(b"" if self.fail == "pull leaves an empty file" else
                            b"something else" if self.fail == "pull copies other bytes" else APKS[args[1]])
            return 0, "1 file pulled"
        if args[0] == "install":
            if not self.accept:
                return 1, "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]"
            self.code, self.abi = 819200079, "x86_64"
            return 0, "Success"
        raise AssertionError(args)

    def shell(self, cmd):
        if cmd.startswith("dumpsys package"):
            if self.fail == "dumpsys":
                return 1, "error: closed"
            if self.code is None:
                return 0, "Unable to find package: org.chromium.chrome"
            return 0, DUMPSYS.format(abi=self.abi, code=self.code, name="x")
        if cmd.startswith("pidof"):
            self.pidof_queries += 1
            answers = {"pidof exits 2": (0, "pidof=2"), "pidof not found": (0, "/system/bin/sh: pidof: not found\npidof=127"),
                       "pidof offline": (1, "adb: device offline"), "pidof says nothing": (0, ""),
                       "pidof exit 2 no output": (2, ""), "pidof exit 1 no output": (1, ""),
                       "pidof ok without pids": (0, "pidof=0"), "pidof pids but status 1": (0, "4242\npidof=1")}
            if self.fail in answers:
                return answers[self.fail]
            if self.fail == "starts during keep" and self.pidof_queries > 1:
                return 0, "4242\npidof=0"
            return (0, "4242 4250\npidof=0") if self.is_running else (0, "pidof=1")
        if cmd.startswith("pm path"):
            if self.fail == "pm path":
                return 1, "Error: package service unavailable"
            if self.fail == "pm path empty":
                return 0, ""
            if self.fail == "pm path garbled":
                return 0, "package:/data/app/a/base.apk\nWARNING: linker: something"
            return 0, "\n".join(f"package:{p}" for p in APKS)
        if cmd.startswith("sha256sum"):
            path = cmd.split("'")[1]
            if self.fail == "sha256sum":
                return 1, "sha256sum: " + path + ": Permission denied"
            if self.fail == "sha256sum garbled":
                return 0, "not-a-digest  " + path
            return 0, f"{hashlib.sha256(APKS[path]).hexdigest()}  {path}"
        raise AssertionError(cmd)


class Update(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        for p in (mock.patch.object(C, "SIGNER", CERT_SHA), mock.patch.object(C, "latest", lambda: "200"),
                  mock.patch.object(C, "fetch", lambda rev, out, **kw: make_apk(
                      os.path.join(out, f"ChromePublic-x64-{rev}.apk")))):
            p.start()
            self.addCleanup(p.stop)

    def update(self, dev, **kw):
        return C.update(dev, self.dir, log=lambda *_: None, **kw)

    def refused(self, dev, pattern, **kw):
        """The update fails with `pattern`, and nothing was installed."""
        with self.assertRaisesRegex(C.Fail, pattern):
            self.update(dev, **kw)
        self.assertEqual(dev.did("install"), [], "install was called")

    def test_updates_and_checks_the_result(self):
        dev = FakeAdb()
        r = self.update(dev)
        self.assertEqual((r["result"], r["after"]["versionCode"], r["after"]["primaryCpuAbi"], r["kept"]),
                         ("updated", 819200079, "x86_64", []))
        self.assertEqual(dev.calls, [("install", "-r", os.path.join(self.dir, "ChromePublic-x64-200.apk"))])

    def test_never_asks_for_a_downgrade(self):
        dev = FakeAdb()
        self.update(dev)
        self.assertNotIn("-d", dev.calls[0])

    def test_an_arm_install_moves_to_x86_64(self):
        r = self.update(FakeAdb(code=814100074, abi="arm64-v8a"))
        self.assertEqual((r["before"]["primaryCpuAbi"], r["after"]["primaryCpuAbi"]), ("arm64-v8a", "x86_64"))

    def test_same_or_newer_build_installs_nothing(self):
        for code in (819200079, 900000079):
            dev = FakeAdb(code=code)
            self.assertEqual(self.update(dev)["result"], "current")
            self.assertEqual(dev.calls, [])

    def test_refuses_while_chromium_runs(self):
        dev = FakeAdb(running=True)
        self.refused(dev, "Chromium is running")
        self.assertEqual(dev.calls, [])
        self.assertEqual(self.update(dev, while_running=True)["result"], "updated")

    def test_while_running_never_asks_whether_it_runs(self):
        dev = FakeAdb(fail="pidof offline")
        self.assertEqual(self.update(dev, while_running=True)["result"], "updated")
        self.assertEqual(dev.pidof_queries, 0)

    def test_a_process_query_that_failed_is_never_read_as_not_running(self):
        for fail in ("pidof exits 2", "pidof not found", "pidof offline", "pidof says nothing",
                     "pidof exit 2 no output", "pidof exit 1 no output", "pidof ok without pids",
                     "pidof pids but status 1"):
            for keep in (False, True):
                with self.subTest(fail=fail, keep=keep):
                    dev = FakeAdb(fail=fail)
                    self.refused(dev, "Chromium is running|could not", keep=keep)
                    self.assertEqual(dev.calls, [], "nothing may be pulled or installed")

    def test_chromium_started_while_the_apks_were_kept(self):
        dev = FakeAdb(fail="starts during keep")
        self.refused(dev, "Chromium is running", keep=True)
        self.assertEqual(len(dev.did("pull")), 2)

    def test_keep_pulls_and_proves_every_installed_apk_first(self):
        dev = FakeAdb()
        r = self.update(dev, keep=True)
        self.assertEqual([c[0] for c in dev.calls], ["pull", "pull", "install"])
        names = [os.path.join(self.dir, f"installed-814200079-{n}.apk") for n in (0, 1)]
        self.assertEqual([k["file"] for k in r["kept"]], names)
        for k, (path, data) in zip(r["kept"], APKS.items()):
            self.assertEqual((k["device_path"], k["sha256"]), (path, hashlib.sha256(data).hexdigest()))
            self.assertEqual(read(k["file"]), data)

    def test_keep_replaces_a_stale_copy_of_the_same_name(self):
        stale = os.path.join(self.dir, "installed-814200079-0.apk")
        with open(stale, "wb") as f:
            f.write(b"left by an earlier run")
        self.update(FakeAdb(), keep=True)
        self.assertEqual(read(stale), APKS["/data/app/a/base.apk"])

    def test_keep_that_kept_nothing_or_not_everything_never_installs(self):
        for fail, pattern, pulls in (
                ("pm path", "could not read the installed APK paths", 0),
                ("pm path empty", "could not read the installed APK paths", 0),
                ("pm path garbled", "could not read the installed APK paths", 0),
                ("sha256sum", "could not read the SHA-256", 0),
                ("sha256sum garbled", "could not read the SHA-256", 0),
                ("pull", "could not keep /data/app/a/split_config.x86_64.apk", 2),
                ("pull leaves no file", "could not keep /data/app/a/base.apk", 1),
                ("pull leaves an empty file", "differs from the device's file", 1),
                ("pull copies other bytes", "differs from the device's file", 1)):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as d:
                self.dir = d
                dev = FakeAdb(fail=fail)
                self.refused(dev, pattern, keep=True)
                self.assertEqual(len(dev.did("pull")), pulls)

    def test_without_keep_the_apk_paths_are_not_needed(self):
        dev = FakeAdb(fail="pm path")
        self.assertEqual(self.update(dev)["result"], "updated")

    def test_an_unreachable_device_is_named_as_such(self):
        self.refused(FakeAdb(online=False), "no device: error: device offline")

    def test_an_unreadable_package_state_stops_the_update(self):
        self.refused(FakeAdb(fail="dumpsys"), "could not read the installed package")

    def test_not_installed(self):
        self.refused(FakeAdb(code=None), "isn't installed")

    def test_a_refused_install_fails_and_says_nothing_changed(self):
        dev = FakeAdb(accept=False)
        with self.assertRaisesRegex(C.Fail, "install refused, nothing changed"):
            self.update(dev)
        self.assertEqual(dev.package()["versionCode"], 814200079)

    def test_a_bad_download_never_reaches_the_device(self):
        dev = FakeAdb()
        with mock.patch.object(C, "fetch", lambda rev, out, **kw: make_apk(
                os.path.join(out, "arm.apk"), abis=("arm64-v8a",))):
            self.refused(dev, "expected only x86_64")
        self.assertEqual(dev.calls, [])


class Bucket(unittest.TestCase):
    def test_names_the_x86_64_desktop_snapshots(self):
        self.assertEqual((C.PLATFORM, C.MEMBER, C.ABI),
                         ("AndroidDesktop_x64", "chrome-android-desktop/apks/ChromePublic.apk", "x86_64"))
        self.assertRegex(C.SIGNER, r"^[0-9a-f]{64}$")

    def test_latest_wants_a_number(self):
        with mock.patch.object(C, "http", lambda url, **kw: (b"1757213\n", {})):
            self.assertEqual(C.latest(), "1757213")
        with mock.patch.object(C, "http", lambda url, **kw: (b"<html>error</html>", {})):
            with self.assertRaises(C.Fail):
                C.latest()

    def test_a_failed_download_leaves_no_file(self):
        class Broken:
            def __init__(self, url):
                raise OSError("network down")

        with tempfile.TemporaryDirectory() as d, mock.patch.object(C, "RemoteFile", Broken):
            with self.assertRaisesRegex(C.Fail, "network down"):
                C.fetch("5", d)
            self.assertEqual(os.listdir(d), [])

    def test_fetch_reuses_a_file_it_already_has(self):
        with tempfile.TemporaryDirectory() as d:
            have = os.path.join(d, "ChromePublic-x64-5.apk")
            open(have, "wb").close()
            with mock.patch.object(C, "RemoteFile", side_effect=AssertionError("no download expected")):
                self.assertEqual(C.fetch("5", d), have)


if __name__ == "__main__":
    unittest.main()
