#!/usr/bin/env bash
# Render the README / marketing art in assets/readme/ from assets/src/readme-art.html with headless Chromium.
# Inputs come from the maintainers' evidence store, never from the repository (CONTRIBUTING.md): the installer design
# renders (design/installer-design/png/) and real captures of our build (repo-evidence/, the archive of the old
# evidence/ folder, and dated capture folders such as 2026-12-01-anal527-readme/). They are linked into
# assets/src/inputs (gitignored). Fonts (Roboto Flex OFL-1.1, Material Symbols Apache-2.0) are fetched once into the
# host data dir and linked into assets/src/fonts (gitignored); never committed.
#
# usage: render-readme-assets.sh            needs chromium (or google-chrome) and ImageMagick (magick)
# Env: OPENBOOK_EVIDENCE (default ~/anybook/evidence/openbook)
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd); S=$R/assets/src; O=$R/assets/readme
A=${OPENBOOK_HOME:-${ANYBOOK_HOME:-$HOME/anybook}}; F=$A/installer/fonts
E=${OPENBOOK_EVIDENCE:-$A/evidence/openbook}; EV=$E/repo-evidence; IN=$S/inputs
CHROME=${CHROME:-$(command -v chromium || command -v google-chrome || command -v chrome)}
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
mkdir -p "$F" "$O/icons"
[ -s "$F/RobotoFlex.ttf" ] || curl -sSLf -o "$F/RobotoFlex.ttf" \
  "https://github.com/google/fonts/raw/main/ofl/robotoflex/RobotoFlex%5BGRAD,XOPQ,XTRA,YOPQ,YTAS,YTDE,YTFI,YTLC,YTUC,opsz,slnt,wdth,wght%5D.ttf"
[ -s "$F/MaterialSymbolsRounded.ttf" ] || curl -sSLf -o "$F/MaterialSymbolsRounded.ttf" \
  "https://github.com/google/material-design-icons/raw/master/variablefont/MaterialSymbolsRounded%5BFILL,GRAD,opsz,wght%5D.ttf"
ln -sfn "$F" "$S/fonts"
rm -rf "$IN"; mkdir -p "$IN"
for f in "$E"/design/installer-design/png/*.png; do ln -s "$f" "$IN/"; done
# The desktop: real Cuttlefish captures of build 20261106.393 (OpenBook Launcher at main's pin), taken 2026-12-01 in
# each theme (ANAL-527; provenance.txt in the same folder).
D=$E/2026-12-01-anal527-readme/vm
ln -s "$D/12-allapps-light.png" "$IN/desktop.png"; ln -s "$D/13-allapps-dark.png" "$IN/desktop-dark.png"
for f in "$IN"/*; do [ -e "$f" ] || { echo "missing input: $(readlink "$f") (OPENBOOK_EVIDENCE=$E)" >&2; exit 1; }; done

shot(){ # out query width height scale
  "$CHROME" --headless=new --disable-gpu --no-sandbox --hide-scrollbars --allow-file-access-from-files \
    --default-background-color=00000000 --force-device-scale-factor="$5" --window-size="$3,$4" \
    --virtual-time-budget=5000 --screenshot="$1" "file://$S/readme-art.html$2" 2>/dev/null
}
jpg(){ # png -> progressive JPEG (gradients and screenshots compress far better than PNG at the same quality)
  magick "$1" -strip -interlace JPEG -sampling-factor 4:2:0 -quality "${3:-88}" "$2"
}

for t in light dark; do
  shot "$TMP/hero-$t.png"     "?art=hero&theme=$t"     1200 520 2 && jpg "$TMP/hero-$t.png"     "$O/hero-$t.jpg"
  shot "$TMP/showcase-$t.png" "?art=showcase&theme=$t" 1200 560 2 && jpg "$TMP/showcase-$t.png" "$O/showcase-$t.jpg"
  shot "$TMP/desktop-$t.png"  "?art=desktop&theme=$t"  1200 720 2 && jpg "$TMP/desktop-$t.png"  "$O/desktop-$t.jpg"
done
# GitHub social preview: 1280x640, under 1 MB (set it under Settings > General > Social preview).
shot "$TMP/social2x.png" "?art=social&theme=light" 1280 640 2 \
  && magick "$TMP/social2x.png" -filter Lanczos -resize 1280x640 "$TMP/social.png" && jpg "$TMP/social.png" "$O/social-preview.jpg" 92
# App icon (transparent PNG) and the feature icons used in the README highlights grid.
shot "$R/assets/brand/openbook-icon-512.png" "?art=appicon" 512 512 1
for g in desktop_windows memory apps usb verified_user science developer_board system_update palette auto_awesome; do
  shot "$O/icons/$g.png" "?art=icon&glyph=$g" 96 96 2
done
magick mogrify -strip "$R/assets/brand/openbook-icon-512.png" "$O"/icons/*.png
# Quire in the README: real captures from the evidence store (QEMU runs of the G14 image, 2026-10-19), cropped to the note.
quire(){ magick "$EV/$1" -crop "$2" +repage -resize "$3" -strip -interlace JPEG -sampling-factor 4:2:0 -quality 86 "$O/$4"; }
quire 2026-10-19-quire-q6/vm/prompt-dark.png                          600x600+98+300   720x720 quire-ask.jpg
quire 2026-10-19-quire-g14/quire-vm/quire/control-mirror.png          1160x1160+220+30 720x720 quire-mirror.jpg
quire 2026-10-19-quire-q6/vm/glass-destructive-question.png           700x510+0+40     960x700 quire-confirm.jpg
quire 2026-10-19-quire-q6/vm/settings-changes-undo.png                800x583+0+240    960x700 quire-undo.jpg
ls -l "$O" "$O/icons" "$R/assets/brand"
