/* OpenBook Themes: the prototype's data, screens and play mode (ANAL-497). index.html holds the tokens and the styles;
   palettes.js the predicted colours. Everything named here is sample data: the apps, the pinned apps, "your" themes,
   the icon packs, the picture and the theme file. docs/themes-design.md is the spec. */
"use strict";
const Q = new URLSearchParams(location.search);
const PLAY = Q.get("play") === "1";
const FALLBACK = Q.get("fallback") === "1";     // every HYPOTHESIS drawn as its fallback (§9)
const STAGE2 = Q.get("stage") === "2";          // only what ANAL-488 builds
const B = document.body;
B.dataset.glass = Q.get("glass") === "0" ? "0" : "1";
B.dataset.play = PLAY ? "1" : "0";
const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const clone = (o) => JSON.parse(JSON.stringify(o));
const ms = (name, cls = "") => `<span class="ms ${cls}" aria-hidden="true">${name}</span>`;

/* ---- shapes: the five OpenBook Launcher offers, so the prototype draws exactly the masks the launcher draws. The circle
   is OpenBook's own two-arc path (docs/googlebook-ui.md §2.4). The square, 4-sided cookie, 7-sided cookie and arch path
   strings are copied unchanged from Launcher3, src/com/android/launcher3/shapes/ShapesProvider.kt (android17-release),
   which carries this notice:

 * Copyright (C) 2025 The Android Open Source Project
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.

   Only those four strings come from that file; the rest of this file is OpenBook's. ---- */
const SHAPES = {
  circle: ["Circle", "M50,0 A50,50 0 1,1 50,100 A50,50 0 1,1 50,0 Z"],
  square: ["Square", "M53.689 0.82 L53.689 .82 C67.434 .82 74.306 .82 79.758 2.978 87.649 6.103 93.897 12.351 97.022 20.242 99.18 25.694 99.18 32.566 99.18 46.311 V53.689 C99.18 67.434 99.18 74.306 97.022 79.758 93.897 87.649 87.649 93.897 79.758 97.022 74.306 99.18 67.434 99.18 53.689 99.18 H46.311 C32.566 99.18 25.694 99.18 20.242 97.022 12.351 93.897 6.103 87.649 2.978 79.758 .82 74.306 .82 67.434 .82 53.689 L.82 46.311 C.82 32.566 .82 25.694 2.978 20.242 6.103 12.351 12.351 6.103 20.242 2.978 25.694 .82 32.566 .82 46.311 .82Z"],
  cookie4: ["4-sided cookie", "M39.888,4.517C46.338 7.319 53.662 7.319 60.112 4.517L63.605 3C84.733 -6.176 106.176 15.268 97 36.395L95.483 39.888C92.681 46.338 92.681 53.662 95.483 60.112L97 63.605C106.176 84.732 84.733 106.176 63.605 97L60.112 95.483C53.662 92.681 46.338 92.681 39.888 95.483L36.395 97C15.267 106.176 -6.176 84.732 3 63.605L4.517 60.112C7.319 53.662 7.319 46.338 4.517 39.888L3 36.395C -6.176 15.268 15.267 -6.176 36.395 3Z"],
  cookie7: ["7-sided cookie", "M 35.209 6.878 C 36.326 5.895 36.884 5.404 37.397 5.006 C 44.82 -0.742 55.18 -0.742 62.603 5.006 C 63.116 5.404 63.674 5.895 64.791 6.878 C 65.164 7.207 65.351 7.371 65.539 7.529 C 68.167 9.734 71.303 11.248 74.663 11.932 C 74.902 11.981 75.147 12.025 75.637 12.113 C 77.1 12.375 77.831 12.506 78.461 12.66 C 87.573 14.893 94.032 23.011 94.176 32.412 C 94.186 33.062 94.151 33.805 94.08 35.293 C 94.057 35.791 94.045 36.04 94.039 36.285 C 93.958 39.72 94.732 43.121 96.293 46.18 C 96.404 46.399 96.522 46.618 96.759 47.056 C 97.467 48.366 97.821 49.021 98.093 49.611 C 102.032 58.143 99.727 68.266 92.484 74.24 C 91.983 74.653 91.381 75.089 90.177 75.961 C 89.774 76.254 89.572 76.4 89.377 76.548 C 86.647 78.626 84.477 81.353 83.063 84.483 C 82.962 84.707 82.865 84.936 82.671 85.395 C 82.091 86.766 81.8 87.451 81.51 88.033 C 77.31 96.44 67.977 100.945 58.801 98.994 C 58.166 98.859 57.451 98.659 56.019 98.259 C 55.54 98.125 55.3 98.058 55.063 97.998 C 51.74 97.154 48.26 97.154 44.937 97.998 C 44.699 98.058 44.46 98.125 43.981 98.259 C 42.549 98.659 41.834 98.859 41.199 98.994 C 32.023 100.945 22.69 96.44 18.49 88.033 C 18.2 87.451 17.909 86.766 17.329 85.395 C 17.135 84.936 17.038 84.707 16.937 84.483 C 15.523 81.353 13.353 78.626 10.623 76.548 C 10.428 76.4 10.226 76.254 9.823 75.961 C 8.619 75.089 8.017 74.653 7.516 74.24 C 0.273 68.266 -2.032 58.143 1.907 49.611 C 2.179 49.021 2.533 48.366 3.241 47.056 C 3.478 46.618 3.596 46.399 3.707 46.18 C 5.268 43.121 6.042 39.72 5.961 36.285 C 5.955 36.04 5.943 35.791 5.92 35.293 C 5.849 33.805 5.814 33.062 5.824 32.412 C 5.968 23.011 12.427 14.893 21.539 12.66 C 22.169 12.506 22.9 12.375 24.363 12.113 C 24.853 12.025 25.098 11.981 25.337 11.932 C 28.697 11.248 31.833 9.734 34.461 7.529 C 34.649 7.371 34.836 7.207 35.209 6.878 Z"],
  arch: ["Arch", "M50 0C77.614 0 100 22.386 100 50C100 85.471 100 86.476 99.9 87.321 99.116 93.916 93.916 99.116 87.321 99.9 86.476 100 85.471 100 83.46 100H16.54C14.529 100 13.524 100 12.679 99.9 6.084 99.116 .884 93.916 .1 87.321 0 86.476 0 85.471 0 83.46L0 50C0 22.386 22.386 0 50 0Z"],
};
document.body.insertAdjacentHTML("afterbegin", `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>${
  Object.entries(SHAPES).map(([k, s]) => `<clipPath id="shp-${k}" clipPathUnits="objectBoundingBox"><path transform="scale(.01)" d="${s[1]}"/></clipPath>`).join("")}</defs></svg>`);

/* ---- the launcher's apps glyph and Themes's own mark (three sheets, fanned) ---- */
const PILL_GLYPH = `<svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><rect x="2" y="2" width="6.5" height="6.5" rx="2"/><rect x="11.5" y="2" width="6.5" height="6.5" rx="2"/>
  <rect x="2" y="11.5" width="6.5" height="6.5" rx="2"/><rect x="11.4" y="11.4" width="6.2" height="6.2" rx="2" transform="rotate(45 14.5 14.5)"/></svg>`;
const MARK = `<svg class="mark" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="3" y="9.5" width="11" height="11" rx="3" opacity=".4" transform="rotate(-16 8.5 15)"/>
  <rect x="6.5" y="6.5" width="11" height="11" rx="3" opacity=".7"/><rect x="10" y="3.5" width="11" height="11" rx="3" transform="rotate(16 15.5 9)"/></svg>`;

/* ---- sample apps (stand-ins; the launcher prototype's list). Colours are the stand-ins' own ---- */
const APPS = [
  ["Browser", "public", "#2F6FDB"], ["Calculator", "calculate", "#5B6170"], ["Calendar", "calendar_month", "#3A7BD5"],
  ["Camera", "photo_camera", "#4E5BC6"], ["Clock", "schedule", "#3E4A8C"], ["Contacts", "person", "#2C8C7E"],
  ["Documents", "description", "#3B82C4"], ["Files", "folder", "#2F7DE1"], ["Gallery", "photo_library", "#D9534F"],
  ["Graphics", "tune", "#7C4DCC"], ["Linux development environment", "terminal", "#2D3340"], ["Mail", "mail", "#C2453D"],
  ["Maps", "map", "#2E9A5A"], ["Messages", "chat", "#2B7FD9"], ["Music", "music_note", "#E2576E"],
  ["Notes", "edit_note", "#E3A21A"], ["Podcasts", "podcasts", "#8E4FC2"], ["Screen Recorder", "screen_record", "#C2185B"],
  ["Settings", "settings", "#55607A"], ["Sound Recorder", "mic", "#D2453A"], ["Translate", "translate", "#3F7FE0"],
  ["Video Player", "movie", "#E0702A"], ["Weather", "partly_cloudy_day", "#3C9BE0"], ["Web Apps", "apps", "#4C8C6B"],
  ["Themes", "palette", "#6A5ACD"],
];
const app = (n) => APPS.find((a) => a[0] === n);
const PINNED = ["Notes", "Files", "Browser", "Mail", "Calendar", "Gallery", "Linux development environment"];
const SHORTCUTS = ["Documents", "Music"];
/* ---- sample icon packs. The names are invented and no real pack is drawn ---- */
const PACKS = {
  line: { name: "Sample Line", cls: "pk-line", covers: APPS.slice(0, 24).map((a) => a[0]).filter((n) => !["Graphics", "Podcasts", "Screen Recorder", "Translate", "Web Apps"].includes(n)) },
  block: { name: "Sample Block", cls: "pk-block", covers: ["Browser", "Files", "Mail", "Calendar", "Camera", "Settings"] },
};
const N_APPS = 24;
/* ---- colour styles (android.content.theming.ThemeStyle), pointer colours (AOSP's six fills) ---- */
const STYLES = { "tonal-spot": "Tonal spot", vibrant: "Vibrant", expressive: "Expressive", spritz: "Spritz", rainbow: "Rainbow", "fruit-salad": "Fruit salad", monochrome: "Monochrome" };
const PRESETS = { indigo: "Indigo", violet: "Violet", rose: "Rose", amber: "Amber", teal: "Teal", moss: "Moss" };
const FILLS = { black: ["Black", "#000000"], green: ["Green", "#1AA64A"], red: ["Red", "#F55E57"], pink: ["Pink", "#F94AAB"], blue: ["Blue", "#009DC9"], purple: ["Purple", "#AD72FF"] };
/* A theme's pointer is one of the six fills with a white or a black outline, never the fill's own tone (§5.5).
   The picker and every setter go through pointerOffered(). scripts/ui/themes-contrast.py reads FILLS, STROKES and
   this list, scores every combination it leaves offered, and lists the ones it takes out. */
