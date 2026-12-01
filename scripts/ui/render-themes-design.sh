#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Render the Themes design (docs/themes-design/index.html, ANAL-497) to images with headless Chromium.
#
#   dp        1920x1200 dp at 1x   -> 1920x1200 PNG      (the QEMU image at 160 dpi)      <design>/png/
#   g14       1920x1200 dp at 1.5x -> 2880x1800 JPEG q92 (the G14 panel at 240 dpi)       <design>/g14/
#   pairs     each screen, light beside dark, 2880x900 JPEG: the set to attach to an issue <design>/pairs/
#   variants  the screens a switch changes: ?fallback=1 (every HYPOTHESIS as its fallback), ?stage=2 (what the first
#             build has) and ?glass=0 (blur off), light and dark                           <design>/png/variants/
#   looks     the gallery with each built-in theme on the desk, light and dark, tiled      <design>/png/looks.png
#   sheet     every screen, light, on one contact sheet                                    <design>/png/sheet.jpg
#   palettes  rewrite docs/themes-design/palettes.js (scripts/ui/themes-palettes.py), the sample picture's seed included
#   check     palettes.js is what themes-palettes.py computes, and every contrast pair passes (themes-contrast.py)
#   fonts     only link the fonts, to open the prototype in a browser
#
# Text fonts are the image's own files in device/anybook/common/desktop/fonts/. Material Symbols Rounded (Apache-2.0)
# is the one scripts/quire/render-design.sh fetches into the host data dir; it is linked into docs/themes-design/fonts/,
# which is gitignored. Renders are output, not source: they go to the design store, never into Git (CONTRIBUTING.md).
# Every render is a design with sample data, and has to be labelled so wherever it is shown (assets/README.md).
#
# usage: render-themes-design.sh [dp|g14|pairs|variants|looks|sheet|palettes|check|fonts|all] [SCREEN...]
#        default: all = dp g14 pairs variants looks sheet, every screen
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd); D=$R/docs/themes-design
A=${OPENBOOK_HOME:-${ANYBOOK_HOME:-$HOME/anybook}}; F=$A/quire/fonts; V=$A/tools-local/brand-venv
O=${OPENBOOK_EVIDENCE:-$A/evidence/openbook}/design/themes-design
CHROME=${CHROME:-$(command -v chromium || command -v google-chrome || command -v chrome)}
WHAT=${1:-all}; shift || true
SCREENS=("$@")
[ ${#SCREENS[@]} -gt 0 ] || SCREENS=(gallery gallery-focus menu editor wallpaper daynight icons icons-app type pointer sound
  applying applied undone dropped picture picture-drop picture-refused import current empty loading failed missing recipes)

fonts(){
  mkdir -p "$F"
  [ -s "$F/MaterialSymbolsRounded.ttf" ] || curl -sSLf -o "$F/MaterialSymbolsRounded.ttf" \
    "https://github.com/google/material-design-icons/raw/master/variablefont/MaterialSymbolsRounded%5BFILL,GRAD,opsz,wght%5D.ttf"
  ln -sfn "$F" "$D/fonts"
}
venv(){ # the brand venv, as scripts/brand/render-brand-assets.sh builds it
  local want; want=$(sha256sum "$R/scripts/brand/requirements.txt" | cut -d' ' -f1)
  if [ "$(cat "$V/.requirements.sha256" 2>/dev/null)" != "$want" ]; then
    rm -rf "$V"; mkdir -p "$(dirname "$V")"; python3 -m venv "$V"
    "$V/bin/pip" install -q --disable-pip-version-check -r "$R/scripts/brand/requirements.txt"
    echo "$want" > "$V/.requirements.sha256"
  fi
}
shot(){ # out query scale
  "$CHROME" --headless=new --disable-gpu --no-sandbox --hide-scrollbars --force-device-scale-factor="$3" \
    --window-size=1920,1200 --virtual-time-budget=6000 --screenshot="$1" "file://$D/index.html?$2" 2>/dev/null
  [ -s "$1" ] || { echo "no render: $1" >&2; exit 1; }
  echo "$1"
}
render_size(){ # dp|g14
  local out sc s v
  case $1 in dp) out=$O/png; sc=1 ;; g14) out=$O/g14; sc=1.5 ;; esac
  mkdir -p "$out"
  for s in "${SCREENS[@]}"; do
    shot "$out/$s.png" "screen=$s" "$sc"; shot "$out/$s-dark.png" "screen=$s&theme=dark" "$sc"
    if [ "$1" = g14 ]; then
      for v in "$s" "$s-dark"; do magick "$out/$v.png" -quality 92 -sampling-factor 1x1 "$out/$v.jpg" && rm "$out/$v.png"; done
    fi
  done
}
render_pairs(){ # light | dark, with a strip that says it is a design
  local T s; T=$(mktemp -d); mkdir -p "$O/pairs"
  for s in "${SCREENS[@]}"; do
    shot "$T/l.png" "screen=$s" 1 >/dev/null; shot "$T/d.png" "screen=$s&theme=dark" 1 >/dev/null
    magick "$T/l.png" "$T/d.png" +append -resize 2880x900 -gravity south -background '#1B1B21' -splice 0x32 \
      -fill '#FFFFFF' -font "$R/device/anybook/common/desktop/fonts/googlesansflex/GoogleSansFlex-VF.ttf" -pointsize 15 \
      -annotate +0+7 "OpenBook Themes · design, not a screenshot · sample data · ?screen=$s · light and dark" \
      -quality 90 "$O/pairs/$s.jpg"
    echo "$O/pairs/$s.jpg"
  done
  rm -rf "$T"
}
render_variants(){
  local out=$O/png/variants s; mkdir -p "$out"
  for s in gallery editor daynight wallpaper type; do
    shot "$out/$s-fallback.png" "screen=$s&fallback=1" 1; shot "$out/$s-fallback-dark.png" "screen=$s&fallback=1&theme=dark" 1
  done
  for s in gallery editor icons wallpaper; do
    shot "$out/$s-stage2.png" "screen=$s&stage=2" 1; shot "$out/$s-stage2-dark.png" "screen=$s&stage=2&theme=dark" 1
  done
  for s in gallery editor applied; do
    shot "$out/$s-blur-off.png" "screen=$s&glass=0" 1; shot "$out/$s-blur-off-dark.png" "screen=$s&glass=0&theme=dark" 1
  done
}
render_looks(){ # the gallery on each built-in theme's desk: Themes itself takes the look's colours
  local T w th tiles=(); T=$(mktemp -d)
  for th in light dark; do for w in folio bloom strata tide; do
    shot "$T/$w-$th.png" "screen=gallery-focus&wall=$w&theme=$th" 1 >/dev/null
    magick "$T/$w-$th.png" -resize 50% "$T/t-$w-$th.png"; tiles+=("$T/t-$w-$th.png")
  done; done
  magick montage "${tiles[@]}" -tile 4x2 -geometry +8+8 -background '#1B1B21' "$O/png/looks.png"
  echo "$O/png/looks.png"; rm -rf "$T"
}
render_sheet(){
  local T s tiles=(); T=$(mktemp -d)
  for s in "${SCREENS[@]}"; do
    shot "$T/$s.png" "screen=$s" 1 >/dev/null
    magick "$T/$s.png" -resize 25% -gravity north -background '#1B1B21' -fill '#FFFFFF' \
      -font "$R/device/anybook/common/desktop/fonts/googlesansflex/GoogleSansFlex-VF.ttf" -pointsize 13 -splice 0x22 -annotate +0+4 "$s" "$T/t-$s.png"
    tiles+=("$T/t-$s.png")
  done
  magick montage "${tiles[@]}" -tile 6x -geometry +6+6 -background '#1B1B21' -quality 90 "$O/png/sheet.jpg"
  echo "$O/png/sheet.jpg"; rm -rf "$T"
}
palettes(){
  local T; T=$(mktemp -d); venv
  magick -background none "$D/picture.svg" -resize 1920x1200 "$T/picture.png"
  "$V/bin/python" -I "$R/scripts/ui/themes-palettes.py" --picture "$T/picture.png"; rm -rf "$T"
}
check(){ venv; "$V/bin/python" -I "$R/scripts/ui/themes-palettes.py" --check; python3 "$R/scripts/ui/themes-contrast.py" >/dev/null; }

case $WHAT in
  fonts) fonts; echo "$D/index.html?play=1" ;;
  palettes) palettes ;;
  check) check ;;
  dp|g14) fonts; mkdir -p "$O/png"; render_size "$WHAT" ;;
  pairs) fonts; render_pairs ;;
  variants) fonts; render_variants ;;
  looks) fonts; mkdir -p "$O/png"; render_looks ;;
  sheet) fonts; mkdir -p "$O/png"; render_sheet ;;
  all) fonts; mkdir -p "$O/png"; render_size dp; render_size g14; render_pairs; render_variants; render_looks; render_sheet ;;
  *) echo "usage: $0 [dp|g14|pairs|variants|looks|sheet|palettes|check|fonts|all] [SCREEN...]" >&2; exit 2 ;;
esac
