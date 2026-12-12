#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""scripts/kernel-g14-firmware.py --check: a staging that is the list passes; a missing, changed or extra file and a
missing licence file are refused, also the second file of a licence line that cites two."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "kernel-g14-firmware.py")
LICENCE = "Redistributable. See LICENSE.amdgpu for details."
LICENCE_TWO = "Redistributable. See LICENSE.QualcommAtheros_ath10k and NOTICE.qca for details"
FILES = {"amdgpu/a_toc.bin": b"toc", "amdgpu/a_ta.bin": b"ta", "amdnpu/17f0_10/npu.sbin": b"npu",
         "qca/nvm_usb_00000302.bin": b"nvm"}


def make(root):
    """A list of four files and one name the driver declares that linux-firmware lacks, and its staging."""
    vf = os.path.join(root, "staged", "vendor", "firmware")
    rows = ["# linux-firmware 0123456789abcdef 2026-10-16", "# file\tlink_target\tsize\tsha256\trequested_by\tdriver\tlicence"]
    for name, data in FILES.items():
        os.makedirs(os.path.dirname(os.path.join(vf, name)), exist_ok=True)
        with open(os.path.join(vf, name), "wb") as f:
            f.write(data)
        link = "amdnpu/17f0_10/npu.sbin.1.0" if name.startswith("amdnpu/") else ""
        rows.append("\t".join([name, link, str(len(data)), hashlib.sha256(data).hexdigest(), "amdgpu", "amdgpu",
                               LICENCE_TWO if name.startswith("qca/") else LICENCE]))
    rows.append("amdnpu/17f0_20/npu.sbin\tMISSING\t\t\tamdxdna\t\t")
    os.makedirs(os.path.join(vf, "LICENSES"))
    for lic in ("LICENSE.amdgpu", "LICENSE.QualcommAtheros_ath10k", "NOTICE.qca"):
        with open(os.path.join(vf, "LICENSES", lic), "w") as f:
            f.write("licence\n")
    with open(os.path.join(root, "list.tsv"), "w") as f:
        f.write("\n".join(rows) + "\n")
    return vf


def check(root):
    return subprocess.run([sys.executable, SCRIPT, "--subset", os.path.join(root, "list.tsv"),
                           "--check", os.path.join(root, "staged")], capture_output=True, text=True)


def case(change, expect):
    """Run the check after `change(vf)`. `expect` is the line it must print, or None when it must pass."""
    root = tempfile.mkdtemp()
    try:
        vf = make(root)
        change(vf)
        r = check(root)
        if expect is None:
            return None if r.returncode == 0 else f"refused a staging that is the list: {r.stdout.strip()}"
        if r.returncode != 1 or expect not in r.stdout:
            return f"expected exit 1 and {expect!r}, got exit {r.returncode}: {r.stdout.strip()} {r.stderr.strip()}"
        return None
    finally:
        shutil.rmtree(root)


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)


def main():
    fails = [f for f in [
        case(lambda vf: None, None),
        case(lambda vf: os.unlink(os.path.join(vf, "amdgpu/a_ta.bin")), "amdgpu/a_ta.bin: in the list, not staged"),
        case(lambda vf: write(os.path.join(vf, "amdgpu/a_toc.bin"), b"other"), "amdgpu/a_toc.bin: sha256 "),
        case(lambda vf: write(os.path.join(vf, "amdgpu/b.bin"), b"extra"), "amdgpu/b.bin: staged, not in the list"),
        case(lambda vf: os.unlink(os.path.join(vf, "LICENSES/LICENSE.amdgpu")),
             "LICENSES/LICENSE.amdgpu: in the list, not staged"),
        case(lambda vf: os.unlink(os.path.join(vf, "LICENSES/NOTICE.qca")),
             "LICENSES/NOTICE.qca: in the list, not staged"),
        # The name linux-firmware lacks is not expected in the staging.
        case(lambda vf: write(os.path.join(vf, "amdnpu/17f0_10/extra.sbin"), b"x"),
             "amdnpu/17f0_10/extra.sbin: staged, not in the list"),
    ] if f]
    # Staging still needs its three directories.
    r = subprocess.run([sys.executable, SCRIPT, "--subset", os.devnull], capture_output=True, text=True)
    if r.returncode != 2 or "--src, --fw and --out" not in r.stderr:
        fails.append(f"staging without --src, --fw and --out: exit {r.returncode}: {r.stderr.strip()}")
    for f in fails:
        print("FAIL:", f)
    print(f"kernel-firmware-check: {7 + 1 - len(fails)}/8 passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
