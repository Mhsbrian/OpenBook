# Changelog

What changed in each OpenBook release, for people who use it. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

Developer previews are `userdebug` builds signed with AOSP's public test keys. They are for testing, not for daily
use. The first target is the ASUS ROG Zephyrus G14 (2025, GA403WR).

## Unreleased

### Changed

- **The installer has five screens: Start, Disk, Confirm, Install and Done.** The language and keyboard screen and the
  hardware check are gone. OpenBook setup asks for the language and the keyboard on the first start, and "Save report
  to USB" is in Help, on every screen.
  - A disk is refused only when OpenBook does not fit on it: about 18 GB, where it was 64 GB. The message gives both
    numbers.
  - Nothing is typed to confirm. You choose "Erase disk and install" yourself, and confirm it on a screen that names
    the disk.
  - A whole-disk install is no longer refused on a low battery: the Confirm screen asks for the charger instead.
    Installing alongside another system still needs the charger or 50 % charge.

## [0.1.0-preview.5] - candidate

Not published yet. This section describes the candidate that is being built and tested from `main`.

The first release made to start on PCs other than the G14: a basic display where OpenBook has no graphics driver,
Radeon firmware and network drivers for other AMD laptops, and an installer that asks less. **No PC other than the
G14 has started OpenBook.** What is new for other PCs was checked in virtual machines, or by comparing the image's
files with a list, and each item below says which.

### Added

- **A basic display for PCs without a supported GPU.** A PC whose only GPU is NVIDIA or Intel used to start with no
  picture. It now gets the desktop, setup and the installer drawn in software on the picture the firmware set up:
  slow, at the firmware's resolution, on one screen, with the GPU unused. Enough to try OpenBook and to install it.
  Checked in a VM whose display adapter has no driver in the image.
- **The desktop follows the screen.** On a desktop PC with a Radeon in the processor and the monitor on a graphics
  card OpenBook has no driver for, the basic display appears on that monitor. Settings › Display › OpenBook Graphics
  says so and names the better option: connect the monitor to the motherboard's video output. Checked in VMs.
- **A PC that still shows no picture can say why.** The stick's new entry "OpenBook - show boot messages" puts the
  kernel's messages on the screen, and one of them names the display controllers OpenBook found and the reason.
- **Radeon firmware for Ryzen laptops back to Ryzen 2000.** The image had the files for the Ryzen 7040, 8040, AI 300
  and AI Max 300 series only, and the Radeon driver cannot start without them. It now has them for every laptop
  chip family in the kernel's table (93 more files). Only the G14's chip has been run; for the others the files
  were checked against linux-firmware, and nothing was started.
- **Drivers and firmware for other laptops' network cards and pointers:** Intel Wi-Fi (AX200, AX201, AX210, AX211,
  BE200), Qualcomm (QCA6174, QCA9377, QCA6390, WCN6855, WCN7850), Realtek (RTL8822BE, 8822CE, 8821CE, 8723DE),
  Realtek Ethernet, common USB Ethernet adapters, and PS/2 touchpads and TrackPoints. Each driver loads only on a
  PC that has the device. None of these cards has been run: the loading was checked in VMs.
  `docs/HARDWARE.md` has the table.

### Changed

- **The installer is five screens: Start, Disk, Confirm, Install, Done.**
  - No minimum disk size beyond what the system needs: a disk is refused only when OpenBook does not fit on it
    (about 18 GB), and the screen gives both numbers. The 64 GB rule is gone.
  - No hardware check and no verdict on the PC. "Save report to USB" is in Help on every screen and writes facts
    only.
  - Nothing is typed to confirm. You choose "Erase disk and install" yourself, and Confirm names the disk again
    before anything is written.
  - A whole-disk install is no longer refused on battery; a low battery gets one line asking for the charger.
  - The language and keyboard are asked once, by setup, when the installed system first starts.
- **A new kernel build on every PC,** the G14 included. It keeps the firmware's picture as a device until a graphics
  driver takes over, and carries the drivers above.
- An NVIDIA card that shows the firmware's picture and has no driver bound is left powered.

### Fixed

