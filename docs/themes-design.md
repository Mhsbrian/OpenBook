# OpenBook Themes: dressing the desk (ANAL-497)

As of 2026-12-01. This is the look and behaviour of OpenBook Themes, the app of the theme engine (ANAL-485): where a person picks a theme, changes any part of it and applies it. **Nothing here is built.** It is drawn before the build so it can be seen and steered, and it is what ANAL-488 builds to. The engine underneath (what applying does, the theme file, permissions) is `docs/theme-engine.md` (ANAL-486, merged 2026-12-01), and where the two differ on behaviour, that document wins. Its measurements settle three of this design's assumptions (§9).

It follows the launcher's design (`docs/launcher-design.md`) and uses its and Quire's material, focus ring, type, spacing and motion (`docs/quire-design.md` §4, §5, §7).

Labels: **C** = confirmed (read in our tree or the pinned AOSP source, or measured), **HYPOTHESIS** = the build or a spike of ANAL-486 has still to show it, and §9 draws what happens if it fails, **PREDICTION** = a colour computed here, not read from a device (§8).

- **Prototype:** [`themes-design/index.html`](themes-design/index.html). `?screen=gallery|gallery-focus|menu|editor|wallpaper|daynight|icons|icons-app|type|pointer|sound|applying|applied|undone|dropped|picture|picture-drop|picture-refused|import|current|empty|loading|failed|missing|recipes`, `&theme=dark`, `&wall=folio|bloom|strata|tide` (the built-in theme on the desk behind Themes), `&glass=0` (blur off), `&fallback=1` (every HYPOTHESIS as its fallback), `&stage=2` (only what the first build has). `?play=1` is clickable: open a theme, change its parts, Apply, Undo; Tab, the arrow keys, Enter and Esc work throughout, and the sound buttons play OpenBook's own sounds. What play mode doesn't do is listed in §14.
- **Open it:** `scripts/ui/render-themes-design.sh fonts` once (it links the icon font), then the file in a browser.
- **Renders:** `scripts/ui/render-themes-design.sh` renders every screen, light and dark, at 1920 × 1200 dp at 1× and at the G14's 2880 × 1800 (1.5×, 240 dpi), plus the fallbacks, the stage 2 form and Themes under each built-in theme. They go to the design store (`$OPENBOOK_EVIDENCE/design/themes-design/`), not into Git.
- **Contrast:** `scripts/ui/themes-contrast.py` scores every text and mark the prototype draws, in every state, through its whole stack over black and over white, on every palette a theme can produce here. All 181 checked pairs pass on 210 palettes; 5 decorative marks are listed without a target, and the one pointer combination the prototype doesn't offer is listed as such (C for the prediction, 2026-12-01, §8).

Every app, every theme called "yours", both icon packs, the picture, the theme file and every value on the screens is sample data. App icons and pack icons are stand-ins. The pack names are invented, and no real pack is drawn. Every render is a design, and is labelled so wherever it is shown (`assets/README.md`).

## Summary

- **Themes shows desks, not swatches.** Each theme is the person's own desk in miniature: its wallpaper, a window with its header in the theme's type, the glass taskbar with their pinned apps in the theme's shape and icon style, and the pointer.
- **You edit on the desk.** The desk sits on top and the six parts beneath: Colour, Wallpaper, Icons, Type, Pointer, Sound. A change shows on the desk at once. Nothing touches the system until Apply.
- **One bar takes things back.** After an apply a bar offers Undo. The same bar brings back dropped changes and a deleted theme, so Themes never asks "are you sure?".
- **Day and night are one theme,** shown side by side.
- **Themes wears the look it applied.** Its window is glass on the desk and its colours are the system's, so after Apply the window itself has changed.
- **The four built-in themes differ in every part they can.** Folio is exactly today's OpenBook.
- **What the platform hasn't shown yet is marked,** and its fallback is drawn (§9): the wallpaper following dark theme, the glass window and reading the pinned apps. Where the engine's measurements settled an assumption, the design follows them: the gallery shows saved cards and only the editor is live, and `variable-*` text keeps OpenBook's own type.

## 1. The idea

OpenBook's desktop is a desk, and panels are glass laid on it (`docs/launcher-design.md` §1). A theme is how that desk is dressed. So the unit Themes shows is a dressed desk, and the question it answers is "what would my desk look like?", not "which colour do I want?".

Four rules follow:
- **The desk first.** Every choice is seen on a desk before it is made: a theme in the gallery, a part in the editor, a proposal from a picture, a file someone sent.
- **Apply is the only door.** Looking, editing and cancelling leave every setting as it was. Apply is one button, and it is the only thing that writes.
- **Everything can be taken back in one step,** from the same bar, for as long as taking it back would overwrite nothing newer.
- **Words a person uses.** "On your desk", "Day" and "Night", "App icons". No interface text names a font, a colour role or another product.

## 2. The window

One pane of glass on the desk, the material of Quire's setup window (`docs/quire-setup.md` §3) without Quire's holographic rim, which stays Quire's own.

