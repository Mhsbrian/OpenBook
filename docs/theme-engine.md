# The theme engine (ANAL-486)

As of 2026-11-29, with what the build measured on 2026-12-01 in §13 and on 2026-12-02 in §6.3. This is the design the theme engine epic (ANAL-485) is built to: what a theme is, how OpenBook Themes applies one, and where each choice comes from. Where an issue's description and this document differ, this document wins.

Labels: **C** = confirmed, measured in a VM or read in the pinned source (the row says which). **H** = a design assumption the named issue has to confirm.

**Where the measurements were made.** A private Cuttlefish copy of `anybook_cf_x86_64_pc` built from `main` at `3e91480` (`userdebug`, test keys, SELinux enforcing, 4 vCPUs, 8 GiB), on 2026-11-29. Logs, screenshots and the spike sources are on ANAL-486. No G14 run: a VM pass is not a hardware pass, and the G14 sees this in a numbered release.

## Summary

- **One owner.** OpenBook Themes (`dev.openbook.themes`), a privileged app in `/system_ext`, holds the themes and is the only thing that applies one. It runs in the `priv_app` domain and is not platform-signed (C, §3.6). The design gives it five allow-listed permissions, fewer than the tested stand-in had (H: ANAL-488, §8).
- **The platform does the work.** Colour goes through the setting Wallpaper & style writes. Shape and fonts are one runtime overlay per user on five framework values. The launcher's choices go through its own provider. Pointer and sound are settings. Themes forks none of it.
- **Icons outside the launcher use a hook, not overlays** (C, §6). An overlay on an app's icon also changes the icon on the package installer's and the device-admin screens, cannot reach an app that declares `<overlayable>`, and cannot carry an image from anywhere but an APK.
- **Font pairings change four framework values** (C, §5). Text that asks for Material's `variable-*` families stays in Google Sans Flex: remapping those at runtime needs signed font files, is device-wide and reaches only restarted processes.
- **Applying is a journalled sequence, not a transaction.** Each part is read back from the platform. A failed part rolls the earlier ones back. The parts land one after another: a timed subset (wallpaper, colour, the overlay, the launcher's shape) took about 0.2 to 0.5 s (C, §4.4), and the full apply is ANAL-488's to time. Nothing promises the parts change on screen at the same instant.
- **Undo belongs to one apply** and ends the moment anything differs from what that apply wrote (§4.6).
- **The gallery shows saved cards; only the editor is live.** One window can hold one live launcher preview, and it draws only the desktop's own items and the pinned row, at the launcher's scale (C, §3.7). Themes draws the other layers of a desk.
- **Day and night are one theme.** The launcher, which is always running, tells Themes when light and dark switch (H, §4.7).
- **A fresh install looks exactly as it does today.** Themes writes nothing until the person applies a theme.

## 1. What a theme is

One named bundle of the choices below, applied in one step and editable part by part.

| Part | What the person chooses | Applied through | Read back from |
|---|---|---|---|
| Colour | from the wallpaper or a seed colour; a style (Tonal spot, Vibrant, Expressive, Spritz, Rainbow, Fruit salad, Monochrome); light, dark or automatic; contrast | `Settings.Secure` `theme_customization_overlay_packages`; `UiModeManager`; `Settings.Secure` `contrast_level` | the framework's `system_accent*` and `system_neutral*` colours, resolved in Themes's own context, against the palette computed for the seed, style and contrast |
| Wallpaper | one of OpenBook's eight, or an image; optionally one for light and one for dark (§4.7) | `WallpaperManager` | `WallpaperManager.getWallpaperId` |
| Icons: shape | Circle, Square, 4-sided cookie, 7-sided cookie, Arch | the launcher's `/shape`, and `config_icon_mask` in Themes's overlay (the path the launcher lists for that shape) | the launcher's `/shape_options`; the resolved string |
| Icons: style | the app's own, Minimal, or an installed icon pack; one app's icon; names on or off | the launcher's provider (§6.1) | the same provider |
| Type | a pairing: headline and body font | the four `config_*FontFamily` values in Themes's overlay | the resolved strings |
| Pointer | one of AOSP's six fills; a white or a black outline, never the fill's own tone; size 1× to 2.5×. "No outline" is not offered (`docs/themes-design.md` §5.5) | `Settings.System` `pointer_fill_style`, `pointer_stroke_style`, `pointer_scale` | the same settings |
| Sound | the sound set | the default ringtone, notification and alarm (`RingtoneManager`) and the interface sounds (`Settings.Global`) (H: ANAL-488) | the same settings |
| Surfaces (later) | glass tint and blur, corner scale, boot animation colours | ANAL-493, ANAL-494 | n/a |

A theme stores choices, never platform state: a shape key and not a path, a pairing's name and not font family strings, a pack's package name and not its art.

**Automatic** light and dark writes nothing: the person's own mode and schedule stay. The built-in themes are Automatic, so applying one never flips dark theme (`docs/themes-design.md` §10).

## 2. Where it stands today (C)

| Fact | Source |
|---|---|
| SystemUI's `ThemeOverlayController` is the colour engine. Google's `ThemeManagerService` is not running: the service list has no theme service, and `android.server.enable_theme_service` is absent from the flag storage of both products, which stores enabled flags only (2,276 flags, all enabled) | VM: `dumpsys -l`; `scripts/aconfig-storage-dump.py` on both product outputs |
| With no theme applied the theme setting is `null`, and SystemUI's three fabricated overlays (`accent`, `neutral`, `dynamic`) carry the wallpaper's colours | VM |
| Our static framework overlay sets the circle mask and Google Sans. A runtime overlay on the same values wins over it | VM, §3.2 |
| The launcher's provider offers shape, the Minimal switch and label hiding to a caller that holds `BIND_WALLPAPER` or the launcher's `GRID_CONTROL` | `LauncherCustomizationProvider.kt:38-56`; VM |
| Nothing substitutes an app's icon outside the launcher | research record on ANAL-485, §5 |

## 3. What the measurements showed

### 3.1 Colour (S3)

- **Writing the setting is enough.** Each of the seven styles, written as Wallpaper & style writes it, changed the resolved palette 60 to 260 ms after the write returned (10 ms timer, about 100 ms polling). Under a build that had the host swapping, the same took up to 1.8 s (C).
- **An unknown style falls back to Tonal spot,** as does `CONTENT` (C). Text that is not JSON resets the colours to the wallpaper's (C).
- **Deleting the setting does not reset the style.** The colours stayed for 6 s and SystemUI kept the last style. To go back to the default, write an explicit value (C).
- **A wallpaper set by an app that is not in the foreground does not recolour the system** until the screen next turns off: SystemUI logs "processing deferred until screen off" (C; `ThemeOverlayController.java:218-240`, `:424-432`).
- **Writing the wallpaper's seed explicitly recolours at once,** even then: `color_source` `home_wallpaper` with `system_palette` set to the seed. A later wallpaper change by a foreground app drops that seed and follows the new wallpaper (C).
- **SystemUI rewrites the setting itself** after a wallpaper change when the source is the wallpaper: it sets `color_both` and adds `_applied_timestamp` (C). Reconciliation ignores those two keys.

### 3.2 Shape and fonts by runtime overlay (S1)

One fabricated overlay on `android` carried a square `config_icon_mask` and AOSP's own serif pairing for the four font values. With nothing restarted (same process ids):

| Surface | Shape | Fonts |
|---|---|---|
| Resolved framework values | changed within 60 ms | changed within 220 ms |
| Settings, already open on its app list | icons redrawn square | headings and text that use the device theme changed; titles styled with `variable-*` stayed in Google Sans Flex |
| Window headers | follow the mask for new windows | the app name changed |
| Taskbar, no shape picked in the launcher | redrawn square | no text |
| All Apps panel | **kept circles until the launcher restarted** | labels unchanged |
| Notification rows posted after the change | square | unchanged, also after SystemUI restarted |
| Launcher with a shape picked | the pick wins on the taskbar whatever the system mask is; clearing the pick follows the mask again | n/a |

- Switching the overlay off brought the circle and Google Sans back, live. The crash buffer stayed empty (C).
- **Overlay changes that follow each other within a fraction of a second did crash the launcher and SystemUI,** as
  every apply makes them, until ANAL-534's framework patch (§13). One change at a time, as measured here, did not.
- **The static overlay does not have to change** (C). It stays the default.
- **Killing SystemUI closes every open window:** all freeform tasks were removed when it died (C). Nothing in the theme engine restarts SystemUI or the launcher.
- **Rows already in the shade** when the mask changes were not observed.
- The All Apps panel is the launcher's own gap, traced and fixed in ANAL-487. Until that lands, a shape change reaches All Apps at the launcher's next start.

### 3.3 Icons by overlay (S2a)

A fabricated overlay replaced the icon resource of an adaptive-icon app and of a legacy-icon app with a PNG.

- **It resolves.** A value with no configuration wins over both `mipmap-anydpi-v26/ic_launcher.xml` and the density PNGs; the `anydpi-v26` configuration is not needed (C).
- **Fresh loads show the replacement:** window header, splash screen, Settings' app info, the share sheet, All Apps and the taskbar. Cached ones keep the old icon: an open window's header, and one of the two notification rows (C).
- **The security screens show it too.** The package installer's "Uninstall this app?" and Settings' "Activate device admin app?" both drew the replacement (C). The permission dialog draws no app icon (C). The biometric prompt could not be captured (a secure window); it loads the icon through `PackageManager`, which applies overlays (read).
- **An app that declares `<overlayable>` is out of reach.** With its icon not listed there, idmap refuses: "target resource has no overlayable declaration", for an overlay owned by a platform-signed system package (C).
- **The image has to be inside an APK.** `idmap` may read `apk_data_file` and system files only (`system/sepolicy/private/idmap.te`). A PNG in `/data/local/tmp` and one in the privileged app's own data directory were both refused with an `avc: denied { read }` for `idmap` (C). An image the person picked could only ride an overlay with a new SELinux rule.
- The replacement is a bitmap, so the app loses its adaptive shape and is drawn on a plate (C).

The 150-overlay run was not made: the security screens and the `<overlayable>` policy had already ruled overlays out.

### 3.4 Icons by a hook (S2b)

A local patch made iconloaderlib's `IconProvider.getIcon` return a test drawable; SystemUI and the launcher were rebuilt with it and pushed.

| Surface | With the hook on | Loads through |
|---|---|---|
| Taskbar, All Apps, Overview's chips, Alt-Tab | test icon | the launcher's `IconProvider` |
| Window header, handle menu, splash screen | test icon | WM Shell's `IconProvider` instances |
| Split and drag veils, picture-in-picture | not exercised; the same class (read) | WM Shell |
| Notification rows | the app's own icon | `AppIconHelper.kt:42-47` |
| Settings' app list and app info | the app's own icon | SettingsLib `Utils.java:765-769` |
| Share sheet | the app's own icon | IntentResolver `TargetPresentationGetter.java:98-123` |
| Package installer, device-admin screen | the app's own icon | `PackageManager` |
| Permission dialog | draws no app icon | n/a |
| Biometric prompt | no call to the hook logged while it was up | `PackageManager`; `IconProvider` only for activities in `config_useActivityLogoForBiometricPrompt`, which is empty in our build (`BiometricPromptLogoProvider.kt:86`) |

All rows C except where marked read.

### 3.5 Font families (S4)

- **A named family can only be built from fonts installed through the updater.** Pointing `variable-title-large` at the image's own Noto Serif by PostScript name failed with `RESULT_ERROR_FONT_NOT_FOUND` (-9), from a root shell and from the privileged app (C; `UpdatableFontDir.java:862-880`).
- **Installing a font needs a signature the system trusts.** The updater enables fs-verity on the file and checks a PKCS#7 signature against `config_fontManagerServiceCerts`, which is empty in AOSP and in our build. With no certificate trusted, the image's own font, signed with a test key, was refused (-2). Once the test certificate was installed (as root, on a debuggable build) the same file was accepted, and the family update then succeeded (C).
- **Only new processes see it.** Settings, open at the time, kept Google Sans Flex until it was restarted. SystemUI kept it. The restarted launcher drew its labels in the new font (C).
- **It is device-wide:** one `/data/fonts/config/config.xml` for all users (C).
- **No overlay can remap those families either.** The framework, SystemUI, SettingsLib, Settings and Launcher3 name them in style items (125 references in their resource files, none in a string resource) and in Kotlin constants (read). A fabricated overlay carries values, not styles.

### 3.6 The production caller (S5)

A throwaway `dev.openbook.themes`, privileged, in `/system_ext/priv-app`, signed with the build's default key (not the platform key), with its allow-list in `/system_ext/etc/permissions`. SELinux enforcing, `ro.control_privapp_permissions=enforce`, a non-root shell that only started its activity. It ran as `u:r:priv_app:s0`. It held six privileged permissions, `UPDATE_FONTS` among them, and `QUERY_ALL_PACKAGES`: more than the design gives Themes (§8).

| Call, made by the app | Result |
|---|---|
| Register and enable a fabricated overlay on `android` (mask and four fonts) | done, 67 ms; resolved in the app's own context within 400 ms |
| Write the theme setting | done; the new palette readable in the app's context 50 to 210 ms later |
| Launcher provider: list shapes, set one, read it back, clear it, read the Minimal switch | done, 1 to 5 ms each once bound, 210 ms for the first call |
| `UiModeManager.setNightModeActivated`; `contrast_level`; `pointer_fill_style` | done |
| Set a wallpaper | done, 108 to 138 ms for a 1920×1080 bitmap |
| Fabricated overlay on another app's icon, image from the app's own APK | done |
| The same, image from the app's own data directory | refused: SELinux, `idmap` |
| `FontManager.updateFontFamily` | -9, as from root |

- **The overlay, the setting and the palette survived a reboot** (C).
- **SELinux:** four denials in the kernel log for that boot. Three are the base image's (`bootanim`, Cuttlefish's `gceservice`, `init` on tracefs); the fourth is the refused image above. None for `priv_app` (C).
- **The target is not debuggable** (`android` has no `DEBUGGABLE` flag), so the enable went through the `CHANGE_OVERLAY_PACKAGES` check and not through the debuggable-target shortcut in `OverlayActorEnforcer.java:107-151` (C).
- **`Resources.getSystem()` in the app's process never showed the new values;** the app context's resources did (C). Readback uses the app context.

