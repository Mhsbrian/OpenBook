#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""mkproto.copy_padded: what the kernel's unlz4 (lib/decompress_unlz4.c) reads after an lz4 ramdisk.

The live stick loads ramdisk.img and then live.img, an uncompressed cpio. Without 4 zero bytes between them, unlz4
takes the cpio's first bytes ("0707") as a chunk length and the kernel cannot start: that happened to every build whose
ramdisk length was a multiple of 4.
"""
import os
import sys
import tempfile
from importlib.machinery import SourceFileLoader

R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
proto = SourceFileLoader("mkproto", f"{R}/scripts/installer/mkproto.py").load_module()
MAGIC = bytes.fromhex("02214c18")  # lz4 legacy, little-endian 0x184C2102


def next_chunk_length(padded, following):
    """What unlz4 reads once the stream's own chunks are consumed: None at the end of the data."""
    rest = padded + following
    at = len(padded.rstrip(b"\0")) if padded.endswith(b"\0") else len(padded)
    return rest[at:at + 4] if len(rest) - at >= 4 else None


fails = []
with tempfile.TemporaryDirectory() as d:
    for n in range(8, 16):
        data = MAGIC + bytes(range(1, n - 3))  # no zero byte at its end
        open(f"{d}/in", "wb").write(data)
        for always in (False, True):
            proto.copy_padded(f"{d}/in", f"{d}/out", always=always) if always else proto.copy_padded(f"{d}/in", f"{d}/out")
            out = open(f"{d}/out", "rb").read()
            zeros = len(out) - len(data)
            ok = out.startswith(data) and len(out) % 4 == 0 and not any(out[len(data):])
            # Before another lz4 stream or the end of the initrds: the next magic number, a zero length, or nothing.
            ok = ok and next_chunk_length(out, MAGIC + b"x" * 8) in (MAGIC, b"\0" * 4)
            ok = ok and next_chunk_length(out, b"") in (None, b"\0" * 4)
            ok = ok and zeros not in (1, 2, 3)
            if always:  # before an uncompressed cpio: always a zero chunk length
                ok = ok and zeros >= 4 and next_chunk_length(out, b"070701" + b"0" * 104) == b"\0" * 4
            else:  # unchanged for streams that are followed by lz4: nothing added to an aligned one
                ok = ok and zeros == (0 if n % 4 == 0 else -n % 4 + 4)
            if not ok:
                fails.append((n, always, zeros))
print("copy_padded:", "ok" if not fails else f"FAIL {fails}")
sys.exit(1 if fails else 0)
