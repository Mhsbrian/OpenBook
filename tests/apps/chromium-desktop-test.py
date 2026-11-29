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
        data = open(self.apk, "rb").read()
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


class FakeDevice:
    def __init__(self, code=814200079, abi="x86_64", running=False, accept=True, online=True):
        self.code, self.abi, self.is_running, self.accept, self.calls = code, abi, running, accept, []
        self.online = online

    def package(self):
        if self.code is None:
            return {}
        return C.parse_package(DUMPSYS.format(abi=self.abi, code=self.code, name="x"))

    def running(self):
        return self.is_running

    def paths(self):
        return ["/data/app/a/base.apk", "/data/app/a/split_config.x86_64.apk"]

    def run(self, *args, timeout=900):
        if args[0] == "get-state":
            return (0, "device") if self.online else (1, "error: device offline")
        self.calls.append(args)
        if args[0] == "install":
            if not self.accept:
                return 1, "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]"
            self.code, self.abi = 819200079, "x86_64"
            return 0, "Success"
        return 0, ""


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

    def test_updates_and_checks_the_result(self):
        dev = FakeDevice()
        r = self.update(dev)
        self.assertEqual((r["result"], r["after"]["versionCode"], r["after"]["primaryCpuAbi"]),
                         ("updated", 819200079, "x86_64"))
        self.assertEqual(dev.calls, [("install", "-r", os.path.join(self.dir, "ChromePublic-x64-200.apk"))])

    def test_never_asks_for_a_downgrade(self):
        dev = FakeDevice()
        self.update(dev)
        self.assertNotIn("-d", dev.calls[0])

    def test_an_arm_install_moves_to_x86_64(self):
        r = self.update(FakeDevice(code=814100074, abi="arm64-v8a"))
        self.assertEqual((r["before"]["primaryCpuAbi"], r["after"]["primaryCpuAbi"]), ("arm64-v8a", "x86_64"))

    def test_same_or_newer_build_installs_nothing(self):
        for code in (819200079, 900000079):
            dev = FakeDevice(code=code)
            self.assertEqual(self.update(dev)["result"], "current")
            self.assertEqual(dev.calls, [])

    def test_refuses_while_chromium_runs(self):
        dev = FakeDevice(running=True)
        with self.assertRaisesRegex(C.Fail, "Chromium is running"):
            self.update(dev)
        self.assertEqual(dev.calls, [])
        self.assertEqual(self.update(dev, while_running=True)["result"], "updated")

    def test_keep_pulls_every_installed_apk_first(self):
        dev = FakeDevice()
        self.update(dev, keep=True)
        self.assertEqual([c[0] for c in dev.calls], ["pull", "pull", "install"])
        self.assertEqual(dev.calls[0][2], os.path.join(self.dir, "installed-814200079-0.apk"))

    def test_an_unreachable_device_is_named_as_such(self):
        with self.assertRaisesRegex(C.Fail, "no device: error: device offline"):
            self.update(FakeDevice(online=False))

    def test_not_installed(self):
        with self.assertRaisesRegex(C.Fail, "isn't installed"):
            self.update(FakeDevice(code=None))

    def test_a_refused_install_fails_and_says_nothing_changed(self):
        dev = FakeDevice(accept=False)
        with self.assertRaisesRegex(C.Fail, "install refused, nothing changed"):
            self.update(dev)
        self.assertEqual(dev.package()["versionCode"], 814200079)

    def test_a_bad_download_never_reaches_the_device(self):
        dev = FakeDevice()
        with mock.patch.object(C, "fetch", lambda rev, out, **kw: make_apk(
                os.path.join(out, "arm.apk"), abis=("arm64-v8a",))):
            with self.assertRaises(C.Fail):
                self.update(dev)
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
