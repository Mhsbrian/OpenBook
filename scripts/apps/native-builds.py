#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Which apps could run natively, and which build F-Droid's client will install next (docs/native-apps.md).

OpenBook lists two ABIs: x86_64, and arm64-v8a through the translator. F-Droid's client takes the compatible build
with the highest version code, and a build is compatible when it carries any ABI the device lists. So when an app
publishes one APK per ABI and gives the arm64 one the higher version code, the client installs the ARM build and
later "updates" a native install to it. This tool applies that rule to an F-Droid index, on the host, with no
device.

  native-builds.py --index index-v2.json RUN_DIR...   one row per app of these app-perf.sh inventory runs: how it
                                                       runs now, what F-Droid would install next, and the x86_64
                                                       build the index has
  native-builds.py --index index-v2.json --survey      every app in the index that a fresh install gets as an ARM
                                                       build although an x86_64 build of that version exists

The index is https://f-droid.org/repo/index-v2.json (or another repository's). The rule is fdroidclient 2.0.2's
UpdateChecker.getUpdates and CompatibilityCheckerImpl; two parts of it can't be applied here and are left out: the
device's feature list, and the installed app's signer (the index's preferred signer stands in for it).
"""
import argparse
import json
import os
import sys

DEVICE_ABIS = ["x86_64", "arm64-v8a"]   # ro.product.cpu.abilist of the PC products, native first
DEVICE_SDK = 37


def min_installable_target_sdk(sdk):
    """CompatibilityCheckerUtils.minInstallableTargetSdk: Android refuses apps that target a very old SDK."""
    return {34: 23, 35: 24, 36: 24, 37: 24}.get(sdk, 1)


def versions_of(package):
    """The package's versions as flat records, highest version code first (VersionDao's order)."""
    out = []
    for v in (package.get("versions") or {}).values():
        m = v.get("manifest") or {}
        sdk = m.get("usesSdk") or {}
        out.append({
            "code": m.get("versionCode", 0), "name": m.get("versionName", ""),
            "abis": sorted(m.get("nativecode") or []),
            "min_sdk": sdk.get("minSdkVersion", 0), "target_sdk": sdk.get("targetSdkVersion", 1),
            "max_sdk": m.get("maxSdkVersion"),
            "signers": (m.get("signer") or {}).get("sha256") or [],
            "channels": v.get("releaseChannels") or [],
            "file": ((v.get("file") or {}).get("name") or "").lstrip("/"),
            "sha256": (v.get("file") or {}).get("sha256"),
        })
    return sorted(out, key=lambda x: -x["code"])


def compatible(v, abis, sdk):
    """CompatibilityCheckerImpl.isCompatible without the feature list: any shared ABI is enough, in any order."""
    if sdk < v["min_sdk"] or (v["max_sdk"] is not None and sdk > v["max_sdk"]):
        return False
    if v["target_sdk"] < min_installable_target_sdk(sdk):
        return False
    return not v["abis"] or any(a in v["abis"] for a in abis)


def candidates(versions, abis, sdk, installed_code=0, signer=None):
    """UpdateChecker.getUpdates: stable, compatible versions above the installed code, highest first. `signer`
    keeps only versions signed with it (versions without a signer entry pass, as in the client)."""
    for v in versions:
        if v["code"] <= installed_code:
            return
        if len(v["signers"]) > 1 or v["channels"] or not compatible(v, abis, sdk):
            continue
        if signer and v["signers"] and signer not in v["signers"]:
            continue
        yield v


def client_pick(versions, abis, sdk, installed_code=0, signer=None):
    """What the client installs: the first candidate, whatever its ABI."""
    return next(candidates(versions, abis, sdk, installed_code, signer), None)


def native_pick(versions, abis, sdk, installed_code=0, signer=None):
    """The best candidate that runs without the translator: no native code, or code for the device's own ABI."""
    return next((v for v in candidates(versions, abis, sdk, installed_code, signer)
                 if not v["abis"] or abis[0] in v["abis"]), None)


def runs(v, abis):
    if v is None:
        return None
    if not v["abis"]:
        return "no native code"
    return abis[0] if abis[0] in v["abis"] else f"translated ({', '.join(a for a in v['abis'] if a in abis)})"


