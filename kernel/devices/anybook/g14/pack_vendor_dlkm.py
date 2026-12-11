#!/usr/bin/env python3
"""Build vendor_dlkm.img the way Android loads it, from Kleaf's vendor_dlkm staging archive (ANAL-198).

usage: pack_vendor_dlkm.py --out DIR --file-contexts FC --modules-list LIST [--modules-options FILE]
                           [--modules-softdep FILE] [--hwid-list LIST] INPUT...

INPUT are the files of a Kleaf vendor_dlkm_image(archive = True) and of //common:kernel_x86_64_system_dlkm_image;
the script picks vendor_dlkm_staging_archive.tar.gz and system_dlkm.modules.load from them. LIST names the
vendor modules to ship (g14/vendor_dlkm.modules.list); the staging also holds GKI kunit modules, which go nowhere.

Kleaf's own vendor_dlkm.flatten.img copies every module of the mixed build, the 100 GKI modules included, and
leaves modules.blocklist out. This lays out what Googlebook's vendor_dlkm holds instead (fs/vendor_dlkm_a on
ruby): lib/modules/ with only the vendor .ko files, flat, and a modules.dep with absolute paths,
/vendor/lib/modules/<m>.ko for vendor modules and /system/lib/modules/<m>.ko for the GKI modules they link
against, which system_dlkm provides. modules.load, modules.blocklist, modules.softdep and modules.options are
kept; modules.alias keeps the aliases of the vendor modules.

--hwid-list LIST names the modules the hardware-ID loader loads (g14/vendor_dlkm.hwid.list: vendor modules, and GKI
modules such as r8152.ko). Their aliases go into lib/modules/modules.hwid, the loader's own table, and into no other
file: modules.alias keeps the aliases of the other vendor modules only, so nothing that reads it ever sees them.
The GKI modules among them get modules.dep lines like the GKI modules that vendor modules link against.
--modules-softdep FILE is appended to the soft dependencies depmod extracted from the modules: the helpers a driver
would ask the kernel to fetch, which this kernel never does (CONFIG_MODPROBE_PATH is empty).

Then, as Kleaf's build_vendor_dlkm does: build_image (erofs, file contexts FC, which here are the platform's
vendor_file labels) and an unsigned AVB hashtree footer. --modules-options FILE becomes lib/modules/modules.options
(Kleaf's vendor_dlkm_image has no options input). Writes DIR/vendor_dlkm.img and
DIR/vendor_dlkm.modules.{load,blocklist,dep,options,softdep,hwid} (options and hwid empty without their flags).
Runs in a Kleaf
hermetic_genrule, which puts python3, build_image, mkfs.erofs and avbtool on PATH.
"""
import argparse
import os
import shutil
import subprocess
import tarfile
import tempfile


def base(p):
    return os.path.basename(p.strip())


def pick(inputs, name):
    (f,) = [i for i in inputs if os.path.basename(i) == name]
    return f


def canon(m):
    return base(m).removesuffix(".ko").replace("-", "_")


def softdep_modules(line):
    """The modules a "softdep <module> pre: <m>... post: <m>..." line names, or None if it is not one."""
    words = line.split()
    if len(words) < 4 or words[0] != "softdep" or words[2] not in ("pre:", "post:"):
        return None
    return [w for w in words[1:] if w not in ("pre:", "post:")]


