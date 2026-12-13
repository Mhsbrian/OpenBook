<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.jpg">
  <img src="assets/readme/hero-light.jpg" alt="OpenBook: the Googlebook experience, open and on the laptop you already own" width="100%">
</picture>

<br>

[![Latest release: 0.1.0-preview.4](https://img.shields.io/badge/release-0.1.0--preview.4-8A5CF0?style=flat-square)](https://github.com/Mhsbrian/OpenBook/releases/tag/v0.1.0-preview.4) [![Developer preview](https://img.shields.io/badge/status-developer_preview-F2A93B?style=flat-square)](#where-it-stands) [![Android 17 desktop](https://img.shields.io/badge/Android_17-desktop-3DDC84?style=flat-square&logo=android&logoColor=white)](docs/aosp-desktop.md) [![Kernel: GKI 6.18](https://img.shields.io/badge/kernel-GKI_6.18-4355B9?style=flat-square&logo=linux&logoColor=white)](docs/kernel.md) [![Radeon: Mesa RADV](https://img.shields.io/badge/Radeon-Mesa_RADV-ED1C24?style=flat-square&logo=amd&logoColor=white)](docs/graphics-amd.md) [![NVIDIA: open driver and NVK](https://img.shields.io/badge/NVIDIA-open_driver_·_NVK-76B900?style=flat-square&logo=nvidia&logoColor=white)](docs/nvk-openbook.md) [![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-1B1B21?style=flat-square)](LICENSE)

**[Where it stands](#where-it-stands)** · **[Features](#features)** · **[Hardware](#hardware)** · **[Quire](#quire)** · **[Install](#install)** · **[Build](#build-it)** · **[Docs](#documentation)**

</div>

<br>

**OpenBook** is an open operating system for x86_64 laptops that brings the Googlebook desktop experience to machines
Google doesn't make. It is Android 17 in its desktop form: apps in resizable windows, a taskbar, and a launcher made
for a keyboard and touchpad. It is built from public AOSP source, Google's GKI kernel and open drivers, with no Google
apps or images inside. The first target is the ASUS ROG Zephyrus G14 (2025), with an AMD Ryzen AI 9 HX 370, a Radeon
890M and an NVIDIA RTX 5070 Ti Laptop GPU. Intel and other AMD laptops come later.

## Where it stands

> [!IMPORTANT]
> **OpenBook is a developer preview.** Releases are `userdebug` builds signed with AOSP's public test keys. Install
> one only on a laptop that holds nothing you need.

**Latest release: [0.1.0-preview.4](https://github.com/Mhsbrian/OpenBook/releases/tag/v0.1.0-preview.4)** (2026-12-02),
for the G14, with the theme engine's first stage. Its image passed the release tests in virtual machines: the live
stick (40/40 checks), installing to a disk (13/13), updating from preview.3 with rollback (33/33), and a smoke test of
Themes and an icon pack. It had no test on the G14 itself, an exception the owner approved for this release: its
kernel, Radeon driver and NVIDIA firmware are byte-identical to preview.3's, which a build with the same parts showed
on the G14. [Install it →](#install)

- **Shown on the G14:** the Android desktop with SELinux enforcing. OpenBook Launcher's taskbar, All Apps, menus and
  Overview. Apps on the NVIDIA GPU through OpenBook NVK, with the GPU powered off when idle. ARM64 apps running
  translated. Wi-Fi, Bluetooth audio, touchpad, keyboard, lid sleep, speakers and battery. A whole-disk install to the
  internal drive, and A/B updates pushed over Wi-Fi that kept apps and data.
- **Shown in a VM only:** most of the launcher's individual features, the first-run setup, installing alongside
  Windows, automatic rollback, the translation cache, WebAssembly in translated browsers, Quire's setup wizard, and
  the theme engine: OpenBook Themes and icon packs.
- **Not working yet:** the deepest sleep state (S0i3). A real switch between the Eco and Hybrid graphics modes. Heavy
  Vulkan stress on the RTX, which can still hit driver errors. The NVIDIA GPU driving the panel or HDMI. Quire's
  agents on a published image, which needs OpenBook's Linux image (not released yet).

The G14 evidence for hardware comes mostly from OpenBook builds of October and early November 2026. Nothing merged
after 2026-11-09 has been checked on the G14 yet; each row below says where it was shown (host, VM or G14).

**Next:** 0.1.0-preview.5 is being prepared. It is a candidate, not a release yet, and will carry the work marked
*on `main`* below: a basic display for PCs OpenBook has no graphics driver for, Radeon firmware and network drivers
for other AMD laptops, and a plainer installer. No PC other than the G14 has started OpenBook, so for other PCs this
is what the image carries, not what is known to work.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/desktop-dark.jpg">
  <img src="assets/readme/desktop-light.jpg" alt="OpenBook's desktop: Settings and Files open as windows, with OpenBook Launcher's All Apps panel open above the taskbar" width="100%">
</picture>

<sub>A real, unedited capture from 2026-12-01: OpenBook build <code>20261106.393</code> running in a Cuttlefish VM
with software rendering, with Settings and Files in windows and OpenBook Launcher's All Apps panel open. Its launcher
and desktop configuration are the ones <code>main</code> builds today. The light and dark captures were taken one
after the other, with OpenBook's Folio wallpaper in each.</sub>

## Features

Each feature carries its state and where it was shown to work.

- **Released:** in the published releases since 0.1.0-preview.2. *(preview.3)* and *(preview.4)* mark what first shipped
  in those releases.
- **On `main`:** merged since preview.4, in no release yet.
- **In progress** and **Planned:** not built, or not finished. Nothing here is described as working until it is.
- **Shown on:** the G14, a VM, or not yet. A VM result is not a hardware result.

### Desktop and launcher

| Feature | State | Shown on |
|---|---|---|
| Apps in freeform, resizable windows, a pinned taskbar and a desktop status bar | Released | G14 |
| Boots to the desktop with SELinux enforcing | Released | G14 |
| The 120 Hz panel: the desktop drew at 120 fps with no missed frames | Released | G14, measured once with a test build of the composer (2026-10-18) |
| **OpenBook Launcher**, a fork of AOSP's Launcher3: a glass taskbar with each app's state, All Apps as a centred glass panel, one glass menu, and Overview for desks | Released *(preview.3)* | G14 (each part opens and draws); details in a VM |
| Click a taskbar icon to minimize, middle-click for a new window, Meta+1 to Meta+9, drag a pin off to remove it, type on the desktop to search | Released *(preview.3)* | VM |
| New apps stay off the desktop (a setting turns this back on) | Released *(preview.3)* | VM |
| A four-finger swipe moves between desks; the two-finger swipe up for All Apps follows the fingers | Released *(preview.4)* | G14, as a test build |

### Look and sound

| Feature | State | Shown on |
|---|---|---|
| Google Sans, circular icons and background blur | Released | G14 |
| 84 of the desktop flags Googlebook turns on, such as window shadows, cascading windows and Quick Settings tooltips | Released | G14 (flag state); the effects in a VM |
| A clean desktop: no search bar, no desktop icons, a short set of pinned apps | Released | VM |
| OpenBook's wallpapers (Folio, Bloom, Strata and Tide, each light and dark) and boot animation | Released | G14 |
| OpenBook's ringtone, notification, alarm and UI sounds, and quiet-by-default touch sounds | Released | G14 (set as defaults); VM |
| OpenBook's pointer: 20 shapes that keep Android's colour and size settings | Released | VM |
| Wallpaper & style › Icons: Style (Default or Minimal), Shape and Names, as on Googlebook, on every launcher surface | Released *(preview.4)* | VM |
| **OpenBook Themes:** pick, edit and apply a whole look (wallpaper, light or dark, colour, contrast, app icons, pointer, sounds) from four built-in themes, with a live launcher preview and Undo. An apply cut short is finished or rolled back at the next start ([design](docs/themes-design.md)) | Released *(preview.4)* | VM: `userdebug` and `user` builds |
| Icon packs you install, and any one app's icon, on the taskbar, All Apps, the desktop, Overview and Alt-Tab. OpenBook ships no packs | Released *(preview.4)* | VM |
| The icon you chose for an app (from an icon pack, or your own picture) in window headers, the splash screen, notifications, Settings and the share sheet, not only in the launcher. The package installer, permission dialogs, the device-admin screen and the biometric prompt keep an app's real icon ([design](docs/theme-engine.md)) | On `main` | VM |
| Font pairings, theme files, day-and-night themes and a theme from any picture ([design](docs/theme-engine.md)) | Planned | not yet |

### Setup

| Feature | State | Shown on |
|---|---|---|
| A nine-page first-run setup with no account: language, keyboard, internet, time, name and lock | Released | VM, including preview.3's own image |
| Skip setup, and no setup on the live stick | Released | VM |

### Graphics

| Feature | State | Shown on |
|---|---|---|
| **Radeon 890M:** the desktop renders through ANGLE on Mesa's RADV, with minigbm and drm_hwcomposer | Released | G14 |
| Radeon conformance: Vulkan 1.4 passes 45,220 dEQP cases with 5 failures; OpenGL ES on ANGLE had 0 failures on the earlier Vulkan 1.1 build | Released | G14 (2026-10-17) |
| **NVIDIA RTX 5070 Ti:** NVIDIA's open kernel driver 615.78.08 and its GSP firmware | Released | G14 |
| The RTX powers off when idle and wakes when an app needs it | Released | G14 |
| The RTX stays off through sleep | Released | G14, on the sibling image only |
| **Apps on the RTX:** OpenBook NVK, a Vulkan driver on NVIDIA's open driver, with OpenGL ES through ANGLE | Released *(preview.3)* | G14: glmark2 `build` at 2,562 fps and a Vulkan n-body demo at 351.6 fps |
| "NVIDIA GPU for apps" on or off, and a GPU choice for each app, in OpenBook Graphics | Released *(preview.3)* | G14, on a build before preview.3 |
| NVK fixes: no more 630 ms frees under contention, safer test teardown | Released *(preview.4)* | G14, as a test copy |
| The RTX stays stable under heavy multi-context Vulkan stress | In progress | fails on the G14 |
| Apps on the RTX start as fast as on the Radeon (today about 2.6 s against 0.16 s, while the GPU wakes) | Planned | not yet |
| Switching between the Eco and Hybrid graphics modes. The switcher ships with firmware writes off | In progress | VM, against a simulated firmware |
| Ultimate mode (the RTX drives the panel) and HDMI output, which is wired to the RTX | Planned | not yet |
| **A basic display on a PC without a supported GPU** (only NVIDIA or Intel graphics): the desktop, setup and the installer drawn in software on the firmware's picture, with the GPU unused | On `main` | VM, with a display adapter the image has no driver for. No such PC yet |
| On a desktop PC with the monitor on such a card and a Radeon in the processor, the basic display follows the screen, and OpenBook Graphics names the better option | On `main` | VM |
| **Radeon firmware for Ryzen laptops back to Ryzen 2000,** so the Radeon driver can start on them | On `main` | not yet: files checked against linux-firmware, no such laptop run |
| Drivers and firmware for other laptops' Intel, Qualcomm and Realtek Wi-Fi, Realtek and USB Ethernet, and PS/2 touchpads, each loaded only where the device is ([the table](docs/HARDWARE.md#network-cards-and-pointers-of-other-laptops)) | On `main` | VM: the loading only. No such card run |

Known limits on the Radeon: one dEQP case that renders into an Android hardware buffer gives a wrong image, and a GPU
hang resets the whole GPU and restarts the UI.

### ARM apps

| Feature | State | Shown on |
|---|---|---|
| ARM64 Android apps run through **Digitalis**, an open translator built from source | Released | G14: six apps on preview.3's build. VM: 14 of 16 ARM-only test apps (2026-10-17) |
| Speed on the G14: about 0.37× native on CoreMark; Lichess starts 3.4× slower; a GPU-bound game runs at 0.95× | Released *(preview.3)* | G14 |
| ARM64 Chromium runs without stalling other apps' launches. It is slow. On the G14, before preview.4, WebAssembly crashed it (the fix is in the next row) | Released | G14 |
| WebAssembly in translated browsers | Released *(preview.4)* | VM |
| Lower translator overhead: faster byte shuffles, cheaper JIT memory mapping, fewer wasted optimizer runs | Released *(preview.4)* | G14, as test builds. App start-up didn't get faster |
| A per-app translation cache that keeps translated code between launches. Off by default | Released *(preview.4)* | VM only. No gain measured on a device |
| 32-bit ARM (armeabi-v7a) apps | Not supported: Digitalis translates arm64 only | — |

Developer tools in this repository (not in the image): a host script that finds installed apps with an x86_64 build available on F-Droid, an
updater that keeps Chromium on its x86_64 snapshot builds, and app-performance tooling over adb
([`docs/native-apps.md`](docs/native-apps.md), [`docs/app-performance.md`](docs/app-performance.md)).

### Google apps

OpenBook ships no Google software. Two options are built in:

| Feature | State | Shown on |
|---|---|---|
| **microG**, as an optional add-on: the image has the signature-spoofing patch and the installer switch, not microG itself | Released | G14, installed over adb on a pre-release build; the installer switch in a VM |
| Install a Google apps package you provide, at install time. Any A/B update removes it | Released | VM, with stand-in packages |

### Quire agents

Quire is OpenBook's agent layer: the AI coding agents you already use, built into the OS. More [below](#quire).

| Feature | State | Shown on |
|---|---|---|
| Shake the pointer or press Meta+Space, and a note opens beside the pointer | Released | G14, on test builds (2026-10-19) |
| Works with coding agents over the open Agent Client Protocol: Claude Code, opencode, GitHub Copilot CLI, Cursor Agent, Kimi Code and others | Released | Development host. On the G14, opencode |
| Agents get 37 OS tools over MCP: open apps, change settings, read the screen, move windows | Released | G14, on a test build; VM |
| The agent uses an app on a separate display that the note mirrors live, with Pause, Take over and Stop | Released | G14, on a test build |
| It asks before anything destructive, and every changed setting has an Undo | Released | VM |
| Private by default: nothing goes to an agent until you connect one, and secure windows stay dark | Released | VM; the consent dialog on the G14 |
| Setup wizard: readies the Linux environment, installs the agents you pick (opencode's free model needs no account), signs them in and tries one | Released *(preview.4)* | VM. On the G14 it couldn't reach the Linux environment, which ran Google's image |
| The wizard spots a Linux environment without Quire's helper and shows the fix; it explains a pasted sign-in code that did nothing | Released *(preview.4)* | VM |
| Voice: hold to talk, with on-device speech to text | Planned | not yet |
| Use your agents from a second computer ([design](docs/quire-pairing.md)) | Planned | not yet |

> [!NOTE]
> Quire's agents run in OpenBook's own Linux image, which carries its helper, `quired`. No release includes that image
> yet, so on a published preview Quire finds no agent unless the image is installed from a build host
> ([`docs/quire-setup.md`](docs/quire-setup.md)).

### Linux environment

| Feature | State | Shown on |
|---|---|---|
| Android's Linux environment: the Terminal app's Debian VM, on AVF over plain KVM. Off by default, in Developer options; it needs virtualization (SVM) on in the firmware | Released | G14 |
| OpenBook's own Linux image with `quired`, so Quire's agents work out of the box | Planned | VM; on the G14 from a build host |
| `quired` updates itself inside the Linux environment and keeps its files | Released *(preview.4)* | VM |

### Install and updates

| Feature | State | Shown on |
|---|---|---|
| A live session from a USB stick that leaves the laptop untouched | Released | VM: preview.4's stick, 40/40 checks. G14: development sticks |
| "OpenBook - show boot messages" on the stick: the kernel's messages on the screen, with the reason when no picture can be drawn | On `main` | VM |
| An install wizard that names the disk and lists what is on it before it erases anything | Released | G14, from a development stick; VM |
| The wizard in five screens: no language or hardware-check screen and no typed disk name. It refuses a disk only when OpenBook does not fit on it (about 18 GB), and a whole-disk install is no longer refused on a low battery | On `main` | VM |
| Install on a whole disk | Released | G14 (2026-10-18) |
| Install alongside Windows. The public beta's stick will offer only a whole-disk install and the live session | Released | VM |
| Survives a power cut at any of six points during the install, and adds its own firmware boot entry | Released | VM |
| A/B updates into the spare slot that keep apps, settings and files | Released | G14: four updates, pushed over Wi-Fi from a build host |
| A slot that fails to boot three times rolls back by itself, and an interrupted update resumes | Released | VM: preview.4 updated from preview.3, 33/33 checks |
| adb asks before it lets a computer in | Released | VM |

Updates are pushed from a build host over adb today ([`docs/adb-debug.md`](docs/adb-debug.md)). There is no update
server yet, and the G14 has only taken test builds this way.

## Hardware

**ASUS ROG Zephyrus G14 (2025, GA403WR):** Ryzen AI 9 HX 370 (Zen 5), Radeon 890M, NVIDIA RTX 5070 Ti Laptop GPU,
MediaTek MT7925 Wi-Fi and Bluetooth, and a 2880×1800 120 Hz OLED panel.

| Component | On the G14 | Not yet, or not shown |
|---|---|---|
| Radeon 890M (gfx1150) | ✅ Drives the panel at 120 Hz; renders the desktop | Rendering into Android hardware buffers; recovery from a GPU hang |
| RTX 5070 Ti Laptop (GB205) | ✅ Runs apps through OpenBook NVK; powers off when idle | Errors under heavy Vulkan stress; Ultimate mode; HDMI |
| Wi-Fi (MT7925) | ✅ Internet over 5 GHz at 160 MHz | Only Wi-Fi 6 links were shown; no throughput test |
| Bluetooth (MT7925) | ✅ Pairs; A2DP audio streams under SELinux enforcing | Reconnecting after a dropped link |
| Touchpad and keyboard | ✅ Work | Occasional phantom input bursts, cause unknown. Reports of broken tap-and-drag weren't reproduced |
| Lid and sleep | ✅ Closing the lid sleeps; opening it wakes. amd-pstate-epp follows the workload | The deepest idle state (S0i3) |
| Speakers and microphone | ✅ Work through ALSA; Android audio plays on the speakers and over Bluetooth | The headphone jack |
| Battery | ✅ Charge and health reach Android | — |
| USB-C and USB4 | 🧪 Detected by the kernel | No data, display or charging test |
| XDNA 2 NPU | 🧪 Detected (`accel0`) | Nothing in Android uses it yet |
| Webcam (UVC) | 🧪 The camera provider is in the image | Works on the sibling image; not checked on OpenBook |

Most rows come from OpenBook builds of 2026-10-16 to 10-19 and haven't been repeated on a release image. The driver
and firmware map is in [`docs/HARDWARE.md`](docs/HARDWARE.md). **Other laptops:** run
[`scripts/hw-inventory.sh`](scripts/hw-inventory.sh). Apart from installing the read-only tools it uses (`--no-install`
skips that), it changes nothing. It redacts serial numbers, and its output is how we plan support for a new machine.
On 0.1.0-preview.4 a PC without a Radeon GPU, such as one whose only GPU is NVIDIA, shows no picture. On `main`, for
the next release, it gets a basic display drawn in software, with its GPU unused. So does a desktop whose monitor is
on such a card: connect it to the motherboard's video output for the Radeon in the processor
([known issues](docs/INSTALL.md#8-known-issues)). For other AMD laptops, [`docs/HARDWARE.md`](docs/HARDWARE.md) lists
the chips and network cards the image has firmware and drivers for, and says that none but the G14's has been run.

## Quire

**Quire puts the AI agents you already use into the OS.** Call it from anywhere, ask in plain words, and the agent does
the work on your laptop where you can watch it. Quire works with any agent that speaks the open Agent Client
Protocol, and gives it the laptop's tools over MCP.

<table>
<tr>
<td width="50%" valign="top"><img src="assets/readme/quire-ask.jpg" alt="Quire's note in dark glass: opencode, running in the laptop's Linux environment, was asked to turn on dark theme; the note shows one step done, the setting changed from Off to On with an undo button, and the answer 'Dark theme is on.'"><br><sub><b>Ask in plain words.</b> Shake the pointer or press Meta+Space, and the note opens beside the pointer. Here opencode, running on the laptop, turns on dark theme.</sub></td>
<td width="50%" valign="top"><img src="assets/readme/quire-mirror.jpg" alt="Quire's note expanded into a live mirror of Settings, with the agent's steps ticking below (Opened Settings, Opened Display, Tapping Dark theme) and Stop, Pause and Take over buttons"><br><sub><b>It works in plain sight.</b> To use an app, the agent opens it on a separate display that the note mirrors live, ticking off each step. Pause, take over or stop at any time.</sub></td>
</tr>
<tr>
<td width="50%" valign="top"><img src="assets/readme/quire-confirm.jpg" alt="Quire asking 'Delete notes-old.txt?' with the file's details, the warning that deleted files can't be brought back, and Keep it and Delete buttons"><br><sub><b>It asks before anything destructive.</b> Deleting, uninstalling, sending, paying, and developer or adb settings wait for you. Don't allow means nothing happens.</sub></td>
<td width="50%" valign="top"><img src="assets/readme/quire-undo.jpg" alt="Quire's list of three changed settings, Battery Saver, Dark theme and Text size, each with its old and new value and an undo button"><br><sub><b>Every change has an Undo.</b> Each setting the agent changes is listed with its old and new value. Undo it with one click, or say "undo that".</sub></td>
</tr>
</table>

<sub>Real screenshots of OpenBook's G14 image running in QEMU on 2026-10-19, cropped to the note: the live mirror from
the test build that first put Quire on the laptop, the other three from the build that added the glass-and-ink note.</sub>

Try it: [`docs/quire-howto.md`](docs/quire-howto.md). How it works: [`docs/quire.md`](docs/quire.md). The note's
design: [`docs/quire-design.md`](docs/quire-design.md). Setup: [`docs/quire-setup.md`](docs/quire-setup.md).

## How it works

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ Apps: x86_64 Android apps, and ARM64 apps translated by Digitalis            │
├──────────────────────────────────────────────────────────────────────────────┤
│ Android 17 desktop (public AOSP)                                             │
│   OpenBook Launcher · freeform windows · taskbar · Quire, agents in the OS   │
│   Graphics: Mesa RADV (Radeon) · OpenBook NVK (RTX) · ANGLE · minigbm · HWC  │
├──────────────────────────────────────────────────────────────────────────────┤
│ Google GKI 6.18, rebuilt from source                                         │
│   OpenBook vendor modules (AMD, NVIDIA's open driver)                        │
│   linux-firmware subset · NVIDIA GSP firmware                                │
├──────────────────────────────────────────────────────────────────────────────┤
│ UEFI · systemd-boot · A/B slots · AVB (orange, test keys)                    │
├──────────────────────────────────────────────────────────────────────────────┤
│ Ryzen AI 300 laptop: Radeon 890M + RTX 50 Laptop GPU                         │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **Kernel:** Google's GKI 6.18 rebuilt from source, plus vendor modules built against its interface. NVIDIA's driver
  needs a wider vendor symbol list (61 symbols, no existing export changed) and one owner-approved exception to
  Google's symbol denylist, so the RTX can power off when idle ([`docs/kernel.md`](docs/kernel.md),
  [`docs/nvidia-open.md`](docs/nvidia-open.md)).
- **Graphics:** Mesa's RADV for the Radeon, built for Android with ACO and no LLVM, and ANGLE for OpenGL ES. A
  boot-time probe pins the composer and allocator to the GPU that drives the panel. Apps on the RTX get OpenBook NVK
  as an updatable graphics driver (`org.openbook.nvk`) ([`docs/graphics-amd.md`](docs/graphics-amd.md),
  [`docs/nvk-openbook.md`](docs/nvk-openbook.md)).
- **Desktop:** a reusable `device/anybook/common/desktop` configuration based on Google's AOSP Desktop image, with
  OpenBook Launcher and the Googlebook look on top ([`docs/aosp-desktop.md`](docs/aosp-desktop.md),
  [`docs/googlebook-ui.md`](docs/googlebook-ui.md), [`docs/launcher-design.md`](docs/launcher-design.md)).
- **Boot and updates:** a raw GPT image with systemd-boot and A/B slots. `openbook-bootsync` keeps the boot menu in
  step with the slots, so a failed update rolls back by itself ([`docs/installer.md`](docs/installer.md),
  [`docs/adb-debug.md`](docs/adb-debug.md)).
- **Shared with the sibling track:** `kernel/` and most of `device/` are the same as in the sibling image built on
  Google's Googlebook OS. A fix made for one goes to the other.

## Install

> [!WARNING]
> Installing to a whole disk erases it. Use a laptop with nothing on it you need, and keep Secure Boot off: the
> stick's loader isn't signed for it yet.

1. Download the image, `SHA256SUMS` and `SHA256SUMS.sig` from the
   [latest release](https://github.com/Mhsbrian/OpenBook/releases/tag/v0.1.0-preview.4), or through
   [openbook.page](https://openbook.page).
2. Check them against OpenBook's release key (`keys/allowed_signers` in this repository):
   ```bash
   ssh-keygen -Y verify -f allowed_signers -I release@openbook.page -n openbook-release -s SHA256SUMS.sig < SHA256SUMS
   sha256sum -c --ignore-missing SHA256SUMS
   ```
3. Write the image to a USB stick of 4 GB or more, boot the PC from it through the firmware's boot menu (on the G14,
   hold **Esc** at power-on), and try OpenBook live. The installer offers to install it from there.

Every step, what you need and the known issues: [`docs/INSTALL.md`](docs/INSTALL.md). Each release also carries
the complete source of its GPL and LGPL parts, with the scripts that built them.

<details>
<summary><b>The installer's design</b></summary>
<br>

<img src="assets/readme/installer/confirm.png" alt="OpenBook installer design: the Confirm screen names the disk and shows what is on it before anything is erased" width="100%">

<sub><b>A design render, not a screenshot.</b> A high-fidelity render (Material 3 Expressive) of the installer's Confirm
screen, with a sample disk. The installer is an Android app in the live session. Full set and rationale:
<a href="assets/readme/installer/gallery.png">gallery</a> · <a href="docs/installer.md"><code>docs/installer.md</code></a>.</sub>

</details>

## Build it

**Needs:** Linux x86_64 with KVM and Docker, but no root. Plan for about 64 GB of RAM (an Android build peaks around
41 GiB), about 600 GB of disk, and a Radeon or NVIDIA GPU for accelerated VM graphics.

```bash
git clone https://github.com/Mhsbrian/OpenBook && cd OpenBook

# 1 · Android 17 sources (pinned android-latest-release) and the build container
docker build -t anybook-aosp -f tools/Dockerfile.aosp \
  --build-arg UID=$(id -u) --build-arg GID=$(id -g) tools/
scripts/aosp-docker.sh -d anybook-aosp-sync /repo/scripts/aosp-sync.sh all
docker wait anybook-aosp-sync

# 2 · Mesa for Android (RADV and radeonsi), staged into the tree
docker build -t anybook-mesa-android -f tools/Dockerfile.mesa-android tools/
scripts/mesa-android-build.sh fetch deps setup build install verify -- upstream
scripts/graphics-amd-stage-mesa.sh

# 3 · Build the OpenBook desktop product and boot it in a VM on your GPU
AOSP_JOBS=32 scripts/aosp-docker.sh -d anybook-aosp-build \
  /repo/scripts/aosp-build.sh anybook_cf_x86_64_pc-cp2a-userdebug
docker wait anybook-aosp-build
docker build -t anybook-cuttlefish -f tools/Dockerfile.cuttlefish tools/
CF_GPU=amd CF_GPU_MODE=gfxstream_guest_angle CF_DEVICE=anybook_vsoc_x86_64 \
  scripts/cf-boot.sh
```

**The G14 image** takes more steps: the kernel with NVIDIA's open driver, NVIDIA's GSP firmware checked against its
pin, OpenBook NVK, the G14 product and a USB disk image. They are in [`docs/BUILD.md`](docs/BUILD.md)
([Kernel](docs/BUILD.md#kernel), [NVK](docs/BUILD.md#nvk-the-nvidia-driver-for-apps),
[The G14 product](docs/BUILD.md#the-g14-product)). **Known gap:** the NVK step runs in a build image
(`anybook-mesa-android-rust`) whose Rust and LLVM toolchain recipe isn't in this repository yet, so a G14 build from a
clean checkout is incomplete until it is. Staging refuses NVIDIA's driver without its firmware, and NVIDIA's
licence goes next to any image you share ([`docs/nvidia-open.md`](docs/nvidia-open.md)). Writing a stick is always a
separate step you take yourself.

<details>
<summary><b>Try the hardware check on your own laptop</b></summary>
<br>

`scripts/installer/make-hwcheck-stick.sh` builds `openbook-hwcheck-<date>.img`. Write it to a USB stick and boot from
it. It loads OpenBook's kernel, drivers and firmware, writes a report and the kernel log to the stick, and powers off.
**It never writes to the laptop's disks.** The script only creates image files. Details are in
[`docs/installer.md`](docs/installer.md) §2.7.

</details>

## Documentation

All docs, grouped by purpose: [`docs/README.md`](docs/README.md).

| Area | Docs |
|---|---|
| **Start here** | [`STATUS`](docs/STATUS.md) · [`PLAN`](docs/PLAN.md) · [`CHANGELOG`](CHANGELOG.md) · [`CONTRIBUTING`](CONTRIBUTING.md) |
| **Install and use** | [`INSTALL`](docs/INSTALL.md) · [`setup`](docs/setup.md) · [`gapps`](docs/gapps.md) · [`quire-howto`](docs/quire-howto.md) · [`native-apps`](docs/native-apps.md) · [`adb-debug`](docs/adb-debug.md) |
| **Build and release** | [`BUILD`](docs/BUILD.md) · [`aosp-build`](docs/aosp-build.md) · [`kernel`](docs/kernel.md) · [`mesa`](docs/mesa.md) · [`RELEASE`](docs/RELEASE.md) · [`tests`](tests/README.md) |
| **Architecture** | [`HARDWARE`](docs/HARDWARE.md) · [`g14-product`](docs/g14-product.md) · [`graphics-amd`](docs/graphics-amd.md) · [`nvidia-open`](docs/nvidia-open.md) · [`nvk-openbook`](docs/nvk-openbook.md) · [`nvidia-graphics-modes`](docs/nvidia-graphics-modes.md) · [`power-input`](docs/power-input.md) · [`installer`](docs/installer.md) · [`digitalis`](docs/digitalis.md) · [`COMPAT-MATRIX`](docs/COMPAT-MATRIX.md) · [`quire`](docs/quire.md) |
| **Design** | [`launcher-design`](docs/launcher-design.md) · [`quire-design`](docs/quire-design.md) · [`quire-setup`](docs/quire-setup.md) · [`theme-engine`](docs/theme-engine.md) · [`themes-design`](docs/themes-design.md) · [`installer design`](docs/installer-design/index.html) |

<details>
<summary><b>Repository layout</b></summary>

```text
device/anybook/   AOSP device tree: desktop config, AMD graphics, NVK, graphics modes, G14 and VM products
kernel/           kernel patches, vendor-module builds (AMD, NVIDIA), G14 module lists, firmware pins
aosp/patches/     patches to AOSP projects, and the pin of OpenBook Launcher
manifests/        source pins: the AOSP revision pin, kernel and Digitalis manifests
mesa/             Mesa patches and the Android build of RADV, radeonsi and NVK
scripts/          build, image, installer, release and inventory tools; VM test harnesses
tests/            fast host tests (tests/run.sh, run by CI)
tools/            toolbox Dockerfiles
assets/           brand mark, wallpapers, boot animation, sounds, pointer, README art and their sources
quire/            Quire's harness host (quired) and its Linux-environment package
docs/             install, build, architecture and design docs (docs/README.md)
```

`kernel/` and most of `device/anybook/` are shared with the sibling repository built on Google's Googlebook OS.
[`docs/nvidia-open.md`](docs/nvidia-open.md) lists what is shared.

</details>

## How we work

Every change lands as a pull request that follows [`CONTRIBUTING.md`](CONTRIBUTING.md): one feature or fix, a
Conventional Commits title, CI green and an independent review, then a squash merge. Test results, logs and screenshots
go on the issue, not into the repository. A claim without a log or test output is labelled a hypothesis, and a VM
result is never presented as a hardware result.

Hardware safety comes first. Nothing flashes, repartitions or wipes a disk, USB stick or laptop, or writes firmware,
without the owner's approval of a request that names the exact image, operation and device.

## License and legal

- **License:** OpenBook's own code is licensed under the [Apache License 2.0](LICENSE). Files that state another
  license keep it. The brand assets (wallpapers, boot animation, sounds, pointer) are CC-BY-4.0
  ([`assets/LICENSE`](assets/LICENSE)).
- **Third-party components** keep their own licenses: AOSP (Apache-2.0), the Linux kernel (GPL-2.0), NVIDIA's open
  kernel modules (MIT/GPL-2.0), Mesa (MIT), Digitalis (Apache-2.0), microG (Apache-2.0, an optional add-on) and
  linux-firmware (per-file licenses).
- **Corresponding source:** every release carries the complete source of its GPL and LGPL parts, with the scripts that
  built them.
- **Firmware:** linux-firmware files ship unmodified under their own licenses. NVIDIA's GSP firmware ships unmodified
  from NVIDIA's 615.78.08 driver package under that driver's licence, whose §1.1(d) allows redistributing it
  unmodified, for an OSI-licensed kernel, with the licence given to every recipient. Every release that includes it
  carries `LICENSE.nvidia-driver-615.78.08` next to the image, and the release tooling checks that each NVIDIA file is
  byte for byte NVIDIA's.
- **No Google software:** OpenBook does not ship or redistribute Google Mobile Services or Googlebook OS images. It
  does not bypass Play Integrity, DRM or verified boot on devices you don't own.
- **Trademarks:** OpenBook is an independent project, not affiliated with or endorsed by Google, ASUS, AMD or NVIDIA.
  Googlebook, Android and Chrome are trademarks of Google LLC, and other names belong to their owners.

<details>
<summary><b>About the name</b></summary>
<br>

The project was called **AnyBook** until 2026-10-16, and the old `Mhsbrian/AnyBook` URL redirects here. Build
identifiers still use the old name until one coordinated rename, planned before the public beta. That covers
`device/anybook/`, the `anybook_*` products, the kernel's `//devices/anybook` and the `anybook-*` Docker images. The
installer and the releases already use OpenBook.

</details>

<div align="center">
<br>
<img src="assets/brand/openbook-mark.svg" width="40" alt="OpenBook mark">
<br>
<sub>OpenBook · open desktop Android for the laptop you already own</sub>
</div>