- Applying or undoing a theme could crash the launcher or SystemUI and roll the apply back.
- An apply or Undo could fail with "not read back within 5000 ms" when SystemUI's wallpaper handling overtook the
  colour.
- After updating from preview.3, Themes said your desk wasn't one of your themes until you applied one.

### Known issues

- **Other PCs are untried.** Graphics on a Radeon other than the G14's, every network card other than the G14's
  MediaTek MT7925, and sound, special keys and screen density on other laptops have not been run.
- The basic display draws everything on the CPU, at the firmware's resolution, on one screen, with no brightness
  control. Firmware pictures of 16 or 24 bits per pixel are not supported; such a PC still shows no picture.
- NVIDIA and Intel GPUs have no display driver. The NVIDIA driver in the image runs apps on the G14's RTX and
  drives no screen.
- A disk of about 18 GB leaves about 4 GB for apps and files. Disks sold as 16 GB do not fit.
- Installing alongside another system on battery below 50 % charge is still refused.
- Under heavy multi-context Vulkan stress, the RTX 5070 Ti Laptop GPU (GB205) can still hit driver errors.
- After the RTX drops off the bus (Xid 79), the kernel's hotplug thread can hang in `nvidia-modeset`. Reading the
  source suggests this blocks reboot and suspend; it hasn't been observed.
- Switching between the Eco and Hybrid graphics modes stays off: the switcher ships with firmware writes off.
- The G14's touchpad can send bursts of empty input while a game renders on the RTX.
- This release includes no Linux environment image, so Quire's agents need OpenBook's image installed from a build
  host.
- Apps on the RTX take longer to start than apps on the Radeon, because the GPU wakes from its deepest power state
  first.
- The images use AOSP's public test keys and report an unlocked (orange) verified-boot state.

## [0.1.0-preview.4] - 2026-12-01

The first release of OpenBook's theme engine. A theme and an icon pack can be picked, applied and undone. Themes and
icon packs were checked in virtual machines only.

### Added

