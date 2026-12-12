#!/usr/bin/env python3
"""Scan every x86-64 ELF under the given roots for instructions that a target CPU lacks.

Disassembles with GNU objdump and counts instructions from ISA extensions the target core does NOT implement.
The default target is AMD Zen 4 (e.g. Ryzen 9 7950X, Ryzen 7040/8040). --target zen3 (Ryzen 5000) and
--target zen2 (Ryzen 4000, the oldest core OpenBook's AMD laptop work covers) add what those cores lack on top:
VAES and VPCLMULQDQ arrived with Zen 3, GFNI and AVX-512 with Zen 4.

AVX-512 is read from the instruction's bytes, not its name: every EVEX-encoded instruction counts (first byte 0x62,
which is nothing else in 64-bit code), and so do the VEX-encoded ones that name a mask register.

A hit is not a verdict: a library may pick such code only after asking the CPU (BoringSSL, dav1d and the kernel's
crypto do). Each file keeps its first hits with their function, so a person can read the check around them.
Whatever could not be read makes the result incomplete, never clean: a root that is missing, a directory that
cannot be listed or entered, a file that cannot be opened, a file objdump fails on. Each is listed and the exit
status is 1.
Only ELF files under the roots are read: unpack APKs and APEXes first, and give the kernel as vmlinux (bzImage is
compressed).

Usage: isa-scan.py [--target zen2|zen3|zen4] OUT.json ROOT [ROOT...]
"""
import json, os, re, stat, subprocess, sys
from concurrent.futures import ProcessPoolExecutor

CORES = ['zen2', 'zen3', 'zen4', 'zen5']
SAMPLES = 3  # hits kept per file and extension, as "address <function>: instruction"

# AVX-512 is decided from the encoding (evex() below), so no list of mnemonics has to be complete: vpandd on ymm1
# prints with no mask, no high register and no {evex} mark. APX's EVEX forms count too; no Zen 2 or Zen 3 has either.
# The mask-register instructions (kmovw, kandw, ...) are VEX-encoded, so those are found by their %k operand.
EVEX = object()
MASK_REG = re.compile(r'%k[0-7]\b')
PREFIXES = {'26', '2e', '36', '3e', '64', '65', '67'}  # segment and address-size overrides: the only ones EVEX allows


def evex(raw):
    """True when the instruction's bytes ("64 67 62 f1 75 28 ef 10") start, after such prefixes, with EVEX's 0x62."""
    for byte in raw.split():
        if byte not in PREFIXES:
            return byte == '62'
    return False


# extension -> (regex on objdump's "mnemonic operands" field, or EVEX; first Zen core that has it or None)
EXTS = {
    'AVX-512':        (EVEX, 'zen4'),
    'GFNI':           (r'^v?gf2p8(affine(inv)?qb|mulb)\b', 'zen4'),
    # The 128-bit forms are AES-NI and PCLMULQDQ under AVX, which Zen 2 has; only wider registers need the extension.
    'VAES':           (r'^vaes(enc|dec)(last)?\b.*%[yz]mm', 'zen3'),
    'VPCLMULQDQ':     (r'^vpclmul([lh]q[lh]q)?dq\b.*%[yz]mm', 'zen3'),
    'AVX-VNNI':       (r'^\{vex\} vpdp(bu|ws)sds?\b', 'zen5'),
    'AVX-IFMA':       (r'^\{vex\} vpmadd52[lh]uq\b', None),
    'AVX-VNNI-INT8':  (r'^vpdpb(ss|su|uu)ds?\b', None),
    'AVX-VNNI-INT16': (r'^vpdpw(su|us|uu)ds?\b', None),
    'AVX-NE-CONVERT': (r'^(vbcstne(bf16|sh)2ps|vcvtne[eo](bf16|ph)2ps|\{vex\} vcvtneps2bf16)\b', None),
    'CMPCCXADD':      (r'^cmpn?[a-z]{1,2}xadd\b', None),
    'SERIALIZE':      (r'^serialize\b', None),
    'MOVDIRI':        (r'^movdir(i|64b)\b', 'zen5'),
    'WAITPKG':        (r'^(umwait|tpause|umonitor)\b', None),
    'KEYLOCKER':      (r'^(aes(enc|dec)(wide)?(128|256)kl|loadiwkey|encodekey(128|256))\b', None),
    'SHA512/SM3/SM4': (r'^(vsha512|vsm3|vsm4)', None),
    'HRESET':         (r'^hreset\b', None),
    'UINTR':          (r'^(uiret|testui|clui|stui|senduipi)\b', None),
    'PREFETCHI':      (r'^prefetchit[01]\b', 'zen5'),
    'AMX':            (r'^(tileloadd|tilestored|tdpb[su][su]d|tdpbf16ps|ldtilecfg|sttilecfg|tilezero|tilerelease)\b', None),
    'ENQCMD':         (r'^enqcmds?\b', None),
    'PTWRITE':        (r'^ptwrite\b', None),
    'APX':            (r'^\{rex2\}|\b(r1[6-9]|r2[0-9]|r3[01])\b', None),
}


