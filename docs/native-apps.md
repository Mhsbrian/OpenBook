# Keeping apps on their x86_64 builds

OpenBook runs two kinds of app code: x86_64 directly, and arm64 through Digitalis, the translator
([`digitalis.md`](digitalis.md)). Translated code runs at roughly a third of native speed on integer work, and a
browser's ARM build spent 70–76% of its CPU time in the translator on the G14 (ANAL-378). So an app that
has an x86_64 build should run that build.

Whether it does depends on where the app came from. OpenBook lists both ABIs (`ro.product.cpu.abilist` is
`x86_64,arm64-v8a`), so a store may hand it either build.

## What each source installs

| Source | How it picks | What OpenBook gets |
|---|---|---|
| One APK that carries several ABIs (most F-Droid apps, "universal" downloads) | Android's package manager takes the first ABI of the device's list that the APK has | x86_64 |
| F-Droid's client, for an app published as one APK per ABI | The compatible build with the highest version code. A build is compatible if it has any ABI the device lists; the order of the list isn't used | x86_64 only if the app gives its x86_64 build the highest version code. Fennec (Firefox) doesn't, and by the index it is one of many (see below) |
| Aurora Store (Google Play) | It sends the device's ABI list, in order; Play chooses | The x86_64 split, for the two apps checked (VLC 3.7.2 and Firefox 160.0.1; Aurora Store 4.8.4, same emulator, 2026-11-29) |
| FFUpdater | The first ABI of the device's list that it knows a download for | x86_64 for Firefox (checked) and, by its source, the other apps it has x86_64 downloads for. ARM for the apps it only knows ARM builds of: Chromium, Fennec F-Droid, Thorium |
| A download named `arm64` | Nothing: it is the ARM build | ARM |

Google Play's rule for an app published as several APKs is the same as F-Droid's: the compatible APK with the
highest version code ([Multiple APK support](https://developer.android.com/google/play/publishing/multiple-apks),
read 2026-11-29). Apps published as bundles get splits for the device instead, as VLC and Firefox did.

## F-Droid's rule

Read from the client's source at tag `2.0.2` (`08f44471`); `master` of 2026-11-26 has the same code:

- **Compatible means any shared ABI.** `CompatibilityCheckerImpl.isNativeCodeCompatible`
  (`libs/index/src/androidMain/kotlin/org/fdroid/CompatibilityChecker.kt:44`) returns true as soon as one of
  `Build.SUPPORTED_ABIS` is in the build's list. It never ranks them.
- **The highest version code wins.** Versions are sorted by version code
  (`libs/database/src/main/java/org/fdroid/database/VersionDao.kt:212`), and `UpdateChecker.getUpdate`
  (`libs/index/src/androidMain/kotlin/org/fdroid/UpdateChecker.kt:104`) takes the first compatible one, for a new
  install and for an update alike.
- **Updates install without asking** when F-Droid installed the app: automatic updates are on by default, on Wi-Fi
  (`SettingsConstants.kt:31`, `SessionInstallManager.canDoAutoUpdate`).

What follows. The first two points were seen with F-Droid 2.0.2 on 2026-11-29, in the Android 17 desktop emulator,
which has the same ABI list as OpenBook; the third is from the source:

- A new install of Fennec gets its ARM build, because Fennec numbers its builds armeabi-v7a, x86_64, arm64-v8a
  (for 161.0.0: 1610000, 1610010, 1610020).
- The x86_64 build can be chosen by hand under **Versions**. F-Droid's next update replaces it with the ARM build
  of the new version, with no prompt.
- **Ignore this update** doesn't help (`UpdateChecker.kt:139`): it hides every build up to that version code, the
  x86_64 one included, and the next version offers the ARM build again.

**How many apps.** `native-builds.py --survey` applies this rule to an index. On f-droid.org's index of 2026-11-28, 475
apps publish their newest version as separate x86_64 and ARM builds, and for 118 of them the rule picks the ARM
build. That is computed from the index, not observed on a device: the survey leaves out the device's feature list,
installed signers and per-app settings, which the client also weighs. Fennec is the one that was installed and seen.

**No system setting changes this.** The client looks only at whether an ABI is in the list. The one lever on
OpenBook's side would be to drop `arm64-v8a` from the list, and then no ARM-only app would install at all. The
fix belongs in the client: among builds of one version, prefer the one for the device's first ABI.

## See which apps run translated

```bash
scripts/perf/app-perf.sh -a ADDR inventory OUT          # how every installed app runs (read-only)
curl -O https://f-droid.org/repo/index-v2.json          # about 75 MB
scripts/apps/native-builds.py --index index-v2.json OUT
scripts/apps/native-builds.py --index index-v2.json --survey     # every affected app in the index
```

`native-builds.py` applies F-Droid's rule on the host. For each app of the inventory it says how the app runs now,
which build F-Droid would install next, and which x86_64 build the index has:

| Result | Meaning |
|---|---|
| `native` | Runs as x86_64, and its next update does too |
| `native now; F-Droid's next update is the ARM build` | Leave it to F-Droid and it becomes translated. The row names the new version's x86_64 build |
| `native now; F-Droid offers this version's ARM build as an update` | The same, for the version already installed: its ARM build has the higher version code |
| `native now; the next version has no x86_64 build` | The app stopped publishing one |
| `translated; an x86_64 build exists` | The row names the build and its file |
| `translated; the index has no x86_64 build` | An ARM-only app. This is what the translator is for |
| `no native code` | Java or Kotlin only: nothing to translate |
| `not in this index` | Installed from somewhere else |

It leaves out two parts of the client's rule that the host can't know: the device's feature list, and the installed
app's signer (it assumes the index's preferred signer).

