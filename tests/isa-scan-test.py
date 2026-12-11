#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/isa-scan.py: real instructions, assembled here with GNU as and read back through objdump, so
the test fails if a binutils release prints them differently. For each target core: what it lacks is counted, what
it has is not (the 128-bit AES and carry-less multiply forms, AVX2 look-alikes), and an unreadable ELF makes the
result incomplete.   python3 tests/isa-scan-test.py (tests/run.sh runs it)"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCAN = Path(__file__).resolve().parents[1] / "scripts" / "isa-scan.py"

# name -> (assembly, extension -> instructions counted for zen2)
SOURCES = {
    "avx512": ("""
        vpaddd %zmm1,%zmm2,%zmm3
        vpaddd %ymm1,%ymm2,%ymm3{%k1}
        vpaddd %xmm17,%xmm2,%xmm3
        vpternlogd $0x96,%xmm1,%xmm2,%xmm3
        vmovdqu64 %ymm1,%ymm2
        vpmovqd %ymm1,%xmm2
        vpopcntd %xmm1,%xmm2
        vpdpbusd %xmm1,%xmm2,%xmm3
        {evex} vaddps %xmm1,%xmm2,%xmm3
        kmovw %k1,%eax
        vaddps (%rax){1to8},%ymm1,%ymm2
        """, {"AVX-512": 11}),
    "gfni": ("""
        gf2p8mulb %xmm1,%xmm2
        vgf2p8affineqb $1,%ymm1,%ymm2,%ymm3
        vgf2p8affineinvqb $1,%xmm1,%xmm2,%xmm3
        """, {"GFNI": 3}),
    "vaes": ("""
        vaesenc %ymm1,%ymm2,%ymm3
        vaesdeclast %ymm1,%ymm2,%ymm3
        vpclmulqdq $0x11,%ymm1,%ymm2,%ymm3
        vpclmulqdq $0x00,%ymm1,%ymm2,%ymm3
        """, {"VAES": 2, "VPCLMULQDQ": 2}),
    # Everything here runs on Zen 2: nothing may be counted for any target.
    "zen2-has-these": ("""
        aesenc %xmm1,%xmm2
        vaesenc %xmm1,%xmm2,%xmm3
        pclmulqdq $0x11,%xmm1,%xmm2
        vpclmulqdq $0x11,%xmm1,%xmm2,%xmm3
        vpmovzxbw %xmm1,%ymm2
        vpmovmskb %ymm1,%eax
        vpermq $0x1b,%ymm1,%ymm2
        vperm2i128 $1,%ymm1,%ymm2,%ymm3
        vpalignr $1,%ymm1,%ymm2,%ymm3
        vpblendvb %ymm1,%ymm2,%ymm3,%ymm4
        vpsravd %ymm1,%ymm2,%ymm3
        vpgatherdd %ymm1,(%rax,%ymm2,4),%ymm3
        vinserti128 $1,%xmm1,%ymm2,%ymm3
        vcvtph2ps %xmm1,%ymm2
        popcnt %rax,%rbx
        sha256rnds2 %xmm0,%xmm1,%xmm2
        vfmadd231ps %ymm1,%ymm2,%ymm3
        pext %rax,%rbx,%rcx
        """, {}),
    "avx-vnni": ("{vex} vpdpbusd %ymm1,%ymm2,%ymm3\n", {"AVX-VNNI": 1}),
}


class Scan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name) / "root"
        cls.root.mkdir()
        for name, (asm, _) in SOURCES.items():
            src = Path(cls.tmp.name) / f"{name}.s"
            src.write_text(f".text\n.globl {name.replace('-', '_')}\n{name.replace('-', '_')}:\n{asm}\nret\n")
            subprocess.run(["as", "--64", "-o", str(cls.root / f"{name}.o"), str(src)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def scan(self, *target, root=None):
        out = Path(self.tmp.name) / "out.json"
        p = subprocess.run([sys.executable, str(SCAN), *target, str(out), str(root or self.root)],
                           capture_output=True, text=True)
        return p, json.loads(out.read_text())

    def counted(self, report):
        return {Path(f).stem: {k: v for k, v in hits.items() if not k.startswith("_")}
                for f, hits in report["files"].items()}

    def test_zen2_lacks_avx512_gfni_vaes_vpclmulqdq(self):
        p, r = self.scan("--target", "zen2")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((r["target"], r["complete"], r["scanned_elf_files"]), ("zen2", True, len(SOURCES)))
        self.assertEqual(self.counted(r), {n: want for n, (_, want) in SOURCES.items() if want})
        self.assertEqual(r["summary"]["VAES"]["since"], "zen3")
        self.assertEqual(r["summary"]["GFNI"]["since"], "zen4")

    def test_a_hit_names_its_function(self):
        _, r = self.scan("--target", "zen2")
        where = next(h for f, h in r["files"].items() if f.endswith("gfni.o"))["_where"]["GFNI"]
        self.assertEqual(len(where), 3)
        self.assertRegex(where[0], r"^0: <gfni>: gf2p8mulb")

    def test_zen3_has_vaes_and_vpclmulqdq(self):
        _, r = self.scan("--target", "zen3")
        self.assertEqual(self.counted(r), {"avx512": {"AVX-512": 11}, "gfni": {"GFNI": 3}, "avx-vnni": {"AVX-VNNI": 1}})

    def test_the_default_is_still_zen4(self):
        _, r = self.scan()
        self.assertEqual(r["target"], "zen4")
        self.assertEqual(self.counted(r), {"avx-vnni": {"AVX-VNNI": 1}})

    def test_an_unreadable_elf_is_incomplete_not_clean(self):
        bad = Path(self.tmp.name) / "bad"
        bad.mkdir()
        good = (self.root / "zen2-has-these.o").read_bytes()
        (bad / "cut.o").write_bytes(good[:64])  # an x86-64 ELF header and nothing behind it
        (bad / "fine.o").write_bytes(good)
        p, r = self.scan("--target", "zen2", root=bad)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("INCOMPLETE", p.stdout)
        self.assertEqual((r["complete"], list(map(lambda f: Path(f).name, r["unread_files"]))), (False, ["cut.o"]))
        self.assertEqual(r["files"], {})

    def test_an_unknown_target_is_refused(self):
        p = subprocess.run([sys.executable, str(SCAN), "--target", "zen1", "/dev/null", str(self.root)],
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Usage", p.stderr)


if __name__ == "__main__":
    unittest.main()