| Token | Value |
|---|---|
| `th.win` | 1440 × 944 dp, centred on the display above the taskbar (at 1920 × 1200 dp: 240 dp from the left, 84 dp from the top). **New:** it is the size at which four desk cards read in a row and the editor's desk and a part fit without scrolling. It is sized for the G14. On a smaller display (the QEMU image is 1280 × 800 dp) the window takes the display less 24 dp on each side, the gallery has three columns, the editor's desk is 448 × 280 dp and the body scrolls. That layout is a rule, not a drawing: ANAL-488's VM screenshots are its first picture |
| `th.win.radius` | 28 dp: Quire's note and the All Apps panel |
| `th.win.surface` | glass (§7): `surface` / `surfaceContainer` at 80 % over the platform's 34 dp blur, lit top edge, soft shadow |
| Header | 64 dp: the mark and "Themes", or back and a breadcrumb ("Themes › Bloom"); close at the right, 36 dp |
| Body | 32 dp side padding |
| Footer (editor, theme file) | 72 dp: a hint at the left, actions at the right |

**C:** Quire's setup activity already runs on a transparent window (`Theme.Quire.Setup`, `device/anybook/common/quire/app/res/values/themes.xml:15`), and Quire's note and consent card draw the platform's background blur from their own view root (`NoteView.kt:445`, `ConsentWaitActivity.kt:221`). **HYPOTHESIS:** a window this size keeps its own header and its glass on the desktop (§9), and its blur fits the frame budget (§7.5).

**The mark** is our own: three sheets, fanned. **Themes's colours are the system's.** Themes has no colour of its own, so after an apply its window takes the new look with everything else.

## 3. The desk in miniature

The one picture every screen is built from. Back to front:

