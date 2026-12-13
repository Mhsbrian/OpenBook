# Status

As of 2026-12-13. This page changes at release time (`CONTRIBUTING.md`). Day-to-day progress, test results and
decisions are on the issues. The history of this page is in Git.

## Latest release

**OpenBook 0.1.0-preview.4** (published 2026-12-02): a `userdebug` developer preview for the ASUS ROG Zephyrus G14
(2025, GA403WR), signed with AOSP's test keys. It is a public pre-release on GitHub with its image, signed checksums
and complete GPL/LGPL source, and on [openbook.page](https://openbook.page) with its torrent.

- **New in it** ([`CHANGELOG.md`](../CHANGELOG.md)):
  - the theme engine's first stage: OpenBook Themes (pick, edit, apply and undo a whole look), icon packs, and Style,
    Shape and Names in Wallpaper & style;
  - Quire setup, the wizard that installs and signs in agents;
  - Digitalis's translation cache (off by default), lower translator overhead and the WebAssembly fix;
  - OpenBook NVK 26.2.5-openbook.4.
- **Checked on its image in VMs:**
  - the live stick (40/40) and install to disk (13/13);
  - updating from preview.3 with rollback (33/33), with an update package that carries the image's own partitions;
  - Themes and an icon pack on that updated system.
- **Not tested on the G14:** adb on the laptop hasn't been reachable since 2026-11-09. The owner approved this exception
  for this release only. Its kernel and modules, Radeon driver and NVIDIA firmware are byte-identical to preview.3's,
  which a build with the same parts showed on the G14.

**The release before it:** 0.1.0-preview.3 (published 2026-11-06), which brought apps on the RTX through OpenBook NVK and
OpenBook Launcher.

### The next release: 0.1.0-preview.5 (candidate)

**0.1.0-preview.5 is a candidate, not a release yet.** It is built and tested from `main`, and is published only after
its release tests, a smoke test on the G14 and the owner's approval. It carries what `main` has gained since preview.4
([`CHANGELOG.md`](../CHANGELOG.md)):

- a basic display, drawn in software, on a PC OpenBook has no graphics driver for, also when the monitor is on such
  a card beside a Radeon, and a stick entry that shows why a PC still has no picture;
- Radeon firmware for Ryzen laptops back to Ryzen 2000, and drivers and firmware for the Intel, Qualcomm and Realtek
  network cards and the PS/2 pointers of other laptops, each loaded only where the device is;
- the installer in five screens, with no 64 GB rule, no hardware check and nothing typed to confirm;
- three fixes to Themes.

- **What that does not mean:** no PC other than the G14 has started OpenBook. The basic display, the loading of the
  new drivers and the installer were checked in VMs; the firmware was checked file by file against a list. For other
  AMD laptops this is drivers and firmware supplied, not laptops known to work.
- **The G14 comes first.** The candidate's kernel is new, so preview.4's exception does not carry over: it is not
  published before it has started on the G14, with the Radeon taking the screen over from the firmware, one sleep
  and wake, Wi-Fi and Bluetooth. adb on the laptop hasn't been reachable since 2026-11-09.

## On the G14 today

The last confirmed look at the reference laptop's Android was on 2026-11-09, over adb: OpenBook test build
`ob20261106.3`, which is preview.3's NVK, Mesa and kernel with a newer OpenBook Launcher, Digitalis patches 1–9 and
Quire setup. adb hasn't been reachable on it since. Nothing merged after 2026-11-09 has run on it.

| Area | State |
|---|---|
| Boot and install | Whole-disk install to the internal NVMe (2026-10-18). Test builds arrived over Wi-Fi as A/B updates that kept apps and data. In VMs: install alongside Windows, power cuts during the install, and automatic rollback. |
| Radeon 890M | amdgpu drives the 120 Hz panel. The desktop renders through ANGLE on Mesa's RADV. dEQP: Vulkan 1.4 has 45,220 passes and 5 failures. |
| NVIDIA RTX 5070 Ti Laptop | NVIDIA's open driver 615.78.08 with its GSP firmware. The GPU powers off when idle. Apps run on it through OpenBook NVK (glmark2 `build` at 2,562 fps). Heavy multi-context Vulkan stress still hits driver errors. |
| Input, Wi-Fi, Bluetooth | Touchpad, keyboard, lid sleep and wake, Wi-Fi with internet, Bluetooth pairing and A2DP audio work. |
| Power | amd-pstate-epp and Android's sleep and wake work. S0i3 isn't reached. |
| Audio | Speakers and microphone work, and Android audio plays on the speakers and over Bluetooth. |
| ARM apps | Digitalis, built from source, runs ARM64 apps translated: six apps on preview.3's build. About 0.37× native on CoreMark. |
| Desktop look | Google Sans, circular icons, blur, Googlebook's desktop flags, OpenBook's wallpapers, boot animation and sounds. The theme engine hasn't run on the G14. |
| Quire | The note, consent, a live mirror of agent actions and laptop control that confirms destructive actions, on test builds. Setup couldn't reach the laptop's Linux environment, which ran Google's image. |

[`README.md`](../README.md#features) has the feature-by-feature state, `docs/HARDWARE.md` the driver and firmware map,
and `docs/COMPAT-MATRIX.md` the ARM app matrix.

## Known issues

- Under heavy multi-context Vulkan stress, the RTX (GB205) can still hit driver errors (ANAL-345).
- After an RTX bus drop (Xid 79), the kernel's hotplug thread can hang in `nvidia-modeset`. That it blocks reboot and
  suspend is inferred from the source, not observed (ANAL-403).
- Eco ↔ Hybrid switching ships with firmware writes off (ANAL-322).
- The touchpad can send bursts of empty input while a game renders on the RTX (ANAL-346).
- The deepest idle state (S0i3) isn't reached.
- On the Radeon, one dEQP case that renders into an Android hardware buffer gives a wrong image, and a GPU hang resets
  the whole GPU and restarts the UI.
- A PC without a Radeon GPU gets only a basic display: the desktop drawn in software on the picture the firmware set
  up, at the firmware's resolution, with its GPU unused. Checked in a VM whose display adapter has no driver in the
  image, not on such a PC. 0.1.0-preview.4 and older show no picture there. `docs/HARDWARE.md`, "PCs without a
  Radeon GPU", has the limits (ANAL-546).
- A desktop with a Radeon in the processor and the monitor on a graphics card OpenBook has no driver for (NVIDIA,
  Intel Arc) gets that basic display too, on the card's monitor. For full graphics the monitor has to be on the
  motherboard's video output; Settings › Display › OpenBook Graphics says so. The GPU is chosen once, at boot.
  Shown in a VM, not on such a PC. `docs/HARDWARE.md`, "A monitor on a GPU OpenBook has no driver for" (ANAL-551).
- AMD laptops other than the G14 are untried. From the next release the image has the Radeon firmware of laptop chips
  back to Ryzen 2000 and drivers for the common Intel, Qualcomm and Realtek network cards; none of those chips or
  cards has been run. `docs/HARDWARE.md`, "Other AMD laptops" and "Network cards and pointers of other laptops"
  (ANAL-556).
- A disk of about 18 GB takes an install and leaves about 4 GB for apps and files; disks sold as 16 GB do not fit
  (ANAL-567). Installing alongside another system on battery below 50 % charge is refused (ANAL-569).
- No release includes OpenBook's Linux environment image yet, so Quire's agents need it installed from a build host.
- On 0.1.0-preview.4, after an update from preview.3, Themes says your desk isn't one of your themes until a theme is
  applied (seen in a VM). Fixed on `main`.
- Previews are `userdebug` builds with test keys. Release keys and a `user` build come with the public beta (M2).

## Milestones

The plan of record is ANAL-334 (2026-11-02). `docs/PLAN.md` has the roadmap.

| Milestone | Goal | State |
|---|---|---|
| **M0** Reset | Repository holds source and docs only, builds reproduce from a clean checkout, one copy of the code shared with GoodBook, a light release process | In progress. Done: the public repository (2026-11-05), public downloads and the source offer. Left: the reproducible build (ANAL-343) and shared code (ANAL-344). |
| **M1** 0.1.0-preview.3: NVIDIA for apps | Apps on the RTX with a per-app choice and an on/off switch, Eco ↔ Hybrid, a speed baseline, published | preview.3 published 2026-11-06. Left: Eco ↔ Hybrid firmware writes (ANAL-322), RTX stress (ANAL-345) and the touchpad bursts (ANAL-346), which wait on the G14. |
| **M2** 0.2.0 public beta | Release keys, `user` build, install or live-only stick | Planned |
| **M3** Experience parity | The theme engine, Quire voice, performance, Chrome and the Linux environment, a second laptop | In progress: the theme engine's first stage is in preview.4 (ANAL-485). The preview.5 candidate adds the basic display and the drivers and firmware for other PCs (ANAL-552); no second laptop has run OpenBook yet |
