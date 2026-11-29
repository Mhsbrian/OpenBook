#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for scripts/apps/native-builds.py: F-Droid's build choice on a device that lists x86_64 and arm64,
on a small synthetic index (no device, no network).
python3 tests/apps/native-builds-test.py (tests/run.sh runs it)"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "..", "scripts", "apps", "native-builds.py")
spec = importlib.util.spec_from_file_location("native_builds", TOOL)
N = importlib.util.module_from_spec(spec)
spec.loader.exec_module(N)

ABIS = ["x86_64", "arm64-v8a"]
KEY, OTHER_KEY = "aa" * 32, "bb" * 32


def ver(code, name, abis, signer=KEY, min_sdk=26, target=36, channels=None, max_sdk=None):
    m = {"versionCode": code, "versionName": name, "usesSdk": {"minSdkVersion": min_sdk, "targetSdkVersion": target},
         "signer": {"sha256": [signer]}}
    if abis:
        m["nativecode"] = abis
    if max_sdk is not None:
        m["maxSdkVersion"] = max_sdk
    v = {"file": {"name": f"/app_{code}.apk", "sha256": f"{code:064x}"}, "manifest": m}
    if channels:
        v["releaseChannels"] = channels
    return v


def pkg(*versions, signer=KEY):
    return {"metadata": {"preferredSigner": signer}, "versions": {str(i): v for i, v in enumerate(versions)}}


# The browser's scheme: one APK per ABI, arm64 with the highest version code.
ARM_ON_TOP = pkg(ver(1610020, "161.0.0", ["arm64-v8a"]), ver(1610010, "161.0.0", ["x86_64"]),
                 ver(1610000, "161.0.0", ["armeabi-v7a"]),
                 ver(1600120, "160.0.1", ["arm64-v8a"]), ver(1600110, "160.0.1", ["x86_64"]))
# The usual scheme: x86_64 with the highest version code.
X86_ON_TOP = pkg(ver(104, "1.0", ["x86_64"]), ver(103, "1.0", ["x86"]), ver(102, "1.0", ["arm64-v8a"]),
                 ver(101, "1.0", ["armeabi-v7a"]))
FAT = pkg(ver(7, "0.7", ["arm64-v8a", "armeabi-v7a", "x86", "x86_64"]))
ARM_ONLY = pkg(ver(5, "0.5", ["arm64-v8a", "armeabi-v7a"]))
JAVA = pkg(ver(9, "0.9", []))
DROPPED_X86 = pkg(ver(22, "2.0", ["arm64-v8a"]), ver(13, "1.0", ["x86_64"]), ver(12, "1.0", ["arm64-v8a"]))
INDEX = {"packages": {"org.example.browser": ARM_ON_TOP, "org.example.usual": X86_ON_TOP, "org.example.fat": FAT,
                      "org.example.armonly": ARM_ONLY, "org.example.java": JAVA}}


def pick(package, installed=0, **kw):
    v = N.client_pick(N.versions_of(package), ABIS, 37, installed, **kw)
    return v and v["code"]


def native(package, installed=0):
    v = N.native_pick(N.versions_of(package), ABIS, 37, installed)
    return v and v["code"]


class ClientRule(unittest.TestCase):
    def test_highest_version_code_wins_whatever_its_abi(self):
        self.assertEqual(pick(ARM_ON_TOP), 1610020)
        self.assertEqual(pick(X86_ON_TOP), 104)
        self.assertEqual(pick(FAT), 7)
        self.assertEqual(pick(ARM_ONLY), 5)

    def test_abi_order_of_the_device_changes_nothing(self):
        versions = N.versions_of(ARM_ON_TOP)
        self.assertEqual(N.client_pick(versions, ["arm64-v8a", "x86_64"], 37)["code"], 1610020)
        self.assertEqual(N.client_pick(versions, ["x86_64"], 37)["code"], 1610010)

    def test_a_native_install_is_offered_the_arm_build_of_the_same_version(self):
        self.assertEqual(pick(ARM_ON_TOP, installed=1610010), 1610020)

    def test_a_native_install_of_an_older_version_updates_to_arm(self):
        self.assertEqual(pick(ARM_ON_TOP, installed=1600110), 1610020)

    def test_nothing_above_the_installed_code(self):
        self.assertIsNone(pick(ARM_ON_TOP, installed=1610020))

    def test_native_pick_is_the_best_x86_64_candidate(self):
        self.assertEqual(native(ARM_ON_TOP), 1610010)
        self.assertEqual(native(ARM_ON_TOP, installed=1600110), 1610010)
        self.assertIsNone(native(ARM_ON_TOP, installed=1610010))
        self.assertIsNone(native(ARM_ONLY))
        self.assertEqual(native(JAVA), 9)

    def test_incompatible_versions_are_skipped(self):
        p = pkg(ver(4, "4", ["x86_64"], min_sdk=38), ver(3, "3", ["x86_64"], channels=["Beta"]),
                ver(2, "2", ["x86_64"], target=22), ver(1, "1", ["x86_64"], max_sdk=30), ver(0, "0", ["mips"]))
        self.assertIsNone(pick(p))
        self.assertEqual(pick(pkg(ver(2, "2", ["x86_64"], signer=OTHER_KEY), ver(1, "1", ["x86_64"])), signer=KEY), 1)

    def test_minimum_target_sdk_follows_the_device(self):
        self.assertEqual(N.min_installable_target_sdk(37), 24)
        self.assertEqual(N.min_installable_target_sdk(34), 23)
        self.assertEqual(N.min_installable_target_sdk(33), 1)

    def test_runs(self):
        versions = {v["code"]: v for v in N.versions_of(ARM_ON_TOP)}
        self.assertEqual(N.runs(versions[1610020], ABIS), "translated (arm64-v8a)")
        self.assertEqual(N.runs(versions[1610010], ABIS), "x86_64")
        self.assertEqual(N.runs(N.versions_of(JAVA)[0], ABIS), "no native code")
        self.assertEqual(N.runs(N.versions_of(FAT)[0], ABIS), "x86_64")


