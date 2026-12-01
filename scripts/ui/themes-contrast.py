#!/usr/bin/env python3
# Copyright (C) 2026 The OpenBook Authors
# SPDX-License-Identifier: Apache-2.0
"""Check WCAG contrast for every text and mark the Themes design draws, in every state (ANAL-497).

Scored the way scripts/ui/launcher-contrast.py scores the launcher: each pair names its whole stack, back to front
(the window's glass, paper on it, a second sheet of paper for a choice tile, a field, a state layer), the stack is
composited over black and over white, and the lower ratio counts. That bounds every wallpaper: the blur averages what
is behind the glass and never makes it darker than black or lighter than white. Each stack is also scored with the
platform's blur off (glass at 96 %, paper and fields opaque), and the lower of the two counts.

Unlike the launcher's check, this one runs every pair on every palette the prototype can put on a desk: each colour
source (OpenBook's eight wallpapers, the sample picture, six preset colours) in each of the seven colour styles,
light and dark, read from docs/themes-design/palettes.js. A theme changes the colours Themes itself is drawn in, so
"a theme can't break legibility" has to hold for all of them. The palettes are predictions (themes-palettes.py).

Tokens (alphas) are read from docs/themes-design/index.html; the tokens derived from roles (ink, soft ink, glass,
paper, the field, Minimal icons, the sample window) are derived here as docs/themes-design/themes.js derives them.

Targets: 4.5:1 for text, 3:1 for marks, icons and focus rings (WCAG 2.2, 1.4.3 and 1.4.11). Two-tone marks that sit
on a wallpaper are checked as technique C40: the two tones at least 9:1 apart. Decorative marks have no target.

usage: themes-contrast.py [--md] [--all] [--sweep] [--device FILE]      exit 1 if any pair misses its target
  --md     the table for docs/themes-design.md §8
  --all    one line per pair and palette, not only each pair's worst
  --sweep  also every tenth hue as a seed, at two chromas, in every style (needs the brand venv: materialyoucolor)
  --device the palettes a device reports, from FILE (scripts/ui/themes-vm-check.py, step palettes), not the predictions
"""
import importlib.util
import json
import pathlib
import re
import sys

R = pathlib.Path(__file__).resolve().parents[2]
css = (R / 'docs/themes-design/index.html').read_text()
pal = (R / 'docs/themes-design/palettes.js').read_text()
PAL = json.loads(pal[pal.index('{'):pal.rindex('}') + 1])
# --device FILE: score the palettes a device reports instead of the predictions (ANAL-488): the same layout as
# palettes.js (roles in its order, p[source][style] = [light, dark]), written by scripts/ui/themes-vm-check.py.
DEVICE = None
if '--device' in sys.argv:
    DEVICE = json.loads(pathlib.Path(sys.argv[sys.argv.index('--device') + 1]).read_text())
    if DEVICE['roles'] != PAL['roles']:
        sys.exit('themes-contrast: the device file names other roles than palettes.js')
ROOT = dict(re.findall(r'--([\w-]+):\s*([^;]+);', re.search(r':root\s*\{(.*?)\n\}', css, re.S).group(1)))
A = {k: float(ROOT[k]) for k in ('glass-a', 'bar-a', 'glass-solid-a', 'paper-a-light', 'paper-a-dark', 'field-a-light',
                                 'field-a-dark', 'hover-a', 'press-a', 'sel-a')}
H, P, SEL = A['hover-a'], A['press-a'], A['sel-a']
TEXT, MARK = 4.5, 3.0
BUILTIN = {('folio', 'tonal-spot'), ('bloom', 'vibrant'), ('strata', 'spritz'), ('tide', 'expressive')}


def rgb(h): return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
def over(fg, a, bg): return tuple(f * a + b * (1 - a) for f, b in zip(fg, bg))


