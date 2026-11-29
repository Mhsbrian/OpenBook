# The theme engine (ANAL-486)

As of 2026-11-29. This is the design the theme engine epic (ANAL-485) is built to: what a theme is, how OpenBook Themes applies one, and where each choice comes from. Nothing here is built yet. Where an issue's description and this document differ, this document wins.

Labels: **C** = confirmed, measured in a VM or read in the pinned source (the row says which). **H** = a design assumption the named issue has to confirm.

**Where the measurements were made.** A private Cuttlefish copy of `anybook_cf_x86_64_pc` built from `main` at `3e91480` (`userdebug`, test keys, SELinux enforcing, 4 vCPUs, 8 GiB), on 2026-11-29. Logs, screenshots and the spike sources are on ANAL-486. No G14 run: a VM pass is not a hardware pass, and the G14 sees this in a numbered release.

## Summary

- **One owner.** OpenBook Themes (`dev.openbook.themes`), a privileged app in `/system_ext`, holds the themes and is the only thing that applies one. It runs in the `priv_app` domain with five allow-listed permissions and is not platform-signed (C, §8).
- **The platform does the work.** Colour goes through the setting Wallpaper & style writes. Shape and fonts are one runtime overlay on five framework values. The launcher's choices go through its own provider. Pointer and sound are settings. Themes forks none of it.
- **Icons outside the launcher use a hook, not overlays** (C, §6). An overlay on an app's icon also changes the icon on the package installer's and the device-admin screens, cannot reach an app that declares `<overlayable>`, and cannot carry an image from anywhere but an APK.
- **Font pairings change four framework values** (C, §5). Text that asks for Material's `variable-*` families stays in Google Sans Flex: remapping those at runtime needs signed font files, is device-wide and reaches only restarted processes.
- **Applying is a journalled sequence, not a transaction.** Each part is read back from the platform. A failed part rolls the earlier ones back. The parts land one after another over about 0.2 to 0.5 s (C, §4.4); nothing promises they change on screen at the same instant.
- **A fresh install looks exactly as it does today.** Themes writes nothing until the person applies a theme.

## 1. What a theme is

One named bundle of the choices below, applied in one step and editable part by part.

| Part | What the person chooses | Applied through | Read back from |
|---|---|---|---|
| Colour | from the wallpaper or a seed colour; a style (Tonal spot, Vibrant, Expressive, Spritz, Rainbow, Fruit salad, Monochrome); light, dark or automatic; contrast | `Settings.Secure` `theme_customization_overlay_packages`; `UiModeManager`; `Settings.Secure` `contrast_level` | the framework's `system_accent*` and `system_neutral*` colours, resolved in Themes's own context, against the palette computed for the seed, style and contrast |
| Wallpaper | one of OpenBook's eight, or an image | `WallpaperManager` | `WallpaperManager.getWallpaperId` |
| Icons: shape | Circle, Square, 4-sided cookie, 7-sided cookie, Arch | the launcher's `/shape`, and `config_icon_mask` in Themes's overlay (the path the launcher lists for that shape) | the launcher's `/shape_options`; the resolved string |
| Icons: style | the app's own, Minimal, or an installed icon pack; one app's icon; names on or off | the launcher's provider (§6.1) | the same provider |
| Type | a pairing: headline and body font | the four `config_*FontFamily` values in Themes's overlay | the resolved strings |
| Pointer | fill, outline, size | `Settings.System` `pointer_fill_style`, `pointer_stroke_style`, `pointer_scale` | the same settings |
| Sound | the sound set | the default ringtone, notification and alarm (`RingtoneManager`) and the interface sounds (`Settings.Global`) (H: ANAL-488) | the same settings |
| Surfaces (later) | glass tint and blur, corner scale, boot animation colours | ANAL-493, ANAL-494 | n/a |

