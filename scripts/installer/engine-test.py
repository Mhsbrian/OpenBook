#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Host tests of openbook-install, the install engine (ANAL-191; device/anybook/common/installer/engine): the
engine runs against a fixture root (--root) whose sysfs describes a USB stick and an NVMe disk, and whose
/dev/block nodes are image files. The stick is a copy of a live image built by scripts/installer-image.sh (with
the install data of MANIFEST.json); targets are sparse files. Nothing here touches a real disk.

Cases:
  disks        the inventory: the stick is the boot disk and refused; a blank NVMe may take a whole-disk install;
               each layout says what it needs and what the disk has
  hwinfo       facts, no verdict: what is found, what is looked for and not there (missing), and what cannot be
               read (unknown); sleep only for a model it was measured on
  plan         the dry run: every operation listed; the target's bytes are unchanged
  refuse-*     apply without OPENBOOK_INSTALL_ERASE, with the wrong disk, on the stick, on a mounted disk, after the
               disk changed since the plan, and from a stick with a corrupted super (S10): refused, and the target
               is unchanged
  fit-whole    the only size rule, for a whole disk: the smallest disk that holds the layout, worked out here from
               the stick's install data, is accepted by the disk list and by the plan, and one sector or one MiB
               less is refused with both numbers (512- and 4096-byte sectors); an install on a disk of exactly that
               size is checked from outside like "whole", and on 4096-byte sectors its GPT is read back here
  fit-alongside  the same for the free space next to another system: a free extent of exactly what the layout
               needs is accepted by the list and the plan, one MiB less is refused with both numbers; an install
               into the exact extent leaves the existing partitions as they were
  fit-sizes    a stick whose install data has other sizes: what a layout needs follows them, for a whole disk, next
               to a system whose ESP is shared (XBOOTLDR) and next to one with no ESP (a new ESP)
  old-manifest a stick whose install data still carries a minimum disk size, and one with none: the engine does not
               read it
  power-*      S8 by layout: a whole-disk install is never refused for power (5 % on battery; supplies that cannot
               be read and no reading given); next to another system it is refused below 50 % on battery, and when
               nothing has a reading, and the disk is unchanged
  hello, confirm, report  the daemon, as the app talks to it (JSON lines on a socket): the power reading; apply is
               refused without the disk's id, with another disk's id and with the disk's name, and goes ahead with
               the id; save_report stores the app's readings, refuses what is not an object or too big, and answers
               "busy" while an install runs
  whole        a whole-disk install; then the GPT (sgdisk -v), the ESP (fsck.fat, mtools: every file against the
               plan), super's metadata (lpdump: the 7 logical partitions at the expected offsets) and every copied
               partition (sha256) are checked from outside the engine
  alongside    a Windows-like disk (ESP with EFI/Microsoft/Boot/bootmgfw.efi and EFI/BOOT/BOOTX64.EFI, MSR, an NTFS
               partition, 70 GiB free): our partitions go into the free space; the existing partitions' bytes are
               unchanged except the ESP, which gains only EFI/OpenBook/systemd-bootx64.efi (S7)
  nvram        (in whole and alongside) a directory in efivarfs's file format stands in for the firmware's variables
               (--efivars), with a "Windows Boot Manager" entry and a BootOrder: the whole-disk install, with consent,
               adds one Boot#### pointing at the new ESP and puts it first; the alongside install, without consent,
               adds one pointing at the existing ESP and appends it to BootOrder, so Windows stays first and the
               Windows entry is byte-identical (S11; owner decision 2026-10-17). A stale BootOrder reference (an
               entry that no longer exists) keeps its place and its number is not reused
Writes RUN/results.json and RUN/SUMMARY.md, and keeps each command's stdout/stderr in RUN/<case>/.

usage: engine-test.py --engine BIN --image LIVE.img --run DIR
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zlib

GiB = 1024 ** 3
MiB = 1024 ** 2
USERDATA_MIB = 4096  # what the installed layout allocates to user data (PROTOCOL.md, disks)
HOST_TOOLS = os.path.expanduser(os.environ.get("OPENBOOK_HOME", os.environ.get("ANYBOOK_HOME", "~/anybook"))) + \
    "/aosp/src/out/host/linux-x86/bin"
results = {"cases": {}}


def sh(*cmd, **kw):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)


def sha_file(path, length=None, offset=0):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(offset)
        left = length if length is not None else os.path.getsize(path) - offset
        while left > 0:
            b = f.read(min(left, 16 * MiB))
            if not b:
                break
            h.update(b)
            left -= len(b)
    return h.hexdigest()


def content_digest(path):
    """sha256 over (offset, bytes) of every non-zero 64 KiB chunk: a file's content, whether its zeros are holes or
    written. Holes are skipped with SEEK_DATA, so a sparse disk image hashes fast."""
    size = os.path.getsize(path)
    h = hashlib.sha256(struct.pack("<Q", size))
    fd = os.open(path, os.O_RDONLY)
    try:
        pos = 0
        while pos < size:
            try:
                pos = os.lseek(fd, pos, os.SEEK_DATA)
            except OSError:
                break
            hole = os.lseek(fd, pos, os.SEEK_HOLE)
            p = pos - pos % 65536
            while p < hole:
                b = os.pread(fd, 65536, p)
                if not b:
                    break
                if b.strip(b"\0"):
                    h.update(struct.pack("<Q", p) + b)
                p += 65536
            pos = max(hole, p)
    finally:
        os.close(fd)
    return h.hexdigest()


def check(case, what, ok, detail=""):
    results["cases"].setdefault(case, []).append({"check": what, "ok": bool(ok), "detail": str(detail)[:300]})
    print(f"[{'PASS' if ok else 'FAIL'}] {case}: {what} {('- ' + str(detail)[:200]) if detail and not ok else ''}",
          flush=True)