def lum(c):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tokens(packed, dark):
    """Role colours and the tokens themes.js derives from them (vars())."""
    t = {r: rgb(packed[i * 6:i * 6 + 6]) for i, r in enumerate(PAL['roles'])}
    t['tint'] = t['surfaceContainer'] if dark else t['surface']
    t['ink'] = t['onSurface']
    t['inkSoft'] = over(t['onSurface'], .85, t['tint'])
    t['paperC'] = t['surfaceContainerHigh'] if dark else t['surfaceContainerLowest']
    t['fieldC'] = t['surfaceContainerHighest'] if dark else t['surfaceContainerLowest']
    t['paperA'] = A['paper-a-dark'] if dark else A['paper-a-light']
    t['fieldA'] = A['field-a-dark'] if dark else A['field-a-light']
    t['miBg'], t['miFg'] = (t['accent2_800'], t['accent1_200']) if dark else (t['accent1_100'], t['accent1_700'])
    t['winBg'] = t['surfaceContainerLow'] if dark else t['surface']
    t['winCaption'] = t['surfaceContainer']
    t['white'], t['black'] = (255, 255, 255), (0, 0, 0)
    return t


def stack(layers, t, back, blur):
    """Composite a stack, back to front, over a backdrop. blur False: the platform's blur-off fallback."""
    c = back
    for l in layers:
        if l == 'glass': c = over(t['tint'], A['glass-a'] if blur else A['glass-solid-a'], c)
        elif l == 'bar': c = over(t['tint'], A['bar-a'] if blur else A['glass-solid-a'], c)
        elif l == 'paper': c = over(t['paperC'], t['paperA'] if blur else 1.0, c)
        elif l == 'field': c = over(t['fieldC'], t['fieldA'] if blur else 1.0, c)
        elif isinstance(l, float): c = over(t['onSurface'], l, c)        # a state layer: onSurface at alpha
        elif isinstance(l, tuple): c = over(t[l[0]], l[1], c)             # a role at alpha
        else: c = t[l]                                                    # an opaque role
    return c