A theme stores choices, never platform state: a shape key and not a path, a pairing's name and not font family strings, a pack's package name and not its art.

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
- **Writing the wallpaper's seed explicitly recolours at once,** even then: `color_source` `home_wallpaper` with `system_palette` set to the seed, which is what Wallpaper & style writes for a wallpaper colour. A later wallpaper change by a foreground app drops that seed and follows the new wallpaper (C).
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
- **Installing a font needs a signature the system trusts.** The updater enables fs-verity on the file and checks a PKCS#7 signature against `config_fontManagerServiceCerts`, which is empty in AOSP and in our build. Unsigned, the image's own font was refused (-2). Signed with a test certificate installed as root on a debuggable build, it was accepted, and the family update then succeeded (C).
- **Only new processes see it.** Settings, open at the time, kept Google Sans Flex until it was restarted. SystemUI kept it. The restarted launcher drew its labels in the new font (C).
- **It is device-wide:** one `/data/fonts/config/config.xml` for all users (C).
- **No overlay can remap those families either.** The framework, SystemUI, SettingsLib, Settings and Launcher3 name them in style items (125 references in their resource files, none in a string resource) and in Kotlin constants (read). A fabricated overlay carries values, not styles.

### 3.6 The production caller (S5)

A throwaway `dev.openbook.themes`, privileged, in `/system_ext/priv-app`, signed with the build's default key (not the platform key), with its allow-list in `/system_ext/etc/permissions`. SELinux enforcing, `ro.control_privapp_permissions=enforce`, a non-root shell that only started its activity. It ran as `u:r:priv_app:s0`.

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

## 4. Applying a theme

### 4.1 Order

Nothing is written before every input is valid: the theme parsed, the wallpaper decoded, the pack installed, the pairing known.

1. **Journal.** Write the look as it is now (every row of §1, read from the platform, plus a copy of the current wallpaper image) and the theme about to be applied; sync it to disk. Enable the recovery receiver (§4.3).
2. **Wallpaper.** It is the slowest part, and SystemUI derives colour from it.
3. **Light or dark, and contrast.** Before the colour write, so there is one final palette to read back.
4. **Colour.** One setting write, always with the seed explicit: a preset seed with `color_source` `preset`, or the wallpaper's seed (computed by Themes with the platform's own `WallpaperColors` and `ColorScheme`) with `color_source` `home_wallpaper`. That recolours at once whether or not Themes is in the foreground, and still lets a later wallpaper change take over (§3.1).
5. **Shape and type.** One fabricated overlay, `dev.openbook.themes:theme`, registered and enabled in one transaction.
6. **The launcher:** shape, style or pack, per-app icons, names.
7. **Pointer and sound.**
8. **Close the journal** and disable the recovery receiver.

Apply runs from Themes's own screen.

### 4.2 Readback, and what a failure does

- **Each part is confirmed from the platform, not from the call returning** (§1, last column). For colour that is the resolved palette, which only changes once SystemUI has applied its overlays; the setting write returning proves nothing (§3.1).
- **A part has 5 s to read back.** After that it has failed.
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

Timed inside the privileged app, each part read back (C, S5):

| Apply | Total | Parts, ms after the first call |
|---|---|---|
| Wallpaper, wallpaper colour, mask and fonts, launcher shape (first run) | 530 ms | wallpaper 124, colour 175, overlay 319, launcher 530 |
| Wallpaper, preset colour, mask and fonts, launcher shape | 309 ms | 125, 227, 286, 309 |
| The same with another wallpaper | 371 ms | 138, 238, 359, 371 |
| Preset colour, mask and fonts, launcher shape (three runs) | 176, 197, 227 ms | colour 101 to 152, overlay 159 to 223 |

The parts reach the screen one after another, each process redrawing when its own change arrives. Nothing here measured frames, so this document makes no promise about what a person sees in between. ANAL-488 records the screen during an apply and says what it shows.

### 4.5 Changes made elsewhere

