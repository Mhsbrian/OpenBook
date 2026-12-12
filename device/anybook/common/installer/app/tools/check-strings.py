#!/usr/bin/env python3
# Copyright (C) 2026 The OpenBook Authors
# SPDX-License-Identifier: Apache-2.0
"""Checks an app's strings against its code, in both directions.

Every <string> and <plurals> in res/values/strings.xml must be used (R.string.x or R.plurals.x in src/, @string/x in
AndroidManifest.xml or res/), and every such reference must be defined. Reads only; exit status 1 on a mismatch.

Usage: tools/check-strings.py [APP_DIR]   (default: the app this script belongs to)
"""
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

app = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent

defined = {}
for el in ET.parse(app / "res" / "values" / "strings.xml").getroot():
    if el.tag in ("string", "plurals"):
        key = (el.tag, el.get("name"))
        if key in defined:
            sys.exit(f"check-strings: {el.tag} {el.get('name')} is defined twice")
        defined[key] = True

# R.string.x in code (not android.R.string.x), @string/x in XML.
in_code = re.compile(r"(?<![\w.])R\.(string|plurals)\.(\w+)")
in_xml = re.compile(r"@(string|plurals)/(\w+)")
used = {}
sources = [(p, in_code) for p in sorted((app / "src").rglob("*")) if p.suffix in (".kt", ".java")]
sources += [(p, in_xml) for p in [app / "AndroidManifest.xml", *sorted((app / "res").rglob("*.xml"))]]
references = 0
for path, pattern in sources:
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for kind, name in pattern.findall(line):
            references += 1
            used.setdefault((kind, name), f"{path.relative_to(app)}:{n}")

unused = sorted(k for k in defined if k not in used)
undefined = sorted(k for k in used if k not in defined)
for kind, name in unused:
    print(f"check-strings: unused {kind}: {name}")
for kind, name in undefined:
    print(f"check-strings: undefined {kind}: {name} (first used at {used[(kind, name)]})")
strings = sum(1 for kind, _ in defined if kind == "string")
print(
    f"check-strings: {'FAILED' if unused or undefined else 'OK'} ({len(defined)} defined: {strings} strings, "
    f"{len(defined) - strings} plurals; {references} references to {len(used)} ids; "
    f"{len(unused)} unused, {len(undefined)} undefined)"
)
sys.exit(1 if unused or undefined else 0)