def layout(archive, gki, wanted, root, options=None, softdep=None, hwid=frozenset()):
    with tempfile.TemporaryDirectory() as t:
        with tarfile.open(archive) as tf:
            try:
                tf.extractall(t, filter="data")
            except TypeError:  # Python without extraction filters; the archive comes from Kleaf
                tf.extractall(t)
        (rel,) = os.listdir(os.path.join(t, "lib/modules"))
        src = os.path.join(t, "lib/modules", rel)
        dst = os.path.join(root, "lib/modules")
        os.makedirs(dst)

        deps = {}
        for line in open(os.path.join(src, "modules.dep")):
            mod, _, rest = line.partition(":")
            deps[mod] = rest.split()
        vendor = [m for m in deps if base(m) in wanted]
        if len(vendor) != len(wanted):
            raise SystemExit(f"not in the staging: {sorted(wanted - {base(m) for m in vendor})}")
        for m in vendor:
            for d in deps[m]:
                if base(d) not in wanted and base(d) not in gki:
                    raise SystemExit(f"{base(m)} needs {base(d)}, which is neither listed nor a GKI module")

        def path(m):
            return ("/system/lib/modules/" if base(m) in gki else "/vendor/lib/modules/") + base(m)

        # The ID-loaded set: vendor modules from `wanted`, and GKI modules, which ship in system_dlkm.
        hwid_gki = [m for m in deps if base(m) in hwid and base(m) in gki]
        missing = hwid - {base(m) for m in vendor} - {base(m) for m in hwid_gki}
        if missing:
            raise SystemExit(f"hwid list: neither a listed vendor module nor a GKI module: {sorted(missing)}")
        for m in hwid_gki:
            for d in deps[m]:
                if base(d) not in gki:
                    raise SystemExit(f"GKI module {base(m)} needs {base(d)}, which is not a GKI module")
        needed_gki = sorted({d for m in vendor + hwid_gki for d in deps[m] if base(d) in gki} | set(hwid_gki),
                            key=base)
        with open(os.path.join(dst, "modules.dep"), "w") as f:
            for m in vendor + needed_gki:
                f.write(f"{path(m)}:" + "".join(f" {path(d)}" for d in deps[m]) + "\n")
        for m in vendor:
            shutil.copy2(os.path.join(src, m), os.path.join(dst, base(m)))

        hwid_names = {canon(m) for m in hwid}
        names = {canon(m) for m in vendor} - hwid_names
        with open(os.path.join(src, "modules.alias")) as f:
            aliases = [l for l in f if l.startswith("alias ")]
        with open(os.path.join(dst, "modules.alias"), "w") as fo:
            fo.writelines(l for l in aliases if canon(l.split()[-1]) in names)
        with open(os.path.join(dst, "modules.hwid"), "w") as fo:
            fo.writelines(l for l in aliases if canon(l.split()[-1]) in hwid_names)
        with open(os.path.join(src, "modules.load")) as fi, open(os.path.join(dst, "modules.load"), "w") as fo:
            fo.writelines(base(l) + "\n" for l in fi if l.strip())
        for name in ("modules.blocklist", "modules.softdep", "modules.options"):
            if os.path.exists(os.path.join(src, name)):
                shutil.copy2(os.path.join(src, name), os.path.join(dst, name))
        open(os.path.join(dst, "modules.blocklist"), "a").close()
        if options:
            shutil.copyfile(options, os.path.join(dst, "modules.options"))
        open(os.path.join(dst, "modules.options"), "a").close()
        if softdep:
            with open(softdep) as fi, open(os.path.join(dst, "modules.softdep"), "a") as fo:
                fo.write(fi.read())
        open(os.path.join(dst, "modules.softdep"), "a").close()
        # A soft dependency on a module the image lacks would be skipped without a word at boot.
        shipped = {canon(m) for m in vendor + needed_gki}
        for line in open(os.path.join(dst, "modules.softdep")):
            for m in softdep_modules(line) or []:
                if canon(m) not in shipped and canon(m) not in {canon(g) for g in gki}:
                    raise SystemExit(f"modules.softdep: {m} is not in the image: {line.strip()}")
                if canon(m) not in shipped:
                    raise SystemExit(f"modules.softdep: {m} has no modules.dep line: {line.strip()}")
    return vendor, needed_gki


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--file-contexts", required=True)
    ap.add_argument("--modules-list", required=True)
    ap.add_argument("--modules-options")
    ap.add_argument("--modules-softdep")
    ap.add_argument("--hwid-list")
    ap.add_argument("inputs", nargs="+")
    a = ap.parse_args()
    gki = {base(l) for l in open(pick(a.inputs, "system_dlkm.modules.load")) if l.strip()}
    os.makedirs(a.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as w:
        root = os.path.join(w, "root")
        def names(path):
            return {l.strip() for l in open(path) if l.strip() and not l.startswith("#")}

        wanted = names(a.modules_list)
        hwid = names(a.hwid_list) if a.hwid_list else set()
        vendor, needed_gki = layout(pick(a.inputs, "vendor_dlkm_staging_archive.tar.gz"), gki, wanted, root,
                                    a.modules_options, a.modules_softdep, hwid)
        props = os.path.join(w, "props")
        with open(props, "w") as f:
            f.write("fs_type=erofs\nuse_dynamic_partition_size=true\nmount_point=vendor_dlkm\n"
                    f"selinux_fc={os.path.abspath(a.file_contexts)}\n")
        img = os.path.join(a.out, "vendor_dlkm.img")
        subprocess.run(["build_image", root, props, img, "/dev/null"], check=True)
        subprocess.run(["avbtool", "add_hashtree_footer", "--partition_name", "vendor_dlkm",
                        "--hash_algorithm", "sha256", "--image", img], check=True)
        for f in ("load", "blocklist", "dep", "options", "softdep", "hwid"):
            shutil.copy2(os.path.join(root, "lib/modules", f"modules.{f}"),
                         os.path.join(a.out, f"vendor_dlkm.modules.{f}"))
    print(f"vendor_dlkm: {len(vendor)} vendor modules; names {len(needed_gki)} GKI modules from system_dlkm: "
          + " ".join(base(m) for m in needed_gki) + f"; {len(hwid)} modules loaded by hardware ID")


if __name__ == "__main__":
    main()