G, PG, PPG = ['glass'], ['glass', 'paper'], ['glass', 'paper', 'paper']     # glass; paper on it; a tile on that paper
SC, PRI = ['secondaryContainer'], ['primary']
# (area, pair, foreground, stack, target)   target None = decorative
PAIRS = [
    # the window: header, titles, the status chips
    ('window', 'Title, breadcrumb, headings, labels', 'ink', G, TEXT),
    ('window', 'Lead, counts, sub-lines (soft ink)', 'inkSoft', G, TEXT),
    ('window', 'Themes mark', 'primary', G, MARK),
    ('window', 'Chevron and info icons', 'onSurfaceVariant', G, MARK),
    ('window', 'Close and back buttons (ink)', 'ink', G, MARK),
    ('window', 'Close and back buttons, hovered', 'ink', G + [H], MARK),
    ('window', 'Close and back buttons, pressed', 'ink', G + [P], MARK),
    ('window', 'Focus ring on glass', 'primary', G, MARK),
    ('window', 'Clock and status icons on their chips', 'ink', G, TEXT),
    # buttons (Quire's four)
    ('buttons', 'Filled: label', 'onPrimary', PRI, TEXT),
    ('buttons', 'Filled: label, hovered', 'onPrimary', PRI + [H], TEXT),
    ('buttons', 'Filled: label, pressed (the layer stays at 8 %)', 'onPrimary', PRI + [H], TEXT),
    ('buttons', 'Filled: the button against glass', 'primary', G, MARK),
    ('buttons', 'Tonal: label and icon', 'onSecondaryContainer', SC, TEXT),
    ('buttons', 'Tonal: label, hovered', 'onSecondaryContainer', SC + [H], TEXT),
    ('buttons', 'Tonal: label, pressed (the layer stays at 8 %)', 'onSecondaryContainer', SC + [H], TEXT),
    ('buttons', 'Paper: label and icon', 'ink', PG, TEXT),
    ('buttons', 'Paper: label, hovered', 'ink', PG + [H], TEXT),
    ('buttons', 'Paper: label, pressed', 'ink', PG + [P], TEXT),
    ('buttons', 'Paper button on the panel', 'ink', PPG, TEXT),
    ('buttons', 'Text: label and icon', 'ink', G, TEXT),
    ('buttons', 'Text: label, hovered', 'ink', G + [H], TEXT),
    ('buttons', 'Text: label, pressed', 'ink', G + [P], TEXT),
    ('buttons', 'Text button on the panel, hovered', 'ink', PG + [H], TEXT),
    ('buttons', 'Apply while it reads "On your desk" (inactive)', 'ink', G + [.10], TEXT),
    ('buttons', 'Apply while applying: label and ring', 'onPrimary', PRI, TEXT),
    # chips
    ('chips', 'On your desk', 'onPrimaryContainer', ['primaryContainer'], TEXT),
    ('chips', 'Edited, Not saved', 'onTertiaryContainer', ['tertiaryContainer'], TEXT),
    ('chips', 'Icon pack missing', 'onErrorContainer', ['errorContainer'], TEXT),
    ('chips', 'OpenBook’s', 'ink', PG, TEXT),
    # gallery
    ('gallery', 'Card: name', 'ink', G, TEXT),
    ('gallery', 'Card: name, hovered', 'ink', G + [H], TEXT),
    ('gallery', 'Card: name, pressed', 'ink', G + [P], TEXT),
    ('gallery', 'Card: recipe line (soft ink)', 'inkSoft', G, TEXT),
    ('gallery', 'Card: recipe line, hovered or pressed (turns to ink)', 'ink', G + [P], TEXT),
    ('gallery', 'Card: more button (ink)', 'ink', G, MARK),
    ('gallery', 'Card: more button, pressed on a hovered card', 'ink', G + [H, P], MARK),
    ('gallery', 'Card: focus ring', 'primary', G, MARK),
    ('gallery', 'New theme: label', 'ink', PG, TEXT),
    ('gallery', 'New theme: label, hovered', 'ink', PG + [H], TEXT),
    ('gallery', 'New theme: sub-line (soft ink)', 'inkSoft', PG, TEXT),
    ('gallery', 'New theme: sub-line, hovered', 'inkSoft', PG + [H], TEXT),
    ('gallery', 'New theme: plus', 'onSurfaceVariant', PG, MARK),
    ('gallery', 'New theme: plus, hovered', 'onSurfaceVariant', PG + [H], MARK),
    ('gallery', 'Banner and empty state: text', 'ink', PG, TEXT),
    ('gallery', 'Banner and empty state: sub-line (soft ink)', 'inkSoft', PG, TEXT),
    ('gallery', 'Banner and empty state: icon', 'onSurfaceVariant', PG, MARK),
    ('gallery', 'Loading: placeholder bars', ('onSurface', .12), G, None),
    # the Undo bar
    ('undo', 'Message', 'ink', PG, TEXT),
    ('undo', 'What Undo brings back (soft ink)', 'inkSoft', PG, TEXT),
    ('undo', 'Tick', 'onPrimary', PRI, MARK),
    ('undo', 'Tick’s disc on the bar', 'primary', PG, MARK),
    ('undo', 'Info icon (changes dropped, theme deleted)', 'onSurfaceVariant', PG, MARK),
    # menu (the launcher's)
    ('menu', 'Label', 'ink', G, TEXT),
    ('menu', 'Label, hovered', 'ink', G + [H], TEXT),
    ('menu', 'Key hint (soft ink)', 'inkSoft', G, TEXT),
    ('menu', 'Key hint, hovered (turns to ink)', 'ink', G + [H], TEXT),
    ('menu', 'Icon', 'onSurfaceVariant', G, MARK),
    ('menu', 'Icon, hovered', 'onSurfaceVariant', G + [H], MARK),
    ('menu', 'Row focus ring', 'primary', G, MARK),
    ('menu', 'Divider', 'outlineVariant', G, None),
    # editor: identity, the view switch, the footer
    ('editor', 'Theme name in its field', 'ink', ['glass', 'field'], TEXT),
    ('editor', 'Caret and focus ring of the name field', 'primary', ['glass', 'field'], MARK),
    ('editor', 'Name field focus ring against glass', 'primary', G, MARK),
    ('editor', 'Changed list: text', 'ink', G, TEXT),
    ('editor', 'Changed list, day and night labels: icons', 'onSurfaceVariant', G, MARK),
    ('editor', 'Footer hint (soft ink)', 'inkSoft', G, TEXT),
    ('editor', 'Failed apply: message', 'ink', G, TEXT),
    ('editor', 'Failed apply: icon', 'error', G, MARK),
    # segmented control: a paper track on glass or on the panel
    ('segmented', 'Choice: label, on glass', 'ink', PG, TEXT),
    ('segmented', 'Choice: label, hovered', 'ink', PG + [H], TEXT),
    ('segmented', 'Choice: icon', 'onSurfaceVariant', PG, MARK),
    ('segmented', 'Choice: icon, hovered', 'onSurfaceVariant', PG + [H], MARK),
    ('segmented', 'Choice: label, on the panel', 'ink', PPG, TEXT),
    ('segmented', 'Choice: label, on the panel, hovered', 'ink', PPG + [H], TEXT),
    ('segmented', 'Chosen: label and icon', 'onSecondaryContainer', SC, TEXT),
    ('segmented', 'Chosen: label, hovered', 'onSecondaryContainer', SC + [H], TEXT),
    ('segmented', 'Focus ring on the track', 'primary', PG, MARK),
    # part tabs
    ('tabs', 'Name', 'ink', PG, TEXT),
    ('tabs', 'Name, hovered', 'ink', PG + [H], TEXT),
    ('tabs', 'Value (soft ink)', 'inkSoft', PG, TEXT),
    ('tabs', 'Value, hovered', 'inkSoft', PG + [H], TEXT),
    ('tabs', 'Icon', 'onSurfaceVariant', PG, MARK),
    ('tabs', 'Icon, hovered', 'onSurfaceVariant', PG + [H], MARK),
    ('tabs', 'Selected: name, value and icon', 'onSecondaryContainer', SC, TEXT),
    ('tabs', 'Selected, hovered', 'onSecondaryContainer', SC + [H], TEXT),
    # the panel and its controls: paper on glass, tiles on that paper
    ('panel', 'Labels', 'ink', PG, TEXT),
    ('panel', 'Label notes, hint lines (soft ink)', 'inkSoft', PG, TEXT),
    ('panel', 'Hint icons', 'onSurfaceVariant', PG, MARK),
    ('panel', 'Back button (ink), pressed', 'ink', PG + [P], MARK),
    ('panel', 'Focus ring on the panel', 'primary', PG, MARK),
    ('panel', 'Tile: name', 'ink', PPG, TEXT),
    ('panel', 'Tile: name, hovered', 'ink', PPG + [H], TEXT),
    ('panel', 'Tile: name, pressed', 'ink', PPG + [P], TEXT),
    ('panel', 'Tile: sub-line (soft ink)', 'inkSoft', PPG, TEXT),
    ('panel', 'Tile: sub-line, hovered', 'inkSoft', PPG + [H], TEXT),
    ('panel', 'Tile: sub-line, pressed', 'inkSoft', PPG + [P], TEXT),
    ('panel', 'Chosen tile: name and sub-line', 'onSecondaryContainer', SC, TEXT),
    ('panel', 'Chosen tile: name, hovered or pressed', 'onSecondaryContainer', SC + [H], TEXT),
    ('panel', 'Chosen tile: its 2 dp edge on the panel', 'primary', PG, MARK),
    ('panel', 'Missing pack: “Not installed” and its icon', 'ink', PPG, TEXT),
    ('panel', 'Shape glyph', 'onSurfaceVariant', PPG, MARK),
    ('panel', 'Shape glyph, hovered', 'onSurfaceVariant', PPG + [H], MARK),
    ('panel', 'Shape glyph, chosen', 'onSecondaryContainer', SC, MARK),
    ('panel', 'Radio: ring, off', 'onSurfaceVariant', PG, MARK),
    ('panel', 'Radio: ring, off, hovered', 'onSurfaceVariant', PG + [H], MARK),
    ('panel', 'Radio: ring and dot, on', 'primary', PG, MARK),
    ('panel', 'Radio: ring and dot, on, hovered', 'primary', PG + [H], MARK),
    ('panel', 'Radio and switch: label', 'ink', PG, TEXT),
    ('panel', 'Radio and switch: label, hovered', 'ink', PG + [H], TEXT),
    ('panel', 'Switch off: edge and thumb', 'onSurfaceVariant', PG, MARK),
    ('panel', 'Switch off, hovered', 'onSurfaceVariant', PG + [H], MARK),
    ('panel', 'Switch on: track on the panel', 'primary', PG, MARK),
    ('panel', 'Switch on, hovered', 'primary', PG + [H], MARK),
    ('panel', 'Switch on: thumb', 'onPrimary', PRI, MARK),
    ('panel', 'Slider: track and stops', 'onSurfaceVariant', PG, MARK),
    ('panel', 'Slider: filled track and thumb', 'primary', PG, MARK),
    ('panel', 'Colour swatch: chosen tick', 'onPrimary', PRI, MARK),
    ('panel', 'Colour swatch: the tick’s disc on the panel', 'primary', PG, MARK),
    ('panel', 'Any-colour slider: thumb against its ring', 'primary', ['surfaceContainerLowest'], MARK),
    ('panel', 'Any-colour slider: ring’s edge on the panel', 'onSurfaceVariant', PG, MARK),
    ('panel', 'Sound: kind (soft ink)', 'inkSoft', PPG, TEXT),
    ('panel', 'Sound: name, play icon', 'ink', PPG, TEXT),
    ('panel', 'Sound: play icon, hovered', 'ink', PPG + [H], MARK),
    ('panel', 'Sound: kind, name and play icon in the chosen set', 'onSecondaryContainer', SC, TEXT),
    ('panel', 'Sound: play icon in the chosen set, hovered', 'onSecondaryContainer', SC + [H], MARK),
    ('panel', 'Sound: stop icon while playing', 'onPrimary', PRI, MARK),
    ('panel', 'Sound: the playing button on its tile', 'primary', PPG, MARK),
    ('panel', 'Sound: progress on its track', 'primary', PPG + [.16], MARK),
    ('panel', 'Sound: stop icon while playing, in the chosen set', 'secondaryContainer', ['onSecondaryContainer'], MARK),
    ('panel', 'Sound: progress on its track, in the chosen set', 'onSecondaryContainer', SC + [.16], MARK),
    ('panel', 'One app: chosen app’s edge', 'primary', PG, MARK),
    ('panel', 'One app: “changed” dot against its ring', 'primary', ['surfaceContainerLowest'], MARK),
    ('panel', 'Divider between columns', 'outlineVariant', PG, None),
    # from a picture, theme file
    ('picture', 'Picture row: name', 'ink', PG, TEXT),
    ('picture', 'Picture row: sub-line (soft ink)', 'inkSoft', PG, TEXT),
    ('picture', 'Proposal: name', 'ink', G, TEXT),
    ('picture', 'Proposal: name, hovered', 'ink', G + [H], TEXT),
    ('picture', 'Proposal: recipe (soft ink)', 'inkSoft', G, TEXT),
    ('picture', 'Proposal: recipe, hovered or pressed (turns to ink)', 'ink', G + [P], TEXT),
    ('picture', 'Drop well: dashed edge and icon', 'onSurfaceVariant', G, MARK),
    ('picture', 'Drop well: text', 'ink', G, TEXT),
    ('picture', 'Drop well: sub-line (soft ink)', 'inkSoft', G, TEXT),
    ('picture', 'Refused file: message', 'ink', G, TEXT),
    ('picture', 'Refused file: icon', 'error', G, MARK),
    ('theme file', 'Captions', 'ink', G, TEXT),
    ('theme file', 'Caption notes (soft ink)', 'inkSoft', G, TEXT),
    ('theme file', 'Caption icons', 'onSurfaceVariant', G, MARK),
    ('theme file', 'Parts: name and value', 'ink', PG, TEXT),
    ('theme file', 'Parts: icon', 'onSurfaceVariant', PG, MARK),
    ('theme file', 'Parts: what is missing', 'ink', PG, TEXT),
    ('theme file', 'Parts: missing icon', 'error', PG, MARK),
    # the desk behind Themes: the launcher's own pairs, under every look a theme can give it
    ('desk (launcher)', 'Taskbar: running line', 'onSurfaceVariant', ['bar'], MARK),
    ('desk (launcher)', 'Taskbar: front line', 'primary', ['bar'], MARK),
    ('desk (launcher)', 'Taskbar: apps glyph on its pill', 'onSecondaryContainer', SC, MARK),
    ('desk (launcher)', 'Taskbar: divider', 'outlineVariant', ['bar'], None),
    # the fallback window: opaque, under the system's own header
    ('fallback window', 'System header: title', 'ink', ['winCaption'], TEXT),
    ('fallback window', 'System header: controls', 'onSurfaceVariant', ['winCaption'], MARK),
    ('fallback window', 'Text on the opaque window', 'ink', ['winBg'], TEXT),
    ('fallback window', 'Soft ink on the opaque window', 'inkSoft', ['winBg'], TEXT),
    ('fallback window', 'Icons, focus ring on the opaque window', 'onSurfaceVariant', ['winBg'], MARK),
    ('fallback window', 'Focus ring on the opaque window', 'primary', ['winBg'], MARK),
    ('fallback window', 'Soft ink on a hovered card, opaque window (turns to ink)', 'ink', ['winBg', P], TEXT),
    # a desk in miniature, drawn in the look it previews
    ('miniature', 'Window header: title', 'ink', ['winCaption'], TEXT),
    ('miniature', 'Window header: controls', 'onSurfaceVariant', ['winCaption'], MARK),
    ('miniature', 'Window: headline and text', 'ink', ['winBg'], TEXT),
    ('miniature', 'Window: button label', 'onPrimary', PRI, TEXT),
    ('miniature', 'Window: button on the window', 'primary', ['winBg'], MARK),
    ('miniature', 'Window: lines standing for text (card)', 'surfaceContainerHighest', ['winBg'], None),
    ('miniature', 'Taskbar: apps glyph on its pill', 'onSecondaryContainer', SC, MARK),
    ('miniature', 'Taskbar: front line', 'primary', ['bar'], MARK),
    ('miniature', 'Minimal icon: glyph on its plate', 'miFg', ['miBg'], MARK),
    # the recipes board: opaque
    ('board', 'Text', 'ink', ['surfaceContainerLow'], TEXT),
    ('board', 'Soft ink', 'inkSoft', ['surfaceContainerLow'], TEXT),
]
# two-tone marks over a wallpaper, checked as C40 (>= 9:1 between the tones): (area, pair, tone a, tone b)
C40 = [('miniature', 'Desktop shortcut’s name, too small to read: a white bar with a dark edge', (255, 255, 255),
        over((27, 27, 33), .85, (255, 255, 255)))]