def write_sys(root, rel, value):
    p = os.path.join(root, rel.lstrip("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(f"{value}\n")


def make_root(run, name, stick_img, target_img, target_serial="internal0", mounted_target=False, power=None,
              firmware_fb=None, sector=512, files=None):
    """A fixture root: sysfs for a USB stick (sda) and an NVMe disk (nvme0n1); /dev/block links to the images.
    power: {supply: {attribute: value}} under /sys/class/power_supply (none by default, like a VM).
    firmware_fb: (vendor, device) of a graphics chip with no driver, whose picture the firmware's framebuffer
    device (efi-framebuffer.0, bound to efidrm) shows as card0 with its one connector: the basic display.
    sector: the NVMe disk's logical sector size. files: {path below the root: content} for anything else."""
    root = f"{run}/roots/{name}"
    shutil.rmtree(root, ignore_errors=True)
    usb = "sys/devices/pci0000:00/0000:00:14.0/usb3/3-1"
    scsi = f"{usb}/3-1:1.0/host0/target0:0:0/0:0:0:0"
    sda = f"{scsi}/block/sda"
    write_sys(root, f"{usb}/idVendor", "46f4")
    write_sys(root, f"{usb}/serial", "1-0000:00:14.0-1")
    write_sys(root, f"{scsi}/vendor", "QEMU    ")
    write_sys(root, f"{scsi}/model", "QEMU HARDDISK   ")
    write_sys(root, f"{sda}/size", os.path.getsize(stick_img) // 512)
    write_sys(root, f"{sda}/removable", 1)
    write_sys(root, f"{sda}/ro", 0)
    write_sys(root, f"{sda}/queue/logical_block_size", 512)
    write_sys(root, f"{sda}/queue/rotational", 0)
    os.makedirs(f"{root}/{sda}/holders", exist_ok=True)
    os.symlink("../../../0:0:0:0", f"{root}/{sda}/device")
    open(f"{root}/{sda}/holders/dm-0", "w").close()  # Android's super and /data sit on the stick
    nvme = "sys/devices/pci0000:00/0000:00:04.0/nvme/nvme0"
    n0 = f"{nvme}/nvme0n1"
    write_sys(root, f"{nvme}/model", "QEMU NVMe Ctrl                          ")
    write_sys(root, f"{nvme}/serial", f"{target_serial}          ")
    write_sys(root, f"{n0}/size", os.path.getsize(target_img) // 512)
    write_sys(root, f"{n0}/removable", 0)
    write_sys(root, f"{n0}/ro", 0)
    write_sys(root, f"{n0}/wwid", "nvme.1b36-696e7465726e616c30-51454d55204e564d65204374726c-00000001")
    write_sys(root, f"{n0}/queue/logical_block_size", sector)
    write_sys(root, f"{n0}/queue/rotational", 0)
    os.makedirs(f"{root}/{n0}/holders", exist_ok=True)
    os.symlink("../../nvme0", f"{root}/{n0}/device")
    if mounted_target:
        os.makedirs(f"{root}/{n0}/nvme0n1p3/holders", exist_ok=True)
        open(f"{root}/{n0}/nvme0n1p3/holders/dm-3", "w").close()
    os.makedirs(f"{root}/sys/block", exist_ok=True)
    os.symlink(f"../../{sda}", f"{root}/sys/block/sda")
    os.symlink(f"../../{n0}", f"{root}/sys/block/nvme0n1")
    os.makedirs(f"{root}/dev/block", exist_ok=True)
    os.symlink(os.path.abspath(stick_img), f"{root}/dev/block/sda")
    os.symlink(os.path.abspath(target_img), f"{root}/dev/block/nvme0n1")
    write_sys(root, "proc/self/mounts", "/dev/block/dm-5 /data f2fs rw 0 0\n/dev/block/sda7 /metadata ext4 rw 0 0")
    write_sys(root, "proc/swaps", "Filename Type Size Used Priority")
    for n, attrs in (power or {}).items():
        for k, v in attrs.items():
            write_sys(root, f"sys/class/power_supply/{n}/{k}", v)
    if firmware_fb:
        chip = "sys/devices/pci0000:00/0000:00:02.0"
        write_sys(root, f"{chip}/vendor", f"0x{firmware_fb[0]:04x}")
        write_sys(root, f"{chip}/device", f"0x{firmware_fb[1]:04x}")
        os.makedirs(f"{root}/{chip}/efi-framebuffer.0/drm/card0", exist_ok=True)
        os.makedirs(f"{root}/sys/bus/platform/drivers/efi-framebuffer", exist_ok=True)
        os.symlink("../../../bus/platform/drivers/efi-framebuffer", f"{root}/{chip}/efi-framebuffer.0/driver")
        os.makedirs(f"{root}/sys/class/drm", exist_ok=True)
        os.symlink(f"../../../{chip}/efi-framebuffer.0/drm/card0", f"{root}/sys/class/drm/card0")
        os.symlink("../../../efi-framebuffer.0", f"{root}/{chip}/efi-framebuffer.0/drm/card0/device")
        conn = f"{chip}/efi-framebuffer.0/drm/card0/card0-Unknown-1"
        write_sys(root, f"{conn}/status", "connected")
        write_sys(root, f"{conn}/modes", "1280x800")
        os.symlink(f"../../../{conn}", f"{root}/sys/class/drm/card0-Unknown-1")
    for rel, value in (files or {}).items():
        write_sys(root, rel, value)
    return root


@contextlib.contextmanager
def unreadable(root, *rels):
    """The files or directories rels below root, with no permission to read them (as SELinux does on Android) for the
    length of the block. The tests do not run as root, so the engine's reads fail with EACCES."""
    paths = [os.path.join(root, r.lstrip("/")) for r in rels]
    modes = [os.stat(p).st_mode & 0o7777 for p in paths]
    for p in paths:
        os.chmod(p, 0)
    try:
        yield
    finally:
        for p, m in zip(paths, modes):
            os.chmod(p, m)


EFI_GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"


def guid_bytes(s):
    b = bytes.fromhex(s.replace("-", ""))
    return b[3::-1] + b[5:3:-1] + b[7:5:-1] + b[8:]


def ucs2(s):
    return s.encode("utf-16-le") + b"\0\0"


def load_option(desc, partnum, start, size, guid, path):
    hd = bytes([4, 1, 42, 0]) + struct.pack("<IQQ", partnum, start, size) + guid_bytes(guid) + bytes([2, 2])
    fp = ucs2(path)
    dp = hd + bytes([4, 4]) + struct.pack("<H", 4 + len(fp)) + fp + bytes([0x7F, 0xFF, 4, 0])
    return struct.pack("<IH", 1, len(dp)) + ucs2(desc) + dp


def efi_write(d, name, data, attrs=7):
    os.makedirs(d, exist_ok=True)
    open(f"{d}/{name}-{EFI_GLOBAL}", "wb").write(struct.pack("<I", attrs) + data)


def efi_read(d, name):
    p = f"{d}/{name}-{EFI_GLOBAL}"
    return open(p, "rb").read() if os.path.exists(p) else None


def efi_parse(raw):
    """A Boot#### variable as efivarfs shows it: attributes, then EFI_LOAD_OPTION."""
    attrs, opt = struct.unpack_from("<I", raw)[0], raw[4:]
    oattrs, dplen = struct.unpack_from("<IH", opt)
    i, desc = 6, ""
    while opt[i:i + 2] != b"\0\0":
        desc += opt[i:i + 2].decode("utf-16-le")
        i += 2
    i += 2
    dp, out = opt[i:i + dplen], {"attrs": attrs, "active": bool(oattrs & 1), "desc": desc}
    j = 0
    while j + 4 <= len(dp):
        t, st, ln = dp[j], dp[j + 1], struct.unpack_from("<H", dp, j + 2)[0]
        if t == 4 and st == 1:
            pn, s, sz = struct.unpack_from("<IQQ", dp, j + 4)
            g = dp[j + 24:j + 40]
            gs = (g[3::-1] + g[5:3:-1] + g[7:5:-1] + g[8:]).hex()
            out.update(partition=pn, start=s, size=sz,
                       guid=f"{gs[:8]}-{gs[8:12]}-{gs[12:16]}-{gs[16:20]}-{gs[20:]}", gpt=dp[j + 40] == 2)
        elif t == 4 and st == 4:
            out["path"] = dp[j + 4:j + ln].decode("utf-16-le").rstrip("\0")
        elif t == 0x7F:
            break
        j += ln
    return out


def efi_dir_digest(d):
    h = hashlib.sha256()
    for f in sorted(os.listdir(d)):
        h.update(f.encode() + open(f"{d}/{f}", "rb").read())
    return h.hexdigest()


class Engine:
    def __init__(self, binary, root, uuid, out, efivars=None, tag=""):
        self.binary, self.root, self.uuid, self.out = binary, root, uuid, out
        self.efivars, self.tag = efivars, tag  # tag: in front of the names of this engine's files in out
        os.makedirs(out, exist_ok=True)
        self.n = 0

    def run(self, *args, env=None):
        self.n += 1
        e = dict(os.environ)
        e.pop("OPENBOOK_INSTALL_ERASE", None)
        e.update(env or {})
        g = ["--efivars", self.efivars] if self.efivars else []
        r = sh(self.binary, "--root", self.root, "--boot-part-uuid", self.uuid, *g, *args, env=e)
        tag = f"{self.tag}{self.n:02d}-{args[0]}"
        open(f"{self.out}/{tag}.stdout.json", "w").write(r.stdout)
        open(f"{self.out}/{tag}.stderr.log", "w").write(r.stderr)
        try:
            j = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
        except ValueError:
            j = {"unparsable": r.stdout[-300:]}
        return r.returncode, j, r


class Daemon:
    """openbook-install daemon on a socket of its own, spoken to as the app does (PROTOCOL.md): one JSON object per
    line. Every message received is kept in OUT/messages.log; the daemon's own log is OUT/installd.log."""

    def __init__(self, binary, root, uuid, out):
        os.makedirs(out, exist_ok=True)
        self.dir = tempfile.mkdtemp(prefix="obd")  # a short path: a socket's name is at most 107 bytes
        self.path = f"{self.dir}/s"
        e = dict(os.environ)
        e.pop("OPENBOOK_INSTALL_ERASE", None)
        self.err = open(f"{out}/installd.stderr.log", "w")
        self.p = subprocess.Popen([binary, "--root", root, "--boot-part-uuid", uuid, "--log", f"{out}/installd.log",
                                   "daemon", "--socket", self.path], stdout=subprocess.DEVNULL, stderr=self.err, env=e)
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        for _ in range(200):
            try:
                self.s.connect(self.path)
                break
            except OSError:
                time.sleep(0.05)
        self.buf, self.stash, self.id = b"", [], 0
        self.log = open(f"{out}/messages.log", "w")

    def send(self, *requests, raw_utf8=False):
        """Send requests (each a dict with "cmd") in one write, so the daemon handles them back to back; their ids."""
        ids, data = [], b""
        for q in requests:
            self.id += 1
            ids.append(self.id)
            data += (json.dumps({"id": self.id, **q}, ensure_ascii=not raw_utf8) + "\n").encode()
        self.s.sendall(data)
        return ids

    def _recv(self, timeout):
        end = time.time() + timeout
        while b"\n" not in self.buf:
            left = end - time.time()
            if left <= 0 or not select.select([self.s], [], [], left)[0]:
                return None
            d = self.s.recv(65536)
            if not d:
                return None
            self.buf += d
        line, self.buf = self.buf.split(b"\n", 1)
        self.log.write(line.decode() + "\n")
        self.log.flush()
        return json.loads(line)

    def final(self, rid, timeout=60):
        """Request rid's final message (the one with "ok"). Events and other requests' messages stay in the stash."""
        end = time.time() + timeout
        while True:
            for i, m in enumerate(self.stash):
                if m.get("id") == rid and "ok" in m and "event" not in m:
                    return self.stash.pop(i)
            m = self._recv(end - time.time())
            if m is None:
                return {"no_reply": True}
            self.stash.append(m)

    def ask(self, cmd, timeout=60, raw_utf8=False, **kw):
        return self.final(self.send({"cmd": cmd, **kw}, raw_utf8=raw_utf8)[0], timeout)

    def events(self, rid):
        return [m for m in self.stash if m.get("id") == rid and "event" in m]

    def close(self):
        self.s.close()
        self.p.terminate()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()
        self.err.close()
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)


def gpt_list(img):
    p = sh("sgdisk", "-p", img).stdout
    return {m.group(6): (int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(5)) for m in
            re.finditer(r"^\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+ \S+)\s+(\S+)\s+(\S+)$", p, re.M)}


def gpt_read(img, sector):
    """The GPT of the image file img, read here for the given sector size (sgdisk reads an image file with
    512-byte sectors only): both headers, whether each one's own CRC32 and its entry array's hold, and the
    primary's partitions as (name, first LBA, last LBA)."""
    sectors = os.path.getsize(img) // sector
    out = {"sectors": sectors, "parts": []}
    with open(img, "rb") as f:
        for which, lba in (("primary", 1), ("backup", sectors - 1)):
            f.seek(lba * sector)
            b = f.read(sector)
            sig, _, hs, crc, _, my, alt, first, last = struct.unpack_from("<8sIIIIQQQQ", b)
            elba, n, es, ecrc = struct.unpack_from("<QIII", b, 72)
            e = b""
            if sig == b"EFI PART" and 92 <= hs <= sector and n * es <= MiB:
                f.seek(elba * sector)
                e = f.read(n * es)
            out[which] = {"ok": bool(e) and zlib.crc32(b[:16] + bytes(4) + b[20:hs]) == crc and zlib.crc32(e) == ecrc,
                          "my": my, "alt": alt, "first": first, "last": last, "entries_lba": elba,
                          "entry_sectors": -(-n * es // sector) if e else 0, "entries": e}
            if which == "primary":
                for i in range(0, len(e), es or 1):
                    if e[i:i + 16] != bytes(16):
                        a, z = struct.unpack_from("<QQ", e, i + 32)
                        out["parts"].append((e[i + 56:i + 128].decode("utf-16-le").rstrip("\0"), a, z))
    return out


def esp_get(img, off, path, dest):
    return sh("mcopy", "-n", "-o", "-i", f"{img}@@{off}", f"::{path}", dest).returncode == 0


def esp_ls(img, off, d):
    return sh("mdir", "-b", "-i", f"{img}@@{off}", f"::{d}").stdout.split()


def layout_span(inst, shared_esp):
    """What the installed layout takes, worked out here from the stick's install data and not by the engine: our
    boot partition, every partition at its size, and the allocation for user data (the last one, the rest)."""
    parts = inst["partitions"]
    assert parts[-1]["mib"] == 0 and all(p["mib"] > 0 for p in parts[:-1]), parts
    boot = inst["xbootldr_mib" if shared_esp else "esp_mib"]
    return (boot + sum(p["mib"] for p in parts) + USERDATA_MIB) * MiB


def whole_need(inst, sector):
    """The smallest whole disk: the first MiB, the layout, and the backup GPT (its header and a 128-entry array)."""
    return MiB + layout_span(inst, False) + sector + -(-16384 // sector) * sector


def windows_disk(path, work, size, data="+200G", recovery="+800M"):
    """A Windows-like GPT disk in the sparse file path: an ESP (260 MiB, FAT32, with Windows' loader and the fallback
    path), an MSR, an NTFS data partition and, with recovery, a recovery partition after it. Returns the file that
    stands in for both loaders, the partitions' start sectors, and `sgdisk -p`'s text."""
    os.makedirs(work, exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    with open(path, "wb") as f:
        f.truncate(size)
    wes = f"{work}/win-esp.img"
    if os.path.exists(wes):
        os.remove(wes)
    sh("mkfs.fat", "-F", "32", "-n", "SYSTEM", "-C", wes, str(260 * 1024))
    for d in ("::/EFI", "::/EFI/Microsoft", "::/EFI/Microsoft/Boot", "::/EFI/BOOT"):
        sh("mmd", "-i", wes, d)
    fake = f"{work}/bootmgfw.efi"
    open(fake, "wb").write(os.urandom(150000))
    sh("mcopy", "-i", wes, fake, "::/EFI/Microsoft/Boot/bootmgfw.efi")
    sh("mcopy", "-i", wes, fake, "::/EFI/BOOT/BOOTX64.EFI")
    rec = ["-n", f"4:0:{recovery}", "-t", "4:2700", "-c", "4:"] if recovery else []
    sh("sgdisk", "-n", "1:2048:+260M", "-t", "1:ef00", "-c", "1:EFI system partition",
       "-n", "2:0:+16M", "-t", "2:0c01", "-c", "2:Microsoft reserved partition",
       "-n", f"3:0:{data}", "-t", "3:0700", "-c", "3:Basic data partition", *rec, path)
    with open(path, "r+b") as f:  # the ESP is partition 1 at sector 2048
        f.seek(2048 * 512)
        f.write(open(wes, "rb").read())
    pw = sh("sgdisk", "-p", path).stdout
    starts = [int(m.group(1)) for m in re.finditer(r"^\s+\d+\s+(\d+)\s+\d+", pw, re.M)]
    with open(path, "r+b") as f:  # an NTFS boot sector on partition 3
        f.seek(starts[2] * 512 + 3)
        f.write(b"NTFS    ")
    return fake, starts, pw


def check_whole_install(case, out, t, plan_j, inst, stick, meta, stick_sha_parts, stick_logs_before):
    """A whole-disk install of plan_j on the image t, checked from outside the engine: the GPT, the ESP and its
    files, super's metadata and logical partitions, the copied and the blank partitions, and the reports."""
    esp = next(p for p in meta["partitions"] if p["name"] == "EFI")
    v = sh("sgdisk", "-v", t).stdout
    check(case, "GPT valid (sgdisk -v)", "No problems found" in v, v[-200:])
    gl = gpt_list(t)
    check(case, "13 partitions as planned", list(gl) == [p["name"] for p in plan_j["partitions"]], list(gl))
    planned = {p["name"]: p for p in plan_j["partitions"]}
    check(case, "partition offsets as planned",
          all(gl[n][1] * 512 == planned[n]["start"] and (gl[n][2] + 1) * 512 == planned[n]["start"] + planned[n]["bytes"]
              for n in gl))
    pu = sh("sgdisk", "-i", "1", t).stdout
    check(case, "ESP PARTUUID is the bootconfig's boot_part_uuid",
          planned["EFI"]["partuuid"].upper() in pu, re.search(r"unique GUID: (\S+)", pu))
    eoff = planned["EFI"]["start"]
    espimg = f"{out}/esp.img"
    sh("dd", f"if={t}", f"of={espimg}", "bs=1M", f"skip={eoff // MiB}", f"count={planned['EFI']['bytes'] // MiB}",
       "status=none")
    fs = sh("fsck.fat", "-n", espimg)
    check(case, "ESP passes fsck.fat", fs.returncode == 0, fs.stdout[-200:] + fs.stderr[-200:])
    ok_files = []
    for f in plan_j["files"]:
        dest = f"{out}/esp/{f['path']}"
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        got = esp_get(espimg, 0, f["path"], dest) and sha_file(dest) == f["sha256"]
        ok_files.append((f["path"], got))
    check(case, "every ESP file read by mtools matches the plan", all(x for _, x in ok_files), ok_files)
    entry = open(f"{out}/esp/loader/entries/openbook-a.conf").read() if os.path.exists(
        f"{out}/esp/loader/entries/openbook-a.conf") else ""
    check(case, "loader entry: kernel, three initrds with bootconfig last, vendor cmdline",
          "linux /openbook/a/kernel" in entry and entry.find("vendor_ramdisk") < entry.find("bootconfig.img") and
          "options " in entry, entry.replace("\n", " | "))
    bcf = f"{out}/esp/openbook/a/bootconfig.img"
    bc = open(bcf, "rb").read() if os.path.exists(bcf) else b""
    bctext = bc[:bc.find(b"\0")].decode() if bc else ""
    check(case, "bootconfig: the new ESP's PARTUUID, a new serial, no live flags, locale",
          f"androidboot.boot_part_uuid = {planned['EFI']['partuuid']}" in bctext and
          "androidboot.openbook.live" not in bctext and "androidboot.openbook.locale = en-US" in bctext and
          f"androidboot.serialno = {plan_j['seeds']['serialno']}" in bctext and bc.endswith(b"#BOOTCONFIG\n"), bctext)
    bcpy = sh("python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "bootconfig.py"), "show", bcf)
    check(case, "bootconfig trailer checks out (bootconfig.py show)", bcpy.returncode == 0, bcpy.stderr)
    # super: metadata for 12 GiB, extents
    sp = planned["super"]
    head = f"{out}/super-head.img"
    sh("dd", f"if={t}", f"of={head}", "bs=1M", f"skip={sp['start'] // MiB}", "count=1", "status=none")
    os.truncate(head, sp["bytes"])
    lp = sh(f"{HOST_TOOLS}/lpdump", head)
    open(f"{out}/lpdump.txt", "w").write(lp.stdout + lp.stderr)
    ext = {e["name"]: e for e in inst["super"]["extents"]}
    got_ext = {m.group(2): int(m.group(1)) for m in re.finditer(r"super: (\d+) \.\. \d+: (\S+) \(", lp.stdout)}
    check(case, "lpdump: super metadata for 12 GiB, virtual A/B, every logical partition at its offset",
          lp.returncode == 0 and "virtual_ab_device" in lp.stdout and
          all(got_ext.get(n) == e["dst"] // 512 for n, e in ext.items()), {n: got_ext.get(n) for n in ext})
    sizes_ok = all(sha_file(t, e["bytes"], sp["start"] + e["dst"]) == e["sha256"] for e in ext.values())
    check(case, "every logical partition's bytes match the product image (sha256)", sizes_ok)
    copies = {p["name"]: p for p in plan_j["partitions"] if p["content"] == "copy"}
    check(case, "boot_a, init_boot_a, vendor_boot_a, vbmeta_a match the stick (sha256)",
          all(sha_file(t, p["source_bytes"], p["start"]) == p["sha256"] for p in copies.values()), list(copies))
    with open(t, "rb") as f:
        heads = {}
        for n in ("userdata", "metadata", "misc", "boot_b"):
            f.seek(planned[n]["start"])
            heads[n] = f.read(MiB).count(0) == MiB
    check(case, "metadata, userdata, misc and slot B start blank (Android formats them on first boot)",
          all(heads.values()), heads)
    rep = [x for x in sh("mdir", "-b", "-i", espimg, "::/openbook/logs").stdout.split() if x.endswith(".json")]
    check(case, "install report on the new ESP", bool(rep), rep)
    srep = [x for x in esp_ls(stick, esp["start"] * 512, "/openbook/logs")
            if "install-" in x and x not in stick_logs_before]
    check(case, "this install's report and log on the stick (S6)", len(srep) == 2, srep)
    stick_esp = f"{out}/stick-esp.img"
    sh("dd", f"if={stick}", f"of={stick_esp}", "bs=1M", f"skip={esp['start'] * 512 // MiB}",
       f"count={esp['sectors'] * 512 // MiB}", "status=none")
    fs2 = sh("fsck.fat", "-n", stick_esp)
    check(case, "the stick's ESP still passes fsck.fat after the report", fs2.returncode == 0, fs2.stdout[-200:])
    os.remove(stick_esp)
    now = {p["name"]: sha_file(stick, p["sectors"] * 512, p["start"] * 512) for p in meta["partitions"] if p["name"] != "EFI"}
    check(case, "the stick's other partitions are unchanged", now == stick_sha_parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--run", required=True)
    a = ap.parse_args()
    run = os.path.abspath(a.run)
    os.makedirs(run, exist_ok=True)
    meta = json.load(open(a.image + ".json"))
    uuid = meta["esp_partuuid"]
    stick = f"{run}/stick.img"
    shutil.copyfile(a.image, stick) if not os.path.exists(stick) else None
    stick_sha_parts = {p["name"]: sha_file(stick, p["sectors"] * 512, p["start"] * 512) for p in meta["partitions"]
                       if p["name"] != "EFI"}
    esp = next(p for p in meta["partitions"] if p["name"] == "EFI")
    esp_off = esp["start"] * 512
    sh("mcopy", "-n", "-o", "-i", f"{stick}@@{esp_off}", "::/openbook/MANIFEST.json", f"{run}/MANIFEST.json")
    man = json.load(open(f"{run}/MANIFEST.json"))
    inst = man["install"]
    scratch = [stick]  # image files of this run, removed at its end

    def blank(name, size):
        p = f"{run}/{name}.img"
        if os.path.exists(p):
            os.remove(p)
        with open(p, "wb") as f:
            f.truncate(size)
        scratch.append(p)
        return p

    def stick_logs():
        return set(esp_ls(stick, esp_off, "/openbook/logs"))

    def erase(by):
        return {"OPENBOOK_INSTALL_ERASE": f"/dev/disk/by-id/{by}"}

    # ---------------------------------------------------------------- disks, plan, refusals
    t = blank("target", 64 * GiB)
    # The firmware's variables before the install: another OS's entry and a USB entry, in that boot order.
    efiv = f"{run}/efivars-main"
    shutil.rmtree(efiv, ignore_errors=True)
    old_guid = "0d9b5c11-6c5f-4c8e-9a8b-1e2f3a4b5c6d"
    efi_write(efiv, "Boot0000", load_option("Windows Boot Manager", 1, 2048, 532480, old_guid,
                                          "\\EFI\\Microsoft\\Boot\\bootmgfw.efi"))
    efi_write(efiv, "Boot0001", struct.pack("<IH", 1, 4) + ucs2("UEFI QEMU HARDDISK") + bytes([0x7F, 0xFF, 4, 0]))
    efi_write(efiv, "BootOrder", struct.pack("<HH", 0, 1))
    ev_before = {n: efi_read(efiv, n) for n in ("Boot0000", "Boot0001")}
    E = Engine(a.engine, make_root(run, "main", stick, t), uuid, f"{run}/plan", efivars=efiv)
    rc, j, _ = E.run("disks")
    disks = {d["name"]: d for d in j.get("disks", [])}
    check("disks", "two disks found, the stick by its USB by-id", set(disks) == {"sda", "nvme0n1"} and
          disks["sda"]["by_id"].startswith("usb-QEMU_QEMU_HARDDISK_1-0000:00:14.0-1-0:0"), list(disks))
    check("disks", "the stick is the boot disk and not a target (S1)", disks.get("sda", {}).get("boot_disk") and
          disks["sda"]["layouts"]["whole"]["why"] == "boot_disk")
    nv = disks.get("nvme0n1", {})
    check("disks", "the NVMe disk: by-id nvme-QEMU_NVMe_Ctrl_internal0", nv.get("by_id") == "nvme-QEMU_NVMe_Ctrl_internal0",
          nv.get("by_id"))
    lay = nv.get("layouts", {})
    check("disks", "blank NVMe: whole ok, alongside refused (no GPT)", lay.get("whole", {}).get("ok")
          and lay["alongside"]["why"] == "no_gpt", lay)
    check("disks", "install source found on the stick", (j.get("source") or {}).get("ok"), j.get("source"))
    check("disks", "whole: need_bytes is the smallest disk for this stick's layout, have_bytes the disk's size",
          lay.get("whole", {}).get("need_bytes") == whole_need(inst, 512) and lay["whole"].get("have_bytes") == 64 * GiB,
          [lay.get("whole"), whole_need(inst, 512)])
    check("disks", "alongside: need_bytes is the layout with its own ESP, have_bytes 0 (no free extent without a GPT)",
          lay.get("alongside", {}).get("need_bytes") == layout_span(inst, False) and lay["alongside"].get("have_bytes") == 0,
          [lay.get("alongside"), layout_span(inst, False)])
    check("disks", "no minimum size beside the fit (no min_bytes)", nv and "min_bytes" not in nv, sorted(nv))

    # ---------------------------------------------------------------- hwinfo: facts, no verdict
    def hwinfo(engine):
        rc, j, _ = engine.run("hwinfo")
        hw = j.get("hw", {})
        return hw, {c["id"]: c for c in hw.get("components", [])}

    def said(comp, cid, state, detail=None):
        c = comp.get(cid, {})
        return c.get("state") == state and (detail is None or c.get("detail") == detail)

    hw, comp = hwinfo(E)
    check("hwinfo", "answers with schema openbook-hwinfo/2 and no verdict",
          hw.get("schema") == "openbook-hwinfo/2" and "verdict" not in hw, sorted(hw))
    check("hwinfo", "a fixture with no hardware files: every part looked for and not there is missing (not_found)",
          all(said(comp, c, "missing", "not_found") for c in ("cpu", "gpu", "display", "wifi", "touchpad", "audio")),
          comp)
    check("hwinfo", "the internal disk is storage; no battery, second GPU or sleep entry is made up",
          said(comp, "storage", "ready") and comp["storage"].get("value") == "QEMU NVMe Ctrl" and
          not {"battery", "dgpu", "sleep"} & set(comp), comp)
    # The basic display (ANAL-546): the only card is the firmware's framebuffer, on an NVIDIA chip with no driver.
    F = Engine(a.engine, make_root(run, "firmware-fb", stick, t, firmware_fb=(0x10de, 0x1c8c)), uuid, f"{run}/firmware-fb")
    hw, comp = hwinfo(F)
    gfx, panel = comp.get("gpu", {}), comp.get("display", {})
    check("hwinfo", "the firmware's framebuffer is a limited display, not a GPU with a driver",
          gfx.get("state") == "limited" and gfx.get("detail") == "firmware_display" and
          gfx.get("value") == "NVIDIA GPU 10de:1c8c", gfx)
    check("hwinfo", "its screen is reported as a fact, with no verdict on the PC",
          panel.get("state") == "ready" and panel.get("value") == "1280 × 800" and "verdict" not in hw,
          [panel, sorted(hw)])
    # Sources that are there: a PC with a keyboard only, no sound card, a monitor output with nothing on it, wired
    # network only and a charger without a battery. Then the same sources without permission to read them.
    some = {
        "proc/cpuinfo": "processor\t: 0\nmodel name\t: Test CPU 9000\ncpu cores\t: 1\n",
        "proc/meminfo": "MemTotal:       16000000 kB",
        "proc/bus/input/devices": 'I: Bus=0011 Vendor=0001 Product=0001 Version=ab41\nN: Name="AT Translated Set 2 '
                                  'keyboard"\nB: PROP=0\nB: EV=120013\n',
        "proc/asound/cards": "--- no soundcards ---",
        "sys/class/drm/card0-HDMI-A-1/status": "disconnected",
        "sys/class/net/eth0/address": "52:54:00:12:34:56",
        "sys/power/mem_sleep": "[s2idle] deep",
    }
    mains = {"ACAD": {"type": "Mains", "online": 1}}
    rs = make_root(run, "hw-none", stick, t, power=mains, files=some)
    hw, comp = hwinfo(Engine(a.engine, rs, uuid, f"{run}/hwinfo"))
    check("hwinfo", "readable sources with nothing in them: display, wifi, touchpad and audio are missing (not_found)",
          all(said(comp, c, "missing", "not_found") for c in ("display", "wifi", "touchpad", "audio")) and
          said(comp, "cpu", "ready") and comp["cpu"].get("value") == "Test CPU 9000", comp)
    check("hwinfo", "a charger and no battery: no battery entry; a model with no measured entry: no sleep entry",
          not {"battery", "sleep"} & set(comp) and (hw.get("machine") or {}).get("ram_bytes") == 16000000 * 1024, comp)
    check("hwinfo", "no state \"new\" and no detail \"untested_model\"",
          not any(c.get("state") == "new" or c.get("detail") == "untested_model" for c in comp.values()), comp)
    with unreadable(rs, "proc/cpuinfo", "proc/bus/input/devices", "proc/asound/cards",
                    "sys/class/drm/card0-HDMI-A-1/status", "sys/class/net", "sys/class/power_supply/ACAD/type"):
        hw, comp = hwinfo(Engine(a.engine, rs, uuid, f"{run}/hwinfo-unreadable"))
    check("hwinfo", "the same sources unreadable: cpu, display, wifi, touchpad, audio and battery are unknown "
                    "(not_readable), none of them missing",
          all(said(comp, c, "unknown", "not_readable") for c in ("cpu", "display", "wifi", "touchpad", "audio", "battery")),
          comp)
    check("hwinfo", "graphics: the DRM cards were listed and none is there, so missing stays missing",
          said(comp, "gpu", "missing", "not_found"), comp.get("gpu"))
    rd = make_root(run, "hw-nodirs", stick, t, files={"sys/class/drm/version": "drm 1.1.0 20060810",
                                                      "sys/bus/pci/devices/0000:00:02.0/class": "0x030000"})
    with unreadable(rd, "sys/class/drm", "sys/bus/pci/devices"):
        hw, comp = hwinfo(Engine(a.engine, rd, uuid, f"{run}/hwinfo-nodirs"))
    check("hwinfo", "neither the PCI devices nor the DRM cards can be listed: graphics and display are unknown",
          said(comp, "gpu", "unknown", "not_readable") and said(comp, "display", "unknown", "not_readable"), comp)
    # The G14: its measured sleep entry, with this boot's mode; its second GPU, known from the model; Wi-Fi as found.
    g14 = {"sys/class/dmi/id/board_name": "GA403WR", "sys/power/mem_sleep": "[s2idle]",
           "sys/class/net/wlan0/wireless/.keep": "", "proc/asound/cards":
           " 0 [Generic        ]: HDA-Intel - HD-Audio Generic\n                      HD-Audio Generic at 0xdc5c8000"}
    hw, comp = hwinfo(Engine(a.engine, make_root(run, "hw-g14", stick, t, files=g14), uuid, f"{run}/hwinfo-g14"))
    check("hwinfo", "GA403WR: sleep is the measured entry (limited, s0i3_not_reached) with this boot's mode",
          said(comp, "sleep", "limited", "s0i3_not_reached") and comp["sleep"].get("value") == "s2idle", comp.get("sleep"))
    check("hwinfo", "GA403WR: the second GPU is off (powered_down); Wi-Fi and audio are reported as found, not as new",
          said(comp, "dgpu", "off", "powered_down") and said(comp, "wifi", "ready") and said(comp, "audio", "ready"),
          [comp.get(c) for c in ("dgpu", "wifi", "audio")])

    before = content_digest(t)
    target = "nvme-QEMU_NVMe_Ctrl_internal0"
    plan = f"{run}/plan/plan-whole.json"
    ev_digest = efi_dir_digest(efiv)
    rc, j, _ = E.run("plan", "--target", f"/dev/disk/by-id/{target}", "--layout", "whole", "--locale", "en-US",
                     "--keyboard", "us", "--set-default", "--out", plan)
    check("plan", "plan succeeds", rc == 0 and j.get("plan_sha256"), j.get("error"))
    check("nvram", "plan: a firmware entry is planned and goes first (consent given)",
          (j.get("boot") or {}).get("nvram") == "planned" and j["boot"].get("boot_order") == "first" and
          "nvram_unavailable" not in j.get("warnings", []), j.get("boot"))
    check("nvram", "plan: the firmware's variables were only read", efi_dir_digest(efiv) == ev_digest)
    ops = [o["op"] for o in j.get("operations", [])]
    check("plan", "operations listed in order (check, recheck, wipe, copies, super, format, files, table, verify, "
                  "activate, nvram, report)", ops[:3] == ["check_source", "recheck", "wipe_table"] and
          ops[-3:] == ["activate", "nvram", "report"] and "super" in ops and "write_table" in ops, ops)
    names = [p["name"] for p in j.get("partitions", [])]
    check("plan", "whole-disk layout (docs/installer.md 3.2)", names == ["EFI", "misc", "boot_a", "boot_b", "init_boot_a",
          "init_boot_b", "vendor_boot_a", "vendor_boot_b", "vbmeta_a", "vbmeta_b", "metadata", "super", "userdata"], names)
    tg = (j.get("target") or {})
    check("plan", "the plan names the disk by id, model, serial and size, and carries no text to type",
          tg.get("by_id") == target and tg.get("model") == "QEMU NVMe Ctrl" and tg.get("serial") == "internal0" and
          tg.get("size_bytes") == 64 * GiB and "confirm_text" not in j, [tg, "confirm_text" in j])
    check("plan", "the target was only read (content unchanged)", content_digest(t) == before)
    plan_j = j

    # refusals
    rc, j, _ = E.run("apply", "--plan", plan, "--confirm-disk", f"/dev/disk/by-id/{target}")
    check("refuse-no-env", "without OPENBOOK_INSTALL_ERASE: refused", rc != 0 and j.get("code") == "confirm_mismatch",
          j.get("code"))
    rc, j, _ = E.run("apply", "--plan", plan, "--confirm-disk", "/dev/disk/by-id/nvme-OTHER",
                     env={"OPENBOOK_INSTALL_ERASE": "/dev/disk/by-id/nvme-OTHER"})
    check("refuse-wrong-disk", "a different disk named: refused", rc != 0 and j.get("code") == "confirm_mismatch")
    check("refuse-wrong-disk", "target unchanged", content_digest(t) == before)
    rc, j, _ = E.run("plan", "--target", disks["sda"]["by_id"], "--layout", "whole")
    check("refuse-boot-disk", "planning onto the stick: refused (not_eligible, why boot_disk)",
          rc != 0 and j.get("code") == "not_eligible" and j.get("why") == "boot_disk" and j.get("error") == "boot_disk", j)
    Em = Engine(a.engine, make_root(run, "mounted", stick, t, mounted_target=True), uuid, f"{run}/refuse-mounted")
    rc, j, _ = Em.run("plan", "--target", target, "--layout", "whole")
    check("refuse-mounted", "a disk with a partition in use: refused (not_eligible, why mounted)",
          rc != 0 and j.get("code") == "not_eligible" and j.get("why") == "mounted", j)
    # the disk changes after the plan
    changed = blank("changed", 64 * GiB)
    Ec = Engine(a.engine, make_root(run, "changed", stick, changed, target_serial="chg0"), uuid, f"{run}/refuse-changed")
    pc = f"{run}/refuse-changed/plan.json"
    rc, j, _ = Ec.run("plan", "--target", "nvme-QEMU_NVMe_Ctrl_chg0", "--layout", "whole", "--out", pc)
    with open(changed, "r+b") as f:
        f.seek(512)
        f.write(b"EFI PART-not-really")
    ch_before = content_digest(changed)
    rc, j, _ = Ec.run("apply", "--plan", pc, "--confirm-disk", "/dev/disk/by-id/nvme-QEMU_NVMe_Ctrl_chg0",
                      env=erase("nvme-QEMU_NVMe_Ctrl_chg0"))
    check("refuse-changed", "the disk changed after the plan: refused (plan_changed, S4)",
          rc != 0 and j.get("code") == "plan_changed", j.get("code"))
    check("refuse-changed", "target unchanged", content_digest(changed) == ch_before)
    os.remove(changed)
    # a corrupted stick (S10)
    bad = f"{run}/stick-bad.img"
    shutil.copyfile(stick, bad)
    scratch.append(bad)
    sup = next(p for p in meta["partitions"] if p["name"] == "super")
    with open(bad, "r+b") as f:
        f.seek(sup["start"] * 512 + 300 * MiB)
        f.write(b"\xde\xad\xbe\xef")
    tb = blank("target-bad", 64 * GiB)
    Eb = Engine(a.engine, make_root(run, "bad", bad, tb, target_serial="bad0"), uuid, f"{run}/refuse-bad-stick")
    pb = f"{run}/refuse-bad-stick/plan.json"
    Eb.run("plan", "--target", "nvme-QEMU_NVMe_Ctrl_bad0", "--layout", "whole", "--out", pb)
    tb_before = content_digest(tb)
    rc, j, _ = Eb.run("apply", "--plan", pb, "--confirm-disk", "/dev/disk/by-id/nvme-QEMU_NVMe_Ctrl_bad0",
                      env=erase("nvme-QEMU_NVMe_Ctrl_bad0"))
    check("refuse-bad-stick", "a corrupted super on the stick: check_source fails (S10)",
          rc != 0 and j.get("failed_step") == "check_source", j.get("error"))
    check("refuse-bad-stick", "nothing written to the target", content_digest(tb) == tb_before)
    os.remove(bad)
    os.remove(tb)

    # ---------------------------------------------------------------- fit: the whole disk
    # The numbers come from the stick's install data, worked out here; nothing is a fixed total.
    def layouts_of(j):
        return next((d for d in j.get("disks", []) if d["name"] == "nvme0n1"), {}).get("layouts", {})

    def said_size(x, need, have):
        return x.get("need_bytes") == need and x.get("have_bytes") == have

    def refused_for_size(p, why, need, have):
        """A plan's refusal for fit: not_eligible, the reason, both numbers, and a sentence that names both."""
        return (p.get("code") == "not_eligible" and p.get("why") == why and said_size(p, need, have) and
                str(need) in p.get("error", "") and str(have) in p.get("error", ""))

    def part(p, name):
        return next((x for x in p.get("partitions", []) if x["name"] == name), {})

    span = layout_span(inst, False)
    need512 = whole_need(inst, 512)
    for sector in (512, 4096):
        need = whole_need(inst, sector)
        up = -(-need // MiB) * MiB  # the smallest disk of a whole number of MiB
        by = f"nvme-QEMU_NVMe_Ctrl_fit{sector}"
        for label, size, fits in (("what it needs", need, True), ("one sector less", need - sector, False),
                                  ("one MiB less", need - MiB, False), (f"{up // MiB} MiB", up, True),
                                  (f"{up // MiB - 1} MiB", up - MiB, False)):
            tf = blank("fit", size)
            Ef = Engine(a.engine, make_root(run, f"fit-{sector}", stick, tf, target_serial=f"fit{sector}", sector=sector),
                        uuid, f"{run}/fit-whole", tag=f"{sector}-{size}-")
            rc, j, _ = Ef.run("disks")
            w = layouts_of(j).get("whole", {})
            rc, p, _ = Ef.run("plan", "--target", by, "--layout", "whole")
            what = f"{sector}-byte sectors, a disk of {size} bytes ({label}; it needs {need})"
            if fits:
                ud = part(p, "userdata")
                check("fit-whole", f"{what}: the list and the plan accept it, and user data gets its {USERDATA_MIB} MiB",
                      w.get("ok") and said_size(w, need, size) and rc == 0 and
                      (p.get("target") or {}).get("sector_size") == sector and ud.get("bytes") == USERDATA_MIB * MiB and
                      ud.get("start", 0) + ud.get("bytes", 0) == MiB + span, [w, rc, p.get("error"), ud])
            else:
                check("fit-whole", f"{what}: the list refuses it (too_small) with both numbers",
                      w.get("ok") is False and w.get("why") == "too_small" and said_size(w, need, size), w)
                check("fit-whole", f"{what}: the plan refuses it (not_eligible, too_small) with both numbers, also in "
                                   "its sentence", rc != 0 and refused_for_size(p, "too_small", need, size), p)
                if sector == 512 and size == need - sector:  # the same refusal from the daemon, as the app gets it
                    D = Daemon(a.engine, Ef.root, uuid, f"{run}/fit-whole")
                    dw = layouts_of(D.ask("disks")).get("whole", {})
                    r = D.ask("plan", target=by, layout="whole")
                    D.close()
                    check("fit-whole", "the daemon's list and plan say the same: too_small, need_bytes, have_bytes",
                          dw.get("ok") is False and dw.get("why") == "too_small" and said_size(dw, need, size) and
                          r.get("ok") is False and refused_for_size(r, "too_small", need, size), [dw, r])
    # An install on a disk of exactly what it needs, checked from outside like "whole".
    tf = blank("fit", need512)
    by = "nvme-QEMU_NVMe_Ctrl_fit512"
    Ef = Engine(a.engine, make_root(run, "fit-512", stick, tf, target_serial="fit512"), uuid, f"{run}/fit-whole",
                tag="install-512-")
    pf = f"{run}/fit-whole/plan.json"
    rc, plan_f, _ = Ef.run("plan", "--target", by, "--layout", "whole", "--locale", "en-US", "--keyboard", "us",
                           "--out", pf)
    logs0 = stick_logs()
    rc, j, _ = Ef.run("apply", "--plan", pf, "--confirm-disk", f"/dev/disk/by-id/{by}", env=erase(by))
    check("fit-whole", f"a disk of exactly {need512} bytes: the install succeeds and verifies",
          rc == 0 and j.get("ok") and j.get("verified"), [j.get("code"), j.get("error")])
    if rc == 0:
        check_whole_install("fit-whole", f"{run}/fit-whole", tf, plan_f, inst, stick, meta, stick_sha_parts, logs0)
        ud = sh("sgdisk", "-i", "13", tf).stdout
        last = re.search(r"Last sector: (\d+)", ud)
        check("fit-whole", "on the disk, user data ends at the last sector before the backup GPT and is "
                           f"{USERDATA_MIB} MiB", last and int(last.group(1)) == need512 // 512 - 34 and
              f"Partition size: {USERDATA_MIB * MiB // 512} sectors" in ud, ud[-300:])
    os.remove(tf)
    # The same on 4096-byte sectors. sgdisk reads an image file with 512-byte sectors only, so the table is read here.
    need4k = whole_need(inst, 4096)
    tf = blank("fit", need4k)
    by = "nvme-QEMU_NVMe_Ctrl_fit4096"
    Ef = Engine(a.engine, make_root(run, "fit-4096", stick, tf, target_serial="fit4096", sector=4096), uuid,
                f"{run}/fit-whole", tag="install-4096-")
    pf = f"{run}/fit-whole/plan-4096.json"
    rc, p4, _ = Ef.run("plan", "--target", by, "--layout", "whole", "--out", pf)
    rc, j, _ = Ef.run("apply", "--plan", pf, "--confirm-disk", f"/dev/disk/by-id/{by}", env=erase(by))
    check("fit-whole", f"4096-byte sectors, a disk of exactly {need4k} bytes: the install succeeds and verifies",
          rc == 0 and j.get("ok") and j.get("verified"), [j.get("code"), j.get("error")])
    g = gpt_read(tf, 4096)
    pri, bak, n = g["primary"], g["backup"], g["sectors"]
    es = pri["entry_sectors"]
    planned = [(x["name"], x["start"] // 4096, (x["start"] + x["bytes"]) // 4096 - 1) for x in p4.get("partitions", [])]
    check("fit-whole", "4096-byte sectors: both GPT headers and entry arrays hold (CRC32), the backup is in the disk's "
                       "last sectors, and the 13 partitions are where the plan put them",
          pri["ok"] and bak["ok"] and pri["entries"] == bak["entries"] and es == 4 and
          (pri["my"], pri["alt"], pri["entries_lba"]) == (1, n - 1, 2) and
          (bak["my"], bak["alt"], bak["entries_lba"]) == (n - 1, 1, n - 1 - es) and
          (pri["first"], pri["last"]) == (bak["first"], bak["last"]) == (2 + es, n - 2 - es) and
          len(planned) == 13 and g["parts"] == planned,
          [{k: v for k, v in h.items() if k != "entries"} for h in (pri, bak)] + g["parts"][-1:])
    check("fit-whole", f"4096-byte sectors: user data is {USERDATA_MIB} MiB and ends at the last usable sector",
          g["parts"][-1:] == [("userdata", pri["last"] + 1 - USERDATA_MIB * MiB // 4096, pri["last"])], g["parts"][-1:])
    os.remove(tf)

    # ---------------------------------------------------------------- fit: the free space next to another system
    # A Windows-like disk whose free space after the last partition is exactly what the layout needs when it shares
    # the existing ESP (an XBOOTLDR partition instead of a new ESP), and the same disk one MiB shorter.
    def free_after(pw):
        """The free space after the last partition in `sgdisk -p`'s text, 1 MiB aligned at both ends: start, bytes."""
        ends = [int(m.group(1)) for m in re.finditer(r"^\s+\d+\s+\d+\s+(\d+)", pw, re.M)]
        lo = -(-(max(ends) + 1) * 512 // MiB) * MiB
        return lo, (int(re.search(r"last usable sector is (\d+)", pw).group(1)) + 1) * 512 // MiB * MiB - lo

    span_x = layout_span(inst, True)
    used = (1 + 260 + 16 + 64) * MiB  # the first MiB, the ESP, the MSR and a 64 MiB data partition
    wfit, afit = f"{run}/win-fit.img", "nvme-QEMU_NVMe_Ctrl_wfit"
    scratch.append(wfit)
    for label, size, fits in (("one MiB less than it needs", used + span_x, False),
                              ("exactly what it needs", used + span_x + MiB, True)):
        wfake, _, pw = windows_disk(wfit, f"{run}/fit-alongside", size, data="+64M", recovery=None)
        lo, free = free_after(pw)
        Ea = Engine(a.engine, make_root(run, "fit-alongside", stick, wfit, target_serial="wfit"), uuid,
                    f"{run}/fit-alongside", tag=f"{size}-")
        rc, j, _ = Ea.run("disks")
        al = layouts_of(j).get("alongside", {})
        w_before = content_digest(wfit)
        rc, p, _ = Ea.run("plan", "--target", afit, "--layout", "alongside")
        D = Daemon(a.engine, Ea.root, uuid, f"{run}/fit-alongside/daemon-{size}")
        dal = layouts_of(D.ask("disks")).get("alongside", {})
        r = D.ask("plan", target=afit, layout="alongside")
        D.close()
        what = f"a free extent of {free} bytes ({label}: {span_x})"
        if fits:
            parts = p.get("partitions", [])
            ud = part(p, "userdata")
            check("fit-alongside", f"{what}: the list and the plan accept it, with an XBOOTLDR partition and "
                                   f"{USERDATA_MIB} MiB for user data, inside the free space",
                  free == span_x and al.get("ok") and said_size(al, span_x, free) and rc == 0 and parts and
                  (parts[0]["name"], parts[0]["start"]) == ("xbootldr", lo) and ud.get("bytes") == USERDATA_MIB * MiB and
                  ud.get("start", 0) + ud.get("bytes", 0) == lo + free, [free, al, rc, p.get("error"), ud])
            check("fit-alongside", "the daemon's list and plan accept it too, with the same numbers",
                  dal.get("ok") and said_size(dal, span_x, free) and r.get("ok") is True and
                  part((r.get("plan") or {}), "userdata").get("bytes") == USERDATA_MIB * MiB, [dal, r.get("error")])
        else:
            check("fit-alongside", f"{what}: the list refuses it (no_space) with both numbers",
                  free == span_x - MiB and al.get("ok") is False and al.get("why") == "no_space" and
                  said_size(al, span_x, free), [free, al])
            check("fit-alongside", f"{what}: the plan refuses it (not_eligible, no_space) with both numbers, also in "
                                   "its sentence", rc != 0 and refused_for_size(p, "no_space", span_x, free), p)
            check("fit-alongside", "the daemon's list and plan say the same: no_space, need_bytes, have_bytes",
                  dal.get("ok") is False and dal.get("why") == "no_space" and said_size(dal, span_x, free) and
                  r.get("ok") is False and refused_for_size(r, "no_space", span_x, free), [dal, r])
        check("fit-alongside", f"{label}: the disk was only read", content_digest(wfit) == w_before)
    # wfit is now the disk that fits exactly; the power cases below use it, and then it takes the install.

    # ---------------------------------------------------------------- the sizes are the install data's
    def stick_with(name, change):
        """A copy of the stick whose install data is changed by change(install): the image, that install data, and
        whether the manifest read back from the copy is the changed one."""
        img = f"{run}/stick-{name}.img"
        sh("cp", "--reflink=auto", "--sparse=always", stick, img)
        scratch.append(img)
        os.makedirs(f"{run}/{name}", exist_ok=True)
        m = json.loads(json.dumps(man))
        change(m["install"])
        json.dump(m, open(f"{run}/{name}/MANIFEST.json", "w"), indent=1, sort_keys=True)
        sh("mcopy", "-o", "-i", f"{img}@@{esp_off}", f"{run}/{name}/MANIFEST.json", "::/openbook/MANIFEST.json")
        back = f"{run}/{name}/MANIFEST.read-back.json"
        sh("mcopy", "-n", "-o", "-i", f"{img}@@{esp_off}", "::/openbook/MANIFEST.json", back)
        return img, m["install"], os.path.exists(back) and json.load(open(back)) == m

    def other_sizes(i):
        i["esp_mib"], i["xbootldr_mib"] = 600, 300
        next(x for x in i["partitions"] if x["name"] == "metadata")["mib"] += 16

    sized, inst2, written = stick_with("fit-sizes", other_sizes)
    meta_mib = next(x for x in inst2["partitions"] if x["name"] == "metadata")["mib"]
    need2, span2, span2x = whole_need(inst2, 512), layout_span(inst2, False), layout_span(inst2, True)
    check("fit-sizes", "a stick with other sizes in its install data (ESP 600 MiB, XBOOTLDR 300 MiB, metadata 16 MiB "
                       "more): what a layout needs is no longer what the image's own data gives",
          written and len({need2, need512}) == 2 and len({span2, span2x, span, span_x}) >= 3,
          [written, need2, need512, span2, span2x, span, span_x])
    tz, zby = f"{run}/sized.img", "nvme-QEMU_NVMe_Ctrl_sz0"
    scratch.append(tz)

    def bare_disk(size):
        blank("sized", size)

    def shared_esp_disk(size):
        windows_disk(tz, f"{run}/fit-sizes", size, data="+64M", recovery=None)

    def no_esp_disk(size):  # a GPT with one Linux partition: nothing to share, so the layout brings its own ESP
        blank("sized", size)
        sh("sgdisk", "-n", "1:2048:+64M", "-t", "1:8300", "-c", "1:data", tz)

    for layout, label, make, base, need, why, boot in (
            ("whole", "a whole disk", bare_disk, 0, need2, "too_small", ("EFI", 600)),
            ("alongside", "next to a system whose ESP is shared", shared_esp_disk, used + MiB, span2x, "no_space",
             ("xbootldr", 300)),
            ("alongside", "next to a system with no ESP", no_esp_disk, (1 + 64 + 1) * MiB, span2, "no_space",
             ("EFI", 600))):
        for short in (MiB, 0):
            make(base + need - short)
            have = need - short if layout == "alongside" else os.path.getsize(tz)
            Ez = Engine(a.engine, make_root(run, "fit-sizes", sized, tz, target_serial="sz0"), uuid, f"{run}/fit-sizes",
                        tag=f"{boot[0]}-{layout}-{'less' if short else 'fits'}-")
            rc, j, _ = Ez.run("disks")
            lz = layouts_of(j).get(layout, {})
            rc, p, _ = Ez.run("plan", "--target", zby, "--layout", layout)
            if short:
                check("fit-sizes", f"{label}, one MiB less than it needs ({need} bytes): the list and the plan refuse "
                                   f"it ({why}) with both numbers",
                      lz.get("ok") is False and lz.get("why") == why and said_size(lz, need, have) and rc != 0 and
                      refused_for_size(p, why, need, have), [lz, p])
            else:
                b = (p.get("partitions") or [{}])[0]
                check("fit-sizes", f"{label}, exactly what it needs ({need} bytes): the list and the plan accept it; "
                                   f"the boot partition is {boot[0]} with {boot[1]} MiB, metadata has {meta_mib} MiB "
                                   f"and user data {USERDATA_MIB} MiB",
                      lz.get("ok") and said_size(lz, need, have) and rc == 0 and
                      (b.get("name"), b.get("bytes")) == (boot[0], boot[1] * MiB) and
                      part(p, "metadata").get("bytes") == meta_mib * MiB and
                      part(p, "userdata").get("bytes") == USERDATA_MIB * MiB, [lz, rc, p.get("error"), b])
    os.remove(tz)
    os.remove(sized)

    # ---------------------------------------------------------------- an older stick's minimum disk size is not read
    # Sticks made before the size rule went away carry install.min_disk_bytes. With a huge value, and with none
    # (what the image builder writes), a disk of exactly what the layout needs is accepted, and needs the same.
    results["image_min_disk_bytes"] = inst.get("min_disk_bytes")
    to = blank("old", need512)
    for name, label, change in (
            ("old-manifest", "min_disk_bytes = 10^15", lambda i: i.update(min_disk_bytes=10 ** 15)),
            ("old-manifest-none", "no min_disk_bytes", lambda i: i.pop("min_disk_bytes", None))):
        old, inst_o, written = stick_with(name, change)
        Eo = Engine(a.engine, make_root(run, name, old, to, target_serial="old0"), uuid, f"{run}/{name}")
        rc, j, _ = Eo.run("disks")
        w = layouts_of(j).get("whole", {})
        rc, p, _ = Eo.run("plan", "--target", "nvme-QEMU_NVMe_Ctrl_old0", "--layout", "whole")
        check("old-manifest", f"a stick whose install data has {label}: a disk of exactly what the layout needs is "
                              "accepted by the list and the plan, and needs the same",
              written and inst_o.get("min_disk_bytes") == (10 ** 15 if name == "old-manifest" else None) and
              (j.get("source") or {}).get("ok") and w.get("ok") and said_size(w, need512, need512) and rc == 0 and
              part(p, "userdata").get("bytes") == USERDATA_MIB * MiB,
              [written, inst_o.get("min_disk_bytes"), j.get("source"), w, p.get("error")])
        os.remove(old)
    os.remove(to)

    # ---------------------------------------------------------------- S8 by layout
    low = {"ACAD": {"type": "Mains", "online": 0}, "BAT1": {"type": "Battery", "scope": "System", "capacity": 5}}
    b41 = {"ACAD": {"type": "Mains", "online": 0}, "BAT1": {"type": "Battery", "scope": "System", "capacity": 41}}
    hid = {"ACAD": {"type": "Mains", "online": 1}, "BAT1": {"type": "Battery", "capacity": 80}}
    types = [f"sys/class/power_supply/{n}/type" for n in hid]
    # A whole-disk install is never refused for power.
    for name, supplies, hide, line, what in (
            ("battery-5", low, False, "power: AC off, battery 5 %",
             "on battery at 5 %, charger off: the whole-disk install is not refused, succeeds and verifies"),
            ("unreadable", hid, True, "power: no reading",
             "power supplies unreadable and no reading given: the whole-disk install is not refused for power, "
             "succeeds and verifies")):
        tp = blank(f"power-{name}", need512)
        by = f"nvme-QEMU_NVMe_Ctrl_pw{name[:3]}"
        rp = make_root(run, f"power-whole-{name}", stick, tp, target_serial=f"pw{name[:3]}", power=supplies)
        Ep = Engine(a.engine, rp, uuid, f"{run}/power-whole-{name}")
        pp = f"{run}/power-whole-{name}/plan.json"
        with unreadable(rp, *(types if hide else [])):
            Ep.run("plan", "--target", by, "--layout", "whole", "--out", pp)
            rc, j, r = Ep.run("apply", "--plan", pp, "--confirm-disk", f"/dev/disk/by-id/{by}", env=erase(by))
        check(f"power-whole-{name}", what, rc == 0 and j.get("ok") and j.get("verified") and j.get("code") != "power",
              [j.get("code"), j.get("error")])
        v = sh("sgdisk", "-v", tp).stdout
        check(f"power-whole-{name}", "the reading is in the log, and the disk has a valid GPT with 13 partitions",
              line in r.stderr and "No problems found" in v and len(gpt_list(tp)) == 13,
              [l for l in r.stderr.splitlines() if "power" in l] + [v[-120:]])
        os.remove(tp)
    # Next to another system: refused below 50 % on battery, and when nothing has a reading.
    for name, supplies, hide, what in (
            ("battery-41", b41, False, "on battery at 41 %, charger off: the install alongside is refused (power, S8)"),
            ("unreadable", hid, True, "power supplies unreadable and no reading given: the install alongside is "
                                      "refused (power; S8 fails closed)")):
        rp = make_root(run, f"power-alongside-{name}", stick, wfit, target_serial="wfit", power=supplies)
        Ep = Engine(a.engine, rp, uuid, f"{run}/power-alongside-{name}")
        pp = f"{run}/power-alongside-{name}/plan.json"
        with unreadable(rp, *(types if hide else [])):
            rcp, _, _ = Ep.run("plan", "--target", afit, "--layout", "alongside", "--out", pp)
            w_before = content_digest(wfit)
            rc, j, _ = Ep.run("apply", "--plan", pp, "--confirm-disk", f"/dev/disk/by-id/{afit}", env=erase(afit))
        check(f"power-alongside-{name}", what, rcp == 0 and rc != 0 and j.get("code") == "power" and
              j.get("failed_step") == "plan", [rcp, j.get("code"), j.get("error")])
        check(f"power-alongside-{name}", "the disk is unchanged", content_digest(wfit) == w_before)

    # ---------------------------------------------------------------- the daemon, as the app talks to it
    # hello: the power reading has no verdict, and is null when the daemon cannot read the supplies.
    td = blank("daemon", need512)
    dby = "nvme-QEMU_NVMe_Ctrl_dmn0"
    rdm = make_root(run, "daemon", stick, td, target_serial="dmn0", power=low)
    D = Daemon(a.engine, rdm, uuid, f"{run}/daemon")
    h = D.ask("hello")
    check("hello", "power is the reading alone: ac and battery_pct, no \"ok\"",
          h.get("ok") and h.get("power") == {"ac": False, "battery_pct": 5}, h.get("power"))
    with unreadable(rdm, *[f"sys/class/power_supply/{n}/type" for n in low]):
        h2 = D.ask("hello")
    check("hello", "power is null when the daemon cannot read the supplies", h2.get("ok") and "power" in h2 and
          h2["power"] is None, h2.get("power"))
    stick_id = (h.get("boot_disk") or {}).get("by_id", "")
    # confirm: the disk's id, nothing else
    dl = next((d for d in D.ask("disks").get("disks", []) if d["name"] == "nvme0n1"), {})
    dw = dl.get("layouts", {}).get("whole", {})
    pl = D.ask("plan", target=dby, layout="whole", locale="en-US", keyboard="us")
    sha = (pl.get("plan") or {}).get("plan_sha256")
    check("confirm", "the daemon lists the disk (exactly what a whole-disk install needs) and plans the install; "
                     "the plan carries no text to type",
          dl.get("by_id") == dby and dw.get("ok") and said_size(dw, need512, need512) and "min_bytes" not in dl and
          pl.get("ok") and sha and "confirm_text" not in (pl.get("plan") or {}), [dl.get("layouts"), pl.get("error")])
    d_before = content_digest(td)
    for what, extra in (("without \"confirm\"", {}),
                        ("with another disk's id (the stick's)", {"confirm": stick_id}),
                        ("with the disk's name in \"typed\", as an older app sent it", {"typed": "QEMU NVMe Ctrl"}),
                        ("with the disk's name as \"confirm\"", {"confirm": "QEMU NVMe Ctrl"})):
        r = D.ask("apply", plan_sha256=sha, target=dby, **extra)
        st = D.ask("status")
        check("confirm", f"apply {what}: confirm_mismatch, no install started, the disk unchanged",
              stick_id.startswith("usb-") and r.get("ok") is False and r.get("code") == "confirm_mismatch" and
              st.get("job") is None and content_digest(td) == d_before, [r, st.get("job")])
    # save_report: the facts with the app's own readings; then what it refuses
    app = {"components": [{"id": "display", "state": "ready", "value": "2880 × 1800", "detail": ""},
                          {"id": "touchpad", "state": "ready", "value": "ASUP1205:00 093A:300C Touchpad", "detail": ""},
                          {"id": "battery", "state": "ready", "value": "5 %", "detail": "on_battery"}]}
    logs0 = stick_logs()
    r = D.ask("save_report", app=app, raw_utf8=True)
    os.makedirs(f"{run}/report", exist_ok=True)
    saved, text = {}, ""
    if r.get("path") and esp_get(stick, esp_off, "/" + r["path"], f"{run}/report/saved.json"):
        saved = json.load(open(f"{run}/report/saved.json"))
    if r.get("path") and esp_get(stick, esp_off, "/" + r["path"][:-5] + ".txt", f"{run}/report/saved.txt"):
        text = open(f"{run}/report/saved.txt").read()
    check("report", "save_report with the app's readings: saved as openbook/logs/hwcheck-live-NNN.json",
          r.get("ok") and re.fullmatch(r"openbook/logs/hwcheck-live-\d{3}\.json", r.get("path", "")), r)
    check("report", "the saved JSON is the facts (schema /2, machine, components, no verdict) with the app's readings "
                    "as given under \"app\"",
          saved.get("schema") == "openbook-hwinfo/2" and "verdict" not in saved and "machine" in saved and
          {c["id"] for c in saved.get("components", [])} >= {"cpu", "gpu", "display", "storage"} and
          saved.get("app") == app, saved)
    check("report", "the text version lists the facts and, under their own heading, the app's readings",
          "Read by the installer's service:" in text and "storage" in text and "Read by the installer app:" in text and
          text.find("2880 × 1800") > text.find("Read by the installer app:") > 0 and "ASUP1205:00" in text and
          "(on_battery)" in text, text)
    logs1 = stick_logs()
    refused = [D.ask("save_report", app=x) for x in
               ("display", [app], 7, None, {"components": [{"id": "display", "value": "x" * 17000}]})]
    check("report", "\"app\" that is not an object (a string, an array, a number, null) or is over 16 KiB: bad_request, "
                    "and nothing is written", all(x.get("code") == "bad_request" for x in refused) and
          stick_logs() == logs1, [x.get("code") for x in refused])
    r2 = D.ask("save_report")
    saved2 = {}
    if r2.get("path") and esp_get(stick, esp_off, "/" + r2["path"], f"{run}/report/saved-no-app.json"):
        saved2 = json.load(open(f"{run}/report/saved-no-app.json"))
    check("report", "without \"app\": saved under the next number, with no \"app\" member",
          r2.get("ok") and r2.get("path") != r.get("path") and saved2.get("schema") == "openbook-hwinfo/2" and
          "app" not in saved2, [r2, sorted(saved2)])
    # The right id starts the install (5 % on battery: no refusal for a whole disk). save_report sent in the same
    # write is handled while the install runs: busy, and nothing is written.
    logs2 = stick_logs()
    ia, ib = D.send({"cmd": "apply", "plan_sha256": sha, "target": dby, "confirm": f"/dev/disk/by-id/{dby}"},
                    {"cmd": "save_report", "app": app})
    busy = D.final(ib, 30)
    st = D.ask("status")
    logs3 = stick_logs()
    check("report", "save_report while the install runs: busy, the job is running, and nothing was written",
          busy.get("ok") is False and busy.get("code") == "busy" and (st.get("job") or {}).get("running") is True and
          logs3 == logs2, [busy, (st.get("job") or {}).get("running"), sorted(logs3 - logs2)])
    fin = D.final(ia, 900)
    res = fin.get("result") or {}
    check("confirm", "apply with the disk's id (here with /dev/disk/by-id/ in front): the install runs, succeeds "
                     "and verifies", fin.get("ok") is True and res.get("verified") and
          any(e.get("event") == "progress" for e in D.events(ia)), [fin.get("code"), fin.get("error")])
    v = sh("sgdisk", "-v", td).stdout
    new_logs = sorted(stick_logs() - logs2)
    check("confirm", "the disk has a valid GPT with 13 partitions; the stick got this install's report and log and "
                     "no hardware report", "No problems found" in v and len(gpt_list(td)) == 13 and
          len(new_logs) == 2 and all("install-" in x for x in new_logs), [v[-120:], new_logs])
    r3 = D.ask("save_report", app=app)
    stick_esp = f"{run}/report/stick-esp.img"
    sh("dd", f"if={stick}", f"of={stick_esp}", "bs=1M", f"skip={esp_off // MiB}", f"count={esp['sectors'] * 512 // MiB}",
       "status=none")
    fs = sh("fsck.fat", "-n", stick_esp)
    os.remove(stick_esp)
    check("report", "once the install has ended save_report works again, and the stick's ESP passes fsck.fat",
          r3.get("ok") and r3.get("path") not in (r.get("path"), r2.get("path")) and fs.returncode == 0,
          [r3, fs.stdout[-200:]])
    log = open(f"{run}/daemon/installd.log").read() if os.path.exists(f"{run}/daemon/installd.log") else ""
    check("confirm", "the install's log has the power reading (AC off, battery 5 %)",
          "power: AC off, battery 5 %" in log, [l for l in log.splitlines() if "power" in l])
    D.close()
    os.remove(td)
    # Next to another system, through the daemon: no reading at all, then the app's reading of 41 % on battery.
    rda = make_root(run, "daemon-alongside", stick, wfit, target_serial="wfit", power=hid)
    with unreadable(rda, *types):
        D = Daemon(a.engine, rda, uuid, f"{run}/daemon-alongside")
        pl = D.ask("plan", target=afit, layout="alongside")
        sha = (pl.get("plan") or {}).get("plan_sha256")
        w_before = content_digest(wfit)
        r1 = D.ask("apply", plan_sha256=sha, target=afit, confirm=afit)
        r2 = D.ask("apply", plan_sha256=sha, target=afit, confirm=afit, power={"ac": False, "battery_pct": 41})
        D.close()
    check("power-alongside-unreadable", "through the daemon, no reading from it or from the app: refused (power), "
                                        "with the report as result", pl.get("ok") and r1.get("ok") is False and
          r1.get("code") == "power" and (r1.get("result") or {}).get("failed_step") == "plan", [pl.get("error"), r1])
    check("power-alongside-battery-41", "through the daemon, the app's reading of 41 % on battery: refused (power)",
          r2.get("ok") is False and r2.get("code") == "power" and "41" in r2.get("error", ""), r2)
    check("power-alongside-battery-41", "the disk is unchanged after both refusals", content_digest(wfit) == w_before)
    # With the app's reading where the daemon has none (charger on, 41 %) the install goes ahead. The disk is the
    # one whose free extent is exactly what the layout needs.
    pw = sh("sgdisk", "-p", wfit).stdout
    lo, free = free_after(pw)
    kept = {int(m.group(1)): (int(m.group(2)), int(m.group(3))) for m in re.finditer(r"^\s+(\d+)\s+(\d+)\s+(\d+)", pw, re.M)}
    kept_sha = {i: sha_file(wfit, (e - b + 1) * 512, b * 512) for i, (b, e) in kept.items() if i != 1}
    with unreadable(rda, *types):
        D = Daemon(a.engine, rda, uuid, f"{run}/fit-alongside/daemon-install")
        pl = D.ask("plan", target=afit, layout="alongside")
        plan_x = (pl.get("plan") or {})
        ia = D.send({"cmd": "apply", "plan_sha256": plan_x.get("plan_sha256"), "target": afit, "confirm": afit,
                     "power": {"ac": True, "battery_pct": 41}})[0]
        fin = D.final(ia, 900)
        lines = [e.get("line", "") for e in D.events(ia) if e.get("event") == "log"]
        D.close()
    check("fit-alongside", "a free extent of exactly what it needs, through the daemon with the app's power reading "
                           "(charger on, 41 %): the install succeeds and verifies",
          fin.get("ok") is True and (fin.get("result") or {}).get("verified") and
          any("power from the app: AC on, battery 41 %" in l for l in lines),
          [fin.get("code"), fin.get("error")] + [l for l in lines if "power" in l])
    v = sh("sgdisk", "-v", wfit).stdout
    gl = gpt_list(wfit)  # ours: the existing partitions' names have spaces and are not matched
    planned = {x["name"]: x for x in plan_x.get("partitions", [])}
    table = sh("sgdisk", "-p", wfit).stdout
    check("fit-alongside", "the GPT is valid (sgdisk -v): the 3 existing partitions where they were and our 13 where "
                           "the plan put them, inside the free space",
          "No problems found" in v and len(re.findall(r"^\s+\d+\s+\d+\s+\d+", table, re.M)) == 16 and
          all(re.search(rf"^\s+{i}\s+{b}\s+{e}\s", table, re.M) for i, (b, e) in kept.items()) and
          list(gl) == list(planned) and len(gl) == 13 and
          all(gl[n][1] * 512 == x["start"] and (gl[n][2] + 1) * 512 == x["start"] + x["bytes"] for n, x in planned.items())
          and min(x["start"] for x in planned.values()) == lo, [v[-200:], list(gl)])
    ud = planned.get("userdata", {})
    check("fit-alongside", f"user data is {USERDATA_MIB} MiB and ends where the free space ended",
          ud.get("bytes") == USERDATA_MIB * MiB and ud.get("start", 0) + ud.get("bytes", 0) == lo + free and
          gl.get("userdata", (0, 0, 0))[2] == (lo + free) // 512 - 1, [ud, gl.get("userdata")])
    weimg, got = f"{run}/fit-alongside/win-esp-after.img", f"{run}/fit-alongside/got.efi"
    sh("dd", f"if={wfit}", f"of={weimg}", "bs=1M", "skip=1", "count=260", "status=none")
    fs = sh("fsck.fat", "-n", weimg)
    check("fit-alongside", "the existing MSR and data partitions are unchanged; the existing ESP passes fsck.fat, "
                           "keeps both of its loaders and gains EFI/OpenBook/systemd-bootx64.efi (S7)",
          kept_sha == {i: sha_file(wfit, (e - b + 1) * 512, b * 512) for i, (b, e) in kept.items() if i != 1} and
          len(kept_sha) == 2 and fs.returncode == 0 and
          esp_get(weimg, 0, "/EFI/Microsoft/Boot/bootmgfw.efi", got) and sha_file(got) == sha_file(wfake) and
          esp_get(weimg, 0, "/EFI/BOOT/BOOTX64.EFI", got) and sha_file(got) == sha_file(wfake) and
          esp_get(weimg, 0, "/EFI/OpenBook/systemd-bootx64.efi", got) and sha_file(got) == next(
              (f["sha256"] for f in plan_x.get("files", []) if f["path"] == "EFI/OpenBook/systemd-bootx64.efi"), None),
          [fs.stdout[-200:], sorted(kept_sha)])
    os.remove(weimg)
    os.remove(wfit)

    # ---------------------------------------------------------------- whole-disk install
    E.out = f"{run}/whole"
    os.makedirs(E.out, exist_ok=True)
    logs0 = stick_logs()
    rc, j, r = E.run("apply", "--plan", plan, "--confirm-disk", f"/dev/disk/by-id/{target}", "--events",
                     env=erase(target))
    check("whole", "apply succeeds and verifies", rc == 0 and j.get("ok") and j.get("verified"), j.get("error"))
    whole_result = j
    steps = j.get("steps", {})
    check("whole", "every step done", all(s["state"] == "done" for s in steps.values()), steps)
    ev = [json.loads(l) for l in r.stdout.splitlines()[:-1] if l.startswith("{\"event\"")]
    check("whole", "progress events streamed", sum(e["event"] == "progress" for e in ev) >= 5 and
          any(e["event"] == "step" for e in ev), len(ev))
    # The firmware entry (S11): one new Boot####, first in BootOrder, the others untouched.
    pe = {p["name"]: p for p in plan_j["partitions"]}["EFI"]
    raw = efi_read(efiv, "Boot0002")
    ent = efi_parse(raw) if raw else {}
    check("nvram", "whole: result says Boot0002 created and first in BootOrder",
          whole_result.get("nvram") == "created" and whole_result.get("nvram_entry") == "Boot0002" and
          whole_result.get("boot_order") == "first", {k: whole_result.get(k) for k in ("nvram", "nvram_entry", "boot_order", "nvram_error")})
    check("nvram", "whole: Boot0002 = \"OpenBook\", active, NV+BS+RT, HD(1, GPT, the new ESP)/\\EFI\\OpenBook\\systemd-bootx64.efi",
          ent.get("desc") == "OpenBook" and ent.get("active") and ent.get("attrs") == 7 and ent.get("gpt") and
          ent.get("partition") == 1 and ent.get("guid") == pe["partuuid"] and ent.get("start") == pe["start"] // 512 and
          ent.get("size") == pe["bytes"] // 512 and ent.get("path") == "\\EFI\\OpenBook\\systemd-bootx64.efi", ent)
    order = struct.unpack("<" + "H" * ((len(efi_read(efiv, "BootOrder")) - 4) // 2), efi_read(efiv, "BootOrder")[4:])
    check("nvram", "whole: BootOrder 0002, 0000, 0001 (OpenBook first, the rest in their order)", order == (2, 0, 1), order)
    check("nvram", "whole: the other entries are byte-identical", all(efi_read(efiv, n) == b for n, b in ev_before.items()))
    rc, jn, _ = E.run("nvram")
    check("nvram", "openbook-install nvram lists the entries and the order",
          [e["num"] for e in jn.get("nvram", {}).get("entries", [])] == ["0000", "0001", "0002"] and
          jn["nvram"].get("boot_order") == ["0002", "0000", "0001"], jn.get("nvram"))
    check_whole_install("whole", f"{run}/whole", t, plan_j, inst, stick, meta, stick_sha_parts, logs0)

    # ---------------------------------------------------------------- alongside a Windows-like disk
    w = f"{run}/windows.img"
    scratch.append(w)
    fake, starts, pw = windows_disk(w, f"{run}/alongside", 300 * GiB)
    parts_before = {}
    for m in re.finditer(r"^\s+(\d+)\s+(\d+)\s+(\d+)", pw, re.M):
        i, s, e = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if i in (2, 3, 4):
            parts_before[i] = sha_file(w, min((e - s + 1) * 512, 64 * MiB), s * 512)
    # The firmware knows Windows: Boot0000 -> HD(1, GPT, its ESP)/\EFI\Microsoft\Boot\bootmgfw.efi, first in BootOrder,
    # then 0001, a stale reference (an entry since deleted, e.g. a USB stick's).
    win_esp_guid = re.search(r"unique GUID: (\S+)", sh("sgdisk", "-i", "1", w).stdout).group(1).lower()
    eva = f"{run}/efivars-alongside"
    shutil.rmtree(eva, ignore_errors=True)
    efi_write(eva, "Boot0000", load_option("Windows Boot Manager", 1, 2048, 260 * 2048, win_esp_guid,
                                           "\\EFI\\Microsoft\\Boot\\bootmgfw.efi"))
    efi_write(eva, "BootOrder", struct.pack("<HH", 0, 1))
    eva_before = {n: efi_read(eva, n) for n in ("Boot0000", "BootOrder")}
    Ea = Engine(a.engine, make_root(run, "alongside", stick, w, target_serial="win0"), uuid, f"{run}/alongside",
                efivars=eva)
    rc, j, _ = Ea.run("disks")
    wd = next((d for d in j.get("disks", []) if d["name"] == "nvme0n1"), {})
    check("alongside", "Windows found on the disk, alongside possible with the free space",
          "Windows" in wd.get("os", []) and wd.get("layouts", {}).get("alongside", {}).get("ok"), wd.get("layouts"))
    pa = f"{run}/alongside/plan.json"
    rc, j, _ = Ea.run("plan", "--target", "nvme-QEMU_NVMe_Ctrl_win0", "--layout", "alongside", "--out", pa)
    check("alongside", "plan: an XBOOTLDR partition and the Android partitions in the free space",
          rc == 0 and j["partitions"][0]["name"] == "xbootldr" and
          all(p["start"] >= 2048 * 512 + (260 + 16) * MiB + 200 * GiB for p in j["partitions"]), j.get("error"))
    check("alongside", "plan keeps every existing partition and erases none", len(j.get("keeps", [])) == 4 and
          not j.get("erases"))
    plan_a = j
    rc, j, _ = Ea.run("apply", "--plan", pa, "--confirm-disk", "/dev/disk/by-id/nvme-QEMU_NVMe_Ctrl_win0",
                      env=erase("nvme-QEMU_NVMe_Ctrl_win0"))
    check("alongside", "apply succeeds and verifies", rc == 0 and j.get("verified"), j.get("error"))
    along_result = j
    v = sh("sgdisk", "-v", w).stdout
    check("alongside", "GPT valid (sgdisk -v)", "No problems found" in v, v[-200:])
    pw2 = sh("sgdisk", "-p", w).stdout
    after = {}
    for m in re.finditer(r"^\s+(\d+)\s+(\d+)\s+(\d+)", pw2, re.M):
        i, s, e = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if i in (2, 3, 4):
            after[i] = sha_file(w, min((e - s + 1) * 512, 64 * MiB), s * 512)
    check("alongside", "MSR, NTFS and recovery partitions unchanged (S7)", after == parts_before)
    check("alongside", "4 + 13 partitions in the table", len(re.findall(r"^\s+\d+\s+\d+\s+\d+", pw2, re.M)) == 17)
    weimg = f"{run}/alongside/win-esp-after.img"
    sh("dd", f"if={w}", f"of={weimg}", "bs=1M", "skip=1", "count=260", "status=none")
    fs = sh("fsck.fat", "-n", weimg)
    check("alongside", "the Windows ESP passes fsck.fat", fs.returncode == 0, fs.stdout[-200:])
    got = f"{run}/alongside/got.efi"
    check("alongside", "EFI/Microsoft/Boot/bootmgfw.efi and EFI/BOOT/BOOTX64.EFI untouched",
          esp_get(weimg, 0, "/EFI/Microsoft/Boot/bootmgfw.efi", got) and sha_file(got) == sha_file(fake) and
          esp_get(weimg, 0, "/EFI/BOOT/BOOTX64.EFI", got) and sha_file(got) == sha_file(fake))
    sdb = next(f for f in plan_a["files"] if f["path"] == "EFI/OpenBook/systemd-bootx64.efi")
    check("alongside", "EFI/OpenBook/systemd-bootx64.efi added to the existing ESP",
          esp_get(weimg, 0, "/EFI/OpenBook/systemd-bootx64.efi", got) and sha_file(got) == sdb["sha256"])
    xb = plan_a["partitions"][0]
    xbimg = f"{run}/alongside/xbootldr.img"
    sh("dd", f"if={w}", f"of={xbimg}", "bs=1M", f"skip={xb['start'] // MiB}", f"count={xb['bytes'] // MiB}", "status=none")
    ls = sh("mdir", "-/", "-b", "-i", xbimg, "::/").stdout
    check("alongside", "XBOOTLDR holds the entry and the boot files, no loader.conf or fallback path",
          "openbook-a.conf" in ls and "/openbook/a/kernel" in ls.replace("::", "") and "loader.conf" not in ls and
          "BOOTX64" not in ls, ls[-300:])
    pt = sh("sgdisk", "-i", str(xb["index"]), w).stdout
    check("alongside", "XBOOTLDR has its type GUID", "BC13C2FF-59E6-4262-A352-B275FD6F7172" in pt)
    ra = efi_read(eva, "Boot0002")
    ea = efi_parse(ra) if ra else {}
    nvop = next((o["text"] for o in plan_a.get("operations", []) if o["op"] == "nvram"), "")
    check("nvram", "alongside: plan puts OpenBook last in BootOrder (no consent), no boot order warning",
          plan_a["boot"].get("boot_order") == "last" and "end of BootOrder" in nvop and
          not any(w.startswith("boot_order") for w in plan_a.get("warnings", [])), [plan_a.get("warnings"), nvop])
    check("nvram", "alongside: result says Boot0002 created and last in BootOrder",
          along_result.get("nvram") == "created" and along_result.get("nvram_entry") == "Boot0002" and
          along_result.get("boot_order") == "last",
          {k: along_result.get(k) for k in ("nvram", "nvram_entry", "boot_order", "nvram_error")})
    check("nvram", "alongside: Boot0002 \"OpenBook\" -> HD(1, GPT, the existing Windows ESP)/\\EFI\\OpenBook\\systemd-bootx64.efi "
          "(0001, the stale BootOrder reference, not reused)",
          ea.get("desc") == "OpenBook" and ea.get("attrs") == 7 and ea.get("partition") == 1 and ea.get("guid") == win_esp_guid and
          ea.get("start") == 2048 and ea.get("size") == 260 * 2048 and ea.get("path") == "\\EFI\\OpenBook\\systemd-bootx64.efi", ea)
    bo = efi_read(eva, "BootOrder") or b""
    order_a = struct.unpack("<" + "H" * ((len(bo) - 4) // 2), bo[4:]) if len(bo) >= 4 else ()
    check("nvram", "alongside: BootOrder 0000, 0001, 0002 (Windows still first, OpenBook appended; owner decision)",
          order_a == (0, 1, 2) and bo[:4] == eva_before["BootOrder"][:4], order_a)
    check("nvram", "alongside: Windows Boot Manager byte-identical; no other variable added or removed (S11)",
          efi_read(eva, "Boot0000") == eva_before["Boot0000"] and sorted(os.listdir(eva)) ==
          sorted(f"{n}-{EFI_GLOBAL}" for n in ("Boot0000", "Boot0002", "BootOrder")), sorted(os.listdir(eva)))

    total = sum(len(v) for v in results["cases"].values())
    passed = sum(x["ok"] for v in results["cases"].values() for x in v)
    results.update(passed=passed, total=total, image=os.path.basename(a.image))
    json.dump(results, open(f"{run}/results.json", "w"), indent=1)
    with open(f"{run}/SUMMARY.md", "w") as f:
        f.write(f"# openbook-install host tests ({os.path.basename(a.image)})\n\n{passed}/{total} checks passed.\n\n"
                "| Case | Check | Result | Detail |\n|---|---|---|---|\n")
        for c, v in results["cases"].items():
            for x in v:
                f.write(f"| {c} | {x['check']} | {'PASS' if x['ok'] else 'FAIL'} | "
                        f"{x['detail'].replace('|', '/')[:120] if not x['ok'] else ''} |\n")
    print(f"{passed}/{total} checks passed")
    for name in scratch:
        if os.path.exists(name):
            os.remove(name)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