def assess(app, package, abis=DEVICE_ABIS, sdk=DEVICE_SDK):
    """One inventory app against its index entry (None if the index doesn't have it)."""
    now = app.get("native_code") or "unknown"
    r = {"package": app["package"], "installed": f"{app.get('version')} ({app.get('versionCode')})", "runs": now,
         "next": None, "native": None, "verdict": "not in this index"}
    if package is None:
        return r
    versions = versions_of(package)
    signer = (package.get("metadata") or {}).get("preferredSigner")
    code = app.get("versionCode") or 0
    nxt = client_pick(versions, abis, sdk, code, signer)

    def native_of(name):
        """That version's own build for the device's first ABI (or without native code), at any version code."""
        return next((v for v in candidates(versions, abis, sdk, 0, signer)
                     if v["name"] == name and (not v["abis"] or abis[0] in v["abis"])), None)

    r["next"] = nxt
    if now.startswith("translated"):
        # The native build to move to: one the client would call an update, else the installed version's own.
        nat = native_pick(versions, abis, sdk, code, signer) or native_of(app.get("version"))
        r["verdict"] = "translated; an x86_64 build exists" if nat else "translated; the index has no x86_64 build"
    elif nxt is not None and (runs(nxt, abis) or "").startswith("translated"):
        # The client's next update is an ARM build. Whether that version has a native build at all decides the
        # warning, not whether the native build's version code is above the installed one: an app that numbers
        # arm64 highest offers a native install the ARM build of the very version it already runs.
        nat = native_of(nxt["name"])
        if nat is None:
            r["verdict"] = "native now; the next version has no x86_64 build"
        elif nat["code"] > code:
            r["verdict"] = "native now; F-Droid's next update is the ARM build"
        else:
            r["verdict"] = "native now; F-Droid offers this version's ARM build as an update"
    else:
        nat = native_pick(versions, abis, sdk, code, signer) or native_of(app.get("version"))
        r["verdict"] = "native" if now == abis[0] else "no native code" if now == "none" else now
    r["native"] = nat
    return r


def survey(index, abis=DEVICE_ABIS, sdk=DEVICE_SDK):
    """Every app whose fresh install is an ARM build while the same version has an x86_64 build."""
    hits, counts = [], {"apps": 0, "per_abi_newest": 0}
    for name, package in sorted((index.get("packages") or {}).items()):
        versions = versions_of(package)
        signer = (package.get("metadata") or {}).get("preferredSigner")
        pick = client_pick(versions, abis, sdk, 0, signer)
        if pick is None:
            continue
        counts["apps"] += 1
        same = [v for v in candidates(versions, abis, sdk, 0, signer) if v["name"] == pick["name"]]
        native = next((v for v in same if abis[0] in v["abis"]), None)
        other = any(v["abis"] and abis[0] not in v["abis"] for v in same)
        if native and other:
            counts["per_abi_newest"] += 1
            if abis[0] not in pick["abis"]:
                hits.append({"package": name, "version": pick["name"], "picked": pick, "native": native})
    counts["arm_picked"] = len(hits)
    return counts, hits


def build(v):
    return "-" if v is None else f"{v['name']} ({v['code']}, {', '.join(v['abis']) or 'no native code'})"


def table(rows, abis):
    out = ["| App | Installed | Runs as | F-Droid installs next | x86_64 build in the index | Result |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        nat = "-" if r["native"] is None else f"{build(r['native'])} `{r['native']['file']}`"
        out.append(f"| {r['package']} | {r['installed']} | {r['runs']} | {build(r['next'])} | {nat} | {r['verdict']} |")
    return "\n".join(out)


def load_inventory(dirs):
    apps = []
    for d in dirs:
        with open(os.path.join(d, "run.json")) as f:
            run = json.load(f)
        if run.get("command") != "inventory" or run.get("outcome") != "ok":
            print(f"skipped {d}: not a finished inventory run", file=sys.stderr)
            continue
        apps += (run.get("result") or {}).get("apps") or []
    return apps


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--index", required=True, help="an F-Droid index-v2.json")
    ap.add_argument("--abis", default=",".join(DEVICE_ABIS), help="the device's ABI list, native first")
    ap.add_argument("--sdk", type=int, default=DEVICE_SDK, help="the device's SDK level")
    ap.add_argument("--survey", action="store_true", help="scan the whole index instead of an inventory")
    ap.add_argument("--json", action="store_true", help="JSON instead of Markdown")
    ap.add_argument("runs", nargs="*", metavar="RUN_DIR", help="app-perf.sh inventory run folders")
    a = ap.parse_args()
    abis = [x for x in a.abis.split(",") if x]
    with open(a.index) as f:
        index = json.load(f)
    if a.survey:
        counts, hits = survey(index, abis, a.sdk)
        if a.json:
            print(json.dumps({"counts": counts, "apps": hits}, indent=1))
            return 0
        print(f"{counts['apps']} apps have a build for this device; {counts['per_abi_newest']} publish their newest "
              f"version as separate {abis[0]} and ARM builds; for {counts['arm_picked']} of those the client "
              f"installs the ARM build.\n")
        print("| App | Version | The client installs | x86_64 build |\n|---|---|---|---|")
        for h in hits:
            print(f"| {h['package']} | {h['version']} | {h['picked']['code']} ({', '.join(h['picked']['abis'])}) | "
                  f"{h['native']['code']} `{h['native']['file']}` |")
        return 0
    if not a.runs:
        ap.error("give inventory run folders, or --survey")
    rows = [assess(app, (index.get("packages") or {}).get(app["package"]), abis, a.sdk)
            for app in load_inventory(a.runs)]
    print(json.dumps(rows, indent=1) if a.json else table(rows, abis))
    return 0


if __name__ == "__main__":
    sys.exit(main())