def lacking(target):
    """The extensions a core does not have: those no Zen core has, and those a later core brought."""
    return {k: rx if rx is EVEX else re.compile(rx) for k, (rx, since) in EXTS.items()
            if since is None or CORES.index(since) > CORES.index(target)}


def is_x86_64_elf(path):
    """Raises OSError when the file cannot be read: that is not the same as a file that is not an ELF."""
    with open(path, 'rb') as f:
        h = f.read(20)
    return len(h) == 20 and h[:4] == b'\x7fELF' and h[4] == 2 and h[18:20] == b'\x3e\x00'


def find(roots):
    """The x86-64 ELF files under the roots (a root may be one file), and what could not be read, with why.
    Every question to the filesystem is asked where its refusal is caught: os.path.isfile() and its like answer
    False for a path they may not look at, and a file skipped that way would pass as read."""
    files, unread = [], {}

    def failed(e, path=None):
        unread[path or e.filename] = e.strerror or str(e)

    def read(p):
        try:
            if is_x86_64_elf(p):
                files.append(p)
        except OSError as e:
            failed(e, p)

    for r in roots:
        try:
            mode = os.stat(r).st_mode  # a root may be a link
        except OSError as e:
            failed(e, r)
            continue
        if stat.S_ISREG(mode):
            read(r)
        elif not stat.S_ISDIR(mode):
            unread[r] = 'not a directory or a regular file'
        for d, _, fs in os.walk(r, onerror=failed) if stat.S_ISDIR(mode) else ():
            for p in (os.path.join(d, f) for f in fs):
                try:
                    mode = os.lstat(p).st_mode
                except OSError as e:
                    failed(e, p)
                    continue
                if stat.S_ISREG(mode):  # not links (they lead to files found elsewhere), devices or pipes
                    read(p)
    return files, unread


def scan(job):
    target, path = job
    hits, where, func = {}, {}, ''
    try:
        p = subprocess.run(['objdump', '-d', '-w', path],
                           capture_output=True, text=True, errors='replace', timeout=900)
    except subprocess.TimeoutExpired:
        return path, {'_error': 'timeout'}
    if p.returncode != 0:
        return path, {'_error': (p.stderr.strip().splitlines() or ['objdump failed'])[-1][-200:]}
    rxs = lacking(target)
    for line in p.stdout.splitlines():
        parts = line.split('\t')  # "  401000:", "62 f1 6d 28 db d9 ", "vpandd %ymm1,%ymm2,%ymm3"
        if len(parts) < 2 or not parts[0].rstrip().endswith(':'):
            if line.endswith('>:'):
                func = line.split(' ', 1)[-1][:-1]
            continue
        raw, ins = parts[1], ' '.join(' '.join(parts[2:]).split())
        wide = evex(raw) or bool(MASK_REG.search(ins))
        for k, rx in rxs.items():
            if wide if rx is EVEX else rx.search(ins):
                hits[k] = hits.get(k, 0) + 1
                if hits[k] <= SAMPLES:
                    where.setdefault(k, []).append(f'{parts[0].strip()} {func}: {ins}'[:200])
    if where:
        hits['_where'] = where
    return path, hits

def main():
    args, target = sys.argv[1:], 'zen4'
    if args[:1] == ['--target']:
        target, args = args[1], args[2:]
    if target not in CORES[:-1] or len(args) < 2:
        sys.exit(__doc__.strip().splitlines()[-1])
    out, roots = args[0], args[1:]
    files, unread = find(roots)
    res = {}
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as ex:
        for path, hits in ex.map(scan, [(target, f) for f in files], chunksize=4):
            if '_error' in hits:
                unread[path] = hits['_error']
            elif hits:
                res[path] = hits
    summary = {}
    for hits in res.values():
        for k in hits:
            if k.startswith('_'):
                continue
            summary.setdefault(k, {'files': 0, 'insns': 0, 'since': EXTS[k][1], 'on_zen5': EXTS[k][1] is not None})
            summary[k]['files'] += 1
            summary[k]['insns'] += hits[k]
    json.dump({'target': target, 'scanned_elf_files': len(files), 'complete': not unread, 'unread_files': unread,
               'summary': summary, 'files': res}, open(out, 'w'), indent=1)
    print(f'scanned {len(files)} x86-64 ELF files for {target}; {len(res)} contain instructions it lacks')
    for k, v in sorted(summary.items(), key=lambda kv: -kv[1]['files']):
        print(f"  {k:<16} files={v['files']:<6} insns={v['insns']:<8} first on {v['since'] or 'no Zen core'}")
    if unread:
        print(f'INCOMPLETE: {len(unread)} paths could not be read, so this is not a clean result')
        for path, why in sorted(unread.items())[:20]:
            print(f'  {path}: {why}')
        sys.exit(1)

if __name__ == '__main__':
    main()