- **A change in Wallpaper & style or Settings becomes the current look.** When Themes opens, it reads every row of §1 from the platform and compares it with the last theme it applied. Any difference shows as an unsaved look, which can be saved as a theme.
- **Themes never writes on its own,** and recovery leaves a part alone when its value is neither the theme's nor the snapshot's (§4.3).
- **Ignored when comparing colour:** `_applied_timestamp` and `color_both`, and SystemUI dropping the seed after a wallpaper change (§3.1).
- **Shape has two homes.** The launcher's pick is the truth. The system mask in Themes's overlay is derived from it. If the person picks another shape in Wallpaper & style, Settings and notifications keep the old one until a theme is applied again; Themes shows that as part of the unsaved look.

## 5. Type

- **A pairing is four framework values:** `config_headlineFontFamily`, `config_headlineFontFamilyMedium`, `config_bodyFontFamily`, `config_bodyFontFamilyMedium`. It applies live and per user, and reverts live (C, §3.2).
- **Pairings are a fixed list compiled into Themes,** each naming four families that exist in the image. A theme file names a pairing; an unknown name is skipped with a note. ANAL-491 picks the list, from fonts already in the image.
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
| `/icon?component=…&size=…` | the chosen icon as a PNG, or not found when the app has none | n/a |
| `/icons_version` | the icon version; observers are notified when it changes | n/a |

Writes need what the provider asks today (`BIND_WALLPAPER` or `GRID_CONTROL`). `/icon` and `/icons_version` are open to system apps: an app's chosen icon is not a secret.

### 6.2 Outside the launcher: the decision (ANAL-490)

**A hook in the shared icon library. No overlays.**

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

- `colour.seed` is used when `source` is `seed`. `wallpaper` is `{"builtin": …}` or `{"image": "wallpaper.jpg"}`. Every part is optional; a missing part leaves that part of the look alone.
- **Unknown keys are ignored. A `format` newer than Themes knows is refused** with a message that says so.
- **Named, never carried:** fonts (a pairing's name), icon packs (a package name), sounds (a set's name). A missing one is skipped with a note.

**What the validator enforces, before anything is shown or applied:**

| Limit | Value |
|---|---|
| Archive | 32 MiB; 64 MiB unpacked; 256 entries; no entry above 100:1 compression |
| Entry names | exactly `theme.json`, `wallpaper.jpg`, `wallpaper.png`, `wallpaper.webp` or `icons/<64 hex>.png`. No directories, no `..`, no absolute paths, no links, no duplicates |
| `theme.json` | 256 KiB, UTF-8, strings up to 256 characters, 512 per-app icons |
| Wallpaper | JPEG, PNG or WebP by its content, 24 MiB, 8192 px a side |
| Icon | PNG by its content, 512 KiB, 1024 px a side; its name is its SHA-256 |
| Values | style, shape, pairing and sound set from the fixed lists; seed `#RRGGBB`; contrast -1 to 1; pointer values in the platform's ranges |

- Bounds are read before any image is decoded.
- **Nothing in the file reaches the platform verbatim.** The overlay's five strings come from the launcher's shape list and Themes's pairing list, never from the file. That matters because `CHANGE_OVERLAY_PACKAGES` would let Themes overlay any resource of most apps (C, §3.6): Themes registers exactly one overlay, on `android`, with those five values.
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

## 8. Who owns what

| State | Kept by | Written by | Read by |
|---|---|---|---|
| Themes, the journal, images of saved themes | Themes, in its credential-protected storage | Themes | Themes |
| Colour | SystemUI; the setting in SettingsProvider | Themes, Wallpaper & style | every process, as framework colours |
| Wallpaper | `WallpaperManagerService` | Themes, Wallpaper & style | n/a |
| Mask and fonts | `OverlayManagerService` (one overlay owned by Themes) | Themes | every process, as framework strings |
| Icon shape pick, style, pack, per-app icons, names | OpenBook Launcher | Themes and Wallpaper & style, through the provider | the launcher; SystemUI, Settings and the share sheet through `/icon` |
| Light or dark, contrast, pointer, sound | system services and settings | Themes, Settings | the framework |

**OpenBook Themes:** package `dev.openbook.themes`, module `OpenBookThemes`, in `/system_ext/priv-app`, source in `device/anybook/common/themes/`. Signed with the build's default key (AOSP's test key in previews, OpenBook's release key from 0.2), **not the platform key**: it parses files from outside, so it gets the permissions below and nothing a platform signature would add.