### 3.7 The launcher's preview surface (S5)

The stand-in asked the launcher's `get_preview` for differently themed cards, as Wallpaper & style asks for its one preview (`GridCustomizationsProxy.java:377-417`; the earlier preview is destroyed at `:387`).

| Question | Result |
|---|---|
| Two cards at once in one window | **only the last one draws.** Every `SurfaceView` in a window has the same host token, and the launcher destroys an earlier preview with the same host token and display. With six cards, the sixth drew (C) |
| What a preview draws | the desktop's own items (none on this VM's clean desktop) and the pinned apps as the launcher's bottom row, at the launcher's own scale, on a transparent surface. No wallpaper, no glass bar, no window header, no pointer (C). A request with `hide_bottom_row` leaves the row out (read: `LauncherPreviewRenderer.java:316-326`) |
| Editing a card: shape to Square, then Minimal | the card's icons changed. The real desktop still read `circle` and Minimal off, and its taskbar was unchanged: a preview has its own preferences (C) |
| Cancelling | an unknown message destroys that preview; so does a new request on the same host token; closing the window released everything (preview layers 14 → 1) (C) |
| Cost | a request returned in 26 to 59 ms. The launcher's PSS rose from 44 MB to 58–61 MB while a preview was up, and fell to 48–55 MB after release (C) |
| A saved picture of a card | the launcher's one-shot `get_preview_bitmap` returned a 655×665 bitmap in 153 to 165 ms and left a live preview in the same window alive (C). Its request has keys for colours, not for a shape or an icon style. On success it returns before it releases its renderer (`GridCustomizationsProxy.java:369`, cleanup at `:373`), so each card would keep one until that is fixed (read). Two captures show it renders; repeated cards were not measured |
| Copying a live preview's pixels | not possible from the app: `PixelCopy` of the `SurfaceView` returned no data, and of the window returned only the app's own drawing (C) |

## 4. Applying a theme

### 4.1 Order

Nothing is written before every input is valid: the theme parsed, the wallpaper decoded, the pack installed, the pairing known.

1. **Journal.** Write the look as it is now (every row of §1, read from the platform, plus a copy of the current wallpaper image) and the theme about to be applied; sync it to disk. Enable the recovery receiver (§4.3).
2. **Wallpaper.** It is the slowest part, and SystemUI derives colour from it.
3. **Light or dark, and contrast.** Before the colour write, so there is one final palette to read back. A theme set to Automatic writes no mode.
4. **Colour.** One setting write, always with the seed explicit: a preset seed with `color_source` `preset`, or the wallpaper's seed (computed by Themes with the platform's own `WallpaperColors` and `ColorScheme`) with `color_source` `home_wallpaper`. That recolours at once whether or not Themes is in the foreground, and still lets a later wallpaper change take over (§3.1).
5. **Shape and type.** One fabricated overlay for this user, `dev.openbook.themes:theme_u<userId>`, registered and enabled in one transaction (§4.9).
6. **The launcher:** shape, style or pack, per-app icons, names.
7. **Pointer and sound.**
8. **Close the journal** and disable the recovery receiver.

Apply runs from Themes's own screen.

### 4.2 Readback, and what a failure does

- **Each part is confirmed from the platform, not from the call returning** (§1, last column). For colour that is the resolved palette, which only changes once SystemUI has applied its overlays; the setting write returning proves nothing (§3.1).
- **A part has 5 s to read back.** After that it has failed.
- **Colour is written again when SystemUI's handling of the wallpaper change overtakes it** (ANAL-533, §13): at once when
  SystemUI's rewrite replaced Themes's value, or when the value is in place and the palette is still another one a second
  after the last write; at most twice. The 5 s don't change.
- **The launcher part fails when the launcher's process dies during it** (ANAL-534, §13). The provider call then
  changes no row (`shape refused`, `style refused`), or the launcher takes the choice and dies before it has saved it,
  and it never reads back.
- **A failed part rolls back** the parts already applied, in reverse order, from the journal's snapshot, each read back the same way. The journal closes when the look is the snapshot again.
- **If a rollback step fails too,** the journal stays open and Themes says which part could not be restored. It shows the look as it is, as an unsaved look, and does not retry on its own.
- **Themes never restarts SystemUI or the launcher** (§3.2).

### 4.3 A crash in the middle

An open journal at Themes's next start, or at `BOOT_COMPLETED`, means an apply was interrupted. Recovery **undoes** it. For each part it compares the platform's current value with the journal:

| Current value is | Recovery |
|---|---|
| the theme's value | puts the snapshot's value back |
| the snapshot's value | nothing |
| neither | leaves it: someone changed it since |

The person ends with the whole previous look, plus anything they changed themselves. Themes then offers to apply the theme again. The recovery receiver is enabled only while a journal is open, so a normal boot never starts Themes.

### 4.4 Not at the same instant

Timed inside the stand-in app (C, S5). This is a **subset** of an apply: wallpaper, colour, the overlay and the launcher's shape, with no journal, no mode or contrast step, no pointer or sound, and colour read back as a changed accent, not against the full expected palette. The full coordinator and its readback are ANAL-488's to time (H).

| Apply | Total | Parts, ms after the first call |
|---|---|---|
| Wallpaper, wallpaper colour, mask and fonts, launcher shape (first run) | 530 ms | wallpaper 124, colour 175, overlay 319, launcher 530 |
| Wallpaper, preset colour, mask and fonts, launcher shape | 309 ms | 125, 227, 286, 309 |
| The same with another wallpaper | 371 ms | 138, 238, 359, 371 |
| Preset colour, mask and fonts, launcher shape (three runs) | 176, 197, 227 ms | colour 101 to 152, overlay 159 to 223 |

The parts reach the screen one after another, each process redrawing when its own change arrives. Nothing here measured frames, so this document makes no promise about what a person sees in between. ANAL-488 records the screen during an apply and says what it shows.

