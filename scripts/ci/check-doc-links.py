#!/usr/bin/env python3
"""Check the relative links in Markdown files: every linked file exists, and every #anchor names a heading.

usage: check-doc-links.py [--external] [FILE.md ...]      default: every Markdown file Git tracks

Checks Markdown links and images ([text](target), ![alt](target)) and HTML href, src and srcset attributes. External
links (http:, https:, mailto:) are listed with --external but not fetched: fetch them once by hand. Anchors follow
GitHub's heading slugs (lowercase, punctuation dropped, spaces to hyphens, -1, -2 ... for repeats). Exit 1 on any
broken link.
"""
import argparse
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MD_LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
HTML_ATTR = re.compile(r"""\b(?:href|src)\s*=\s*["']([^"']+)["']""", re.I)
SRCSET = re.compile(r"""\bsrcset\s*=\s*["']([^"']+)["']""", re.I)
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
EXTERNAL = ("http://", "https://", "mailto:")


def rel(path):
    try:
        return path.relative_to(ROOT)
    except ValueError:
        return path


def strip_code(lines, inline=True):
    """Lines outside fenced code blocks, with inline code spans blanked (inline=True)."""
    out, fenced = [], False
    for line in lines:
        if FENCE.match(line):
            fenced = not fenced
            out.append("")
            continue
        out.append("" if fenced else re.sub(r"`[^`]*`", "", line) if inline else line)
    return out


def slugs(path):
    """GitHub's anchors for the headings of a Markdown file (and explicit id/name anchors)."""
    seen, found = {}, set()
    text = path.read_text(encoding="utf-8")
    for line in strip_code(text.splitlines(), inline=False):
        for m in re.finditer(r"""<a\s+(?:id|name)\s*=\s*["']([^"']+)["']""", line, re.I):
            found.add(m.group(1))
        h = HEADING.match(line)
        if not h:
            continue
        title = re.sub(r"<[^>]+>", "", h.group(2))                 # inline HTML
        title = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", title)   # links keep their text
        slug = re.sub(r"[^\w\- ]", "", title.lower().replace("`", "")).replace(" ", "-")
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        found.add(slug if n == 0 else f"{slug}-{n}")
    return found


def targets(text):
    for lineno, line in enumerate(strip_code(text.splitlines()), 1):
        for m in MD_LINK.finditer(line):
            yield lineno, m.group(1)
        for m in HTML_ATTR.finditer(line):
            yield lineno, m.group(1)
        for m in SRCSET.finditer(line):
            for part in m.group(1).split(","):
                if part.strip():
                    yield lineno, part.strip().split()[0]


def check(md, external):
    errors, ext = [], []
    for lineno, target in targets(md.read_text(encoding="utf-8")):
        where = f"{rel(md)}:{lineno}"
        if target.startswith(EXTERNAL):
            ext.append(f"{where}: {target}")
            continue
        path, _, anchor = target.partition("#")
        dest = md if not path else (md.parent / urllib.parse.unquote(path)).resolve()
        if path and not dest.exists():
            errors.append(f"{where}: missing file {target}")
            continue
        if anchor and dest.suffix == ".md" and urllib.parse.unquote(anchor) not in slugs(dest):
            errors.append(f"{where}: no heading for #{anchor} in {rel(dest)}")
    return errors, ext


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--external", action="store_true", help="also list external links (not fetched)")
    a = ap.parse_args()
    if not a.files:
        a.files = subprocess.run(["git", "ls-files", "*.md"], cwd=ROOT, check=True, capture_output=True,
                                 text=True).stdout.split()
    errors, ext, count = [], [], 0
    for f in a.files:
        md = (ROOT / f).resolve()
        e, x = check(md, a.external)
        errors += e
        ext += x
        count += 1
    for line in errors:
        print(f"BROKEN {line}")
    if a.external:
        for line in ext:
            print(f"EXTERNAL {line}")
    print(f"{count} file(s), {len(errors)} broken relative link(s)", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