def app(package, version, code, native_code):
    return {"package": package, "version": version, "versionCode": code, "native_code": native_code}


class Assess(unittest.TestCase):
    def verdict(self, a):
        return N.assess(a, INDEX["packages"].get(a["package"]), ABIS, 37)

    def test_translated_with_a_native_build(self):
        r = self.verdict(app("org.example.browser", "160.0.1", 1600120, "translated (arm64-v8a)"))
        self.assertEqual(r["verdict"], "translated; an x86_64 build exists")
        self.assertEqual((r["next"]["code"], r["native"]["code"]), (1610020, 1610010))

    def test_translated_on_the_newest_version_names_that_versions_native_build(self):
        r = self.verdict(app("org.example.browser", "161.0.0", 1610020, "translated (arm64-v8a)"))
        self.assertEqual(r["verdict"], "translated; an x86_64 build exists")
        self.assertIsNone(r["next"])
        self.assertEqual(r["native"]["code"], 1610010)

    def test_native_now_but_the_update_is_arm(self):
        r = self.verdict(app("org.example.browser", "160.0.1", 1600110, "x86_64"))
        self.assertEqual(r["verdict"], "native now; F-Droid's next update is the ARM build")
        self.assertEqual((r["next"]["code"], r["native"]["code"]), (1610020, 1610010))

    def test_native_on_the_newest_version_is_offered_that_versions_arm_build(self):
        # The x86_64 build of the newest version is installed; nothing native is above it, and the ARM build of the
        # same version is. That version has a native build: the installed one.
        r = self.verdict(app("org.example.browser", "161.0.0", 1610010, "x86_64"))
        self.assertEqual(r["verdict"], "native now; F-Droid offers this version's ARM build as an update")
        self.assertEqual((r["next"]["code"], r["native"]["code"]), (1610020, 1610010))

    def test_native_now_and_the_next_version_dropped_x86_64(self):
        r = N.assess(app("org.example.dropped", "1.0", 13, "x86_64"), DROPPED_X86, ABIS, 37)
        self.assertEqual(r["verdict"], "native now; the next version has no x86_64 build")
        self.assertEqual(r["next"]["code"], 22)

    def test_native_and_staying_native(self):
        self.assertEqual(self.verdict(app("org.example.usual", "0.9", 90, "x86_64"))["verdict"], "native")
        self.assertEqual(self.verdict(app("org.example.fat", "0.7", 7, "x86_64"))["verdict"], "native")

    def test_arm_only_and_java_only(self):
        r = self.verdict(app("org.example.armonly", "0.5", 5, "translated (arm64-v8a)"))
        self.assertEqual(r["verdict"], "translated; the index has no x86_64 build")
        self.assertEqual(self.verdict(app("org.example.java", "0.9", 9, "none"))["verdict"], "no native code")

    def test_not_in_the_index(self):
        r = self.verdict(app("org.example.sideloaded", "1", 1, "translated (arm64-v8a)"))
        self.assertEqual(r["verdict"], "not in this index")


class Survey(unittest.TestCase):
    def test_counts_and_hits(self):
        counts, hits = N.survey(INDEX, ABIS, 37)
        self.assertEqual(counts, {"apps": 5, "per_abi_newest": 2, "arm_picked": 1})
        self.assertEqual([(h["package"], h["picked"]["code"], h["native"]["code"]) for h in hits],
                         [("org.example.browser", 1610020, 1610010)])


class CommandLine(unittest.TestCase):
    def run_tool(self, *args):
        return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True)

    def test_table_from_an_inventory_run(self):
        with tempfile.TemporaryDirectory() as d:
            index = os.path.join(d, "index-v2.json")
            with open(index, "w") as f:
                json.dump(INDEX, f)
            os.mkdir(os.path.join(d, "inv"))
            os.mkdir(os.path.join(d, "failed"))
            apps = [app("org.example.browser", "160.0.1", 1600110, "x86_64")]
            with open(os.path.join(d, "inv", "run.json"), "w") as f:
                json.dump({"command": "inventory", "outcome": "ok", "result": {"apps": apps}}, f)
            with open(os.path.join(d, "failed", "run.json"), "w") as f:
                json.dump({"command": "inventory", "outcome": "invalid: input", "result": {"apps": apps}}, f)
            r = self.run_tool("--index", index, os.path.join(d, "inv"), os.path.join(d, "failed"))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("not a finished inventory run", r.stderr)
            rows = [l for l in r.stdout.splitlines() if l.startswith("| org.example")]
            self.assertEqual(len(rows), 1)
            self.assertIn("161.0.0 (1610020, arm64-v8a)", rows[0])
            self.assertIn("`app_1610010.apk`", rows[0])
            self.assertIn("native now; F-Droid's next update is the ARM build", rows[0])
            r = self.run_tool("--index", index, "--survey")
            self.assertIn("2 publish their newest version as separate x86_64 and ARM builds; for 1 of those",
                          r.stdout)
            self.assertEqual(self.run_tool("--index", index).returncode, 2)


if __name__ == "__main__":
    unittest.main()