**No part needs a restart** (§3.2), so Apply never asks for one. One gap remains until ANAL-487's fix lands: the All Apps panel takes a new shape at the launcher's next start.

### 4.5 Changes made elsewhere

- **A change in Wallpaper & style or Settings becomes the current look.** When Themes opens, it reads every row of §1 from the platform and compares it with the last theme it applied. Any difference shows as an unsaved look, which can be saved as a theme.
- **Themes never writes on its own,** and recovery leaves a part alone when its value is neither the theme's nor the snapshot's (§4.3).
- **Ignored when comparing colour:** `_applied_timestamp` and `color_both`, and SystemUI dropping the seed after a wallpaper change (§3.1).
- **Shape has two homes.** The launcher's pick is the truth. The system mask in Themes's overlay is derived from it. If the person picks another shape in Wallpaper & style, Settings and notifications keep the old one until a theme is applied again; Themes shows that as part of the unsaved look.

### 4.6 Undo

Undo is a separate thing from the journal. The journal exists only while an apply is running and serves recovery (§4.3). When an apply completes, its snapshot becomes that apply's **Undo record**: every part's previous value, the copy of the previous wallpaper, and every value the apply wrote (the new wallpaper's id included).

- **Undo is valid only while the platform still reads exactly what that apply wrote,** for every part. Themes checks when it shows the offer and again when Undo is pressed.
- **It ends, and its kept wallpaper is deleted, when:**

  | Event | Why |
  |---|---|
  | another apply completes | that apply has its own Undo |
  | the wallpaper or any setting of §1 is changed by hand (Wallpaper & style, Settings, the launcher) | a value differs from what the apply wrote; restoring would overwrite a later choice |
  | light and dark switch | by hand, the mode differs from what the apply wrote. With a day/night theme, Themes has set the other wallpaper, so the wallpaper differs. A scheduled switch of a theme with one wallpaper changes nothing the apply wrote, and its Undo stays |
  | Undo is used | it is used up; there is no undo of an Undo |

- **Never partial.** A record that no longer matches is gone as a whole; Themes does not restore "the parts that still match".
- **Undo is an apply:** the same coordinator, journal, readback and rollback, with the snapshot as its theme. It leaves no Undo record of its own.
- It has no time limit and survives a restart of Themes and a reboot, as long as it is still valid.

All of §4.6 is design (H: ANAL-488 builds and tests it).

### 4.7 Day and night

A theme may name a light and a dark wallpaper. One wallpaper for both stays valid.

- **What the platform gives** (C): a switch by hand changes `Settings.Secure` `ui_night_mode`; a switch on a schedule changes no setting at all, and `UiModeManagerService` sends no broadcast for either (VM, `s5/night-mode-settings.txt`; source). So nothing the platform stores or sends can start Themes at a scheduled switch.
- **Who tells Themes** (H: ANAL-498 builds and measures it): OpenBook Launcher. It is always running and receives the configuration change. On a light/dark change, and once at its own start, it sends one explicit broadcast to a receiver in Themes. The launcher shares its identity with the broadcast and Themes accepts it from the launcher only. A forged one could do no more than make Themes check the wallpaper against the current mode.
- **What keeps Themes able to hear it:** that receiver is a manifest component, enabled only while the applied theme has a pair. Themes does not stay running, and nothing polls. With no pair applied, the broadcast reaches nothing.
- **One coordinator.** The receiver runs an ordinary apply of one part, the matching wallpaper (and its seed, when colour comes from the wallpaper): journalled, read back, rolled back like any other.
- **What the person set by hand wins.** Before writing, the coordinator checks that the wallpaper's id is still the one Themes last wrote. If it is not, the person has chosen another wallpaper since: nothing is written, and the receiver is disabled until the next apply. The colour is rewritten only if the setting is still what Themes wrote (§4.5).
- **Colour follows at once,** although the switch runs in the background, because the seed is written explicitly (C, §3.1).
- **Undo ends at a switch** of a day/night theme (§4.6).
- **Not promised:** that the wallpaper changes in the same frame as the colours. Themes has to start first. ANAL-498 measures the gap on screen before any wording describes it.
- **Not chosen: a live wallpaper that draws both images.** It would need no messenger, but the platform would no longer hold an image: Overview's desk tiles read the wallpaper image, and Wallpaper & style's tools expect one.

### 4.8 Before Apply: live desks, saved cards and proposals

**How the gallery and the editor are hosted** (decided from §3.7):
- **The gallery shows saved cards.** A card is a picture, made once and kept until the theme, the pinned apps or the icon version changes. A gallery of live previews is not possible: one window holds one.
- **The editor has the one live preview.** It is requested when the editor opens, edited through its message channel, and destroyed when the editor closes (the window going away releases it; Themes also sends the release itself). Nothing the editor does reaches the real desktop before Apply (C, §3.7).
- **Who draws each layer of a desk** (the five layers of `docs/themes-design.md` §3, OpenBook PR #23):

  | Layer | Drawn by | Basis |
  |---|---|---|
  | 1. The wallpaper | Themes | C |
  | 2. The desktop's own items | the launcher: the live preview in the editor, `get_preview_bitmap` for a card, both with `hide_bottom_row` | both paths C (§3.7); hiding the row read |
  | 3. A window, its header in the theme's type | Themes | the real header's title follows a pairing live (C, §3.2) |
  | 4. The glass taskbar with the pinned apps in the theme's shape and icon style | Themes. The list comes from the launcher's `/pinned_apps`, each icon from its `/icon` drawn in the candidate shape and style (§6.1) | H: ANAL-488, ANAL-489. The preview's own row is at the launcher's scale, which a card's larger-than-life taskbar doesn't match |
  | 5. The pointer | Themes, from OpenBook's pointer vectors | C |

  Colours for every layer come from the platform's palette code, below.

- **One small launcher change is needed for layer 2:** a preview request has to carry the shape and the icon style. Today the bitmap request has keys for colours only (read), and the live path takes shape and style as messages after it is created (C). Until that lands, a card's desktop items are in the current shape and style, and the editor's live preview is exact.
- **Fallback, always available:** Themes draws every layer but the second, with the apps' own icons under the theme's mask (`docs/themes-design.md` §9, fallback 1).

**What the measurements settle in `docs/themes-design.md` §9:**

| # | Hypothesis | Result |
|---|---|---|
| 1 | The live desk, several at once, never touching the real desktop | partly: one live preview per window, and an edit never reaches the desktop (C). The gallery uses saved cards |
| 3 | Fonts reach the `variable-*` families | no (C, §3.5): the fallback line stands |
| 5 | Shape and fonts reach window headers without a restart | yes for the title's font (C); the icon's shape for new windows (C); open windows not observed |
| 2, 4, 6 | The wallpaper follows dark theme; Themes's own header and glass; the pinned apps | open: ANAL-498 (§4.7), ANAL-488, ANAL-488 (`/pinned_apps`) |

**Colours shown before an apply come from the platform's own palette code,** for the pinned release: `WallpaperColors.fromBitmap`, `ColorScheme.getSeedColors` and `ColorScheme` from the `monet` and `libmonet` libraries in the same tree, which is what SystemUI runs (`ThemeOverlayController.java:306`) and what Wallpaper & style links. The inputs are the same four: seed, style, light or dark, contrast. So a preview, a proposal and the readback after an apply (§1) are all computed by one piece of code. `scripts/brand/monet.py` is not that: it follows the 2025 colour specification where the platform asks for 2026 (its own header says so), and stays a prediction for design renders.

**A theme from a picture** (ANAL-499) is three themes made by Themes from one image: the picture as wallpaper, its first seed, and the styles Tonal spot (calm), Vibrant (vivid) and Monochrome (mono). The rest of each recipe is `docs/themes-design.md`'s. A proposal is an ordinary unsaved theme: shown as a card, applied and undone like any other. The picture passes the wallpaper limits of §7 first.

### 4.9 One overlay per user

The platform registers a fabricated overlay's contents **for every user** and unregisters them for every user; only enabling is per user (`OverlayManagerServiceImpl.java:608-650`, `:671-688`, read). One shared name would let user B's apply replace or remove user A's mask and fonts.

- **Each user has its own name:** `theme_u<userId>`, owned by `dev.openbook.themes`. It is registered for every user, as the platform does, and enabled only for its own.
- **Themes touches only its own user's name.** Apply, rollback, recovery and Undo each register, enable, replace or unregister `theme_u<own userId>` and nothing else. Registering it updates a disabled entry in every other user, which draws nothing there.
- **A user who is removed leaves an orphan.** Themes running as the system user unregisters a `theme_u<N>` whose user no longer exists at its next start. The platform allows it: every user's Themes has the same package.
- **Readback** is the user's own: the resolved strings in Themes's own context.
- **Isolation at runtime is H** until ANAL-488's two-user check passes: two users with different masks and pairings, and B's apply, Undo and recovery leaving A unchanged.

## 5. Type

- **A pairing is four framework values:** `config_headlineFontFamily`, `config_headlineFontFamilyMedium`, `config_bodyFontFamily`, `config_bodyFontFamilyMedium`. It applies and reverts live (C, §3.2). It rides the user's own overlay, so it is per user by design; that one user's pairing leaves another's alone is H until ANAL-488's two-user check (§4.9).
- **Pairings are a fixed list compiled into Themes,** each naming four families in `/product/etc/fonts_customization.xml`. A pairing that needs a family the config lacks (a medium weight, a rounded cut) adds it there from a file already in the image, never a new file (ANAL-491; `docs/themes-design.md` §5.4 names five). A theme file names a pairing; an unknown name is skipped with a note.
- **What stays in Google Sans Flex:** every text that asks for a `variable-*` family. That is Settings' expressive titles, the notification shade and Quick Settings, and the launcher's labels (C, §3.2, §3.5).
- **Not used: `FontManager.updateFontFamily`.** It would need a font-signing certificate in the framework overlay and a signed copy of every font, it is device-wide where a theme is per user, and SystemUI would only show it after a restart that closes every window (C, §3.5).
- Making the `variable-*` families follow a pairing needs a platform patch. It is not in this epic.

## 6. Icons

### 6.1 In the launcher (ANAL-489)

- **A pack is one more icon theme.** Launcher3 keeps a keyed set of icon-theme factories and stores the one in use as `factoryId:themeId`; a pack is a second factory beside the monochrome one. Pack icons are bitmaps, so they come in through the launcher's icon provider (`LauncherIconProviderImpl.loadPackageIcon`).
- **The launcher holds the icon choices:** the pack, the per-app icons (with any image the person supplied, in its own storage) and the names switch. It is always running, it has the parser and the cache, and Wallpaper & style already talks to it.
- **Drawing.** A pack icon is drawn as the pack made it: no mask and no plate. The chosen shape applies to the apps a pack does not cover, unless the person chose the pack's backdrop for them.
- **Cache.** The launcher adds an icon version to the state its icon cache is keyed on (`IconProvider.getApplicationInfoHash`, `updateSystemState`). Every change to a choice, a pack update and a pack removal bumps it, so no stale icon survives and All Apps redraws.

**The provider contract,** under the launcher's existing authority (`com.android.launcher3.grid_control`). The first three paths exist today.

| Path | Read | Write |
|---|---|---|
| `/shape_options`, `/shape` | the shapes with their paths; the one picked | pick, or clear with an empty key |
| `/icon_themed` | the Minimal switch | on or off; a pack and Minimal exclude each other |
| `/workspace_items_label_hidden` | names hidden | on or off |
| `/icon_packs` | installed packs: package, name, apps covered, apps in total | n/a |
| `/icon_theme` | `default`, `minimal` or `pack:<package>`, and how uncovered apps are drawn (`backdrop` or `own`) | the same |
| `/app_icons` | per-app choices: component, and `pack:<package>/<drawable>` or `image:<sha256>` | set or clear one; an image arrives as a file descriptor |
| `/pinned_apps` | the taskbar's pinned components, in order | n/a |
| `/icon?component=…&size=…[&shape=…&style=…]` | the chosen icon as a PNG, or not found when the app has none. With `shape` and `style`, the icon as that candidate would draw it, so a desk shows the launcher's own rendering | n/a |
| `/icons_version` | the icon version; observers are notified when it changes | n/a |

Writes, and reading `/pinned_apps`, need what the provider asks today (`BIND_WALLPAPER` or `GRID_CONTROL`). `/icon` and `/icons_version` are open to system apps: an app's chosen icon is not a secret.

**As built (ANAL-489, 2026-12-01).** OpenBook Launcher's `OpenBookIcons` and `IconPackPaths` implement the table above, with these additions and settled points:
- **Columns.** `/icon_packs`: `package`, `title`, `covered`, `total`, `has_backdrop`, `in_use`. `/icon_theme`: `value`, `uncovered`, and `pack_installed`, so Themes can show a pack in use that was uninstalled. `/app_icons`: `user`, `component`, `icon`; a write takes `component`, an optional `user` and `icon`, and an empty `icon` clears.
- **`own` for one app** is a third value beside `pack:` and `image:`: the app's own icon even while a pack is in use.
- **A picture** is written by opening `/app_icons?component=…` for writing; the launcher reads it when the caller closes the file, refuses it over 8 MB or 8,192 px, and keeps only a 256 px PNG named by its SHA-256.
- **A pack is found** by the actions packs declare (`org.adw.launcher.THEMES`, `org.adw.launcher.icons.ACTION_PICK_ICON`, `com.gau.go.launcherex.theme`, `com.novalauncher.THEME`, `com.teslacoilsw.launcher.THEME`, `com.anddoes.launcher.THEME`) and must have an `appfilter.xml`. Its index is parsed once per installed version and kept in the launcher's cache.
- **Matching:** an app's exact activity, or its package when the app has one launcher activity and the pack names one drawable for it. A calendar's day icon is the prefix and the day of the month.
- **Minimal and one app's icon:** Minimal draws every icon in the theme's colours, a chosen one included. Minimal and a pack exclude each other.
- **A pack in use that is uninstalled** keeps its place: its apps draw their own icons until it is back.
- **Wallpaper & style's Style row** shows a third option, "Icon pack", while a pack is in use (OpenBook's ThemePicker patch). Default and Minimal replace the pack. With `icon_themed` the picker sends `openbook_icon_style` (`default`, `minimal`, `pack`), which the launcher's preview takes too.

### 6.2 Outside the launcher: the decision (ANAL-490)

**A hook in the shared icon library. No overlays.** What was built from it, and where it differs, is §6.3.

| | Overlay on each app's icon | Hook in `IconProvider`, plus three small ones |
|---|---|---|
| Package installer and device-admin screens keep the app's real icon | **no**: both drew the replacement, and an overlay cannot exempt a surface (C) | yes: they load through `PackageManager`, which the hook does not touch (C) |
| Apps that declare `<overlayable>` | cannot be covered (C) | covered |
| An image the person picked | refused by SELinux unless it is inside an APK (C) | served by the launcher |
| Open windows and posted notifications | keep the old icon (C) | redraw when the icon version changes |
| Platform patches | none | four small ones |

How the hook works:
- **One helper beside AOSP's class** in iconloaderlib, with one-line calls into it. It asks the launcher's `/icon` for the component and falls through to the app's own icon when there is none.
- **With no pack and no per-app icon chosen it does nothing:** the icon version is 0, the helper returns before any call, and every surface draws what it draws today.
- **Per process** it keeps a small cache keyed by component, size and icon version, and observes `/icons_version`.
- **It never waits on the launcher for long.** Past the budget (§10) the surface draws the app's own icon.
- **The three other call sites** get the same one-line call: `AppIconHelper.kt` (notification rows), SettingsLib `Utils.java` (Settings' app list and app info), IntentResolver `TargetPresentationGetter.java` (share sheet).

What keeps the real icon, with a test for each in ANAL-490:
- **Package installer, permission dialogs, device-admin screens:** they do not go through any hooked call (C, §3.4). The SettingsLib hook must not reach `DeviceAdminAdd`.
- **Biometric prompt:** its one `IconProvider` call (`BiometricPromptLogoProvider.kt:86`) is changed to the helper's original-icon path, so an activity later added to `config_useActivityLogoForBiometricPrompt` cannot show a chosen icon.
- **An icon pack never changes an app's name.** The hook returns drawables only.

### 6.3 Outside the launcher, as built (ANAL-490)

`ChosenIcons` in iconloaderlib (`aosp/patches/frameworks/libs/systemui/`), four patches on `frameworks/base`, one on IntentResolver, and OpenBook Launcher's `/icon`. Measured on 2026-12-02 in a private Cuttlefish copy of `anybook_cf_x86_64_pc` (`userdebug`, 1920×1200 at 240 dpi, 4 vCPUs, 8 GiB) with `scripts/ui/icons-outside-check.py` and the test app in `device/anybook/common/icons/`; the screenshots and logs are on ANAL-490. A VM pass is not a hardware pass.

**Where each surface gets the icon.** §3.4 and §6.2 named three of the call sites from reading. Running them showed two were one layer off.

| Surface | Hooked at | When a choice changes |
|---|---|---|
| Window header, handle menu, resize veil | `IconProvider.getIcon` in iconloaderlib, one line | the open header loads its icon again |
| Splash screen, split veil, picture-in-picture's enter animation | the same line | drawn when it next appears |
| Notification row | `AppIconProviderImpl`, above `AppIconHelper`: the helper also feeds AOD's icons, whose cache isn't kept per user, so those keep the app's own | posted notifications are inflated again |
| Settings' app list, App info and the per-app access pages | SpaPrivileged's `AppRepository`: these pages are SPA and load through `IconDrawableFactory`, not SettingsLib's `Utils`. `Utils.getBadgedIcon(Context, ApplicationInfo)` is hooked too, for the pages that aren't SPA and call it (Open by default, an app's battery use) | an open SPA page loads its icons again; the others when reopened (read) |
| Share sheet | `TargetPresentationGetter.getIconBitmap` in IntentResolver, after an app's own substitute icon | the next time the sheet opens |

All C except where marked read. Four packages carry the class: SystemUI, Settings, IntentResolver and OpenBook Launcher, where it is off (C: the image's 164 packages searched). PermissionController and the package installer don't.

**What the launcher answers.** `/icon` and `/icons_version` (§6.1) grew what these surfaces need:
- **`package=`** in place of `component=`: the app as a whole. Notification rows, Settings and the share sheet know only a package.
- **`inherit=1`** with `component=`: the activity draws its app's icon.
- **`badge=0`:** no work badge, since every surface adds its own.
- **`chosen`** beside `version`: 1 while a pack in use is installed, or any app has an icon other than `own`. The version only grows, so after the first choice it can't say that nothing is chosen.
- **A caller from another user** is answered without looking its packages up: only a holder of `INTERACT_ACROSS_USERS` reaches another user's provider, and the launcher may not look packages up across users.

**Which icon an activity gets:**
- **A launcher activity:** its own choice. `own` for it ends the search, so another activity's choice never replaces it.
- **Another activity that draws its app's icon** (`icon == 0`: a deep link, a share target): the app's, which is the choice of the launcher activity that stands for the app. That is one that draws the app's own icon before one with an icon of its own, then the first by component name.
- **An activity with an icon of its own** keeps it: it is that activity's, not the app's.
- **An app with no launcher activity** (a keyboard, an overlay) keeps its icon everywhere, a pack's backdrop included. It isn't in the launcher.

**Users.** A surface asks the launcher that holds the app's icons: the profile parent's for a work app, with `user=<profile>`, and the second user's own for a second user's app, although SystemUI runs as the system user (§9, §13). When that launcher can't be asked, the app's own icon is drawn, never another user's choice. `UserManager.getProfileParent` is a system API that iconloaderlib, built against the public SDK, calls by reflection; SystemUI, Settings and IntentResolver are platform-signed and hold `INTERACT_ACROSS_USERS`. Not run: a work profile of a second user.

**Waiting, and what became of §10's budget:**
- **A surface that draws at once** (a header, the splash screen, a notification row) waits 45 ms at most, which keeps the whole call inside 50 ms, then draws the app's own icon. The icon that arrives late is kept, and the surface draws again.
- **A surface that loads its icons off the main thread behind a placeholder and draws each once** (Settings' rows, the share sheet's targets) may wait 500 ms. With 50 ms, a row whose turn came late kept the app's own icon beside rows with the pack's: seen in Settings' list right after a pack was picked.
- **A launcher that is starting or hung costs each wait once per process,** not once per icon: after one caller has given up, the others don't wait until the worker finishes a lookup.
- **One worker thread per process** asks the launcher, and identical lookups share one. The launcher's answers and its version changes reach that thread in order, so an answer for an older choice is never drawn after a newer choice is known.

**Drawn as it is.** The launcher's finished drawing comes back as a drawable the icon factories neither put on a plate nor mask nor tint (`BitmapInfo.Extender`; `BaseIconFactory` makes no themed version of it; the share sheet's `SimpleIconFactory` skips its normalizing). Each surface adds its own work badge.

**Nothing chosen, nothing done.** With `chosen` at 0 a lookup returns before any call. A process reads `/icons_version` once, on its first lookup, and observes it. In OpenBook Launcher's own process the class is off before anything is created.

**What keeps the real icon** (§11), each run with a picture chosen for the app:

| Screen | Result |
|---|---|
| Package installer, "Uninstall this app?" | the app's own icon (C) |
| Settings, "Activate device admin app?" | the app's own icon (C): `DeviceAdminAdd` loads through `DeviceAdminInfo` |
| Permission dialog | no app icon (C). PermissionController also builds its own copy of iconloaderlib |
| Biometric prompt, allow-list empty, as in today's build | the prompt made no `IconProvider` call (C) |
| Biometric prompt, the test app on `config_useActivityLogoForBiometricPrompt` | `getOriginalIcon` returned the app's own icon while a chosen one existed (C, from its trace: the window is secure, so there is no screenshot) |

- **The allow-list holds package names** (`BiometricPromptLogoProvider.shouldUseActivityLogo`), not activity names.
- **The window around such a screen** is the asking app's own when the screen opens in its task (device-admin activation, the permission dialog). Its header shows the app's chosen icon, as the taskbar does; the screen itself shows the real one.
- **Settings' per-app access pages** show the chosen icon, as App info does, where they are SPA pages on its loader: run for picture-in-picture; Display over other apps, Install unknown apps, All files access, Alarms & reminders and Modify system settings are built the same way (read). Usage access loads through the SettingsLib call (read). The person chose the icon, and each page names the app. Notification access loads through `IconDrawableFactory` and keeps the app's own (read).

**Limits:**
- **§10's 10 ms holds for some lookups, not all** (below): 10 of 26 answers with an icon came within it. When an answer takes longer than the surface waits, the surface shows the app's own icon and then the chosen one.
- **Settings pages that aren't SPA and load through `IconDrawableFactory` themselves** keep the app's own icon: App notifications (C), and from reading notification access, and the lists for data usage, trust agents and connected work and personal apps. Hooking `IconDrawableFactory` would reach PermissionController.
- **A removed profile's choices stay in the launcher** (its store from ANAL-489 keeps them, and its provider refuses a user that no longer exists). While one is left, `chosen` stays 1, so the surfaces keep asking and are told "not found" (C). Nothing wrong is drawn. Dropping them belongs to the launcher.
- **The app badge on a conversation's avatar** in the People widget loads through the SettingsLib call and so takes the chosen icon (read, not run).
- **The veil of a drag to split** (`DragLayout.java:363`) goes through the same `IconProvider` line and was not run: the VM's desktop offered no drag to split.
- **The taskbar** shows the app's own icon for a window whose first activity isn't a launcher activity, while its header shows the app's chosen one. The launcher keys its icons by launcher activity (ANAL-489).
- **The older window decoration** (`DesktopModeWindowDecoration`) isn't patched: `enable_window_decoration_refactor` is on and read-only in this build, so it never runs.
- **AOD's notification icons** keep the app's own (above).

**Results** (`scripts/ui/icons-outside-check.py`: 70 checks on an image built from this change on `main` at `69e030e`). The image without the change is `main` at `4dc27a8`; boot and frame times compare it with this change on that same commit.

| Check | Result |
|---|---|
| Nothing chosen: every surface | the app's own icon. Nine crops are pixel for pixel those of the image without this change: the four headers, the handle menu, the splash screen, the share sheet, and the icons of the notification row and of Settings' App info. No `/icon` call |
| A picture for one activity, `own` for another | header, handle menu, resize veil, splash screen, notification row, Settings' App info and list, and share sheet draw the picture with no plate; the `own` activity and the activity with an icon of its own keep theirs; the deep link draws the app's |
| A pack picked while a window is open | its header follows, SystemUI not restarted; right after, every row of Settings' list was answered |
| A new picture while surfaces are open | the header, a posted notification and Settings' App info each follow, with no process restarted |
| Back to Default | `chosen` is 0 with the version past 0; every surface as with nothing chosen; no `/icon` call |
| The launcher held back 300 ms (a debug property) | a window's first caller gave up at 45 ms and the next didn't wait again; both drew the app's own icon, and the chosen one when it arrived |
| Two choices in a row, the first answer held back 2 s | the header never showed the first after the second |
| The launcher held back 150 ms | the share sheet and Settings' App info waited (157 and 165 ms) and drew the chosen icon |
| A work profile | header and notification row show the profile's choice, with one badge; with its choice cleared and the profile removed, `chosen` is 0 again |
| A second user | its window shows its own choice, not the first user's |
| Picture-in-picture's enter animation, the split veil | the chosen icon |
| Settings' other pages | the picture-in-picture access page (SPA), Open by default and an app's battery use (SettingsLib) draw the chosen icon; App notifications draws the app's own |
| Lookup times | an icon the process already holds: 0 to 1 ms. The launcher's "not found": 0 to 5 ms. Its 26 answers with an icon: 1 to 56 ms, median 15 ms; 10 within 10 ms, 16 from 11 to 56 ms. The slow ones are taken to be its first drawing of an icon at a size (H): the checks change the choice each time, and the same icon asked for again, from the same or another process, took 1 to 4 ms. 2 arrived after their caller's 45 ms and were drawn late. No surface that draws at once waited more than 46 ms, no patient caller more than 307 ms |
| Boot, warm reboots in alternating blocks on a quiet host | no measurable added time. `enable_screen` at 4,455 ms with the change and 4,436 ms without, the end of the boot animation at 5,256 and 5,220 ms (medians of 15 and 10 boots; the boots of one image range over 300 to 560 ms). With a picture chosen: 4,479 and 5,237 ms (5 boots) |
| Frame times, SystemUI while 10 windows open, six runs per state | no difference beyond the runs' own spread, which is all this test resolves. Janky frames at the median: 0.82% without the change, 0.83% with it and nothing chosen, 0.97% with a picture chosen (1 to 7 frames of about 300 in a run). 90th percentile 5 ms in all three; 95th 6.5, 7 and 7.5 ms |

## 7. The theme file

A theme file is data. It is a ZIP archive holding `theme.json` and images, and nothing else.

```json
{
  "format": 1,
  "name": "Tide at dusk",
  "colour": { "source": "wallpaper", "seed": "#1E88E5", "style": "TONAL_SPOT", "mode": "auto", "contrast": 0.0 },
  "wallpaper": { "builtin": "tide-dark" },
  "icons": {
    "shape": "circle",
    "style": "pack",
    "pack": { "package": "org.example.pack", "uncovered": "own" },
    "names": true,
    "apps": {
      "org.example.app/.Main": { "pack": "org.example.pack", "drawable": "example_alt" },
      "org.example.other/.Main": { "image": "icons/3f2a….png" }
    }
  },
  "type": { "pairing": "google-sans" },
  "pointer": { "fill": 0, "outline": 0, "scale": 1.0 },
  "sound": { "set": "openbook" },
  "assets": [
    { "path": "icons/3f2a….png", "sha256": "3f2a…", "origin": "own", "share": true }
  ]
}
```

- `colour.seed` is used when `source` is `seed`. `wallpaper` is `{"builtin": …}` or `{"image": "wallpaper.jpg"}`, or a pair: `{"light": {…}, "dark": {…}}`. Every part is optional; a missing part leaves that part of the look alone.
- **Unknown keys are ignored. A `format` newer than Themes knows is refused** with a message that says so.
- **Named, never carried:** fonts (a pairing's name), icon packs (a package name), sounds (a set's name). A missing one is skipped with a note.

**What the validator enforces, before anything is shown or applied:**

| Limit | Value |
|---|---|
| Archive | 32 MiB; 64 MiB unpacked; 256 entries; no entry above 100:1 compression |
| Entry names | exactly `theme.json`, `card.png`, `wallpaper`, `wallpaper-light` or `wallpaper-dark` with `.jpg`, `.png` or `.webp`, or `icons/<64 hex>.png`. No directories, no `..`, no absolute paths, no links, no duplicates |
| `theme.json` | 256 KiB, UTF-8, strings up to 256 characters, 512 per-app icons |
| Wallpaper | JPEG, PNG or WebP by its content, 24 MiB, 8192 px a side |
| Icon | PNG by its content, 512 KiB, 1024 px a side; its name is its SHA-256 |
| Card | PNG by its content, 1 MiB, 1600×1000 px at most |
| Values | style, shape, pairing and sound set from the fixed lists; seed `#RRGGBB`; contrast -1 to 1; pointer: one of the six fills, an outline white or black and not the fill's own tone, scale 1 to 2.5 |

- Bounds are read before any image is decoded.
- **Nothing in the file reaches the platform verbatim.** The overlay's five strings come from the launcher's shape list and Themes's pairing list, never from the file. That matters because `CHANGE_OVERLAY_PACKAGES` would let Themes overlay any resource of most apps (C, §3.6): Themes registers one overlay per user (§4.9), on `android`, with those five values and no others.
- **Not possible in a theme file:** an APK, an overlay, a script, a font binary, a path outside the archive.

### 7.1 Where each image came from

Every image in a theme has an origin, stored with the theme and written to `assets` on export.

| Origin | What it is | Export |
|---|---|---|
| `builtin` | OpenBook's own wallpapers (CC-BY-4.0) | by name; no bytes needed |
| `own` | a file the person chose | embedded only if the person says, at export, that they may share it |
| `pack` | an icon from an installed pack | the pack's package and the drawable's name; never the artwork |
| `unknown` | anything else, such as an image from an imported theme whose file did not say | not embedded |

- Installing a pack does not give the right to pass its art on. A theme that uses a pack's icons exports references only.
- An export contains nothing personal: no paths, no account or device names. The wallpaper is included only when the person says so.

### 7.2 The card

A theme file carries `card.png`, a picture of its desk, so the file looks like something before it is opened.

- **At export the card is drawn by Themes from the export's own contents:** the wallpaper only if the wallpaper is in the file, sample app icons in a sample layout, the theme's shape, colours and pointer. It is never a screenshot and never the live preview, so it cannot show the person's pinned apps, a pack's artwork or a wallpaper that was left out.
- **At import the card is an untrusted illustration.** It is decoded under the limits above and shown as the file's own picture. It is never the preview a person applies from: before Apply, Themes shows its own preview, drawn from the validated theme.
- A file without a card is valid.

## 8. Who owns what

| State | Kept by | Written by | Read by |
|---|---|---|---|
| Themes, the journal, the Undo record, saved cards, images of saved themes | Themes, in its credential-protected storage | Themes | Themes |
| Colour | SystemUI; the setting in SettingsProvider | Themes, Wallpaper & style | every process, as framework colours |
| Wallpaper | `WallpaperManagerService` | Themes, Wallpaper & style | n/a |
| Mask and fonts | `OverlayManagerService` (one overlay per user, owned by Themes, §4.9) | Themes | every process, as framework strings |
| Icon shape pick, style, pack, per-app icons, names | OpenBook Launcher | Themes and Wallpaper & style, through the provider | the launcher; SystemUI, Settings and the share sheet through `/icon` |
| Light or dark, contrast, pointer, sound | system services and settings | Themes, Settings | the framework |

**OpenBook Themes:** package `dev.openbook.themes`, module `OpenBookThemes`, in `/system_ext/priv-app`, source in `device/anybook/common/themes/`. Signed with the build's default key (AOSP's test key in previews, OpenBook's release key from 0.2), **not the platform key**: it parses files from outside, so it gets the permissions below and nothing a platform signature would add.

| Permission | Kind | For |
|---|---|---|
| `CHANGE_OVERLAY_PACKAGES` | privileged | registering and enabling its user's overlay on `android` |
| `WRITE_SECURE_SETTINGS` | privileged | the theme setting, contrast, interface sounds |
| `BIND_WALLPAPER` | privileged | the launcher's provider, as Wallpaper & style holds it |
| `MODIFY_DAY_NIGHT_MODE` | privileged | light or dark |
| `READ_WALLPAPER_INTERNAL` | privileged | copying the current wallpaper into the journal, and into a saved look |
| `SET_WALLPAPER`, `SET_WALLPAPER_HINTS`, `WRITE_SETTINGS` | normal, preinstalled | wallpaper, pointer, default sounds |
| `RECEIVE_BOOT_COMPLETED` | normal | the recovery receiver at boot (§4.3): `BOOT_COMPLETED` is sent only to holders (`UserController.java:1151`) |

- The five privileged ones go in `privapp-permissions-dev.openbook.themes.xml` in `/system_ext/etc/permissions`.
- **What the VM shows, and what it doesn't.** A stand-in with these five, plus `UPDATE_FONTS` and `QUERY_ALL_PACKAGES`, had every one granted through its allow-list with the allow-list enforced, and made every call of §3.6 (C). This exact set, without those two, is H: ANAL-488's `user` run confirms it. `READ_WALLPAPER_INTERNAL` was granted but its call was not made (H).
- **Package visibility.** A system app is still filtered (`AppsFilterBase.java`, read), and Themes doesn't hold `QUERY_ALL_PACKAGES`. Its manifest declares `<queries>` for the launcher's provider authority (`com.android.launcher3.grid_control`) and for launchable apps (`MAIN`/`LAUNCHER`), whose names a desk shows. That this is enough is H: ANAL-488.
- **Not requested:** `INTERACT_ACROSS_USERS`, `UPDATE_FONTS`, `QUERY_ALL_PACKAGES`, `SET_WALLPAPER_COMPONENT`, `DUMP`.
- **No new SELinux rule.** Themes is an ordinary `priv_app`.

**What this design asks of OpenBook Launcher,** all small and in our fork:

| Change | For | Issue |
|---|---|---|
| Provider paths for packs, per-app icons, `/icon` (with candidate rendering) and `/icons_version`; the icon version in the cache key | icon packs; icons outside the launcher; a desk's taskbar | ANAL-489 |
| `/pinned_apps`, read-only | a desk's taskbar | ANAL-488 |
| A preview request carries the shape and the icon style | a desk's layer 2 in saved cards | ANAL-488 |
| `get_preview_bitmap` releases its renderer on success and on error, checked with a bounded run of repeated cards | saved cards | ANAL-488 |
| One broadcast to Themes on a light/dark change and at start | day and night | ANAL-498 |
| All Apps redraws when the shape changes | shape reaching All Apps | ANAL-487 |

### 8.1 What still has to be confirmed on a `user` build

ANAL-488's results are in §13.

Every run here was on `userdebug`. ANAL-488 repeats these with the real package on a `user` build, SELinux enforcing, with no root and no shell grant:

| Conclusion | Rests on |
|---|---|
| Themes registers and enables its overlay on `android`, writes the theme setting, calls the launcher's provider, sets light or dark, contrast, pointer and wallpaper | the stand-in app on `userdebug` (S5) |
| No SELinux denial for Themes | the same; `userdebug` policy can allow more |
| What shape and fonts change on screen, and what needs a restart | root-shell overlays (S1); S5 repeated the overlay and the resolved values, and one screenshot, with the stand-in |
| Each colour style's palette and timing | a root shell (S3); S5 repeated one preset and both wallpaper cases with the stand-in |
| The launcher's preview: one live preview per window, the bitmap path, an edit not reaching the desktop | the stand-in app on `userdebug` (S5) |
| The production caller: the five privileged permissions without `UPDATE_FONTS` or `QUERY_ALL_PACKAGES`, `RECEIVE_BOOT_COMPLETED`, and package visibility through `<queries>` | a stand-in that held more (S5) |
| One overlay per user, and one user's apply, Undo and recovery leaving another's mask and fonts alone | source only (§4.9) |
| The wallpaper copy for the journal, the sound settings, the recovery receiver, Undo, the full apply coordinator and its readback, the day/night receiver | not run: H |

S2a, S2b and S4 used root too, but they decide what the platform draws, not what Themes may call.

## 9. Users, and a fresh install

- **A theme is per user.** The setting, the wallpaper and the launcher's choices are per user, and each user has an overlay of its own (§4.9). Themes runs as the user who opened it and holds no cross-user permission.
- **What a second user's theme does not reach (H: ANAL-488 measures it):** SystemUI runs as the system user, so what SystemUI itself draws with the mask and the four font values (notification icons, window header names) follows the first user's theme. Colour is the exception: SystemUI applies each user's palette itself. A chosen icon is another: SystemUI asks the launcher of the app's own user (C, §6.3).
- **A fresh install looks exactly as it does today:** Folio light, circles, Google Sans, OpenBook's pointer and sounds. Themes has written nothing: no setting (it reads `null`), no overlay, no launcher pick (C for today's image, §2). Themes shows that look as Folio, already current.
- **The built-in themes** are Folio, Bloom, Strata and Tide, each light and dark, from `assets/wallpapers/` and the seeds in `assets/wallpapers/monet.json`.

## 10. Budgets

The targets are what the build has to meet. The baselines are what this VM measured, on a subset where the row says so; they are not the G14's.

| Budget | Target for the build | Baseline measured in the VM |
|---|---|---|
| An apply with no wallpaper change, every part read back | 1 s | 176 to 227 ms for colour, overlay and launcher shape only (§4.4) |
| An apply with a wallpaper | 2 s | 309 to 530 ms for the same subset plus a 1920×1080 bitmap; a 2880×1800 image not measured |
| One part's readback before it counts as failed | 5 s | slowest readback seen: 1.8 s, colour, with the host swapping (§3.1) |
| Added boot time | none measurable | three boots each: 5,874 ms with the overlay, 5,945 ms without, to the end of the boot animation; single boots 5,580 to 6,172 ms |
| An icon lookup outside the launcher | 10 ms once bound; a surface that draws at once waits 50 ms at most, then draws the app's own icon; one that loads its icons in the background behind a placeholder waits 500 ms at most (§6.3) | provider calls 1 to 5 ms, the first 210 ms (§3.6). As built (ANAL-490): the launcher's answers with an icon took 1 to 56 ms, median 15 ms, 10 of 26 within 10 ms; "not found" 0 to 5 ms; the longest waits 46 ms and 307 ms (§6.3) |
| Opening the editor's live preview | 100 ms for the request | 26 to 59 ms (§3.7) |
| A saved card | 300 ms each, off the main thread, never while a person waits on Apply; no renderer left behind | 153 to 165 ms for two launcher bitmaps (§3.7); repeated cards and Themes's own drawing not measured |
| Launcher memory while the editor is open | 20 MB over idle, returned on close | +14 to 17 MB; 44 MB before, 48 to 55 MB after release (§3.7) |
| The launcher's cold start with a 5,000-entry pack | 150 ms over the same build with no pack; the index parsed off the main thread and cached | met (ANAL-489, 2026-12-01; medians of 10): first frame 247 ms with the 5,008-entry test pack, 252.5 ms with no pack; workspace bound 230 and 238 ms. The index is read from the launcher's cache in 5 to 7 ms, off the main thread. A 50,769-entry pack (Arcticons): 251.5 ms, index 37 to 47 ms; its first parse after install took 0.35 s in a warm process and 3.8 s in a cold one |

## 11. Rules every issue keeps

- Permission dialogs, the biometric prompt, the package installer and device-admin screens always show an app's real icon.
- An icon pack never changes an app's name.
- Nothing weakens overlay policy, SELinux or verified boot. No new SELinux rule and no platform signature for Themes.
- Themes works on a `user` build with allow-listed permissions.
- A theme file is data, validated before use.
- Our own code and art. Icon packs are installed by the person and never shipped. A new font file is a licensing call for the owner.
- A fresh install looks exactly as it does today.
- A theme can't break legibility: colours come from the platform's tonal palettes, and anything else a theme may set stays inside ranges the contrast check has passed.
- Small hooks: our code beside AOSP's with one-line calls into it. Patch subjects start with `OPENBOOK:`.

## 12. Decisions

**C** rows rest on a measurement; the file named is in the archive attached to ANAL-486, and the screenshots are on the sheets attached there (the full set is in the maintainers' evidence store). **H** rows are design choices with no run behind them yet; the issue named confirms them.

| # | Decision | Label | Evidence |
|---|---|---|---|
| D1 | Colour goes through the platform's setting; Themes does not create colour overlays | C | `s3/s3-run2.txt`, `s5/s5-run3.txt` |
| D2 | The seed is always written explicitly, also for wallpaper colour | C | `s5/s5-wallpaper-background.txt` |
| D3 | Readback for colour is the resolved palette in the app's own context, never `Resources.getSystem()` and never the write returning | C for where to read it; comparing the full expected palette is H: ANAL-488 | `s5/s5-run2.txt`, `s5/s5-run3.txt` |
| D4 | Shape and fonts are a fabricated overlay on `android`, one per user; the static overlay stays as it is | C for the rendering; one overlay per user is H: ANAL-488 (§4.9, from source) | `s1/s1-log.txt`, sheet S1, `s5/s5-run2.txt` |
| D5 | Nothing restarts SystemUI or the launcher | C | `s1/s1-crash-check.txt` |
| D6 | Themes sets the launcher's pick and the system mask together | C that they are separate and the pick wins on the taskbar | `s1/s1-log.txt`, sheet S1 (bottom row) |
| D7 | Icons outside the launcher: a hook in `IconProvider` and three small ones; no overlays. As built, the three are in `AppIconProviderImpl`, SpaPrivileged's `AppRepository` (with SettingsLib's `Utils`) and `TargetPresentationGetter` (§6.3) | C | `s2a/s2a-log.txt`, sheet S2a (the package installer and device-admin screens), `s2b/s2b-log.txt`, sheet S2b |
| D8 | The launcher holds the icon choices and serves chosen icons to other processes | C for the reasons; the `/icon` path is H: ANAL-489 | `s5/s5-run2.txt` (provider timings), `s5/s5-run3.txt` (image overlays refused) |
| D9 | The biometric prompt's `IconProvider` call takes the original-icon path | C, with that list empty and with a test app on it (§6.3, ANAL-490) | `s2b/s2b-log.txt`; ANAL-490's `bio/log-fixture-listed.txt` |
| D10 | Font pairings change the four framework values; `variable-*` text stays in Google Sans Flex; no `FontManager` | C | sheet S1, `s4/s4-log.txt`, sheet S4-S5 |
| D11 | Themes is a privileged `/system_ext` app with the default key and the permissions of §8 | C that a privileged, non-platform-signed app makes the calls (it held six privileged grants and `QUERY_ALL_PACKAGES`); the §8 set, `<queries>` and `RECEIVE_BOOT_COMPLETED` are H: ANAL-488 | `s5/s5-run2.txt`, `s5/s5-denials-and-crashes.txt` |
| D12 | Apply order: journal, wallpaper, mode and contrast, colour, overlay, launcher, pointer and sound | C for the subset timed (wallpaper, colour, overlay, launcher shape: 176 to 530 ms); the full coordinator and readback are H: ANAL-488 | `s5/s5-run3.txt`; §3.1 |
| D13 | Recovery undoes an interrupted apply and leaves alone what someone else changed | H: ANAL-488 | `s5/s5-wallpaper-background.txt` shows a write from the background recolours when the seed is explicit |
| D14 | No promise that the parts change at the same instant | C | `s5/s5-run3.txt` |
| D15 | Budgets as in §10 | C for the baselines; the targets are for ANAL-488, 489 and 490 to meet | `s5/s5-run3.txt`, `boot/boot-times.txt`, `s5/s5-preview.txt` |
| D16 | Google's `ThemeManagerService` is off in our build; colour sits behind one interface in Themes | C that it is off; what a future engine needs is not known (below) | `s3/theme-service-absent.txt`, `s3/aconfig-*.txt` |
| D17 | The gallery shows saved cards and only the editor has a live preview; the launcher draws a desk's layer 2, Themes the other four | C for the preview's limits; the taskbar's icon path is H: ANAL-488, ANAL-489 | `s5/s5-preview.txt`, sheet S5-previews |
| D18 | Undo is valid only while the platform reads what its apply wrote; another apply, a change by hand or a day/night theme's switch ends it | H: ANAL-488 | n/a |
| D19 | The launcher tells Themes of a light/dark switch; the receiver is enabled only while a day/night theme is applied | H: ANAL-498 | `s5/night-mode-settings.txt` shows the platform records no scheduled switch |
| D20 | Colours before an apply, proposals and readback all use the platform's `monet` code; a card is drawn from the export's contents and an imported card is never the preview | H: ANAL-499, ANAL-492 | n/a |

**When `ThemeManagerService` turns on.** `ThemeModule.java:59-70` swaps SystemUI's controller for the server's. Themes reaches colour through one small interface (write a seed, style and source; read the palette back). Today's implementation is the setting. What the service accepts, and whether only that interface would change, isn't known: the pin move that turns the flag on reads the service and says what Themes needs.

## 13. As built (ANAL-488)

OpenBook Themes is `device/anybook/common/themes/`. Measured on 2026-12-01 in a private Cuttlefish copy of
`anybook_cf_x86_64_pc` (SELinux enforcing, from a fresh `/data`) with `scripts/ui/themes-vm-check.py`; logs, screenshots
and the recording are on ANAL-488. A VM pass is not a hardware pass.

### What the build settled

- **The colour seed from the wallpaper is the platform's,** read from `WallpaperManager.getWallpaperColors` after the
  platform's colours-changed callback for the new wallpaper (C). Until that callback the service still reports the old
  wallpaper's colours; a seed read earlier was the old wallpaper's, and SystemUI then dropped it as not the new
  wallpaper's (`isSeedColorSet`), so the colour never read back. Themes waits for the callback, up to 3 s.
- **An unset theme setting is Folio's colour** (the wallpaper's, Tonal spot: SystemUI's defaults), so applying Folio on a
  fresh install writes nothing (C).
- **So is the same written out** (ANAL-532). While a user's setup is unfinished, SystemUI writes its defaults into the
  setting, `{color_source: home_wallpaper, theme_style: TONAL_SPOT}` (ThemeOverlayController, the hardware colour
  defaults); a system set up on 0.1.0-preview.3 and updated carries it (C: the preview.4 release suite). Themes reads a
  desk as Folio when the setting gives SystemUI's default colours: the home wallpaper and Tonal spot, each unset or
  written, with no seed or the wallpaper's own seed, and no other key (`Plan.isDefaultColour`). The light or dark mode
  isn't compared, because Folio is Automatic and writes none; the fresh and the updated systems both had `night=1`.
- **SystemUI's handling of a wallpaper change can overtake the colour write** (ANAL-533). Every apply and Undo changes
  the wallpaper. SystemUI handles that on its main thread (`ThemeOverlayController.handleWallpaperColors`) and a change
  of the setting on a background thread, with nothing ordering either against Themes's write. Traced in QEMU with
  Themes's own logs, since SystemUI's DEBUG logging is compiled out (C):
  - *a lost update:* SystemUI reads the setting before Themes's write and writes its rewrite (seed dropped, the old
    style kept) 0 to 8 ms after it, replacing Themes's value;
  - *a mixed palette:* Themes's value is in place, but SystemUI applies Themes's seed with the style it read from its own
    rewrite, which then stays;
  - *deferred colours:* SystemUI defers a new wallpaper's colours until the screen turns off when the wallpaper was set
    from the background, and also when its own wallpaper-changed broadcast loses a race with the colours callback. A
    colour with no seed, as Undo or a rollback can put back, is then coloured from the old wallpaper's.

  Each way the colour never read back within 5 s, and the apply or Undo rolled back. The first two end when SystemUI
  evaluates the setting again, which a new write makes it do. So while the readback misses, the colour part writes its
  value again: at once when SystemUI's rewrite replaced it (`Plan.isWallpaperRewrite`), or when its value is in place
  and the palette is still another one a second after the last write (`engine/WriteAgain.kt`). At most twice per
  write; a value set elsewhere is left alone. A new write doesn't help the third, so a colour that follows the
  wallpaper without a seed is written with the seed of the wallpaper now set (`Plan.withWallpaperSeed`), as every
  colour write is (§4.1), and is written again whenever the wallpaper is. SystemUI recolours from an explicit seed at
  once even while it defers (§3.1). SystemUI deferred in 82 of the operations below; every write with a seed completed,
  and the one without failed.
- **The colour part reads the setting from the provider, not the process's settings cache** (ANAL-533).
  SettingsProvider reads a value and its generation under two separate holds of its lock, so a read on another thread
  that straddles a write can leave the old value cached as current until the setting next changes (C: a trace observer
  reading on its own thread caused exactly that; the shipped engine reads on one thread).
- **An apply could crash the launcher or SystemUI, and a launcher that died failed the launcher part** (ANAL-534).
  - *What an apply does to every process.* It changes the overlays on `android` several times in a row: SystemUI's
    three colour overlays, once or more, then Themes's own. Each change gives every process new resources: the
    launcher took one to four such updates per apply or Undo, two most often, a median of 0.1 s apart (C: its log over
    298 operations). A fabricated overlay that is registered again moves to the end of the overlay list, so Themes's
    overlay, which holds the font family names, moves by three places each time (C: `cmd overlay list` during a run).
  - *The platform's swap has a gap.* `Resources.setImpl` publishes the new `AssetManager` and then rebases the
    themes, one after another, and `Resources.newTheme` registers a theme after it has read the implementation. A
    thread that styles a view in between gets a `TypedArray` that the theme filled from the old `AssetManager` and
    that reads its strings from the new one (`TypedArray.obtain`). An asset cookie is an index into one
    `AssetManager`'s APKs, so the same cookie names another overlay's string pool in the other (read: the pinned
    source; AOSP `main` is the same as of 2026-12-02).
  - *Who has a second thread.* The launcher's taskbar has a UI thread of its own. A window applies a configuration
    change, and the pending asset paths with it, on its own thread (read: `ActivityThread`'s `ConfigChangedCallback`,
    `ResourcesManager.applyConfigurationToResources`), so either of the launcher's two UI threads can swap the
    resources while the other builds views: it died eight times on its main thread and once on the taskbar's.
    SystemUI inflates layouts on background threads and died once. Each time it was `IndexOutOfBoundsException` in
    `StringBlock.nativeGetString` under `TypedArray.getFont`: the font family of a `TextView` being built (C: QEMU,
    the whole log streamed to the host).
  - *What Themes saw.* A launcher that dies during its part answers the provider call with no row, or loses the
    choice with its process. Themes rolled back each time. The launcher's provider returns one row for every shape
    write, and Themes's part was right to fail.
  - *The fix is in the platform:* a themed `TypedArray` reads its strings from the theme's `AssetManager`, the one
    that filled it (`aosp/patches/frameworks/base/0012`). Outside a swap the two are the same object.
  - *Not covered, and not seen:* a `TypedArray`'s file-based values (drawables, colour lists) still load through the
    `Resources`' current implementation. That matters only for an overlay APK with files that is listed after the
    fabricated overlays, when their number changes. The launcher's static overlay is one, with one layout, which is
    loaded by its id.
- **The repeat check reads the crash buffer after every operation, and once more at the end** (ANAL-534). Its
  `logcat -c` emptied that buffer too, so a crash check that ran after it found nothing: ANAL-533's "no crash" was
  such a check. A crash can follow the last operation's result, so the last reading counts as well.
- **The standard check fails on any crashed process** (ANAL-491). Its `denials` step looked for Themes and the
  launcher by name in the crash buffer, so a SystemUI crash passed it. The run now reads the buffer after every step
  and before every reboot, which empties it. Its verdict is its last check, given after one more reading: any crash
  since the run began fails it, whichever steps ran.
- **The launcher's icon style is `/icon_theme`** (`default`, `minimal`, `pack:<package>`), so an icon pack chosen in
  Wallpaper & style is part of the look: shown as a change made elsewhere, replaced by a theme's style on Apply, and put
  back by name by Undo. Preview requests and live edits name the style too, so a pack in use doesn't show in a theme's
  preview. Saving a look with a pack keeps App icons until Themes offers packs.
- **Undo covers the parts its apply wrote.** A theme set to Automatic writes no mode, so a dark-theme switch by hand
  doesn't end its Undo and Undo never touches the mode (§4.6's rule, applied to what was written).