const POINTER_NOT_OFFERED = [["black", "black"]];
const pointerOffered = (fill, stroke) => !POINTER_NOT_OFFERED.some(([f, s]) => f === fill && s === stroke);
const STROKES = { white: ["White", "#FFFFFF"], black: ["Black", "#000000"] };
/* ---- font pairings: every file is already in the image (docs/themes-design.md §5.4). Names are ours: no interface
   text names a font ---- */
const PAIRS = {
  standard: { name: "Standard", say: "OpenBook's own sans", head: "'OB Sans'", body: "'OB Sans'", w: 500 },
  bookish: { name: "Bookish", say: "A warm serif for headlines", head: "'OB Serif'", body: "'OB Sans'", w: 600 },
  narrow: { name: "Narrow", say: "Condensed headlines, plain text", head: "'OB Narrow'", body: "'OB Grotesk'", w: 600, ls: ".01em" },
  rounded: { name: "Rounded", say: "Soft, rounded letters", head: "'OB Sans Flex'", body: "'OB Sans Flex'", w: 600, fv: "'ROND' 100" },
  print: { name: "Print", say: "A newspaper serif, plain text", head: "'OB Times'", body: "'OB Grotesk'", w: 700 },
};
const SOUNDS = {
  openbook: { name: "OpenBook", say: "One glass-mallet voice", rows: [["Ringtone", "Open Pages", "ringtones/OpenBook_Pages.ogg", 5.9], ["Notification", "Spark", "notifications/OpenBook_Spark.ogg", 1.9],
    ["Alarm", "First Light", "alarms/OpenBook_FirstLight.ogg", 17.2], ["System", "Lock, unlock, charging", "ui/OpenBook_Unlock.ogg", 0.5]] },
  android: { name: "Android", say: "The platform's own set", rows: [["Ringtone", "Android's default", null, 4], ["Notification", "Android's default", null, 1],
    ["Alarm", "Android's default", null, 8], ["System", "Lock, unlock, charging", null, 0.5]] },
};
const PARTS = [["colour", "Colour", "palette"], ["wallpaper", "Wallpaper", "wallpaper"], ["icons", "Icons", "category"], ["type", "Type", "text_fields"], ["pointer", "Pointer", "arrow_selector_tool"], ["sound", "Sound", "music_note"]]
  .filter((p) => !(STAGE2 && p[0] === "type"));

/* ---- themes. The four built-in recipes are §6 of the doc; "yours" are sample data ---- */
const base = { src: "wallpaper", names: true, mode: "auto", contrast: "default", scale: 1, sound: "openbook", uncovered: "backdrop", per: {} };
const THEMES = {
  folio: { ...base, name: "Folio", wall: ["folio-light", "folio-dark"], style: "tonal-spot", shape: "circle", icons: "own", type: "standard", fill: "black", stroke: "white" },
  bloom: { ...base, name: "Bloom", wall: ["bloom-light", "bloom-dark"], style: "vibrant", shape: "cookie7", icons: "own", type: "bookish", fill: "pink", stroke: "white" },
  strata: { ...base, name: "Strata", wall: ["strata-light", "strata-dark"], style: "spritz", shape: "square", icons: "minimal", type: "narrow", fill: "purple", stroke: "white" },
  tide: { ...base, name: "Tide", wall: ["tide-light", "tide-dark"], style: "expressive", shape: "arch", icons: "minimal", type: "rounded", fill: "blue", stroke: "white" },
  harbour: { ...base, own: true, name: "Harbour", wall: ["picture", "picture"], style: "vibrant", shape: "cookie4", icons: "own", type: "standard", fill: "purple", stroke: "white" },
  paper: { ...base, own: true, name: "Paper and ink", wall: ["strata-light", "strata-light"], style: "monochrome", shape: "square", icons: STAGE2 ? "minimal" : "block", type: "print", fill: "black", stroke: "white", uncovered: "own" },
};
Object.entries(THEMES).forEach(([id, t]) => { t.id = id; });
const BUILTIN = ["folio", "bloom", "strata", "tide"];

/* ============================================================================================
   Colour: roles from palettes.js, and the tokens derived from them (the same derivation as themes-contrast.py)
   ============================================================================================ */
const CSSV = (n) => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(n));
const AL = { glass: CSSV("--glass-a"), solid: CSSV("--glass-solid-a"), bar: CSSV("--bar-a"), paperL: CSSV("--paper-a-light"), paperD: CSSV("--paper-a-dark"), fieldL: CSSV("--field-a-light"), fieldD: CSSV("--field-a-dark") };
const KEB = { surfaceContainerLowest: "surface-lowest", surfaceContainerLow: "surface-low", surfaceContainer: "surface-container", surfaceContainerHigh: "surface-high", surfaceContainerHighest: "surface-highest" };
const kebab = (r) => KEB[r] || r.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.substr(i, 2), 16));
const hex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("").toUpperCase();
function roles(src, style, dark) {
  const s = OB_PAL.p[src][style][dark ? 1 : 0], o = {};
  OB_PAL.roles.forEach((r, i) => { o[r] = "#" + s.substr(i * 6, 6); });
  return o;
}
function vars(r, dark) {
  const tint = rgb(dark ? r.surfaceContainer : r.surface), ink = rgb(r.onSurface), ov = rgb(r.outlineVariant);
  const paper = rgb(dark ? r.surfaceContainerHigh : r.surfaceContainerLowest), field = rgb(dark ? r.surfaceContainerHighest : r.surfaceContainerLowest);
  const out = OB_PAL.roles.filter((k) => !k.startsWith("accent")).map((k) => `--${kebab(k)}:${r[k]}`);
  out.push(`--ink:${r.onSurface}`, `--ink-soft:${hex(ink.map((v, i) => v * .85 + tint[i] * .15))}`, `--tint:${tint.join(",")}`, `--state:${ink.join(",")}`,
    `--glass:rgba(${tint.join(",")},${AL.glass})`, `--glass-solid:rgba(${tint.join(",")},${AL.solid})`, `--bar:rgba(${tint.join(",")},${AL.bar})`,
    `--paper:rgba(${paper.join(",")},${dark ? AL.paperD : AL.paperL})`, `--paper-solid:${hex(paper)}`, `--field:rgba(${field.join(",")},${dark ? AL.fieldD : AL.fieldL})`, `--field-solid:${hex(field)}`,
    `--paper-outline:rgba(${ov.join(",")},${dark ? .6 : .4})`,
    `--mi-bg:${dark ? r.accent2_800 : r.accent1_100}`, `--mi-fg:${dark ? r.accent1_200 : r.accent1_700}`,
    `--win-bg:${dark ? r.surfaceContainerLow : r.surface}`, `--win-caption:${r.surfaceContainer}`, `--win-line:${r.surfaceContainerHighest}`);
  return out.join(";");
}
const palSrc = (look, dark) => (look.src === "wallpaper" ? look.wall[dark ? 1 : 0] : look.src);
const lookRoles = (look, dark) => roles(palSrc(look, dark), look.style, dark);
const wallUrl = (key, thumb) => (key === "picture" ? "picture.svg" : `../../assets/wallpapers/${thumb ? "thumbs" : "1920x1080"}/openbook-${key}.jpg`);
const typeOf = (look) => PAIRS[STAGE2 ? "standard" : look.type] || PAIRS.standard;
const typeVars = (look) => { const p = typeOf(look); return `--f-head:${p.head};--f-body:${p.body};--f-head-w:${p.w};--f-head-ls:${p.ls || 0};--f-head-var:${p.fv || "normal"}`; };
const specVars = (look, dark) => { const r = lookRoles(look, dark); return `--shape:url(#shp-${look.shape});--mi-bg:${dark ? r.accent2_800 : r.accent1_100};--mi-fg:${dark ? r.accent1_200 : r.accent1_700}`; };
const lookVars = (look, dark) => `${vars(lookRoles(look, dark), dark)};--shape:url(#shp-${look.shape});${typeVars(look)}`;

/* ============================================================================================
   Icons and the pointer
   ============================================================================================ */
/* An app's icon as the look draws it. where: "launcher" (taskbar, desktop) or "system" (window headers): until the
   icons reach the rest of the system (ANAL-490), a window header keeps the app's own art in the chosen shape. */