| Permission | Kind | For |
|---|---|---|
| `CHANGE_OVERLAY_PACKAGES` | privileged | registering and enabling its one overlay on `android` |
| `WRITE_SECURE_SETTINGS` | privileged | the theme setting, contrast, interface sounds |
| `BIND_WALLPAPER` | privileged | the launcher's provider, as Wallpaper & style holds it |
| `MODIFY_DAY_NIGHT_MODE` | privileged | light or dark |
| `READ_WALLPAPER_INTERNAL` | privileged | copying the current wallpaper into the journal, and into a saved look |
| `SET_WALLPAPER`, `SET_WALLPAPER_HINTS`, `WRITE_SETTINGS` | normal, preinstalled | wallpaper, pointer, default sounds |

- The five privileged ones go in `privapp-permissions-dev.openbook.themes.xml` in `/system_ext/etc/permissions`. All were granted that way in the VM with the allow-list enforced (C). `READ_WALLPAPER_INTERNAL` was granted but its call was not made (H: ANAL-488).
- **Not requested:** `INTERACT_ACROSS_USERS`, `UPDATE_FONTS`, `QUERY_ALL_PACKAGES`, `SET_WALLPAPER_COMPONENT`, `DUMP`.
- **No new SELinux rule.** Themes is an ordinary `priv_app`.

### 8.1 What still has to be confirmed on a `user` build

Every run here was on `userdebug`. ANAL-488 repeats these with the real package on a `user` build, SELinux enforcing, with no root and no shell grant:

| Conclusion | Rests on |
|---|---|
| Themes registers and enables its overlay on `android`, writes the theme setting, calls the launcher's provider, sets light or dark, contrast, pointer and wallpaper | the stand-in app on `userdebug` (S5) |
| No SELinux denial for Themes | the same; `userdebug` policy can allow more |
| What shape and fonts change on screen, and what needs a restart | root-shell overlays (S1); S5 repeated the overlay and the resolved values, and one screenshot, with the stand-in |
| Each colour style's palette and timing | a root shell (S3); S5 repeated one preset and both wallpaper cases with the stand-in |
| The wallpaper copy for the journal, the sound settings, the recovery receiver | not run: H |

S2a, S2b and S4 used root too, but they decide what the platform draws, not what Themes may call.

## 9. Users, and a fresh install

- **A theme is per user.** The setting, the wallpaper, the launcher's choices and the overlay's enabled state are all per user, and Themes runs as the user who opened it. It holds no cross-user permission.
- **What a second user's theme does not reach (H: ANAL-488 measures it):** SystemUI runs as the system user, so what SystemUI itself draws with the mask and the four font values (notification icons, window header names) follows the first user's theme. Colour is the exception: SystemUI applies each user's palette itself.
- **A fresh install looks exactly as it does today:** Folio light, circles, Google Sans, OpenBook's pointer and sounds. Themes has written nothing: no setting (it reads `null`), no overlay, no launcher pick (C for today's image, §2). Themes shows that look as Folio light, already current.
- **The built-in themes** are Folio, Bloom, Strata and Tide, each light and dark, from `assets/wallpapers/` and the seeds in `assets/wallpapers/monet.json`.

## 10. Budgets

| Budget | Value | From |
|---|---|---|
| An apply with no wallpaper change, every part read back | 1 s | 176 to 227 ms measured in the VM (§4.4) |
| An apply with a wallpaper | 2 s | 309 to 530 ms with a 1920×1080 bitmap; a 2880×1800 image was not measured |
| One part's readback before it counts as failed | 5 s | the slowest single readback seen, with the host swapping: 1.8 s (§3.1) |
| Added boot time | none measurable: the mean of three boots within 0.3 s of the same image without a theme | 5,874 ms with the overlay, 5,945 ms without, to the end of the boot animation; single boots ranged 5,580 to 6,172 ms |
| An icon lookup outside the launcher | 10 ms once bound; a surface waits 50 ms at most, then draws the app's own icon | provider calls took 1 to 5 ms, the first one 210 ms (§3.6); the limits are set here, not measured |
| The launcher's cold start with a 5,000-entry pack | 150 ms over the same build with no pack; the pack's index is parsed off the main thread and cached | set here, not measured: no pack code exists. ANAL-489 measures both |