- **The built-in themes leave contrast alone,** as Automatic leaves the mode alone.
- **A part put back from a kept copy reads a new value** (the wallpaper gets a new id). Rollback and recovery record what
  they put back as the last applied look, so the wallpaper Themes restored isn't later shown as a change made elsewhere.
- **A part of several fields is recovered field by field.** The launcher (shape, style, names), the pointer (fill,
  outline, size) and the sounds are separate writes, so a crash can land between two of them. Recovery puts back each
  field that reads the apply's value and leaves the others, so a field changed since (a size set in Settings) stays (C).
- **An unrecorded wallpaper write is Themes's only if the wallpaper's bytes are the picture Themes was setting.**
  WallpaperManager keeps the stream it was given as the original file (C: Themes's own write was recognised byte for
  byte), and ids don't say who set a wallpaper. A wallpaper set in Wallpaper & style after the crash is left (C). The
  same picture set again by hand can't be told from Themes's own write, and is put back.
- **Undo is offered again after Themes or the laptop restarts,** from a valid record (§4.6), and not from a stale one (C).
- **The editor's live preview is told every input of the draft:** shape, style, names, and the colour with the seed
  resolved, so a new wallpaper recolours it (C). The request's inputs are a snapshot taken before it goes out; when the
  preview arrives it is told whatever changed since, including a seed resolved while the request was outstanding
  (`engine/PreviewSync.kt`, host-tested).
