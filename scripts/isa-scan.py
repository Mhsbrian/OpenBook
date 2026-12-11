#!/usr/bin/env python3
"""Scan every x86-64 ELF under the given roots for instructions that a target CPU lacks.

Disassembles with GNU objdump and counts instructions from ISA extensions the target core does NOT implement.
The default target is AMD Zen 4 (e.g. Ryzen 9 7950X, Ryzen 7040/8040). --target zen3 (Ryzen 5000) and
--target zen2 (Ryzen 4000, the oldest core OpenBook's AMD laptop work covers) add what those cores lack on top:
VAES and VPCLMULQDQ arrived with Zen 3, GFNI and AVX-512 with Zen 4.

A hit is not a verdict: a library may pick such code only after asking the CPU (BoringSSL, dav1d and the kernel's
crypto do). Each file keeps its first hits with their function, so a person can read the check around them. A file
objdump could not read makes the result incomplete, never clean: it is listed and the exit status is 1.
Only ELF files under the roots are read: unpack APKs and APEXes first, and give the kernel as vmlinux (bzImage is
compressed).

Usage: isa-scan.py [--target zen2|zen3|zen4] OUT.json ROOT [ROOT...]
"""
import json, os, re, subprocess, sys
from concurrent.futures import ProcessPoolExecutor

CORES = ['zen2', 'zen3', 'zen4', 'zen5']
SAMPLES = 3  # hits kept per file and extension, as "address <function>: instruction"

# AVX-512 by its operands (512-bit and mask registers, registers 16-31, broadcast, rounding, zeroing), by the
# assembler's {evex} mark, and by the mnemonics that exist only with EVEX, for 128/256-bit forms on low registers.
AVX512 = (r'%zmm\d|%k[0-7]\b|%[xy]mm(1[6-9]|2\d|3[01])\b|\{1to\d+\}|\{(r[ndu]|rz)-sae\}|\{sae\}|\{z\}|^\{evex\}'
          r'|^v(movdq(a32|a64|u8|u16|u32|u64)|pternlog[dq]|pmov(u?s)?[qdw][bwd]|pmov[bwdq]2m|pmovm2[bwdq]'
          r'|p(compress|expand)[bwdq]|(compress|expand)p[sd]|pconflict[dq]|plzcnt[dq]|pro[lr]v?[dq]'
          r'|p?scatter[dq](d|q|ps|pd)|(getexp|getmant|rndscale|scalef|fixupimm|range|reduce|fpclass)[ps][sd]'
          r'|popcnt[bwdq]|psh[lr]dv?[wdq]|perm[it]2(b|w|d|q|ps|pd)|perm[bw]|pmultishiftqb|p2intersect[dq]'
          r'|p?blendm([bwdq]|p[sd])|pbroadcastm(b2q|w2d)|ptestn?m[bwdq]|pmullq|p(max|min)[su]q|pabsq|psraq|psrav[qw]'
          r'|ps[lr]lvw|cvtt?(ps|pd|ss|sd)2u(dq|qq|si)|cvtu(dq|qq|si)2(ps|pd|ss|sd)|cvtt?p[sd]2qq|cvtqq2p[sd]'
          r'|align[dq]|shuf[fi](32x4|64x2)|(insert|extract|broadcast)[fi](32x[248]|64x[24])|dbpsadbw|pshufbitqmb'
          r'|pdp(bu|ws)sds?|pmadd52[lh]uq|cvtne2?ps2bf16|dpbf16ps)\b')

# extension -> (regex on objdump's "mnemonic operands" field, first Zen core that has it or None)
EXTS = {
    'AVX-512':        (AVX512, 'zen4'),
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
    return {k: re.compile(rx) for k, (rx, since) in EXTS.items()
            if since is None or CORES.index(since) > CORES.index(target)}


def is_x86_64_elf(path):
    try:
        with open(path, 'rb') as f:
            h = f.read(20)
        return len(h) == 20 and h[:4] == b'\x7fELF' and h[4] == 2 and h[18:20] == b'\x3e\x00'
    except OSError:
        return False

def scan(job):
    target, path = job
    hits, where, func = {}, {}, ''
    try:
        p = subprocess.run(['objdump', '-d', '--no-show-raw-insn', '-w', path],
                           capture_output=True, text=True, errors='replace', timeout=900)
    except subprocess.TimeoutExpired:
        return path, {'_error': 'timeout'}
    if p.returncode != 0:
        return path, {'_error': (p.stderr.strip().splitlines() or ['objdump failed'])[-1][-200:]}
    rxs = lacking(target)
    for line in p.stdout.splitlines():
        parts = line.split('\t', 1)
        if len(parts) != 2 or not parts[0].rstrip().endswith(':'):
            if line.endswith('>:'):
                func = line.split(' ', 1)[-1][:-1]
            continue
        ins = parts[1].strip()
        for k, rx in rxs.items():
            if rx.search(ins):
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
    files = []
    for r in roots:
        for d, _, fs in os.walk(r):
            for f in fs:
                p = os.path.join(d, f)
                if not os.path.islink(p) and is_x86_64_elf(p):
                    files.append(p)
    res, unread = {}, {}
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
        print(f'INCOMPLETE: {len(unread)} files could not be read, so this is not a clean result')
        for path, why in sorted(unread.items())[:20]:
            print(f'  {path}: {why}')
        sys.exit(1)

if __name__ == '__main__':
    main()