function icon(name, look, size, where = "launcher", force) {
  const a = app(name), sz = size ? `;--s:${size}` : "";
  let style = force || (look.per[name] || look.icons);
  if (STAGE2 && where === "system") style = "own";
  if (look.missing && PACKS[style]) style = "own";
  if (style === "picture") return `<span class="ico pic" style="--pic:url('picture.svg')${sz}"></span>`;
  const pack = PACKS[style];
  if (pack && !pack.covers.includes(name)) {
    if (look.uncovered === "backdrop") return `<span class="ico ${pack.cls} backdrop" style="--c:${style === "line" ? "#FBFAF6" : "#3B3F4C"}${sz}"><span class="ms" style="color:${style === "line" ? a[2] : "#FFF6E4"}">${a[1]}</span></span>`;
    style = "own";
  }
  const cls = pack ? pack.cls : style === "minimal" ? "minimal" : "";
  return `<span class="ico ${cls}" style="--c:${a[2]}${sz}"><span class="ms">${a[1]}</span></span>`;
}
/* OpenBook's own pointer shapes (assets/pointer/preview/*.svg, CC-BY-4.0): the body in the fill, the outline behind it */
const PTR = {
  arrow: "M4.33 4.07 Q4.33 3.07 5.02 3.79 L14.27 13.47 Q15.03 14.27 13.93 14.3 L12.77 14.32 Q10.93 14.37 9.62 14.64 L8.91 14.79 Q8.03 14.97 7.36 15.57 L5.15 17.54 Q4.33 18.27 4.33 17.17 L4.33 4.07 Z",
  hand: "M10 10.3 L14.2 10.3 C16.19 10.3 17.8 11.91 17.8 13.9 L17.8 16.3 C17.8 18.29 16.19 19.9 14.2 19.9 L10 19.9 C8.01 19.9 6.4 18.29 6.4 16.3 L6.4 13.9 C6.4 11.91 8.01 10.3 10 10.3 Z M5.69 10.74 L8.69 14.14 C9.22 14.74 9.16 15.66 8.56 16.19 L8.56 16.19 C7.96 16.72 7.04 16.66 6.51 16.06 L3.51 12.66 C2.98 12.06 3.04 11.14 3.64 10.61 L3.64 10.61 C4.24 10.08 5.16 10.14 5.69 10.74 Z M9.5 2.3 L9.5 2.3 C10.33 2.3 11 2.97 11 3.8 L11 11.8 C11 12.63 10.33 13.3 9.5 13.3 L9.5 13.3 C8.67 13.3 8 12.63 8 11.8 L8 3.8 C8 2.97 8.67 2.3 9.5 2.3 Z M12.35 8 L12.35 8 C13.1 8 13.7 8.6 13.7 9.35 L13.7 12.05 C13.7 12.8 13.1 13.4 12.35 13.4 L12.35 13.4 C11.6 13.4 11 12.8 11 12.05 L11 9.35 C11 8.6 11.6 8 12.35 8 Z M14.9 8.7 L14.9 8.7 C15.62 8.7 16.2 9.28 16.2 10 L16.2 12.2 C16.2 12.92 15.62 13.5 14.9 13.5 L14.9 13.5 C14.18 13.5 13.6 12.92 13.6 12.2 L13.6 10 C13.6 9.28 14.18 8.7 14.9 8.7 Z M16.6 9.7 L16.6 9.7 C17.26 9.7 17.8 10.24 17.8 10.9 L17.8 12.7 C17.8 13.36 17.26 13.9 16.6 13.9 L16.6 13.9 C15.94 13.9 15.4 13.36 15.4 12.7 L15.4 10.9 C15.4 10.24 15.94 9.7 16.6 9.7 Z",
  text: "M12 3.6 L12 3.6 C12.55 3.6 13 4.05 13 4.6 L13 17.4 C13 17.95 12.55 18.4 12 18.4 L12 18.4 C11.45 18.4 11 17.95 11 17.4 L11 4.6 C11 4.05 11.45 3.6 12 3.6 Z M9.4 2.6 L14.6 2.6 C15.15 2.6 15.6 3.05 15.6 3.6 L15.6 3.6 C15.6 4.15 15.15 4.6 14.6 4.6 L9.4 4.6 C8.85 4.6 8.4 4.15 8.4 3.6 L8.4 3.6 C8.4 3.05 8.85 2.6 9.4 2.6 Z M9.4 17.4 L14.6 17.4 C15.15 17.4 15.6 17.85 15.6 18.4 L15.6 18.4 C15.6 18.95 15.15 19.4 14.6 19.4 L9.4 19.4 C8.85 19.4 8.4 18.95 8.4 18.4 L8.4 18.4 C8.4 17.85 8.85 17.4 9.4 17.4 Z",
  grab: "M8.5 9.1 L12.9 9.1 C14.89 9.1 16.5 10.71 16.5 12.7 L16.5 15.3 C16.5 17.29 14.89 18.9 12.9 18.9 L8.5 18.9 C6.51 18.9 4.9 17.29 4.9 15.3 L4.9 12.7 C4.9 10.71 6.51 9.1 8.5 9.1 Z M3.86 8.98 L7.16 12.78 C7.66 13.37 7.6 14.25 7.02 14.76 L7.02 14.76 C6.43 15.26 5.55 15.2 5.04 14.62 L1.74 10.82 C1.24 10.23 1.3 9.35 1.88 8.84 L1.88 8.84 C2.47 8.34 3.35 8.4 3.86 8.98 Z M7.2 2.9 L7.2 2.9 C7.92 2.9 8.5 3.48 8.5 4.2 L8.5 10.6 C8.5 11.32 7.92 11.9 7.2 11.9 L7.2 11.9 C6.48 11.9 5.9 11.32 5.9 10.6 L5.9 4.2 C5.9 3.48 6.48 2.9 7.2 2.9 Z M9.9 1.7 L9.9 1.7 C10.62 1.7 11.2 2.28 11.2 3 L11.2 9.4 C11.2 10.12 10.62 10.7 9.9 10.7 L9.9 10.7 C9.18 10.7 8.6 10.12 8.6 9.4 L8.6 3 C8.6 2.28 9.18 1.7 9.9 1.7 Z M12.6 2.3 L12.6 2.3 C13.32 2.3 13.9 2.88 13.9 3.6 L13.9 10 C13.9 10.72 13.32 11.3 12.6 11.3 L12.6 11.3 C11.88 11.3 11.3 10.72 11.3 10 L11.3 3.6 C11.3 2.88 11.88 2.3 12.6 2.3 Z M15.15 4.1 L15.15 4.1 C15.84 4.1 16.4 4.66 16.4 5.35 L16.4 10.85 C16.4 11.54 15.84 12.1 15.15 12.1 L15.15 12.1 C14.46 12.1 13.9 11.54 13.9 10.85 L13.9 5.35 C13.9 4.66 14.46 4.1 15.15 4.1 Z",
  hresize: "M4.51 11.63 L8.12 9.73 Q8.74 9.4 8.74 10.03 L8.74 10.5 Q8.74 10.8 9.04 10.8 L14.96 10.8 Q15.26 10.8 15.26 10.5 L15.26 10.03 Q15.26 9.4 15.88 9.73 L19.49 11.63 Q20.2 12 19.49 12.37 L15.88 14.27 Q15.26 14.6 15.26 13.97 L15.26 13.5 Q15.26 13.2 14.96 13.2 L9.04 13.2 Q8.74 13.2 8.74 13.5 L8.74 13.97 Q8.74 14.6 8.12 14.27 L4.51 12.37 Q3.8 12 4.51 11.63 Z",
  dresize: "M6.54 6.01 L10.44 7.22 Q11.11 7.43 10.66 7.88 L10.33 8.21 Q10.12 8.42 10.33 8.63 L15.37 13.67 Q15.58 13.88 15.79 13.67 L16.12 13.34 Q16.57 12.89 16.78 13.56 L17.99 17.46 Q18.22 18.22 17.46 17.99 L13.56 16.78 Q12.89 16.57 13.34 16.12 L13.67 15.79 Q13.88 15.58 13.67 15.37 L8.63 10.33 Q8.42 10.12 8.21 10.33 L7.88 10.66 Q7.43 11.11 7.22 10.44 L6.01 6.54 Q5.78 5.78 6.54 6.01 Z",
};
function ptr(shape, fill, stroke, attrs = "") {
  const f = FILLS[fill][1], s = STROKES[stroke][1];
  return `<svg ${attrs} viewBox="0 0 24 24" aria-hidden="true"><path d="${PTR[shape]}" fill="${s}" stroke="${s}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/><path d="${PTR[shape]}" fill="${f}"/></svg>`;
}

/* ============================================================================================
   §3 The desk: one theme as a desk in miniature
   Back to front: the wallpaper; the desktop's own shortcuts (the launcher's preview surface, HYPOTHESIS: left out in
   the fallback); a window with its header in the theme's type; the glass taskbar with the pinned apps in the theme's
   shape and icon style; the pointer. A card (under 500 dp wide) is drawn larger than life so it reads.
   ============================================================================================ */
function desk(look, dark, w, o = {}) {
  const card = w < 500, k = w / (card ? 60 : 100), pinned = PINNED.slice(0, card ? 6 : 7);
  const short = FALLBACK || o.plain ? "" : `<div class="d-short">${SHORTCUTS.map((n) => `<div>${icon(n, look)}${look.names ? "<b></b>" : ""}</div>`).join("")}</div>`;
  const body = card ? `<h4>Thursday</h4><i style="width:100%"></i><i style="width:72%"></i><div class="go"></div>`
    : `<h4>Thursday</h4><p>Proofs to the printer by noon.<br>Call Ada about the cover.</p><div class="go"><span class="t">Done</span></div>`;
  return `<div class="desk ${card ? "card-d" : "big"} ${o.cls || ""}" data-theme="${dark ? "dark" : "light"}" style="width:${w}px;height:${w * .625}px;--k:${k};${lookVars(look, dark)};--dwall:url('${wallUrl(look.wall[dark ? 1 : 0], card)}');--ptr-scale:${look.scale}">
    ${short}
    <div class="d-win"><div class="d-cap">${icon("Notes", look, null, "system")}<span class="t">Notes</span><div class="ctl"><i></i><i></i><i></i></div></div><div class="d-body">${body}</div></div>
    <div class="d-bar"><div class="d-pill">${PILL_GLYPH}</div>${pinned.map((n, i) => `<div class="d-app ${i === 0 ? "front" : ""}">${icon(n, look)}</div>`).join("")}</div>
    ${ptr("arrow", look.fill, look.stroke, 'class="d-ptr"')}
  </div>`;
}

/* ---- what a look is, in words ---- */
const packName = (id) => (PACKS[id] ? PACKS[id].name : null);
const iconWord = (look) => (look.missing ? `${packName(look.icons)}, missing` : packName(look.icons) || (look.icons === "minimal" ? "Minimal icons" : "App icons"));
const colourWord = (look) => `${STYLES[look.style]} · ${look.src === "wallpaper" ? "the wallpaper" : PRESETS[look.src].toLowerCase()}`;
const wallName = (k) => (k === "picture" ? "Harbour at dusk" : k[0].toUpperCase() + k.slice(1, k.indexOf("-")));
const wallWord = (look) => (look.wall[0] === look.wall[1] || wallName(look.wall[0]) === wallName(look.wall[1]) ? wallName(look.wall[0]) : `${wallName(look.wall[0])} and ${wallName(look.wall[1])}`);
const pointerWord = (look) => `${FILLS[look.fill][0]}, ${STROKES[look.stroke][0].toLowerCase()} outline${look.scale > 1 ? `, ${look.scale}×` : ""}`;
const recipe = (look) => [STYLES[look.style], SHAPES[look.shape][0], iconWord(look)].concat(STAGE2 ? [] : [typeOf(look).name]).join(" · ");
const VALUE = { colour: colourWord, wallpaper: wallWord, icons: (l) => `${SHAPES[l.shape][0]} · ${iconWord(l)}`, type: (l) => typeOf(l).name, pointer: pointerWord, sound: (l) => SOUNDS[l.sound].name };
/* what differs between a look and the one it started from: S.base in the editor, the applied look for "On your desk" */
function diff(look, from) {
  if (!from) return [];
  return (look.name !== from.name ? [["edit", `Name: ${look.name}`]] : []).concat(PARTS.filter(([p]) => VALUE[p](look) !== VALUE[p](from) || (p === "icons" && (look.names !== from.names || JSON.stringify(look.per) !== JSON.stringify(from.per) || look.uncovered !== from.uncovered))
    || (p === "colour" && (look.mode !== from.mode || look.contrast !== from.contrast))).map(([p, n, g]) => [g, `${n}: ${VALUE[p](look)}`]));
}

/* ============================================================================================
   State
   ============================================================================================ */
const START = THEMES[Q.get("wall")] && BUILTIN.includes(Q.get("wall")) ? Q.get("wall") : "folio";
const S = {
  dark: Q.get("theme") === "dark",       // the system's light or dark, now
  applied: clone(THEMES[START]),         // the look on the desk
  hand: null,                            // what was changed outside Themes since the last apply, in words
  saved: ["harbour", "paper"],
  page: "gallery", edit: null, base: null, part: "colour", view: "day",   // base: the look the editor started from
  undo: null, undone: null, note: null, menu: null, sub: null, subApp: null, applying: null, failed: false, playing: null, anim: false,
  fx: {},                                // still renders: which element is hovered, focused, pressed
};
const editing = () => S.edit;
const isApplied = (look) => !S.hand && look.id === S.applied.id && diff(look, S.applied).length === 0;
const previewDark = () => (S.view === "night" ? true : S.view === "day" ? false : S.dark);
const fx = (id) => (S.fx.focus === id ? " kfocus" : "") + (S.fx.hover === id ? " hover" : "") + (S.fx.pressed === id ? " pressed" : "");
const B_ = (cls, act, label, o = {}) => `<button class="btn ${cls} hit${fx(o.fid || act)}" data-act="${act}" data-fid="${o.fid || act}" ${o.arg != null ? `data-arg="${esc(o.arg)}"` : ""} ${o.disabled ? "disabled" : ""}>${o.icon ? ms(o.icon) : ""}${o.pre || ""}${label}</button>`;
const seg = (name, cur, opts) => `<div class="seg paper" role="radiogroup" aria-label="${name}" data-group="${name}">${opts.map(([v, l, g]) =>
  `<button role="radio" aria-checked="${v === cur}" class="hit${fx(`${name}-${v}`)}" data-act="set" data-key="${name}" data-arg="${v}" data-fid="${name}-${v}">${g ? ms(g) : ""}${l}</button>`).join("")}</div>`;