# the pointer: read from the prototype (themes.js), so the check scores exactly what the picker offers. Every fill with
# every outline is scored; a combination in POINTER_NOT_OFFERED is listed as not offered and is not a pass or a fail.
# Any other combination under 3:1 fails, and so does a not-offered entry that names a fill or outline that isn't there.
js = (R / 'docs/themes-design/themes.js').read_text()


def js_table(name):
    body = re.search(r'const ' + name + r' = \{(.*?)\};', js).group(1)
    return {k: (label, hexc[1:]) for k, label, hexc in re.findall(r'(\w+): \["([^"]+)", "(#[0-9A-Fa-f]{6})"\]', body)}


FILLS, STROKES = js_table('FILLS'), js_table('STROKES')
NOT_OFFERED = set(re.findall(r'\["(\w+)", "(\w+)"\]', re.search(r'const POINTER_NOT_OFFERED = \[(.*?)\];', js).group(1)))


def score(t):
    out = []
    for area, name, fg, layers, target in PAIRS:
        worst = None
        for blur in (True, False):
            for back in ((0, 0, 0), (255, 255, 255)):
                bg = stack(layers, t, back, blur)
                f = over(t[fg[0]], fg[1], bg) if isinstance(fg, tuple) else t[fg]
                r = ratio(f, bg)
                worst = r if worst is None else min(worst, r)
        out.append(worst)
    return out


