#!/usr/bin/env python3
# Copyright (C) 2026 The OpenBook Authors
# SPDX-License-Identifier: Apache-2.0
"""Predict the colour roles the Themes design prototype draws with (ANAL-497): docs/themes-design/palettes.js.

For every colour source the prototype offers (OpenBook's eight wallpapers, the sample picture, six preset colours)
and each of the seven colour styles Android 17 allows system-wide (ThemeStyle: TONAL_SPOT, VIBRANT, EXPRESSIVE,
SPRITZ, RAINBOW, FRUIT_SALAD, MONOCHROMATIC), it writes the light and the dark scheme's roles, plus the four tones
Launcher3 draws Minimal icons with (iconloaderlib res/values-v31 and values-night-v31: accent1_100/_700,
accent1_200 on accent2_800).

These are PREDICTIONS. The schemes come from materialyoucolor (MIT), the port scripts/brand/monet.py uses, with
spec 2025; AOSP 17 asks for spec 2026, which the port does not have. Wallpaper seeds are monet.py's
(assets/wallpapers/monet.json). The device's own values are the truth for the build (docs/themes-design.md §8).
Contrast level is Default (0.0) only.

usage: themes-palettes.py [--check] [--picture RASTER]
  (no option)       rewrite docs/themes-design/palettes.js
  --check           exit 1 if the committed file differs from what this script computes
  --picture RASTER  take the sample picture's seed from a raster of docs/themes-design/picture.svg (monet.py's
                    WallpaperColors port) instead of the seed already in palettes.js
Run it with the brand venv (scripts/brand/requirements.txt), as scripts/ui/render-themes-design.sh does.
"""
import json
import pathlib
import re
import sys

from materialyoucolor.dynamiccolor.material_dynamic_colors import MaterialDynamicColors
from materialyoucolor.hct import Hct
from materialyoucolor.scheme.scheme_expressive import SchemeExpressive
from materialyoucolor.scheme.scheme_fruit_salad import SchemeFruitSalad
from materialyoucolor.scheme.scheme_monochrome import SchemeMonochrome
from materialyoucolor.scheme.scheme_neutral import SchemeNeutral
from materialyoucolor.scheme.scheme_rainbow import SchemeRainbow
from materialyoucolor.scheme.scheme_tonal_spot import SchemeTonalSpot
from materialyoucolor.scheme.scheme_vibrant import SchemeVibrant

R = pathlib.Path(__file__).resolve().parents[2]
OUT = R / "docs/themes-design/palettes.js"
SPEC = "2025"
# com.android.systemui.monet.ColorScheme maps SPRITZ to SchemeNeutral; the others by name.
STYLES = {"tonal-spot": SchemeTonalSpot, "vibrant": SchemeVibrant, "expressive": SchemeExpressive,
          "spritz": SchemeNeutral, "rainbow": SchemeRainbow, "fruit-salad": SchemeFruitSalad,
          "monochrome": SchemeMonochrome}
ROLES = ["primary", "onPrimary", "primaryContainer", "onPrimaryContainer", "secondaryContainer",
         "onSecondaryContainer", "tertiaryContainer", "onTertiaryContainer", "error", "errorContainer",
         "onErrorContainer", "surface", "surfaceContainerLowest", "surfaceContainerLow", "surfaceContainer",
         "surfaceContainerHigh", "surfaceContainerHighest", "onSurface", "onSurfaceVariant", "outline",
         "outlineVariant", "inverseSurface", "inverseOnSurface"]
# Minimal icons: system_accent1_100, _200, _700 and system_accent2_800 are tones 90, 80, 30 and 20.
TONES = [("accent1_100", "primary_palette", 90), ("accent1_200", "primary_palette", 80),
         ("accent1_700", "primary_palette", 30), ("accent2_800", "secondary_palette", 20)]
# Preset colours for "A colour": the brand's hues (assets/README.md) and two complements.
PRESETS = {"indigo": "#4355B9", "violet": "#7A4CE0", "rose": "#FF7A9C", "amber": "#FFB38A", "teal": "#1F9E96",
           "moss": "#5B8C4A"}
GOOGLE_BLUE = 0xFF1B6EF3


def hexc(argb):
    return "%06X" % (argb & 0xFFFFFF)


def packed(seed, style, dark):
    hct = Hct.from_int(int(seed[1:], 16) | 0xFF000000)
    if hct.chroma < 5:      # ColorScheme: a seed this grey falls back to Google blue
        hct = Hct.from_int(GOOGLE_BLUE)
    scheme = STYLES[style](hct, dark, 0.0, spec_version=SPEC)
    mdc = MaterialDynamicColors(spec=SPEC)
    out = [hexc(getattr(mdc, role).get_argb(scheme)) for role in ROLES]
    out += [hexc(getattr(scheme, palette).tone(tone)) for _, palette, tone in TONES]
    return "".join(out)


def picture_seed(raster):
    sys.path.insert(0, str(R / "scripts/brand"))
    import monet
    seeds, _ = monet.seed_colors(monet.wallpaper_colors(raster))
    return monet.hexc(seeds[0])


def committed_picture_seed():
    found = re.search(r'"picture": "(#[0-9A-F]{6})"', OUT.read_text()) if OUT.exists() else None
    if not found:
        sys.exit("no picture seed yet: pass --picture RASTER (scripts/ui/render-themes-design.sh palettes does)")
    return found.group(1)


def build(picture):
    monet = json.loads((R / "assets/wallpapers/monet.json").read_text())
    seeds = {name[len("openbook-"):-len(".jpg")]: entry["seeds"][0] for name, entry in sorted(monet.items())}
    seeds["picture"] = picture
    seeds.update(PRESETS)
    data = {
        "spec": f"materialyoucolor, spec {SPEC}: a prediction. AOSP 17 asks for spec 2026.",
        "roles": ROLES + [name for name, _, _ in TONES],
        "styles": list(STYLES),
        "seeds": seeds,
        "p": {src: {style: [packed(seed, style, False), packed(seed, style, True)] for style in STYLES}
              for src, seed in seeds.items()},
    }
    head = ("/* Generated by scripts/ui/themes-palettes.py; do not edit. Predicted colour roles for the Themes design\n"
            "   prototype (docs/themes-design.md §8): p[source][style] = [light, dark], six hex digits per role, in the\n"
            "   order of `roles`. The device's own values are the truth for the build. */\n")
    return head + "const OB_PAL = " + json.dumps(data, indent=1) + ";\n"


def main():
    args = sys.argv[1:]
    picture = picture_seed(args[args.index("--picture") + 1]) if "--picture" in args else committed_picture_seed()
    text = build(picture)
    if "--check" in args:
        if not OUT.exists() or OUT.read_text() != text:
            sys.exit(f"{OUT.relative_to(R)} is not what themes-palettes.py computes; rerun it")
        print(f"{OUT.relative_to(R)}: up to date")
        return
    OUT.write_text(text)
    print(OUT)


if __name__ == "__main__":
    main()