/* ============================================================================================
   The frame: the desk, Themes's window, the taskbar
   ============================================================================================ */
function frame(o) {
  const L = S.applied, tb = PINNED.map((n) => `<div class="tb-app ${n === "Notes" ? "run" : ""}">${icon(n, L)}<span class="ind"></span></div>`).join("");
  const crumb = o.crumb ? `<button class="ibtn hit back${fx("back")}" data-act="back" data-fid="back" aria-label="Back to all themes">${ms("arrow_back")}</button><span class="crumb">Themes${ms("chevron_right")}<b>${esc(o.crumb)}</b></span>`
    : `${MARK}<span>Themes</span>`;
  /* fallback (§9): Themes as an ordinary desktop window, opaque, under the system's own header */
  const head = FALLBACK ? `<div class="syscap">${icon("Themes", L, "20px", "system")}<span>Themes</span><div class="sp"></div>${ms("minimize")}${ms("crop_square")}${ms("close")}</div>${o.crumb ? `<header class="hd">${crumb}</header>` : `<div style="height:20px;flex:none"></div>`}`
    : `<header class="hd">${crumb}<div class="sp"></div><button class="ibtn hit${fx("close")}" data-act="close" data-fid="close" aria-label="Close">${ms("close")}</button></header>`;
  return `<div class="stage" id="stage" data-theme="${S.dark ? "dark" : "light"}" style="${lookVars(L, S.dark)};--wall:url('${wallUrl(L.wall[S.dark ? 1 : 0])}')">
    <div class="wall-next" id="wall-next"></div>
    <div class="status"><span class="st">10:24 · Sun, Nov 29</span><div class="sp"></div><span class="st">${ms("wifi")}${ms("battery_5_bar")}</span></div>
    <section class="win ${FALLBACK ? "plain" : "glass"}" role="dialog" aria-label="Themes">
      ${head}
      <div class="bd ${S.anim ? "anim" : ""}">${o.body}</div>
      ${o.footer ? `<footer class="ft">${o.footer}</footer>` : ""}${o.undo || ""}${o.menu || ""}
    </section>
    <div class="taskbar"><div class="tb-row"><div class="tb-pill">${PILL_GLYPH}</div><div class="tb-div"></div>${tb}<div class="tb-div"></div><div class="tb-app front">${icon("Themes", L)}<span class="ind"></span></div></div></div>
    ${S.fx.ptr ? ptr(S.fx.ptrShape || "arrow", L.fill, L.stroke, `class="pointer" style="left:${S.fx.ptr[0]}px;top:${S.fx.ptr[1]}px;width:${24 * L.scale}px;height:${24 * L.scale}px"`) : ""}
  </div>`;
}

/* ============================================================================================
   §4 Gallery
   ============================================================================================ */
function card(look, o = {}) {
  const on = isApplied(look) && !o.current, id = o.fid || `card-${look.id}`;
  const chip = o.current ? `<span class="chip note">${ms("edit")}Not saved</span>` : on ? `<span class="chip on">${ms("check")}On your desk</span>`
    : look.missing ? `<span class="chip warn">${ms("error")}Icon pack missing</span>` : "";
  return `<div class="card hit${fx(id)}" role="button" tabindex="0" data-act="open" data-arg="${o.current ? "@current" : look.id}" data-fid="${id}" data-grid="cards" aria-label="${esc(look.name)}. ${esc(recipe(look))}${on ? ". On your desk" : ""}">
    ${desk(look, S.dark, 326, { cls: S.fx.loading ? "loading" : "d-live" })}
    <div class="nm">${S.fx.loading ? `<i class="skel" style="width:96px"></i>` : `<span>${esc(look.name)}</span>`}<div class="sp"></div>${S.fx.loading ? "" : chip}
      ${S.fx.loading ? "" : `<button class="ibtn hit more${fx(`more-${look.id}`)}" data-act="menu" data-arg="${look.id}" data-fid="more-${look.id}" aria-label="More for ${esc(look.name)}">${ms("more_vert")}</button>`}</div>
    <div class="rc">${S.fx.loading ? `<i class="skel" style="width:210px;margin-top:6px"></i>` : esc(recipe(look))}</div></div>`;
}
function pageGallery() {
  const A = S.applied, names = PARTS.map((p) => p[1].toLowerCase());
  const tools = STAGE2 ? "" : B_("paperb", "picture", "From a picture", { icon: "image" }) + B_("paperb", "import", "Import", { icon: "file_open" });
  const banner = S.hand ? `<div class="banner paper">${ms("info")}<div><b>Your desk has changed since ${esc(A.name)}.</b><span class="meta">${esc(S.hand)} Themes keeps your desk as it is.</span></div><div class="sp"></div>
      ${B_("text", "revert", `Go back to ${esc(A.name)}`)}${B_("tonal", "open", "Save as a theme", { arg: "@current", fid: "save-current" })}</div>` : "";
  const cur = S.hand ? card({ ...S.hand_look, name: "Current look" }, { current: true, fid: "card-current" }) : "";
  const mine = S.saved.map((id) => card(THEMES[id])).join("");
  const neu = `<div class="card new hit${fx("card-new")}" role="button" tabindex="0" data-act="open" data-arg="@new" data-fid="card-new" data-grid="cards"><div class="well paper">${ms("add")}New theme<span class="meta">Starts from your desk as it is now</span></div></div>`;
  const yours = S.saved.length || S.hand ? `<div class="cards">${cur}${mine}${neu}</div>`
    : `<div class="empty paper">${ms("style")}<div>Themes you save show up here.<br><span class="meta">Start from your desk as it is now, and change any part.</span></div>${B_("tonal", "open", "New theme", { arg: "@new", fid: "card-new", icon: "add" })}</div>`;
  return frame({
    body: `<div class="g-top"><div class="t"><h1>Themes</h1><p class="lead">A theme dresses your desk: ${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}. Open one to see it large and change any part.</p></div>${tools}</div>
      ${banner}<h2 class="label">OpenBook’s</h2><div class="cards">${BUILTIN.map((id) => card(THEMES[id])).join("")}</div>
      <h2 class="label">Yours${S.saved.length ? ` <span class="n">· ${S.saved.length}</span>` : ""}</h2>${yours}`,
    undo: undoBar(), menu: menuFor(S.menu),
  });
}
function undoBar() {
  if (S.note) return `<div class="undo paper ${S.anim ? "anim" : ""}" role="status">${ms("info")}<span>${S.note.html}</span><div class="sp"></div>${B_("tonal", S.note.act, S.note.label, { icon: "undo", fid: "undo" })}</div>`;
  if (S.undone) return `<div class="undo paper ${S.anim ? "anim" : ""}" role="status"><span class="tick">${ms("check")}</span><span><b>${esc(S.undone)}</b> is back on your desk.</span><div class="sp"></div></div>`;
  if (!S.undo) return "";
  return `<div class="undo paper ${S.anim ? "anim" : ""}" role="status"><span class="tick">${ms("check")}</span><span><b>${esc(S.undo.name)}</b> is on your desk.<span class="meta">Undo brings back ${esc(S.undo.prevName)}.</span></span><div class="sp"></div>${B_("tonal", "undo", "Undo", { icon: "undo" })}</div>`;
}
function menuFor(id) {
  if (!id) return "";
  const t = THEMES[id], row = (g, l, act, kb = "") => `<button class="row hit${fx(`m-${act}`)}" role="menuitem" data-act="${act}" data-arg="${id}" data-fid="m-${act}" data-group="menu">${ms(g)}<span>${l}</span>${kb ? `<span class="kb">${kb}</span>` : ""}</button>`;
  const pos = S.menuAt || [0, 0, 0];   /* left, top or bottom edge, 1 = opens upward: a menu flips where it has no room (launcher §4) */
  return `<div class="menu glass ${S.anim ? "anim" : ""}" role="menu" aria-label="${esc(t.name)}" style="left:${pos[0]}px;${pos[2] ? "bottom" : "top"}:${pos[1]}px;transform-origin:100% ${pos[2] ? "100%" : "0"}">
    ${row("open_in_full", "Open", "open", "Enter")}${t.own ? row("edit", "Rename", "rename", "F2") : ""}${row("content_copy", "Duplicate", "duplicate")}${STAGE2 ? "" : row("ios_share", "Export", "export")}
    ${t.own ? `<hr>${row("delete", "Delete", "delete", "Del")}` : ""}</div>`;
}

/* ============================================================================================
   §5 Editor: the desk on top, the parts beneath
   ============================================================================================ */