def palettes():
    for src, styles in (DEVICE or PAL)['p'].items():
        for style, (light, dark) in styles.items():
            yield src, style, 'light', tokens(light, False)
            yield src, style, 'dark', tokens(dark, True)


def sweep():
    spec = importlib.util.spec_from_file_location('tp', R / 'scripts/ui/themes-palettes.py')
    tp = importlib.util.module_from_spec(spec); spec.loader.exec_module(tp)
    from materialyoucolor.hct import Hct
    for hue in range(0, 360, 10):
        for chroma in (24, 90):
            seed = '#%06X' % (Hct.from_hct(hue, chroma, 50).to_int() & 0xFFFFFF)
            for style in tp.STYLES:
                yield f'hue {hue} chroma {chroma}', style, 'light', tokens(tp.packed(seed, style, False), False)
                yield f'hue {hue} chroma {chroma}', style, 'dark', tokens(tp.packed(seed, style, True), True)


rows = {i: {'all': (99, ''), 'light': (99, ''), 'dark': (99, ''), 'built': (99, '')} for i in range(len(PAIRS))}
count, lines = 0, []
for src, style, mode, t in list(palettes()) + (list(sweep()) if '--sweep' in sys.argv else []):
    count += 1
    built = (src.split('-')[0], style) in BUILTIN
    for i, r in enumerate(score(t)):
        where = f'{src} {style} {mode}'
        for key in ('all', mode) + (('built',) if built else ()):
            if r < rows[i][key][0]: rows[i][key] = (r, where)
        if '--all' in sys.argv: lines.append(f'{r:6.2f}:1  {PAIRS[i][0]}: {PAIRS[i][1]}  [{where}]')