## Move an F-Droid app to its x86_64 build

1. On the app's page in F-Droid, open **Versions**, expand the rows of the newest version, and install the one whose
   **Architectures** line says `x86_64`.
   - If the ARM build of that version is already installed, its version code is higher and Android won't go down.
     Wait for the next version, or uninstall first (that removes the app's data). On a preview build, which is
     `userdebug`, `adb install -r -d FILE.apk` replaces it and keeps the data.
2. To keep it there, open the app's menu (⋮) and choose **Ignore all updates**. By the client's source, F-Droid
   then offers and installs no update for the app, and you update it yourself from **Versions**, choosing `x86_64`
   each time (this step hasn't been tried). Without it, F-Droid's automatic updates install the ARM build of the
   next version.

That is a poor trade for an app that needs prompt updates, such as a browser. Use a source that picks x86_64 by
itself instead.

## Firefox

- **Fennec F-Droid** is one of the affected apps: F-Droid installs and updates its ARM build.
- **Mozilla's Firefox** (`org.mozilla.firefox`) arrived as x86_64 from both sources checked in the same emulator on
  2026-11-29:
  - **Aurora Store** 4.8.4, anonymous account: Firefox 160.0.1 with the `config.x86_64` split.
  - **FFUpdater** 81.0.0 ("Firefox Browser"): Firefox 161.0 from
    `archive.mozilla.org/pub/fenix/releases/161.0/android/fenix-161.0-android-x86_64/`. FFUpdater's last commit
    is from 2026-06-27, and its tracker has an open notice that it is no longer maintained (#789).
- It is a different app from Fennec, signed by Mozilla, so it doesn't take over Fennec's tabs and logins. Firefox
  Sync carries them across.

## Chromium

The desktop build of Chromium for Android on x86_64 exists only as Google's snapshot builds, in the
`AndroidDesktop_x64` folder of the `chromium-browser-snapshots` bucket. No store carries them, and snapshot builds
don't update themselves. They are development builds of Chromium's main branch: unbranded, with no stable channel.

Two ways to end up on ARM again:
- repositories that republish `AndroidDesktop_arm64` snapshots: every build there is ARM;
- FFUpdater's "Chromium" entry: it knows only the ARM phone builds, which are signed with the same key, so it
  would replace an x86_64 Chromium with an ARM one.

**Update over adb**, from another computer:

```bash
scripts/apps/chromium-desktop.py update -s SERIAL DIR --keep
```

- It downloads only `ChromePublic.apk` from the newest snapshot (about 180 MiB of the 490 MiB archive) into `DIR`.
- Before anything is installed it checks the zip's CRC, the package name, that the APK's only native code is
  x86_64, and that its signing certificate is the one Chromium's snapshots use. It reads the certificate; Android
  verifies the signature when it installs.
- It installs with `adb install -r`, which keeps the app's data. Android itself refuses an APK signed by another
  key or older than the installed one.
- `--keep` pulls every installed APK into `DIR` first and compares each copy's SHA-256 with the device's file.
  Going back to it is a downgrade, which only a preview (`userdebug`) build allows, and a profile the newer build
  has opened may not open in the older one.
- It won't run while Chromium is running, because the install would close it.
- A device answer that fails or can't be read stops it before the install. It is never taken for "not running" or
  "nothing to keep".
- It doesn't back up Chromium's profile, and it doesn't watch whether someone is using the laptop.
- An ARM Chromium is moved to x86_64 the same way: the x86_64 build of a newer snapshot has a higher version code.
- Snapshots that follow each other closely share a version code. When the device already has it, the tool
  installs nothing.

For a first install: `scripts/apps/chromium-desktop.py fetch DIR`, then `adb install DIR/ChromePublic-x64-N.apk`.

**On the laptop itself**, without another computer (the same files; not tried on OpenBook yet): open
`https://storage.googleapis.com/chromium-browser-snapshots/AndroidDesktop_x64/LAST_CHANGE` to get the newest
revision `N`, download `…/AndroidDesktop_x64/N/chrome-android-desktop.zip`, extract it in Files, and open
`apks/ChromePublic.apk`. Android applies the same two refusals.