function pageEditor() {
  const L = S.edit, ch = diff(L, S.base), on = isApplied(L), dk = previewDark(), both = S.view === "both";
  const viewSeg = seg("view", S.view, [["day", "Day", "light_mode"], ["night", "Night", "dark_mode"], ["both", "Both"]]);
  const nameBox = L.own ? `<input class="namefield${fx("name")}" data-fid="name" aria-label="Name" value="${esc(L.name)}" spellcheck="false">`
    : `<h1>${esc(L.name)}</h1>`;
  const chips = `<div class="rowc" style="display:flex;gap:8px;flex-wrap:wrap">${L.own ? "" : `<span class="chip quiet">OpenBook’s</span>`}${on ? `<span class="chip on">${ms("check")}On your desk</span>` : ""}${ch.length ? `<span class="chip note">${ms("edit")}Edited</span>` : ""}
      ${L.missing ? `<span class="chip warn">${ms("error")}Icon pack missing</span>` : ""}</div>`;
  const chList = ch.length ? `<div><p class="label" style="margin:8px 0 8px">Changed</p><ul>${ch.map(([g, t]) => `<li>${ms(g)}${esc(t)}</li>`).join("")}</ul></div>${B_("text", "reset", "Reset", { icon: "restart_alt" })}` : "";
  const note = FALLBACK ? "The desk is drawn by Themes. Shortcuts and widgets on your desktop aren’t shown." : "Your own desk, as this theme would dress it.";
  const top = both
    ? `<div class="e-top" style="display:block"><div class="mid">${[false, true].map((d) => `<div>${desk(L, d, 560)}<div class="pairlbl">${ms(d ? "dark_mode" : "light_mode")}${d ? "Night" : "Day"}</div></div>`).join("")}</div>
        <div style="display:flex;align-items:center;gap:12px;margin-top:10px">${L.own ? "" : `<b style="font-size:15px;font-weight:500">${esc(L.name)}</b>`}${chips}<div class="sp"></div><span class="meta">${dayNightLine(L)}</span>${viewSeg}</div></div>`
    : `<div class="e-top"><div class="e-side">${nameBox}${chips}${chList}</div><div class="mid">${desk(L, dk, 704)}</div>
        <div class="e-side right"><p class="label" style="margin:4px 0 0">Show the desk</p>${viewSeg}<p class="meta" style="margin:4px 0 0;max-width:280px">${note}</p></div></div>`;
  const tabs = `<div class="tabs" role="tablist" aria-label="Parts" style="--n:${PARTS.length}">${PARTS.map(([p, n, g]) =>
    `<button class="tab paper hit${fx(`tab-${p}`)}" role="tab" aria-selected="${p === S.part}" data-act="part" data-arg="${p}" data-fid="tab-${p}" data-group="tabs">${ms(g)}<div><b>${n}</b><span class="v">${esc(VALUE[p](L))}</span></div></button>`).join("")}</div>`;
  const hint = S.failed ? `<div class="hint" role="alert" style="color:var(--ink)">${ms("error", "err")}<span><b style="font-weight:600">${esc(L.name)} wasn’t applied.</b> The wallpaper couldn’t be set, so nothing on your desk was changed.</span></div>`
    : `<div class="hint">${ms("info")}Nothing changes on your desk until you apply.</div>`;
  const ring = `<svg class="ring" viewBox="0 0 16 16"><circle class="bg" cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="6" stroke-dasharray="${S.applying ? (37.7 * S.applying.i / S.applying.n).toFixed(1) : 0} 37.7" transform="rotate(-90 8 8)"/></svg>`;
  const apply = S.applying ? B_("filled", "noop", `Applying ${S.applying.i} of ${S.applying.n}`, { fid: "apply", pre: ring, disabled: false })
    : on ? B_("filled", "noop", "On your desk", { fid: "apply", disabled: true }) : B_("filled", "apply", S.failed ? "Try again" : "Apply", { fid: "apply" });
  return frame({
    crumb: L.name, body: top + tabs + `<div class="panel paper" role="tabpanel" aria-label="${S.part}" style="${specVars(L, dk)}">${(S.sub && PANEL[S.sub] || PANEL[S.part])(L, dk)}</div>`,
    footer: `${hint}${B_("text", "back", "Cancel", { fid: "cancel", disabled: !!S.applying })}${ch.length || L.fresh ? B_("paperb", "save", L.own && !L.fresh ? "Save" : "Save as…", { disabled: !!S.applying }) : ""}${apply}`,
  });
}
function dayNightLine(L) {
  const one = L.wall[0] === L.wall[1];
  if (FALLBACK || STAGE2) return one ? "One wallpaper, day and night." : "The wallpaper changes when you apply the theme, not when dark theme turns on.";
  return one ? "One wallpaper, day and night. The colours follow dark theme." : "The wallpaper and the colours change together when dark theme turns on.";
}
const opt = (key, v, cur, inner, o = {}) => `<button class="opt hit ${o.cls || ""}${fx(`${key}-${v}`)}" role="radio" aria-checked="${v === cur}" data-act="set" data-key="${key}" data-arg="${v}" data-fid="${key}-${v}" data-group="${key}" ${o.label ? `aria-label="${esc(o.label)}"` : ""} ${o.style ? `style="${o.style}"` : ""} ${o.disabled ? "disabled" : ""}>${inner}</button>`;
const PANEL = {
  colour(L, dk) {
    const srcKey = palSrc(L, dk), seed = OB_PAL.seeds[srcKey], sw = (st) => { const r = roles(srcKey, st, dk); return `<span class="swq"><i style="background:${r.primary}"></i><i style="background:${r.secondaryContainer}"></i><i style="background:${r.tertiaryContainer}"></i><i style="background:${r.surfaceContainerHighest}"></i></span>`; };
    const rad = (v, l) => `<button class="radio hit${fx(`src-${v}`)}" role="radio" aria-checked="${(L.src === "wallpaper") === (v === "wallpaper")}" data-act="set" data-key="srckind" data-arg="${v}" data-fid="src-${v}" data-group="srckind"><i></i>${l}</button>`;
    return `<div class="col" style="width:268px"><p class="label">Colour from</p><div role="radiogroup" aria-label="Colour from">
        <div style="display:flex;align-items:center;gap:8px">${rad("wallpaper", "The wallpaper")}<span class="seed" style="--c:${OB_PAL.seeds[L.wall[dk ? 1 : 0]]}" role="img" aria-label="The wallpaper’s colour"></span></div>${rad("colour", "A colour")}</div>
        <div class="rowc" role="radiogroup" aria-label="Colours" style="margin:6px 0 0 36px;gap:6px">${Object.entries(PRESETS).map(([k, n]) =>
          `<button class="seed hit${fx(`src-${k}`)}" role="radio" aria-checked="${L.src === k}" aria-label="${n}" data-act="set" data-key="src" data-arg="${k}" data-fid="src-${k}" data-group="src" style="--c:${OB_PAL.seeds[k]}"></button>`).join("")}</div>
        <div class="hue${fx("hue")}" role="slider" tabindex="0" aria-label="Any colour" aria-valuetext="Blue violet" data-fid="hue" style="margin:18px 0 0 36px;--at:66%"></div></div>
      <div class="vr"></div>
      <div class="col" style="flex:1"><p class="label">Style <span class="n">· for ${dk ? "night" : "day"}, from ${seed}</span></p><div class="rowc" role="radiogroup" aria-label="Style">${Object.entries(STYLES).map(([k, n]) => opt("style", k, L.style, `${sw(k)}${n}`, { style: "width:88px" })).join("")}</div>
        <p class="where">${ms("info")}These colours are a prediction. The laptop works out the real ones when you apply.</p></div>
      <div class="vr"></div>
      <div class="col" style="width:280px"><p class="label">Light and dark</p>${seg("mode", L.mode, [["light", "Light"], ["dark", "Dark"], ["auto", "Automatic"]])}
        <p class="label" style="margin-top:16px">Contrast</p>${seg("contrast", L.contrast, [["default", "Default"], ["medium", "Medium"], ["high", "High"]])}</div>`;
  },
  wallpaper(L) {
    const one = L.wall[0] === L.wall[1], pairs = ["folio", "bloom", "strata", "tide"], cur = L.wall[0] === "picture" ? "picture" : L.wall[0].split("-")[0];
    const well = (i, g, l) => `<button class="well2 hit${fx(`well-${i}`)}" data-act="well" data-arg="${i}" data-fid="well-${i}" style="border-radius:12px;--a:url('${wallUrl(L.wall[i], true)}')" aria-label="${l}: ${wallName(L.wall[i])}. Change"><div class="th"></div><div class="cap">${ms(g)}${l}</div></button>`;
    const follow = FALLBACK || STAGE2 ? `<p class="where" style="max-width:380px">${ms("info")}${dayNightLine(L)}</p>`
      : `<button class="sw hit${fx("same")}" role="switch" aria-checked="${one}" data-act="set" data-key="same" data-arg="${one ? 0 : 1}" data-fid="same" style="margin-top:12px"><i></i>The same picture day and night</button>`;
    return `<div class="col"><p class="label">On your desk</p><div style="display:flex;gap:16px">${well(0, "light_mode", "Day")}${one && !(FALLBACK || STAGE2) ? "" : well(1, "dark_mode", "Night")}</div>${follow}</div>
      <div class="vr"></div>
      <div class="col"><p class="label">OpenBook’s <span class="n">· each has a day and a night picture</span></p><div class="rowc nw" role="radiogroup" aria-label="OpenBook’s wallpapers">${pairs.map((p) =>
        opt("wall", p, cur, `<span class="th"></span>${p[0].toUpperCase() + p.slice(1)}`, { cls: "wp", style: `--a:url('${wallUrl(p + "-light", true)}');--b:url('${wallUrl(p + "-dark", true)}')` })).join("")}</div></div>
      <div class="vr"></div>
      <div class="col"><p class="label">Yours</p><div class="rowc nw" role="radiogroup" aria-label="Your pictures">${opt("wall", "picture", cur, `<span class="th"></span>Harbour at dusk`, { cls: "wp one", style: "--a:url('picture.svg')" })}
        <button class="opt wp hit${fx("wall-choose")}" data-act="noop" data-fid="wall-choose"><span class="th" style="background:rgba(var(--state),.06);display:grid;place-items:center">${ms("add_photo_alternate")}</span>Choose a picture…</button></div></div>`;
  },
  icons(L) {
    const four = ["Files", "Browser", "Mail", "Graphics"], demo = (st) => `<span class="four">${four.map((n) => icon(n, { ...L, per: {}, missing: false, icons: st }, "32px")).join("")}</span>`;
    const st = (k, name, sub, o = {}) => opt("icons", k, L.missing ? null : L.icons, `${demo(k)}<span>${name}<span class="sub">${sub}</span></span>`, { cls: "istyle " + (o.cls || "") });
    const packs = STAGE2 ? "" : Object.entries(PACKS).filter(([k]) => !(L.missing && k === L.icons)).map(([k, p]) => st(k, p.name, `${p.covers.length} of ${N_APPS} apps`)).join("");
    const gone = L.missing ? `<div class="opt istyle miss" role="img" aria-label="${packName(L.icons)}, not installed" style="opacity:1"><span class="four">${four.map(() => `<span class="ico" style="--s:32px;background:rgba(var(--state),.10);clip-path:none;border-radius:24%"></span>`).join("")}</span>
        <span>${packName(L.icons)}<span class="sub" style="display:flex;align-items:center;gap:4px;color:var(--ink)">${ms("error")}Not installed</span></span></div>` : "";
    const isPack = !!PACKS[L.icons] && !L.missing;
    const unc = isPack ? `<div class="col"><p class="label">Apps ${PACKS[L.icons].name} doesn’t cover <span class="n">· ${N_APPS - PACKS[L.icons].covers.length}</span></p>${seg("uncovered", L.uncovered, [["backdrop", "On the pack’s backdrop"], ["own", "Their own icons"]])}</div>` : "";
    const packNote = STAGE2 ? "" : L.missing ? `<p class="where">${ms("info")}This theme uses ${packName(L.icons)}. Until it is installed again, apps keep their own icons.</p>`
      : `<p class="where">${ms("info")}An icon pack you install shows up here. A pack never changes an app’s name.</p>`;
    return `<div class="col" style="flex:1"><div style="display:flex;gap:32px"><div class="col"><p class="label">Style</p><div class="rowc" role="radiogroup" aria-label="Icon style">${st("own", "App icons", "As each app made them")}${st("minimal", "Minimal", "In the theme’s colours")}${packs}${gone}</div></div>
        <div class="col"><p class="label">Shape${isPack ? ` <span class="n">· for apps the pack doesn’t draw</span>` : ""}</p><div class="rowc" role="radiogroup" aria-label="Icon shape">${Object.entries(SHAPES).map(([k, s]) =>
          opt("shape", k, L.shape, `<svg viewBox="0 0 100 100"><path d="${s[1]}"/></svg>`, { cls: "shape", label: s[0] })).join("")}</div></div></div>
      <div style="display:flex;gap:32px;align-items:flex-end;margin-top:14px">${unc}<div class="col"><button class="sw hit${fx("names")}" role="switch" aria-checked="${L.names}" data-act="set" data-key="names" data-arg="${L.names ? 0 : 1}" data-fid="names"><i></i>Show app names</button></div>
        ${STAGE2 ? "" : `<div class="col">${B_("paperb", "sub", "Change one app’s icon…", { arg: "app", icon: "edit", fid: "one-app" })}</div>`}<div class="sp"></div>${packNote}</div></div>`;
  },
  type(L) {
    /* measured (docs/theme-engine.md §5): text that asks for a variable-* family stays in OpenBook's own type */
    const where = "Shows in window headers, dialogs, Settings and apps. Settings’ large titles, notifications, Quick Settings and the launcher’s labels keep OpenBook’s own type.";
    return `<div class="col" style="flex:1"><p class="label">Pairing <span class="n">· a headline face and a text face</span></p><div class="rowc nw" role="radiogroup" aria-label="Font pairing">${Object.entries(PAIRS).map(([k, p]) =>
      opt("type", k, L.type, `<span class="hd1" style="font-family:${p.head};font-weight:${p.w};letter-spacing:${p.ls || 0};font-variation-settings:${p.fv || "normal"}">Thursday, 4 pm</span>
        <span class="bd1" style="font-family:${p.body}">Proofs to the printer by noon. Call Ada about the cover, then lunch.</span><span class="nm1">${p.name}<span class="sub">${p.say}</span></span>`, { cls: "pair", label: `${p.name}. ${p.say}` })).join("")}</div>
      <p class="where">${ms("info")}${where}</p></div>`;
  },
  pointer(L, dk) {
    const v = (L.scale - 1) / 1.5;
    /* a tile that would give the fill its own tone is shown, not offered: drawn with the outline it can't have */
    const fillOpt = ([k, f]) => { const ok = pointerOffered(k, L.stroke);
      return opt("fill", k, L.fill, ptr("arrow", k, ok ? L.stroke : "white"), { cls: "pfill", label: ok ? f[0] : `${f[0]}: needs the white outline`, disabled: !ok }); };
    const strokeOpt = ([k, s]) => { const ok = pointerOffered(L.fill, k);
      return opt("stroke", k, L.stroke, ptr("arrow", ok ? L.fill : "green", k), { cls: "pfill", label: ok ? s[0] : `${s[0]}: not with a ${FILLS[L.fill][0].toLowerCase()} fill`, disabled: !ok }); };
    return `<div class="col" style="width:376px"><p class="label">Fill</p><div class="rowc nw" role="radiogroup" aria-label="Pointer fill">${Object.entries(FILLS).map(fillOpt).join("")}</div>
        <p class="where">${ms("info")}The outline is always another tone than the fill, so the pointer shows on any wallpaper. No outline stays in Accessibility settings.</p></div>
      <div class="col"><p class="label">Outline</p><div class="rowc nw" role="radiogroup" aria-label="Pointer outline">${Object.entries(STROKES).map(strokeOpt).join("")}</div></div>
      <div class="col"><p class="label">Size <span class="n">· ${L.scale}×</span></p><div class="slider${fx("scale")}" role="slider" tabindex="0" aria-label="Pointer size" aria-valuemin="1" aria-valuemax="2.5" aria-valuenow="${L.scale}" data-fid="scale" data-slider="scale" style="--v:${v}">
        <span class="tr"></span>${[0, 1, 2, 3].map((i) => `<span class="stop" style="left:calc(10px + (100% - 20px) * ${i / 3})"></span>`).join("")}<span class="fill"></span><span class="th"></span></div></div>
      <div class="vr"></div>
      <div class="col"><p class="label">The whole set <span class="n">· on this theme’s wallpaper</span></p><div class="pset" style="--dwall:url('${wallUrl(L.wall[dk ? 1 : 0], true)}')">${Object.keys(PTR).map((s) => ptr(s, L.fill, L.stroke)).join("")}</div></div>`;
  },
  sound(L) {
    return `<div class="col" style="flex:1"><p class="label">Sound set</p><div class="rowc" role="radiogroup" aria-label="Sound set" style="align-items:flex-start;gap:16px">${Object.entries(SOUNDS).map(([k, s]) =>
      `<div class="opt sset${L.sound === k ? "" : ""}" role="radio" tabindex="0" aria-checked="${L.sound === k}" data-act="set" data-key="sound" data-arg="${k}" data-fid="sound-${k}" data-group="sound">
        <div class="top"><span>${s.name}<span class="sub" style="display:inline;font-weight:400"> · ${s.say}</span></span></div>
        ${s.rows.map(([kind, name, file, secs], i) => { const id = `${k}-${i}`, on = S.playing === id; return `<div class="snd"><span class="k">${kind}</span><span>${name}</span>
          ${on ? `<span class="bar" style="margin-left:auto"><i style="--at:${S.playAt || 40}%"></i></span>` : ""}<button class="play hit ${on ? "on" : ""}${fx(`play-${id}`)}" ${on ? 'style="margin-left:8px"' : ""} data-act="play" data-arg="${id}" data-fid="play-${id}" aria-label="${on ? "Stop" : "Play"} ${esc(name)}">${ms(on ? "stop" : "play_arrow", "fill")}</button></div>`; }).join("")}</div>`).join("")}
      <p class="where" style="max-width:300px;align-self:center">${ms("info")}Play any sound before you choose. Sounds you picked yourself in Settings stay as they are until you apply.</p></div></div>`;
  },
};
/* one app's icon: a view inside the Icons part, so the desk stays in sight (§5.3.1) */
PANEL.app = (L) => {
  const name = S.subApp || "Browser", cur = L.per[name] || "theme", plain = { ...L, per: {} };
  const cell = (k, inner, label) => `<button class="opt cellb hit${fx(`pa-${k}`)}" role="radio" aria-checked="${k === cur}" aria-label="${label}" data-act="per" data-arg="${k}" data-fid="pa-${k}" data-group="per">${inner}<span>${label}</span></button>`;
  const packs = Object.entries(PACKS).filter(([k, p]) => p.covers.includes(name) && k !== L.icons).map(([k, p]) => cell(k, icon(name, plain, "44px", "launcher", k), p.name)).join("");
  return `<div class="col" style="width:412px"><div style="display:flex;align-items:center;gap:8px;margin:-4px 0 8px -8px"><button class="ibtn hit${fx("sub-back")}" data-act="sub" data-arg="" data-fid="sub-back" aria-label="Back to Icons">${ms("arrow_back")}</button><p class="label" style="margin:0">One app’s icon</p></div>
      <div class="apps" role="radiogroup" aria-label="App">${APPS.slice(0, 16).map((a) => `<button class="appb hit${fx(`app-${a[0]}`)}" role="radio" aria-checked="${a[0] === name}" aria-label="${a[0]}${L.per[a[0]] ? ", changed" : ""}" data-act="subApp" data-arg="${a[0]}" data-fid="app-${a[0]}" data-group="subapp">${icon(a[0], L, "36px")}${L.per[a[0]] ? "<u></u>" : ""}</button>`).join("")}</div>
      <p class="where">${ms("info")}16 of your ${N_APPS} apps. Type a name to find another.</p></div>
    <div class="vr"></div>
    <div class="col" style="flex:1"><p class="label">${name} <span class="n">· choose its icon</span></p><div class="rowc nw" role="radiogroup" aria-label="Icon for ${name}">
        ${cell("theme", icon(name, plain, "44px"), "The theme’s")}${cell("own", icon(name, plain, "44px", "launcher", "own"), "The app’s own")}${cell("minimal", icon(name, plain, "44px", "launcher", "minimal"), "Minimal")}${packs}${cell("picture", icon(name, plain, "44px", "launcher", "picture"), "Your picture")}</div>
      <div class="rowc" style="margin-top:14px">${B_("paperb", "noop", "Search your packs…", { icon: "search", fid: "pa-search" })}${B_("paperb", "noop", "Choose a picture…", { icon: "add_photo_alternate", fid: "pa-file" })}<div class="sp"></div>${B_("text", "per", "Use the theme’s", { arg: "theme", fid: "pa-reset", icon: "restart_alt" })}</div>
      <p class="where">${ms("info")}Only the launcher’s picture of ${name} changes. Its name stays, and permission, sign-in and install prompts keep the app’s real icon.</p></div>`;
};