fail = []
for i, (area, name, fg, layers, target) in enumerate(PAIRS):
    if target and rows[i]['all'][0] < target: fail.append((area, name, rows[i]['all']))
ptr = [(f'{FILLS[fk][0]} fill, {STROKES[sk][0].lower()} outline', ratio(rgb(FILLS[fk][1]), rgb(STROKES[sk][1])), (fk, sk) not in NOT_OFFERED)
       for fk in FILLS for sk in STROKES]
unknown = [p for p in NOT_OFFERED if p[0] not in FILLS or p[1] not in STROKES]
fail += [('pointer', f'not offered, but no such fill or outline: {p}', (0, 'themes.js')) for p in unknown]
c40 = [(area, name, ratio(a, b)) for area, name, a, b in C40]
fail += [('pointer', n, (r, 'any')) for n, r, offered in ptr if offered and r < MARK] + [(a, n, (r, 'any')) for a, n, r in c40 if r < 9]


def on(layers):
    return ' + '.join(f'{round(l * 100)} %' if isinstance(l, float) else f'{l[0]} {round(l[1] * 100)} %' if isinstance(l, tuple)
                      else l if l in ('glass', 'bar', 'paper', 'field') else f'`{l}`' for l in layers)


if '--md' in sys.argv:
    print('| Area | Pair | Foreground | On (back to front) | Built-in themes, worst | Light, worst | Dark, worst | Target | |')
    print('|---|---|---|---|---|---|---|---|---|')
    for i, (area, name, fg, layers, target) in enumerate(PAIRS):
        f = f'`{fg}`' if isinstance(fg, str) else f'`{fg[0]}` {round(fg[1] * 100)} %'
        ok = target is None or rows[i]['all'][0] >= target
        print(f'| {area} | {name} | {f} | {on(layers)} | {rows[i]["built"][0]:.2f}:1 | {rows[i]["light"][0]:.2f}:1 | '
              f'{rows[i]["dark"][0]:.2f}:1 | {f"{target:g}:1" if target else "decorative"} | {"pass" if ok else "**FAIL**"} |')
    for n, r, offered in ptr:
        print(f'| pointer | {n} | fill | outline | {r:.2f}:1 | | | 3:1 | {("pass" if r >= MARK else "**FAIL**") if offered else "not offered"} |')
    for area, name, r in c40:
        print(f'| {area} | {name} | white | its edge (C40) | {r:.2f}:1 | | | 9:1 | {"pass" if r >= 9 else "**FAIL**"} |')
else:
    for l in lines: print(l)
    for i, (area, name, fg, layers, target) in enumerate(PAIRS):
        r, where = rows[i]['all']
        ok = target is None or r >= target
        print(f'{"PASS" if ok else "FAIL"} {r:5.2f}:1 (target {f"{target:g}" if target else "-"}) {area}: {name}: '
              f'{fg if isinstance(fg, str) else fg[0]} on {on(layers)}  [worst: {where}]')
    for n, r, offered in ptr:
        print(f'{("PASS" if r >= MARK else "FAIL") if offered else "NOT OFFERED"} {r:5.2f}:1 (target 3) pointer: {n}')
    for area, name, r in c40: print(f'{"PASS" if r >= 9 else "FAIL"} {r:5.2f}:1 (target 9) {area}: {name} (C40)')
checked = sum(1 for p in PAIRS if p[4]) + sum(1 for p in ptr if p[2]) + len(c40)
print(f'{checked} checked pairs on {count} palettes, {len(fail)} failing; {sum(1 for p in PAIRS if not p[4])} decorative; '
      f'{sum(1 for p in ptr if not p[2])} pointer combination(s) not offered',
      file=sys.stderr)
sys.exit(1 if fail else 0)