- **The recovery receiver's enabled state is written synchronously** (`PackageManager.SYNCHRONOUS`). Without it the
  package manager wrote it seconds later, and a reboot in between left the receiver disabled and the apply unrecovered (C).
- **The sound set is the three default sounds** (ringtone, notification, alarm), as URIs of the image's files; the
  interface sounds are not part of it.
- **Focus on Apply** is placed once the window is focused and in keyboard mode: in touch mode nothing clickable takes
  focus, and the first key would otherwise land on the first control (C).

### Results

| Check | Result |
|---|---|
| Each built-in theme applied from a fresh `/data`, every part read back | pass; 253 to 671 ms warm, about 1.8 s on a cold first start; the plan 4 to 9 ms |
| Undo after each built-in theme, part by part | pass |
| Apply and Undo of each built-in, 25 rounds, `main`'s colour part and the fix side by side in QEMU, three times (ANAL-533) | `main`'s: 6 colour timeouts in 807 operations that started (2 and 4 on a loaded host, none on a quiet one; 6 more that the first trace caused aren't counted). The fix: none in 573; the colour was written again 7 times for SystemUI's handling (4 lost updates, 3 mixed palettes) and each of those completed, in 0.9 to 2.05 s |
| Apply and Undo of each built-in, 25 rounds a VM, in QEMU on 0.1.0-preview.4's framework and on the patched one, with the same Themes, launcher and SystemUI files (ANAL-534) | preview.4's: 10 crashes in 1,188 operations that started (the launcher 9, SystemUI 1); 4 operations failed at the launcher part and 3 didn't start, each next to a launcher crash. Patched: no crash in 900, and every operation started and completed. One of the unpatched VMs ran beside the three patched ones and had 2 of the crashes |
| Undo of a seedless Vibrant colour with Themes in the background (a debug pause before the wallpaper part), five tries each (ANAL-533) | before the seed was written out: SystemUI deferred in all 5 and all 5 failed; after: all 5 completed, the 3 that SystemUI deferred with the colour read back 115 to 118 ms after the wallpaper |
| A part made to fail after wallpaper, colour and overlay had applied | rolled back, read back part by part |
| Killed in the middle of an apply, started again; rebooted in the middle of an apply | the whole previous look; the boot receiver recovered at `BOOT_COMPLETED` |
| Killed inside the launcher part (after its shape) and inside the pointer part (after its fill, then the size changed in Settings) | the written fields put back, the size set in Settings kept |
| Killed after the wallpaper write, before the journal recorded it; then a wallpaper set in Wallpaper & style | the one set by hand is left; without it, Themes's own write is put back |
| Undo after Themes restarts and after a reboot; a stale record | offered again and works; a stale one isn't offered |
| A desktop item in the editor's live desk; names off, then another wallpaper; Cancel | the launcher draws the item, the preview follows both edits, and the real desktop reads back unchanged |
| A theme across a reboot | every part reads the same |
| A colour changed elsewhere; a wallpaper set in Wallpaper & style; a pointer changed in Settings | kept and shown as the current look; Undo ends; Themes writes nothing |
| Previews opened, edited and cancelled | the platform and the launcher's choices read back unchanged |
| Two users with different masks | each user's overlay is enabled only for itself; the second user's apply, Undo and recovery leave the first user's mask unchanged; a removed user's overlay is unregistered by the system user's Themes |
| What SystemUI draws for the second user | the launcher (the second user's own process) follows the second user's theme; a window header, drawn by SystemUI as the system user, does not take the second user's shape (§9) |
| The contrast pairs of `scripts/ui/themes-contrast.py` on the device's own palettes (`--device`), the four built-in themes, light and dark | 181 checked pairs, 0 failing |
| 40 saved cards made in a row (`get_preview_bitmap`) | the launcher's PSS and the surface layer count did not grow |
| SELinux | no denial for `priv_app` or Themes |
| The caller | `u:r:priv_app`, privileged, not platform-signed; the five privileged permissions granted from the allow-list; no `QUERY_ALL_PACKAGES`, `UPDATE_FONTS` or cross-user permission |

**Which build each result is from.** Every row above ran on `userdebug`. The `user` build (`ro.debuggable=0`, no root,
the real package) ran the earlier set, before the review fixes: a fresh install, the four built-in themes applied and
read back, Undo after each, a theme across a reboot, changes made elsewhere and Undo ending, previews, two users (apply
and Undo), no SELinux denial, the permission set, the debug kill points inert, and a force-stop 120 ms into an apply
recovered at the next start. The rows on a kill inside a part, an unrecorded wallpaper write, Undo after a restart and
the desktop item in the live desk are the review's follow-ups, run on `userdebug` only; they need a debug kill point or
root to place the test item, and add no permission or platform call the `user` run didn't make.

**What a person sees during an apply** (a screen recording at 10 frames a second, Tide over Folio): the wallpaper
changes first, with one frame in which the desk behind the windows is black; the system's colours arrive about 0.3 s
later, Themes's own window with them; the taskbar is empty for one frame and returns in the new shape and style; then
the gallery and the bar. Nothing is promised to change in the same frame (§4.4).

### Differences from the prototype (`docs/themes-design.md`, `?stage=2`)

- **The window is §9's fallback:** the system's header over an opaque surface. Window blur would blur the editor's live
  desk too, whose layers are surfaces under the window. The glass pane and its blur cost (§7.5) stay open.
- **"Show the desk" has Day and Night, not Both:** a window holds one live launcher preview (§3.7).
- **A desk's window is the first pinned app** with today's weekday as its headline, where the prototype draws sample
  text; the recipe line names "Standard type" until ANAL-491.
- **The hue slider, From a picture, Import, packs and per-app icons** are not in this build, as in `?stage=2`.