/* ============================================================================================
   §6 From a picture, and a theme file
   ============================================================================================ */
const PROPOSALS = [
  { ...base, id: "p-calm", own: true, fresh: true, name: "Harbour, calm", wall: ["picture", "picture"], style: "tonal-spot", shape: "circle", icons: "own", type: "standard", fill: "black", stroke: "white", word: "Calm" },
  { ...base, id: "p-vivid", own: true, fresh: true, name: "Harbour, vivid", wall: ["picture", "picture"], style: "vibrant", shape: "cookie4", icons: "own", type: "standard", fill: "purple", stroke: "white", word: "Vivid" },
  { ...base, id: "p-mono", own: true, fresh: true, name: "Harbour, mono", wall: ["picture", "picture"], style: "monochrome", shape: "square", icons: "minimal", type: "standard", fill: "black", stroke: "white", word: "Mono" },
];
function pagePicture() {
  const lead = `<h1>A theme from a picture</h1><p class="lead">Give Themes a picture and it proposes three whole looks made from it. The colours are worked out on this laptop; the picture goes nowhere.</p>`;
  if (S.fx.drop) return frame({ crumb: "From a picture", body: `<div style="padding-top:4px">${lead}</div>
    <div class="drop${fx("drop")}">${ms("image")}<div>Drop a picture here</div>${B_("tonal", "pick", "Choose a picture", { icon: "folder_open" })}
      ${S.fx.dropError ? `<div role="alert" style="display:flex;gap:8px;align-items:center;font-size:14px">${ms("error", "err")}<span style="color:var(--ink)"><b style="font-weight:600">notes.txt isn’t a picture.</b> Nothing was changed.</span></div>` : `<span class="meta">A photo, a drawing or a screenshot</span>`}</div>` });
  return frame({ crumb: "From a picture", body: `<div style="padding-top:4px">${lead}</div>
    <div class="pic-row paper" style="--pic:url('picture.svg')"><div class="th" role="img" aria-label="Harbour at dusk"></div><div><b style="font-weight:500">Harbour at dusk</b><div class="meta">Your picture${S.fx.loading ? " · reading its colours…" : ` · its colour is ${OB_PAL.seeds.picture}`}</div></div>${B_("text", "pickAgain", "Choose another", { icon: "swap_horiz" })}</div>
    <div class="props">${PROPOSALS.map((p) => `<div class="prop hit${fx(`prop-${p.id}`)}" role="button" tabindex="0" data-act="open" data-arg="${p.id}" data-fid="prop-${p.id}" data-grid="props" aria-label="${p.word}. ${esc(recipe(p))}">
      ${desk(p, S.dark, 437, { cls: S.fx.loading ? "loading" : "" })}<div class="nm">${S.fx.loading ? `<i class="skel" style="width:80px"></i>` : p.word}</div><div class="rc">${S.fx.loading ? `<i class="skel" style="width:240px;margin-top:8px"></i>` : esc(recipe(p))}</div></div>`).join("")}</div>
    <p class="where" style="margin-top:16px">${ms("info")}Open one to change any part. Nothing changes on your desk until you apply.</p>` });
}
const IMPORTED = { ...base, id: "imported", own: true, fresh: true, name: "Lighthouse", wall: ["tide-light", "tide-dark"], style: "expressive", shape: "cookie7", icons: "block", missing: true, type: "standard", fill: "blue", stroke: "white" };
function pageImport() {
  const L = IMPORTED, row = (g, k, v, m) => `<div class="prow">${ms(g)}<b>${k}</b><div>${v}${m ? `<div class="m">${ms("error")}<span style="color:var(--ink)">${m}</span></div>` : ""}</div></div>`;
  return frame({ crumb: "Lighthouse", body: `<div style="padding-top:4px"><h1>Lighthouse</h1><p class="lead">A theme file from Downloads. Themes has checked it: it holds pictures and settings, and nothing that can run.</p></div>
    <div class="imp"><div><div class="filecard" role="img" aria-label="The picture that came with the file" style="--pic:url('${wallUrl("tide-light")}')">${fileCardArt()}</div><div class="cap2">${ms("draft")}The file’s own picture</div><p class="meta" style="margin:2px 0 0">Drawn by whoever made the file, with sample apps.</p></div>
      <div>${desk(L, S.dark, 437)}<div class="cap2">${ms("desktop_windows")}How it will look here</div><p class="meta" style="margin:2px 0 0">Drawn by Themes from what the file really holds.</p></div>
      <div><p class="label">What’s in it</p><div class="parts paper">
        ${row("palette", "Colour", "Expressive, from the wallpaper")}${row("wallpaper", "Wallpaper", "Tide, a day and a night picture, in the file")}
        ${row("category", "Icons", "7-sided cookie · Sample Block", "Sample Block isn’t installed here. Apps keep their own icons until it is.")}
        ${row("text_fields", "Type", "Poster", "This OpenBook doesn’t have that pairing. Standard is used.")}
        ${row("arrow_selector_tool", "Pointer", "Blue, white outline")}${row("music_note", "Sound", "OpenBook")}</div></div></div>`,
    footer: `<div class="hint">${ms("info")}Nothing changes on your desk until you apply.</div>${B_("text", "back", "Cancel", { fid: "cancel" })}${B_("paperb", "saveImport", "Save to your themes")}${B_("filled", "applyImport", "Apply", { fid: "apply" })}` });
}
/* the picture a theme file carries: its maker's drawing of the desk, with sample apps (ANAL-492). Here: a pack's look */
function fileCardArt() {
  const L = { ...IMPORTED, missing: false, uncovered: "backdrop", type: "print" };
  return `<div style="position:absolute;inset:0;${lookVars(L, false)};font-size:7.28px" data-theme="light"><div class="desk card-d" style="position:absolute;inset:0;width:auto;height:auto;border-radius:0;box-shadow:none;--k:7.28;--dwall:url('${wallUrl("tide-light", true)}');background:var(--dwall) center / cover">
    <div class="d-win"><div class="d-cap">${icon("Notes", L, null)}<span class="t">Notes</span><div class="ctl"><i></i><i></i><i></i></div></div><div class="d-body"><h4>Lighthouse</h4><i style="width:100%"></i><i style="width:72%"></i><div class="go"></div></div></div>
    <div class="d-bar"><div class="d-pill">${PILL_GLYPH}</div>${["Files", "Browser", "Mail", "Calendar", "Camera", "Settings"].map((n, i) => `<div class="d-app ${i === 0 ? "front" : ""}">${icon(n, L)}</div>`).join("")}</div>
    ${ptr("arrow", "blue", "white", 'class="d-ptr"')}</div></div>`;
}