- **OpenBook Themes**, one place to pick, edit and apply a whole look: wallpaper, light or dark, colour, contrast,
  app icons, pointer and sounds. It comes with four themes, Folio (today's OpenBook look), Bloom, Strata and Tide, and
  an editor with a live preview of the launcher. Undo puts back what the last apply changed. An apply cut short by a
  crash or a restart is finished or rolled back at the next start. Open it from the launcher, Settings › Display, the
  desktop's menu or Wallpaper & style.
- **Icon packs.** Install an icon pack app, and OpenBook Launcher can draw its icons on the taskbar, All Apps, the
  desktop, Overview and Alt-Tab. One app's icon can be changed on its own. OpenBook ships no icon packs.
- **Wallpaper & style › Icons** offers Style (Default or Minimal), Shape and Names, as on Googlebook, on every
  launcher surface. While an icon pack is in use, it shows as a third Style.
- **Desks:** a four-finger swipe slides to the neighbouring desk.
- **Quire setup**, a wizard that readies the Linux environment, installs the agents you pick, signs them in and
  tries one. Quire in All Apps and the note's "Set up Quire" both open it.
  - It recognises a Linux environment set up from Google's image, which lacks Quire's helper, and shows the two ways
    to fix it.
  - Claude Code's paste-back sign-in says why a pasted code did nothing.
- **A translation cache for ARM apps** that keeps Digitalis's translated code between launches. It is off by default
  and turned on per app, for testing.

### Changed

- **The ARM translator costs less:** faster byte shuffles (`TBL`/`TBX`), cheaper JIT memory mapping and fewer wasted
  optimizer runs. App start-up didn't get measurably faster.
- **OpenBook NVK 26.2.5-openbook.4.** A memory free on the RTX no longer waits behind busy threads: on the G14 the
  longest wait went from 630 ms to 3.4–10.7 ms. Two one-time log lines are now thread-safe.
- The two-finger swipe up opens All Apps once and follows the fingers.
- For diagnostics, the vendor helper can hand over one run's GPU lines from the kernel log, with proof that none
  is missing.

### Fixed

- Translated (arm64) Chromium no longer crashes on its first WebAssembly call.
- An executable mapping placed over translated code now drops the old translations.
- An empty `berberis.profiling` property no longer makes every translated program write a perf map.
- Heavy translations no longer depend on leftover memory. No miscompile was seen; optimization choices varied.

### Known issues

- Under heavy multi-context Vulkan stress, the RTX 5070 Ti Laptop GPU (GB205) can still hit driver errors.
- After the RTX drops off the bus (Xid 79), the kernel's hotplug thread can hang in `nvidia-modeset`. Reading the
  source suggests this blocks reboot and suspend; it hasn't been observed.
- Switching between the Eco and Hybrid graphics modes stays off: the switcher ships with firmware writes off.
- The G14's touchpad can send bursts of empty input while a game renders on the RTX.
- This release includes no Linux environment image, so Quire's agents need OpenBook's image installed from a build
  host.
- After updating from preview.3, Themes says your desk isn't one of your themes until you apply one (seen in a VM).
- Apps on the RTX take longer to start than apps on the Radeon, because the GPU wakes from its deepest power state
  first.
- The images use AOSP's public test keys and report an unlocked (orange) verified-boot state.

## [0.1.0-preview.3] - 2026-11-03

### Added

- **Apps can run on the NVIDIA GPU.** OpenBook NVK, a Vulkan driver built on NVIDIA's open kernel driver, ships
  in the image as the system package `org.openbook.nvk`. OpenGL ES apps reach it through ANGLE. OpenBook Graphics
  adds an "NVIDIA GPU for apps" switch and a GPU choice for each app. The Radeon stays the default.
- **OpenBook Launcher**, OpenBook's own desktop launcher. It is a fork of AOSP Launcher3, running in its desktop form:
  - a glass taskbar with one line of state;
  - click a running app's taskbar icon to minimize it; middle-click it to open a new window;
  - Meta+1 to Meta+9 open or focus the taskbar's apps in order;
  - drag a pinned app off the taskbar to unpin it;
  - All Apps as a centred glass panel, with app names on up to two lines;
  - start typing on the desktop to search;
  - one glass menu for the desktop, the taskbar and All Apps;
  - Overview for desks;
  - one motion system for the launcher's animations.
- **New apps stay off the desktop.** Installing an app no longer adds its icon to the desktop. A setting turns
  this back on.
- **OpenBook Graphics** in the G14 image: the graphics-mode app (Eco and Hybrid) with its allow-list.

### Changed

- Vulkan 1.0 apps now draw on the RTX. Before, they couldn't create a swapchain on it.
- Frames from the RTX are copied into the window with the GPU's copy engine, which speeds up light OpenGL ES
  scenes on the RTX.
- The Eco and Hybrid switch is safer with NVIDIA's driver: the dGPU is powered off only when nothing holds it, and
  an unfinished switch is never repeated.

### Known issues

- Under heavy Vulkan stress tests, the RTX 5070 Ti Laptop GPU (GB205) can still hit driver errors.
- Apps on the RTX take longer to start than apps on the Radeon, because the GPU wakes from its deepest power state
  first.
- The images use AOSP's public test keys and report an unlocked (orange) verified-boot state.

## [0.1.0-preview.2] - 2026-10-31

### Security

- adb asks before it lets a computer in (`ro.adb.secure=1`). preview.1 let any computer on the same network open a
  root shell over adb without asking. Releases now check this from the image itself and refuse an image without it.

## 0.1.0-preview.1 - 2026-10-31 [withdrawn]

The first public build. It was withdrawn about 12 minutes after publication because of the adb issue that
preview.2 fixes. It added the live USB stick and its installer, NVIDIA's open kernel driver with its GSP firmware
(under NVIDIA's distribution terms), and the GPL/LGPL source bundle.

[0.1.0-preview.4]: https://github.com/Mhsbrian/OpenBook/releases/tag/v0.1.0-preview.4
[0.1.0-preview.3]: https://github.com/Mhsbrian/OpenBook/releases/tag/v0.1.0-preview.3
[0.1.0-preview.2]: https://github.com/Mhsbrian/OpenBook/releases/tag/v0.1.0-preview.2