Budgets hold on the VM used here. The G14 has not been measured.

## 11. Rules every issue keeps

- Permission dialogs, the biometric prompt, the package installer and device-admin screens always show an app's real icon.
- An icon pack never changes an app's name.
- Nothing weakens overlay policy, SELinux or verified boot. No new SELinux rule and no platform signature for Themes.
- Themes works on a `user` build with allow-listed permissions.
- A theme file is data, validated before use.
- Our own code and art. Icon packs are installed by the person and never shipped. A new font file is a licensing call for the owner.
- A fresh install looks exactly as it does today.
- Small hooks: our code beside AOSP's with one-line calls into it. Patch subjects start with `OPENBOOK:`.

## 12. Decisions

Each is C. The evidence is on ANAL-486, in the files named.

| # | Decision | Evidence |
|---|---|---|
| D1 | Colour goes through the platform's setting; Themes does not create colour overlays | `s3/s3-run2.txt`, `s5/s5-run3.txt` |
| D2 | The seed is always written explicitly, also for wallpaper colour | `s5/s5-wallpaper-background.txt` |
| D3 | Readback for colour is the resolved palette in the app's own context, never `Resources.getSystem()` and never the write returning | `s5/s5-run2.txt`, `s5/s5-run3.txt` |
| D4 | Shape and fonts are one fabricated overlay on `android`; the static overlay stays as it is | `s1/s1-log.txt` and its screenshots, `s5/s5-run2.txt` |
| D5 | Nothing restarts SystemUI or the launcher | `s1/s1-crash-check.txt` |
| D6 | Themes sets the launcher's pick and the system mask together | `s1/s1-log.txt`, screenshots `40` to `44` |
| D7 | Icons outside the launcher: a hook in `IconProvider` and three small ones; no overlays | `s2a/s2a-log.txt`, `s2a/ov-sec-uninstall.png`, `s2a/ov-sec-deviceadmin.png`, `s2b/s2b-log.txt` and its screenshots |
| D8 | The launcher holds the icon choices and serves chosen icons to other processes | `s5/s5-run2.txt` (provider timings), `s5/s5-run3.txt` (image overlays refused) |
| D9 | The biometric prompt's `IconProvider` call takes the original-icon path | `s2b/s2b-log.txt`; source |
| D10 | Font pairings change the four framework values; `variable-*` text stays in Google Sans Flex; no `FontManager` | `s1` screenshots `15`, `20`; `s4/s4-log.txt` and its screenshots |
| D11 | Themes is a privileged `/system_ext` app with the default key and five allow-listed permissions | `s5/s5-run2.txt`, `s5/s5-denials-and-crashes.txt` |
| D12 | Apply order: journal, wallpaper, mode and contrast, colour, overlay, launcher, pointer and sound | `s5/s5-run3.txt`; §3.1 |
| D13 | Recovery undoes an interrupted apply and leaves alone what someone else changed | design; `s5/s5-wallpaper-background.txt` shows undoing works from the background |
| D14 | No promise that the parts change at the same instant | `s5/s5-run3.txt` |
| D15 | Budgets as in §10 | `s5/s5-run3.txt`, `boot/boot-times.txt` |
| D16 | Google's `ThemeManagerService` is off; when it turns on, only the colour part of the applier changes | `s3/theme-service-absent.txt`, `s3/aconfig-*.txt` |

**When `ThemeManagerService` turns on.** `ThemeModule.java:59-70` swaps SystemUI's controller for the server's. Themes reaches colour through one small interface (write a seed, style and source; read the palette back). Today's implementation is the setting. A second one is written when a pin move turns the flag on, after reading what the service accepts. Nothing else in Themes knows which engine is live.