/* ---- board: the four built-in recipes (§6) ---- */
function pageRecipes() {
  const L = S.applied, rows = (t) => [["Colour", colourWord(t)], ["Wallpaper", `${wallName(t.wall[0])}, day and night`], ["Icon shape", SHAPES[t.shape][0]], ["Icon style", iconWord(t)],
    ["Type", t.type === "standard" ? "Standard" : `${PAIRS[t.type].name}; Standard until font pairings are built`], ["Pointer", pointerWord(t)], ["Sound", SOUNDS[t.sound].name]];
  return `<div class="stage" id="stage" data-theme="${S.dark ? "dark" : "light"}" style="${lookVars(L, S.dark)};--wall:none"><div class="board"><h1>OpenBook’s four themes</h1>
    <p class="lead">A design, with sample apps. Each built-in theme differs in every part it can: colour style, icon shape, icon style, type and pointer. Folio is exactly today’s OpenBook. Colours are predictions.</p>
    <div class="rgrid">${BUILTIN.map((id) => { const t = THEMES[id]; return `<div class="rcol">${desk(t, false, 416)}<div style="height:16px"></div>${desk(t, true, 416)}<h3>${t.name}</h3>
      <dl>${rows(t).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>`; }).join("")}</div></div></div>`;
}

/* ============================================================================================
   Render
   ============================================================================================ */
const PAGE = { gallery: pageGallery, editor: pageEditor, picture: pagePicture, import: pageImport, recipes: pageRecipes };
function render(keepFocus) {
  const fid = S.focusNext || (keepFocus && document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.fid : null);
  S.focusNext = null;
  $("#root").innerHTML = PAGE[S.page]();
  const st = $("#stage");
  B.style.cssText = st.style.cssText; B.dataset.theme = st.dataset.theme;
  const el = fid && ($(`[data-fid="${fid}"]`) || (S.page === "gallery" && $(`[data-fid="card-${S.applied.id}"]`)));
  if (el) { el.focus(); if (S.selectName && el.select) el.select(); }
  S.selectName = false;
  const hd = $("#h-dark"); if (hd) hd.checked = S.dark;
  S.anim = false;
}

/* ---- still screens: the state each ?screen= draws ---- */
const openEdit = (id, part = "colour", view = S.dark ? "night" : "day") => { S.page = "editor"; S.edit = clone(THEMES[id]); S.base = clone(THEMES[id]); S.part = part; S.view = view; };
const other = () => (START === "bloom" ? "tide" : "bloom");
const SCREENS = {
  gallery() { S.fx = { hover: "card-bloom", ptr: [770, 470] }; },
  "gallery-focus"() { S.fx = { focus: "card-strata" }; },
  menu() { S.menu = "harbour"; S.menuAt = [139, 205, 1]; S.fx = { hover: "m-duplicate", ptr: [548, 716] }; },
  editor() { openEdit(other()); S.fx = { focus: "apply" }; },
  wallpaper() { openEdit(other(), "wallpaper"); S.fx = { hover: "wall-strata", ptr: [1010, 866] }; },
  daynight() { openEdit("tide", "wallpaper", "both"); S.fx = { focus: "view-both" }; },
  icons() { openEdit(other(), "icons"); S.edit.icons = STAGE2 ? "minimal" : "line"; S.fx = { focus: STAGE2 ? "icons-minimal" : "icons-line" }; },
  "icons-app"() { openEdit(other(), "icons"); S.edit.icons = "line"; S.edit.per = { Browser: "block" }; S.sub = "app"; S.subApp = "Browser"; S.fx = { focus: "pa-block" }; },
  type() { openEdit("strata", "type"); S.fx = { hover: "type-rounded", ptr: [1150, 838] }; },
  pointer() { openEdit("folio", "pointer"); S.edit.scale = 1.5; S.fx = { focus: "scale" }; },   /* the black fill: its black outline is shown, not offered (§5.5) */
  sound() { openEdit("folio", "sound"); S.playing = "openbook-1"; S.playAt = 45; S.fx = { focus: "play-openbook-1" }; },
  applying() { openEdit(other()); S.applying = { i: 3, n: PARTS.length }; },
  applied() { const prev = S.applied; S.applied = clone(THEMES[other()]); S.undo = { name: S.applied.name, prevName: prev.name, prev }; S.fx = { focus: "undo" }; },
  undone() { S.undone = S.applied.name; },
  dropped() { const id = other(), L = { ...clone(THEMES[id]), style: "rainbow" }; S.note = { html: `Your changes to <b>${THEMES[id].name}</b> were dropped.`, label: "Bring them back", act: "restore", look: L, base: clone(THEMES[id]) }; S.fx = { focus: "undo" }; },
  picture() { S.page = "picture"; S.fx = { hover: "prop-p-vivid", ptr: [960, 640] }; },
  "picture-drop"() { S.page = "picture"; S.fx = { drop: true, focus: "pick" }; },
  "picture-refused"() { S.page = "picture"; S.fx = { drop: true, dropError: true }; },
  import() { S.page = "import"; S.fx = { focus: "apply" }; },
  current() { S.hand = "The wallpaper was changed in Wallpaper & style."; const w = START === "tide" ? "strata" : "tide"; S.hand_look = { ...clone(S.applied), id: "current", own: true, wall: [w + "-light", w + "-dark"] }; S.applied.wall = S.hand_look.wall; S.fx = { focus: "save-current" }; },
  empty() { S.saved = []; S.fx = { focus: "card-new" }; },
  loading() { S.fx = { loading: true }; },
  failed() { openEdit(other()); S.failed = true; S.fx = { focus: "apply" }; },
  missing() { THEMES.paper.missing = true; openEdit("paper", "icons"); },
  recipes() { S.page = "recipes"; },
};

/* ============================================================================================
   Play: the prototype's behaviour. Nothing is applied to anything real; sounds are OpenBook's own files.
   ============================================================================================ */
let audio = null, timers = [];
const later = (ms_, fn) => timers.push(setTimeout(fn, B.dataset.motion === "off" ? 0 : ms_));
function stopSound() { if (audio) { audio.pause(); audio = null; } S.playing = null; }
function goto(page) { S.page = page; S.menu = null; S.sub = null; S.anim = true; }
function startEdit(arg) {
  let L;
  if (arg === "@current" || arg === "@new") L = { ...clone(S.hand_look || S.applied), id: "new-" + Date.now(), own: true, fresh: true, name: "My theme" };
  else L = clone(THEMES[arg] || PROPOSALS.find((p) => p.id === arg));
  S.edit = L; S.base = clone(L); S.part = "colour"; S.view = S.dark ? "night" : "day"; S.failed = false; goto("editor");
}
function applyLook(L) {
  const prev = S.applied, n = PARTS.length;
  S.applying = { i: 0, n };
  const step = () => {
    if (S.applying.i < n) { S.applying.i++; render(true); later(160, step); return; }
    S.applying = null; S.undone = null; S.note = null; S.hand = null; S.hand_look = null;
    S.undo = { name: L.name, prevName: prev.name, prev, prevDark: S.dark };
    if (L.mode !== "auto") S.dark = L.mode === "dark";
    const next = $("#wall-next"); next.style.setProperty("--wall-next", `url('${wallUrl(L.wall[S.dark ? 1 : 0])}')`); next.classList.add("show");
    later(200, () => { S.applied = clone(L); if (L.fresh) { delete S.applied.fresh; } goto("gallery"); render(); const u = $('[data-fid="undo"]'); if (u) u.focus(); });
  };
  render(true); later(160, step);
}
const ACT = {
  open(arg) { S.note = null; startEdit(arg); S.focusNext = isApplied(S.edit) ? `tab-${PARTS[0][0]}` : "apply"; },
  back() { stopSound(); const L = S.page === "editor" && S.edit;
    S.note = L && diff(L, S.base).length ? { html: `Your changes to <b>${esc(L.name)}</b> were dropped.`, label: "Bring them back", act: "restore", look: clone(L), base: clone(S.base) } : null;
    S.focusNext = S.note ? "undo" : L ? `card-${L.id}` : null; goto("gallery"); },   /* focus: the bar when it can bring something back, else the theme's card */
  close() { ACT.back(); },
  restore() { S.edit = S.note.look; S.base = S.note.base; S.note = null; S.failed = false; goto("editor"); S.focusNext = "apply"; },
  undelete() { S.saved.push(S.note.id); S.note = null; S.focusNext = `card-${S.saved[S.saved.length - 1]}`; },
  part(arg) { S.part = arg; S.sub = null; },
  set(arg, el) {
    const L = S.edit, k = el.dataset.key;
    if (k === "view") { S.view = arg; return; }
    if (!L) return;
    if (k === "srckind") L.src = arg === "wallpaper" ? "wallpaper" : (L.src === "wallpaper" ? "indigo" : L.src);
    else if (k === "wall") L.wall = arg === "picture" ? ["picture", "picture"] : [arg + "-light", arg + "-dark"];
    else if (k === "same") L.wall = arg === "1" ? [L.wall[0], L.wall[0]] : [L.wall[0], L.wall[0].replace("-light", "-dark")];
    else if (k === "names") L.names = arg === "1";
    else if (k === "icons") { L.icons = arg; L.missing = false; }
    else if (k === "sound") { L.sound = arg; }
    else if (k === "fill" || k === "stroke") { const f = k === "fill" ? arg : L.fill, s = k === "stroke" ? arg : L.stroke; if (pointerOffered(f, s)) L[k] = arg; }
    else L[k] = arg;
  },
  sub(arg) { S.sub = arg || null; S.subApp = S.subApp || "Browser"; },
  subApp(arg) { S.subApp = arg; },
  per(arg) { const n = S.subApp; if (arg === "theme") delete S.edit.per[n]; else S.edit.per[n] = arg; },
  reset() { S.edit = clone(S.base); },
  save() { const L = S.edit; if (!L.own || L.fresh) { L.id = "mine-" + Date.now(); L.own = true; L.name = L.fresh ? L.name : `${L.name}, mine`; S.focusNext = "name"; S.selectName = true; } delete L.fresh; THEMES[L.id] = clone(L); S.base = clone(L); if (!S.saved.includes(L.id)) S.saved.push(L.id); },
  apply() { applyLook(S.edit); return false; },
  undo() { S.applied = S.undo.prev; S.dark = S.undo.prevDark; S.undone = S.applied.name; S.undo = null; S.anim = true; later(4000, () => { S.undone = null; render(true); }); },
  revert() { S.applied = clone(THEMES[S.applied.id] || S.applied); S.hand = null; S.hand_look = null; },
  menu(arg, el) { const r = el.getBoundingClientRect(), w = $(".win").getBoundingClientRect(), up = r.bottom + 220 > w.bottom; S.menu = S.menu === arg ? null : arg;
    S.menuAt = up ? [r.right - w.left - 224, w.bottom - r.top + 4, 1] : [r.right - w.left - 224, r.bottom - w.top + 4, 0]; S.anim = true; },
  duplicate(arg) { const L = { ...clone(THEMES[arg]), id: "mine-" + Date.now(), own: true, name: `${THEMES[arg].name}, copy` }; THEMES[L.id] = L; S.saved.push(L.id); S.menu = null; },
  delete(arg) { S.saved = S.saved.filter((i) => i !== arg); S.menu = null; S.note = { html: `<b>${esc(THEMES[arg].name)}</b> was deleted.`, label: "Undo", act: "undelete", id: arg }; },
  rename(arg) { S.note = null; startEdit(arg); S.focusNext = "name"; S.selectName = true; },
  export() { S.menu = null; },
  picture() { goto("picture"); S.fx = { drop: true }; },
  pick() { S.fx = { loading: true }; later(700, () => { S.fx = {}; render(true); }); },
  pickAgain() { S.fx = { drop: true }; },
  import() { goto("import"); },
  saveImport() { const L = clone(IMPORTED); delete L.fresh; THEMES[L.id] = L; if (!S.saved.includes(L.id)) S.saved.push(L.id); goto("gallery"); },
  applyImport() { S.edit = clone(IMPORTED); applyLook(S.edit); return false; },
  play(arg) {
    if (S.playing === arg) { stopSound(); return; }
    stopSound(); const [set, i] = arg.split("-"), row = SOUNDS[set].rows[+i]; S.playing = arg; S.playAt = 0;
    const end = () => { if (S.playing === arg) { stopSound(); render(true); } };
    if (row[2]) { audio = new Audio(`../../assets/sounds/${row[2]}`); audio.onended = end; audio.ontimeupdate = () => { if (!audio) return; S.playAt = Math.round(100 * audio.currentTime / (audio.duration || row[3])); const b = $(".snd .bar i"); if (b) b.style.setProperty("--at", S.playAt + "%"); }; audio.play().catch(() => {}); }
    else later(row[3] * 1000, end);
  },
  well() { }, noop() { },
};
function play() {
  document.addEventListener("click", (e) => {
    const el = e.target.closest("[data-act]");
    if (!el || el.disabled) { if (S.menu && !e.target.closest(".menu")) { S.menu = null; render(true); } return; }
    if (el.dataset.act !== "menu" && !el.closest(".menu")) S.menu = null;
    if (!el.closest('[data-act="play"]') && el.dataset.act !== "set") stopSound();
    e.stopPropagation();
    if (ACT[el.dataset.act](el.dataset.arg, el) !== false) render(true);
  });
  document.addEventListener("keydown", (e) => {
    const el = document.activeElement, k = e.key;
    if (k === "Escape") { stopSound(); if (S.menu) { S.focusNext = `more-${S.menu}`; S.menu = null; } else if (S.sub) S.sub = null; else if (S.page !== "gallery") ACT.back(); render(true); return; }
    /* on a card: Shift+F10 or the menu key opens its menu with the first row focused; F2 renames and Del deletes one of the person's own */
    const card = el && el.closest && el.closest(".card[data-arg]"), id = card && card.dataset.arg, own = id && THEMES[id] && THEMES[id].own;
    if (card && ((k === "F10" && e.shiftKey) || k === "ContextMenu") && THEMES[id]) { e.preventDefault(); ACT.menu(id, $(`[data-fid="more-${id}"]`)); render(); const r = $(".menu .row"); if (r) r.focus(); return; }
    if (card && own && k === "F2") { e.preventDefault(); ACT.rename(id); render(); return; }
    if (card && own && k === "Delete") { e.preventDefault(); ACT.delete(id); S.focusNext = "undo"; render(); return; }
    if ((k === "Enter" || k === " ") && el && el.tagName !== "BUTTON" && el.dataset.act) { e.preventDefault(); el.click(); return; }
    if (el && el.dataset.slider && (k === "ArrowLeft" || k === "ArrowRight")) { S.edit.scale = Math.max(1, Math.min(2.5, S.edit.scale + (k === "ArrowRight" ? .5 : -.5))); render(true); return; }
    const move = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 1, ArrowUp: -1 }[k];
    if (!move || !el) return;
    const g = el.dataset.group, grid = el.dataset.grid;
    if (g || grid) {
      const all = [...document.querySelectorAll(g ? `[data-group="${g}"]` : `[data-grid="${grid}"]`)].filter((x) => !x.disabled), cols = grid === "cards" ? 4 : grid === "props" ? 3 : 0;
      let i = all.indexOf(el) + (cols && (k === "ArrowDown" || k === "ArrowUp") ? move * cols : move);
      if (cols) i = Math.max(0, Math.min(all.length - 1, i)); else i = (i + all.length) % all.length;
      e.preventDefault(); all[i].focus();
      if (g && ["radio", "tab"].includes(all[i].getAttribute("role"))) all[i].click();   /* in a group, moving chooses, so the desk follows the focus */
    }
  });
  /* typing a name changes the draft; the editor redraws when the field is left, so the caret never jumps */
  document.addEventListener("input", (e) => { if (e.target.dataset.fid === "name" && S.edit) S.edit.name = e.target.value; });
  document.addEventListener("change", (e) => { if (e.target.dataset.fid === "name") render(); });
  $("#h-motion").onchange = (e) => { B.dataset.motion = e.target.checked ? "off" : "on"; };
  $("#h-glass").onchange = (e) => { B.dataset.glass = e.target.checked ? "0" : "1"; };
  $("#hud").insertAdjacentHTML("beforeend", `<label><input type="checkbox" id="h-dark" ${S.dark ? "checked" : ""}> Dark theme</label><label><input type="checkbox" id="h-hand"> Change the wallpaper by hand</label>`);
  /* a light/dark change and a change made by hand both end the last apply's Undo (§5.3) */
  $("#h-dark").onchange = (e) => { S.dark = e.target.checked; S.undo = null; S.undone = null; render(true); };
  $("#h-hand").onchange = (e) => { if (e.target.checked) { const w = S.applied.wall[0].startsWith("tide") ? "strata" : "tide"; S.hand = "The wallpaper was changed in Wallpaper & style."; S.hand_look = { ...clone(S.applied), id: "current", own: true, wall: [w + "-light", w + "-dark"] }; S.applied.wall = S.hand_look.wall; S.undo = null; }
    else ACT.revert(); render(true); };
}

document.fonts.ready.then(() => {
  const screen = Q.get("screen") || "gallery";
  if (!PLAY && SCREENS[screen]) SCREENS[screen]();
  if (PLAY) S.focusNext = `card-${S.applied.id}`;
  render();
  if (PLAY) play();
  document.body.dataset.ready = "1";
});