| Layer | What | Drawn by | Status |
|---|---|---|---|
| 1 | The theme's wallpaper, for day or for night | Themes: it holds the picture | C (a file Themes owns) |
| 2 | What the person keeps on the desktop: shortcuts, with their names as a white bar with a dark edge, since a name is too small to read at this scale | the launcher: the one live preview in the editor (`get_preview`), a saved picture for a card (`get_preview_bitmap`), both without the launcher's own bottom row | C: one live preview per window, and an edit never reaches the real desktop (`docs/theme-engine.md` §3.7). Until the launcher's preview request carries the shape and icon style (an ANAL-488 change), a card's desktop items are in the current shape and style. Fallback: left out |
| 3 | A window of one of their apps, in front. Its header shows the app's icon and name in the theme's headline face; its body a headline, text and a filled button, so type and colour are seen together | Themes | C: the real header's title follows a pairing live, and the icon takes a new shape in new windows (`docs/theme-engine.md` §3.2). Open windows' icons were not observed |
| 4 | The glass taskbar: the apps pill and the person's pinned apps in the theme's shape and icon style, the front app's line in `primary` | Themes, from the launcher's icons | **HYPOTHESIS:** the pinned apps come from OpenBook Launcher's `/pinned_apps` and each icon from its `/icon` (ANAL-488, ANAL-489). Fallback: the first apps of the app list |
| 5 | The pointer, in the theme's fill, outline and size | Themes, from OpenBook's pointer vectors (`assets/pointer/`) | C (our own vectors and AOSP's colour styles) |

Two sizes, one drawing:

| | Card | Editor, day and night pair |
|---|---|---|
| Used at | 326 × 204 dp (gallery), 437 × 273 dp (proposals, theme file) | 704 × 440 dp (editor), 560 × 350 dp (pair) |
| Unit | 1/60 of the width: the same things drawn larger than life, so shape, icon style and type read at card size | 1/100 of the width |
| Taskbar | 5.4 units tall, 6 pinned apps at 4 units | 6.2 units tall, 7 pinned apps at 4.5 units |
| Window | 30 × 22 units, header 4.4 units, title 2 units (11 dp at 326 dp); body: a headline and two lines standing for text | 44 × 30 units, header 4.6 units, title 1.85 units (13 dp at 704 dp); body: a headline, two lines of text, a button |
| Corners | 16 dp | 20 dp (the launcher's desk tile) |

A desk is a picture: nothing in it takes focus or a click. The card or the editor around it does. **A card is a saved picture,** made once and kept until the theme, the pinned apps or the icon version changes; only the editor's desk is live, since one window can hold one live launcher preview (`docs/theme-engine.md` §4.8).

**Until the icons reach the rest of the system (ANAL-490),** the window header keeps the app's own art, in the theme's shape. `?stage=2` draws that.

## 4. Gallery

`?screen=gallery`, `gallery-focus`, `menu`, `current`, `empty`, `loading`.

| Part | Geometry and tokens |
|---|---|
| Title | "Themes" at 30/38, then one line of soft ink at 15/22 that names the parts |
| Tools | "From a picture" and "Import", paper buttons, right of the title (not in the first build) |
| Sections | "OpenBook's", then "Yours" with its count: 13/20 at weight 600 |
| Grid | 4 columns of 326 dp, 24 dp gaps |
| Card | the desk (326 × 204 dp, 16 dp corners); 12 dp under it the name at 15/22 weight 500 and, at its right, a chip and the More button (36 dp); then the recipe in soft ink at 12/16: colour style · shape · icon style · type |
| Chips | 24 dp. "On your desk" (`primaryContainer`, a tick), "Not saved" (`tertiaryContainer`), "Icon pack missing" (`errorContainer`) |
| New theme | a paper tile the size of a desk: a plus, "New theme", "Starts from your desk as it is now" |

**States of a card.** Hover: the 8 % layer behind the whole card and the desk lifts 4 dp on `spring.settle` (Overview's lift); the recipe line turns from soft ink to ink (§8). Pressed: 12 %. Focus: the 2 dp `primary` ring, 8 dp outside the card. A click or Enter opens the theme in the editor: it never applies.

**The More menu** is the launcher's glass menu (`docs/launcher-design.md` §4): Open (Enter), Rename (F2) and Delete (Del) for the person's own themes, Duplicate, Export. Near the window's edge it opens upward.

**The current look** (`?screen=current`). A wallpaper or setting changed elsewhere (Wallpaper & style, Settings) is the person's own choice. Themes never overwrites it by itself: a paper banner says what changed, with "Go back to <theme>" and "Save as a theme", and the desk as it is now is the first card of "Yours", marked "Not saved".

**Empty** (`?screen=empty`): with no saved theme, "Yours" is one paper row: "Themes you save show up here", and New theme. **Loading** (`?screen=loading`): each card shows its wallpaper at once; the rest of the desk fades in over `duration.fade` when it is drawn, and names are placeholder bars. Nothing shimmers.

## 5. Editor: the desk on top, the parts beneath

`?screen=editor`, and one screen per part.

| Part | Geometry and tokens |
|---|---|
| Desk band | 440 dp: the desk (704 × 440 dp) in the middle; left of it the theme's name at 30/38 (a 48 dp field for the person's own themes), its chips, and what has been changed since it was opened, with Reset; right of it "Show the desk": Day, Night, Both |
| Part tabs | six, 56 dp, 16 dp corners, 8 dp apart: an icon (20 dp), the part's name at 14/20 weight 500, and its current value in soft ink at 12/16. The selected one is tonal (`secondaryContainer`) |
| Panel | the selected part's controls, on one sheet of paper, 16 dp corners; choices are tiles on that paper (14 dp corners), the chosen one tonal with a 2 dp `primary` edge |
| Footer | "Nothing changes on your desk until you apply."; Cancel (text), Save or Save as… (paper, only once something changed), Apply (filled) |

Opening a theme puts focus on Apply, so Enter, Enter applies a theme from the gallery. For the theme that is already on the desk, Apply reads "On your desk" and is inactive, and focus starts on the first tab.

### 5.1 Colour

- **Colour from:** the wallpaper (its colour shown as a swatch), or a colour: six presets (the brand's indigo, violet, rose and amber, and teal and moss) or any hue on a slider.
- **Style:** the seven the platform allows system-wide (C: `ThemeOverlayController.java:874-879`): Tonal spot, Vibrant, Expressive, Spritz, Rainbow, Fruit salad, Monochrome. Each tile shows four of its colours for the wallpaper and the day or night on show.
- **Light and dark:** Light, Dark, Automatic. Automatic leaves dark theme as the person has it, schedule included, and is what the built-in themes use, so applying one never flips it.
- **Contrast:** Default, Medium, High (the system's).
- The line under the styles says the colours are a prediction (§8). The prototype holds Default contrast only, and its hue slider doesn't move.

### 5.2 Wallpaper, and day and night

`?screen=wallpaper`, `daynight`.

- **On your desk:** two wells, Day and Night, and a switch, "The same picture day and night".
- **OpenBook's:** the four pairs, each tile split diagonally into its day and its night picture. **Yours:** the person's pictures, and "Choose a picture…".
- **Both** in "Show the desk" puts the day and the night desk side by side (560 × 350 dp each), with the line "The wallpaper and the colours change together when dark theme turns on."
- **HYPOTHESIS (ANAL-498):** that Themes can change the wallpaper when dark theme turns on, by hand or on schedule. Fallback, and the first build: both wells stay, the switch goes, and the line reads "The wallpaper changes when you apply the theme, not when dark theme turns on."

### 5.3 Icons

`?screen=icons`, `icons-app`, `missing`.

- **Style,** as tiles that each show four of the person's apps drawn that way: **App icons** (as each app made them), **Minimal** (in the theme's colours; C: Launcher3 draws them `system_accent1_700` on `system_accent1_100`, and `system_accent1_200` on `system_accent2_800` in dark, `iconloaderlib/res/values-v31` and `values-night-v31`), and one tile per installed pack with its coverage ("19 of 24 apps").
- **Shape:** the five the launcher offers (C: `ShapesProvider.kt`): Circle, Square, 4-sided cookie, 7-sided cookie, Arch. The prototype draws the launcher's own four paths, copied unchanged with AOSP's copyright and licence notice beside them in `themes-design/themes.js`; the circle is OpenBook's. A pack's own icons keep the pack's outline, so with a pack chosen the label reads "for apps the pack doesn't draw". How a pack's bitmaps meet the shape is `docs/theme-engine.md`'s to settle; this is what the prototype assumes.
- **Apps a pack doesn't cover:** on the pack's backdrop, or their own icons. Shown only with a pack chosen, with the count.
- **Show app names:** a switch.
- **One app's icon** opens inside the panel, so the desk stays in sight: the person's apps at the left (a dot marks a changed one), and for the chosen app its icon as the theme draws it, the app's own, Minimal, each pack that has one, or a picture; "Search your packs…", "Choose a picture…", and "Use the theme's" to reset. A line says what never changes: the app's name, and its real icon in permission, sign-in and install prompts.
- **A missing pack** (`?screen=missing`): the theme keeps its place for the pack, as a tile marked "Not installed"; apps keep their own icons until it is back, and the card and the editor carry "Icon pack missing".
- A line says an installed pack shows up here. Themes never ships or fetches one.

### 5.4 Type

`?screen=type`. Five pairings of a headline face and a text face, each tile set in its own fonts with the same two lines. Every file is already in the image, so none needs a licence decision (C: `device/anybook/common/desktop/fonts/`):

| Pairing (the name in the interface) | Headline | Text |
|---|---|---|
| Standard | Google Sans | Google Sans Text (today's four values) |
| Bookish | Gelasio | Google Sans Text |
| Narrow | Archivo Narrow | Arimo |
| Rounded | Google Sans Flex with rounded terminals (`ROND` 100) | Google Sans Flex |
| Print | Tinos | Arimo |

The interface never names a font: the Google fonts' trademark terms forbid it for theirs (`device/anybook/common/desktop/fonts/README.md`), and one rule for all is simpler. A pairing that needs a named family the font config doesn't have yet (a medium weight, the rounded cut) adds a family to `fonts_customization.xml`, not a file (ANAL-491).

**Where a pairing shows (C, `docs/theme-engine.md` §3.5, §5):** a pairing changes the four framework values, live. Text that asks for one of Material's `variable-*` families stays in Google Sans Flex: Settings' large titles, the notification shade and Quick Settings, and the launcher's labels. Making those follow needs a platform patch, which isn't in the epic. So the line under the tiles reads: "Shows in window headers, dialogs, Settings and apps. Settings' large titles, notifications, Quick Settings and the launcher's labels keep OpenBook's own type."

### 5.5 Pointer

`?screen=pointer`. **Fill:** AOSP's six (black, green, red, pink, blue, purple; C: `assets/pointer/values/styles.xml`). **Outline:** white or black. **Size:** the system's slider, 1× to 2.5× (C: `PointerIcon.DEFAULT_POINTER_SCALE`, `LARGE_POINTER_SCALE`). **The whole set:** six of the twenty shapes in the chosen fill and outline, on the theme's own wallpaper.

**The outline is never the fill's own tone,** so a pointer always has two tones and shows on any wallpaper. That rules out "no outline" and a black outline on the black fill. The rest, every fill with either outline, is at least 3.1:1 (§8).
- **In the picker,** a choice that would break the rule is shown but not offered: with the black fill, the black outline tile is inactive and drawn over a colour fill; with the black outline, the black fill tile is inactive and drawn with the white one. Each says why to a screen reader ("Black: needs the white outline"). Arrow keys pass over them. This holds whichever control changes first, and every setter checks the same rule (`pointerOffered` in `themes.js`).
- **The check reads the rule from the prototype:** `themes-contrast.py` scores every fill with every outline, and lists the ones `POINTER_NOT_OFFERED` takes out as not offered. Removing the rule makes it fail (black on black, 1:1).
- **Set elsewhere:** no outline, or black on black, stays possible in Accessibility settings, and a person who set it there keeps it as their current look. Saving that look as a theme keeps the fill and gives it the white outline; the editor's Changed list says so before Save. A theme file with a pointer the rule forbids is refused by the validator (`docs/theme-engine.md` §7).

### 5.6 Sound

`?screen=sound`. A sound set is a tile with four rows: Ringtone, Notification, Alarm, System. Each row has a play button (32 dp); the playing one becomes Stop, with a progress line. The image has two sets: OpenBook's and Android's. Sounds a person picked themselves in Settings stay until they apply.

### 5.7 Apply, and the bar

`?screen=applying`, `applied`, `undone`, `dropped`, `failed`.

- **Applying:** Apply shows a ring and "Applying 3 of 6", one step per part as the platform confirms it. Cancel and Save are inactive. The parts are not promised to change on screen at the same instant, and the prototype doesn't draw them doing so.
- **Applied:** Themes returns to the gallery, in the new look. A bar rises at the window's bottom centre: paper, 56 dp, pill-shaped, at least 520 dp wide, 24 dp above the edge: a tick, "**Bloom** is on your desk.", "Undo brings back Folio." in soft ink, and Undo (tonal), which has focus.
- **Undo** brings back the whole look from before that apply, light or dark included; the bar then reads "**Folio** is back on your desk." for 4 s.
- **The bar is not timed.** It stays while Undo is valid, that is while the platform still reads what that apply wrote, and goes when something newer would be overwritten: another apply, a wallpaper or setting changed by hand, a switch between light and dark made by hand, or the switch of a theme with a day and a night wallpaper (`docs/theme-engine.md` §4.6 owns the rule). It lives in Themes's window, so it needs no window of its own and no extra permission; closing and reopening Themes shows it again while it is valid.
- **The same bar takes back what Themes itself dropped:** leaving the editor with changes ("Your changes to **Bloom** were dropped." Bring them back) and deleting a theme ("**Harbour** was deleted." Undo). So Cancel, Esc and Delete act at once and ask nothing.
- **Every edit has a starting point,** kept when the editor opens: the saved theme, or for a new theme, a proposal from a picture or a renamed one, the look it was opened with. "Changed", Reset and the bar all compare with it, so a new draft left with Esc comes back like any other. Saving moves the starting point to what was saved.
- **Failed:** the footer's hint becomes "**Bloom wasn't applied.** The wallpaper couldn't be set, so nothing on your desk was changed.", with the error icon, and Apply reads "Try again". It names the part that failed and says the desk is as it was, which is the engine's all-or-nothing rule.

## 6. From a picture, and a theme file

**From a picture** (`?screen=picture-drop`, `picture-refused`, `picture`). A dashed well: "Drop a picture here", or Choose a picture. A file that isn't a picture is refused in place: "**notes.txt isn't a picture.** Nothing was changed." Then the picture, its name and its colour on one paper row, and three proposals as desks of 437 × 273 dp:

| Proposal | Colour style | Shape | Icons | Pointer |
|---|---|---|---|---|
| Calm | Tonal spot | Circle | App icons | black, white outline |
| Vivid | Vibrant | 4-sided cookie | App icons | the fill nearest the picture's colour, white outline |
| Mono | Monochrome | Square | Minimal | black, white outline |

Each has the picture as its wallpaper, day and night, and the Standard pairing. Opening one opens the editor on it. The lead says the colours are worked out on the laptop and the picture goes nowhere. While the picture is read, the three desks show it alone and their names are placeholder bars.

**A theme file** (`?screen=import`). Its name, and "Themes has checked it: it holds pictures and settings, and nothing that can run." Then three columns:
- **The file's own picture,** captioned as that: "Drawn by whoever made the file, with sample apps." It is an illustration and is never the preview.
- **How it will look here:** the desk Themes draws from what the file really holds, with the person's own apps.
- **What's in it:** the six parts, one row each. A part this machine can't honour says so under its value, with the error icon: "Sample Block isn't installed here. Apps keep their own icons until it is.", "This OpenBook doesn't have that pairing. Standard is used."

Cancel, Save to your themes, Apply. The file's format and limits are `docs/theme-engine.md`'s and ANAL-492's.

## 7. Tokens

### 7.1 Type

Google Sans Flex, as the launcher (`docs/launcher-design.md` §6.1). Every role is an existing one:

| Role | Size | Weight | Used for | From |
|---|---|---|---|---|
| Title | 30/38 | 400 | Page titles, a built-in theme's name | Quire setup |
| Lead | 15/22 | 400, soft ink | The line under a title | Quire setup |
| Name | 15/22 | 500 | A card's name, the header | `quire.type.prompt` |
| Field | 16/24 | 400 | A theme's name while it can be typed | `ob.type.field` |
| Menu | 14/20 | 450 (500 for a tab's name) | Rows, switches, radios, the bar | `ob.type.menu` |
| Chip | 13/20 | 500 (600 for section labels) | Buttons, labels | `quire.type.chip` |
| Meta | 12/16 | 400 (500 on chips and tiles) | Recipes, values, sub-lines, hints | `ob.type.meta` |

### 7.2 Spacing and shape

The 4 dp grid and the 4, 8, 12, 16, 24, 32 dp scale. Radii: window 28, desk in the editor 20, card, paper and tab 16, tile 14, row 10 dp; buttons, chips, the bar and segmented controls are pills. Buttons are Quire's: 36 dp, 16 dp side padding. The focus ring is the one ring: 2 dp `primary`, 2 dp outside (8 dp outside a card, so it clears the lifted desk).

### 7.3 Material

Glass, paper and ink are Quire's (`docs/quire-design.md` §4) with the launcher's values (`docs/launcher-design.md` §6.3):

| Token | Light | Dark |
|---|---|---|
| Glass | `surface` at 80 % over the 34 dp blur | `surfaceContainer` at 80 % |
| Paper (banners, tabs, the panel, tiles, the bar, paper buttons) | `surfaceContainerLowest` at 72 % | `surfaceContainerHigh` at 80 % |
| Field (the name) | `surfaceContainerLowest` at 80 % | `surfaceContainerHighest` at 85 % |
| Ink, soft ink | `onSurface`; `onSurface` at 85 % over the glass's colour | the same |
| Chosen (a tab, a tile, a segment) | `secondaryContainer` / `onSecondaryContainer` | the same |
| State layers | `onSurface`: hover 8 %, pressed 12 % | the same |

### 7.4 New, and why

| New | Reason |
|---|---|
| `th.win`, 1440 × 944 dp | §2 |
| Segmented control: a 36 dp paper pill, the chosen segment tonal | Three-way choices (Day, Night, Both; Light, Dark, Automatic; contrast) had no control. Built from paper and Quire's tonal selection |
| The bar: 56 dp paper pill | Quire's Undo pill (24 dp) sits in a line of text. This one carries a sentence and a button, and has to be found without looking for it |
| Press on a filled or tonal surface keeps the 8 % layer, and shows as the 0.97 scale | At 12 % a tonal label falls to 4.4:1 in dark Expressive palettes (§8) |
| Icon buttons (close, back, More) are ink, not `onSurfaceVariant` | On a pressed layer `onSurfaceVariant` falls to 2.96:1, and to 2.7:1 on a hovered card (§8) |
| In a chosen (tonal) sound set, the playing button and its progress take `onSecondaryContainer` | `primary` on `secondaryContainer` falls to 2.9:1 in dark Vibrant palettes (§8) |
| Switch off: edge and thumb in `onSurfaceVariant` | The platform's `outline` is 2.0:1 on bare glass in dark, over a light wallpaper (2.5:1 in light over a dark one). `onSurfaceVariant` holds on glass and on paper, so a switch looks the same wherever it sits |

### 7.5 Blur cost and fallbacks

The window blurs 1440 × 944 dp: 3.1 Mpx at 1.5×, 59 % of the G14's panel, against 20 % for All Apps and 100 % for the shade, which runs on the G14 with no GPU fault (C, `docs/launcher-design.md` §8). The desks blur nothing of the real desktop: their taskbars are drawn inside Themes. **Budget, HYPOTHESIS until ANAL-488 measures it on the G14** (`scripts/ui/blur-report.py`): the thresholds B2 set for a full-screen blur there, RenderEngine ≤ 6 ms on average and ≤ 8 ms at p90 per GPU-composed frame with Themes in front (`docs/quire-design.md` §4.5), and no janky frame while a choice redraws the desk. If it fails, the window is the 96 % tint with no blur, which is also the platform's blur-off state (`?glass=0`): same layout, paper and fields opaque.

## 8. Colour and contrast

**Colours here are predictions.** `scripts/ui/themes-palettes.py` computes the roles in `themes-design/palettes.js` with the library `scripts/brand/monet.py` uses, which implements the 2025 colour specification where the pinned platform asks for 2026 (`monet.py`'s own header). The seeds are `monet.py`'s for the eight wallpapers (`assets/wallpapers/monet.json`) and for the sample picture. In Cuttlefish the device's primary colour matched `monet.py`'s within 3 RGB units for 7 of the 8 wallpapers (C for Tonal spot only, `docs/googlebook-ui.md` §2.5); the other six styles have never been compared with a device. **The device's own values are the truth for the build:** Themes shows colours from the platform's own palette code, and ANAL-488 re-runs this check on what the device reports.

**Measured** with `scripts/ui/themes-contrast.py` (C for these predictions, 2026-12-01). Like `launcher-contrast.py`, each pair names its whole stack back to front (glass; paper on it; a tile on that paper; a field; a state layer), composited over black and over white, and the lower ratio counts. Each stack is also scored with blur off (glass at 96 %, paper opaque). Unlike the launcher's check, it runs on **every palette a theme can produce here:** 15 colour sources (the eight wallpapers, the picture, six presets) × 7 styles × light and dark = 210, because a theme changes the colours Themes itself is drawn in. `--sweep` adds every tenth hue at two chromas (1,218 palettes); all pass there too. Only Default contrast is scored: the prototype holds no Medium or High palettes. Targets: 4.5:1 for text, 3:1 for marks, icons and focus rings, 9:1 between the tones of a two-tone mark on a wallpaper (C40). `--md` prints all 181 pairs; the lowest:

| Pair | Built-in themes | Any light | Any dark | Target |
|---|---|---|---|---|
| Menu icon, hovered (`onSurfaceVariant` on glass + 8 %) | 3.3:1 | 3.3:1 | 3.3:1 | 3:1 |
| Error icon on glass (failed apply, refused file) | 3.4:1 | 3.8:1 | 3.4:1 | 3:1 |
| Focus ring, the Themes mark, a filled button's edge (`primary` on glass) | 3.8:1 | 3.8:1 | 4.2:1 | 3:1 |
| Info and part icons, the drop well's edge (`onSurfaceVariant` on glass) | 3.8:1 | 3.8:1 | 4.0:1 | 3:1 |
| Progress of a playing sound in the chosen set | 3.9:1 | 4.5:1 | 3.9:1 | 3:1 |
| "Icon pack missing" chip (`errorContainer`, the system's own pair) | 4.5:1 | 4.5:1 | 4.5:1 | 4.5:1 |
| "Edited", "Not saved" chips (`tertiaryContainer`) | 6.0:1 | 4.7:1 | 6.0:1 | 4.5:1 |
| Soft ink on glass (leads, recipes, hints) | 4.8:1 | 4.8:1 | 4.9:1 | 4.5:1 |
| A pointer's fill against its outline, every combination offered: colour fills on white 3.2:1, on black 6.6:1, black on white 21:1. Black on black (1:1) is not offered (§5.5) | | | | 3:1 |
| A desktop shortcut's name in a desk: white against its dark edge | 10.8:1 | | | 9:1 (C40) |

Decorative, with no target: dividers, the lines that stand for text in a card's window, placeholder bars while loading, and a swatch's hairline. Stand-in app icons and pack icons are sample art and aren't scored. The desk's own pairs (the launcher's taskbar marks, the window header, Minimal icons) are scored in the look each desk previews, and pass in all 210.

**What the check found** before it passed, all in dark Vibrant or Expressive palettes that the launcher's Folio-only check never sees:
- close, back and More icons in `onSurfaceVariant` on a pressed layer: 2.96:1, and 2.7:1 hovered on a hovered card;
- a tonal button's label on a 12 % press layer: 4.37:1;
- the playing button in the chosen sound set, `primary` on `secondaryContainer`: 2.9:1, and its progress 2.15:1.

The fixes are the four rows of §7.4. Soft ink on a hovered card is 4.2:1, as the launcher found for menus, so a card's recipe line turns to ink on hover.

**A theme can't break legibility** because a theme can set only what this check covers: a colour source and one of seven styles (the roles are the platform's tonal palettes), a pointer fill with an outline, and pictures that sit under glass or inside a desk.

## 9. Hypotheses and their fallbacks

`?fallback=1` draws all the open ones at once. The engine design's measurements (`docs/theme-engine.md` §4.8, merged 2026-12-01) settled rows 1, 3 and 5 as the Result column says; the others are still open.

| # | Hypothesis | Settled by | Result | The prototype draws | Fallback, as drawn |
|---|---|---|---|---|---|
| 1 | The live desk: the launcher's preview surface gives Themes the person's own desktop, several at once, and editing or cancelling one never touches the real desktop | ANAL-486 S5, then ANAL-488 on a `user` build | **Partly (C):** one live preview per window, and an edit never reaches the desktop. So the gallery shows saved cards and only the editor is live (§3) | layer 2 of §3 in every desk | Themes draws every desk itself. Shortcuts and widgets on the desktop aren't shown, and the editor says so: "The desk is drawn by Themes." |
| 2 | The wallpaper follows dark theme | ANAL-498 | open: the launcher tells Themes of a switch (`docs/theme-engine.md` §4.7) | the switch and the "change together" line (§5.2) | both pictures stay in the theme; the wallpaper changes when the theme is applied |
| 3 | Fonts reach the `variable-*` families | ANAL-486 S4 | **No (C):** they stay in Google Sans Flex. The design takes what was the fallback (§5.4), so `?fallback=1` no longer changes it | the line that names what keeps OpenBook's own type | n/a |
| 4 | Themes's window keeps its own header and its glass | ANAL-488's VM run | open | the glass pane of §2 | an ordinary desktop window: the system's header (40 dp, the app's icon and name, minimise, maximise, close) over an opaque `surface` window with 16 dp corners. The breadcrumb stays under it; Themes's own close button and mark go |
| 5 | A runtime change of shape and fonts reaches window headers without a restart | ANAL-486 S1 | **Yes (C)** for the title's font, and for the icon's shape in new windows; open windows not observed | the header's icon in the theme's shape and its title in the theme's face | the desk can only show what the system will show: if a restart is needed, Apply says so before it writes (wording in `docs/theme-engine.md`), and this isn't drawn |
| 6 | Themes can read the pinned apps | ANAL-488 (a provider path in OpenBook Launcher) | open: `/pinned_apps` | the person's pinned apps in every taskbar | the first apps of the app list |

## 10. The built-in themes

`?screen=recipes`. Each differs from the others in every part a built-in theme can: colour style, icon shape, type and pointer. Icon style has two values a built-in theme can use, since packs are never shipped, so two themes take each.

| | Folio | Bloom | Strata | Tide |
|---|---|---|---|---|
| Wallpaper | Folio, day and night | Bloom, day and night | Strata, day and night | Tide, day and night |
| Colour | Tonal spot, from the wallpaper | Vibrant, from the wallpaper | Spritz, from the wallpaper | Expressive, from the wallpaper |
| Light and dark | Automatic | Automatic | Automatic | Automatic |
| Icon shape | Circle | 7-sided cookie | Square | Arch |
| Icon style | App icons | App icons | Minimal | Minimal |
| Names | on | on | on | on |
| Type | Standard | Bookish | Narrow | Rounded |
| **Type until ANAL-491** | Standard | Standard | Standard | Standard |
| Pointer | black, white outline, 1× | pink, white outline, 1× | purple, white outline, 1× | blue, white outline, 1× |
| Sound | OpenBook | OpenBook | OpenBook | OpenBook |

- **Folio is exactly today's OpenBook** (C: the default wallpaper, the platform's default Tonal spot from it, the circle mask and the Google Sans values of `AnyBookDesktopFrameworkOverlay`, the pointer's style 0 for fill and for outline, black and white (`PointerIcon.java:187`, `:209`), OpenBook's sounds). Applying Folio on a fresh install changes nothing, and a fresh install is Folio without Themes ever running.
- **Bloom** is the spark's warm light, so its colour is at full strength (Vibrant), its icons keep their own colours in a shape with petals, its headlines are a warm serif, and its pointer is the one pink.
- **Strata** is page edges, so it is the quiet one: Spritz is nearly neutral, Minimal icons on squares stack like sheets, and condensed headlines read like a ledger. With everything else grey, the pointer is the wallpaper's own violet and is never lost.
- **Tide** is teal light and a ribbon. Expressive keeps the teal and brings a second, warm colour for the ribbon; the arch stands on the taskbar like something on a waterline; rounded letters and the blue pointer follow the water.
- **Sound** is OpenBook's set in all four: the image has one set of our own. A second is new art and its own issue.

`?stage=2` draws the first build: no Type tab, no packs or per-app icons, no From a picture or Import, the day and night fallback, and the window header's icon in the app's own art.

## 11. Keyboard

Every control is reachable, and the focused one always has the same ring.

| Where | Order and keys |
|---|---|
| Gallery | From a picture, Import; then each card and its More button, in reading order; the bar's button; Close. The arrow keys move between cards by row and column. Enter opens a card. Shift+F10 or the menu key opens its menu; F2 renames and Del deletes one of the person's own |
| Start | the card that is on the desk; after an apply, a deletion or changes dropped by Esc or Cancel, the bar's button; back from the editor with nothing dropped, the theme's card |
| Menu | ↑ ↓ move and wrap, Enter activates, Esc closes and gives focus back to More |
| Editor | Back; the name (the person's own themes); Reset; Show the desk; the tabs; the panel's controls, left to right; Cancel, Save, Apply; Close |
| Groups | The tabs, a row of tiles, a segmented control and the swatches are each one stop: ← → move inside, and moving chooses, so the desk follows the focus. Sliders take ← →. Switches and play buttons take Space or Enter |
| Start | Apply; or the first tab when the theme is already on the desk; the name's text, selected, after Save as… |
| One app's icon | Back to Icons; the apps (arrow keys; typing finds one); its icons; Search, Choose a picture, Use the theme's |
| Esc | closes a menu, then leaves "One app's icon", then leaves the editor for the gallery, where the bar brings the changes back. It never applies and never deletes |
| From a picture | Choose a picture; then Choose another, and the three proposals (arrow keys, Enter opens) |
| Theme file | Cancel, Save to your themes, Apply. Apply has focus |

A sound stops when its button is pressed again, when another starts, on Esc, and when the part or the page changes.

## 12. Motion

On the launcher's tokens (`docs/launcher-design.md` §7); none is new. Geometry on springs, opacity and colour on durations, and Remove animations makes every one a cut.

| What | Token |
|---|---|
| State layers | `duration.hover` (in 100 ms, out 150 ms) |
| A card's desk lifting 4 dp on hover | `spring.settle` |
| Press on a button | scale 0.97 on `spring.tick` |
| Gallery ↔ editor, a part's sub-view | the page's scale 0.985 → 1 on `spring.panel`, opacity on `duration.fade`; leaving on `duration.exit` |
| A choice arriving on the desk | what changed crossfades over `duration.fade`. A shape is a cut: masks don't morph |
| Tabs, tiles, segments changing colour | `duration.fade` |
| A switch's thumb | `spring.settle` |
| The bar arriving | the All Apps open: scale 0.96 → 1, 16 dp rise, `spring.panel`; opacity on `duration.fade`. Leaving: `duration.exit` |
| The menu | the launcher's |
| The applying ring | follows the parts as they are confirmed. It never spins by itself |
| Loading | a desk's contents fade in over `duration.fade`. No loop |

Nothing loops, so nothing has to stop for economy. **The desktop's own change after Apply** (the wallpaper, the colours arriving in each window) is the platform's, not Themes's. The prototype crossfades the wallpaper in 200 ms only so the click-through reads; the build shows what the platform does, and nothing promises a crossfade until it is measured (ANAL-498).

## 13. What this changes for the build

For ANAL-488, beyond its description:
- **The desk is five layers** (§3), and the PR says which the launcher's surface drew. Drawing the taskbar needs the pinned apps: one read-only provider path in OpenBook Launcher.
- **The pointer** in a theme is one of six fills with a white or a black outline, never the fill's own tone: no outline and black on black are not offered, and a look saved with either takes the white outline (§5.5).
- **Every edit keeps its starting point,** for new themes and proposals too, so the bar can bring a dropped draft back (§5.7).
- **Light, Dark or Automatic** is part of a theme, and the built-in ones are Automatic.
- **The bar** lives in Themes's window, is not timed, and also takes back dropped changes and a deleted theme (§5.7). Themes has no confirmation dialogs.
- **New theme** starts from the desk as it is; the current look gets a banner with two actions (§4).
- **The recipes** of §10, with Standard type until ANAL-491.
- **The window** is §2's, with §9's fallback and §7.5's budget.
- **The contrast check** runs again on the device's own palettes for the four built-in themes.

For ANAL-489: the pack tile (four of the person's apps, coverage), the uncovered-apps choice, and "One app's icon" inside the panel (§5.3). For ANAL-491: the five pairings and their interface names (§5.4). For ANAL-492: the two pictures of a theme file and the parts list (§6). For ANAL-498: the two wells, the switch and the line (§5.2). For ANAL-499: the three recipes (§6).

## 14. Not in this design, and what play mode doesn't do

Glass tint and corner scale as parts of a theme (ANAL-493), boot animation colours (ANAL-494), Quire making themes (ANAL-495), a store or a gallery of other people's themes, per-desk themes, and lock screen styling.

**Play mode** works through everything in §4 to §6 and §11, with these exceptions. Each control below is drawn, and does what the table says:

| Control | In play mode |
|---|---|
| Export, in a card's menu | closes the menu |
| Choose a picture… (wallpaper, one app's icon), the Day and Night wells | nothing: there is no file chooser |
| The any-colour slider | doesn't move; the six presets work |
| Search your packs…, finding an app by typing | nothing |
| From a picture › Choose a picture | always reads the sample picture |
| Import | always opens the sample theme file |
| Save as… | names the theme itself ("My theme", or the theme's name and ", mine") and selects the name, so typing renames it |
| Opening Themes when the desk changed by hand | the HUD's "Change the wallpaper by hand" stands in for it |
| A current look whose pointer was set in Accessibility settings (no outline, black on black) | not drawn; §5.5 says what Save does with it |

## Reproduce

```bash
scripts/ui/render-themes-design.sh fonts       # link the icon font, then open docs/themes-design/index.html?play=1
scripts/ui/render-themes-design.sh             # every render, into the design store
scripts/ui/render-themes-design.sh palettes    # rewrite palettes.js (the brand venv)
scripts/ui/render-themes-design.sh check       # palettes.js is current, and every contrast pair passes
python3 scripts/ui/themes-contrast.py --md     # the full table
```
