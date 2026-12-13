# AMD graphics in the OpenBook device tree

`device/anybook/common/graphics-amd/` is the AMD graphics stack for every OpenBook product, VM or bare metal. It
builds on the NDK build of Mesa (`docs/mesa.md`, ANAL-173) and the `anybook_cf_x86_64_pc` desktop product
(`docs/aosp-desktop.md`, ANAL-169). The bare-metal G14 product (ANAL-199) inherits it.

This page covers the stack itself (ANAL-174), the basic display for PCs it has no driver for (ANAL-546) and for a
monitor on a GPU it has no driver for (ANAL-551), the dEQP and CTS check on the G14 (ANAL-177), background blur and
the renderer properties (ANAL-203), the refresh rate on the G14's panel (ANAL-212) and YV12 buffers (ANAL-210).

## What it is

- **Mesa 26.2.5:** radeonsi (EGL/GLES) and RADV (Vulkan), using ACO and no LLVM, plus GBM. libelf is a shared
  library by default; a switch links it statically.
- **minigbm with an amdgpu backend.** Allocation goes through Mesa's GBM, and buffers fall back to linear when GBM is
  missing. This is a patch to AOSP's minigbm.
- **drm_hwcomposer** and **ANGLE**.
- The four `ro.hardware.*` properties, SELinux policy and an init `.rc`.
- **HAL selection happens at boot, not per product.** `anybook_gpu_probe` reads the DRM drivers and PCI IDs at
  early-init, and looks again once the drivers have loaded: the GPU with a screen on it wins. On an AMD GPU it
  switches to radv/angle/minigbm/drm. minigbm picks its backend from the DRM driver name, `amdgpu` or `virtio_gpu`,
  inside one allocator.
- **Vulkan 1.4.** RADV is built without android-strict, so it reports Vulkan 1.4 on Android (decided in ANAL-177; see
  "Vulkan 1.1 or 1.4" below).

Where it has run:
- **Cuttlefish** (`gfxstream_guest_angle` on the build host's Radeon 610M): no regression against the desktop product
  without it. `sys.boot_completed` 16–18 s after `cvd create`, the same renderer string and 11 composed layers, 0 %
  janky frames at 5 ms p50–p99, no new AVC denial. The probe reports `hal=virtio`.
- **The build host's Radeon 610M (RDNA2), in a container** with the image's own bionic and binaries but no Android
  framework: RADV, radeonsi and the patched minigbm all work on real AMD silicon (see "Verification").
- **The G14's Radeon 890M (gfx1150, RDNA 3.5):** the desktop, dEQP and ANGLE end2end (see "dEQP and CTS on the
  G14"), the refresh-rate work and the YV12 fix.

## Layout

```
device/anybook/common/graphics-amd/
  graphics-amd.mk            product half: packages (Mesa, gralloc0, ANGLE, probe; platform HALs if wanted)
  BoardConfig.mk             board half: vendor sepolicy dirs
  Android.bp                 anybook_gpu_probe (vendor + host), anybook_gpu_probe_test (host unit test)
  init.anybook.graphics-amd.rc
  gpu_probe/                 probe source, tests, testdata/ (captures from real machines + synthetic cases)
  sepolicy/vendor/           probe domain, its property, SP-HAL labels for Mesa + gralloc0 (every product)
  sepolicy/platform/         allocator, mapper, drm_hwcomposer labels (products without Cuttlefish's)
device/anybook/cuttlefish/anybook_vsoc_x86_64/BoardConfig.mk   VM board: Cuttlefish's + graphics-amd policy
aosp/patches/external/minigbm/0001-ANYBOOK-amdgpu-...patch    minigbm amdgpu backend on GBM
aosp/patches/external/minigbm/0003-OPENBOOK-gralloc-...patch  minigbm on the system dma-buf heap (the basic display)
aosp/patches/external/drm_hwcomposer/0001-OPENBOOK-drm-send-the-CTM-only-when-it-changes.patch
aosp/patches/external/drm_hwcomposer/0003-OPENBOOK-drm-no-framebuffer-...patch   no framebuffer outside the size limits
aosp/patches/external/drm_hwcomposer/0004-OPENBOOK-drm-a-copy-mode-...patch      the copy mode (card's own dumb buffers)
aosp/patches/external/drm_hwcomposer/0005-OPENBOOK-hwc-report-a-frame-...patch   the copy mode's report of a frame on screen
mesa/patches/upstream/       RADV patches (deferred swapchain bind, modifier-less layout, YV12)
vendor/anybook/mesa/         (AOSP tree only, never committed) Mesa prebuilts, staged by a script
```

- **Device directory.** `anybook_cf_x86_64_pc` uses `PRODUCT_DEVICE := anybook_vsoc_x86_64`, because vendor
  sepolicy can only be added from a `BoardConfig.mk`. That file includes Cuttlefish's `vsoc_x86_64_only` board
  config unchanged.
  - The images land in `out/target/product/anybook_vsoc_x86_64/`, so boot with
    `CF_DEVICE=anybook_vsoc_x86_64 scripts/cf-boot.sh`.
  - `ro.product.device` is `anybook_vsoc_x86_64`.
- **`ANYBOOK_GRAPHICS_PLATFORM_HALS`** defaults to on. It also installs the minigbm allocator and mapper,
  drm_hwcomposer, the Vulkan/GLES feature XMLs and `sepolicy/platform`.
  - Cuttlefish already packages and labels all of these (cf.gralloc, the ranchu and drm_hwcomposer composer APEXes,
    cf.vulkan). The VM product and board therefore set it to `false`.
  - The G14 product keeps it on.

## How the HALs get picked

```mermaid title="Graphics HAL selection at boot"
flowchart TD
  A[early-init: exec anybook_gpu_probe] --> B{bound DRM card or PCI display controller}
  B -->|amdgpu driver, or AMD 0x1002 not yet bound| C[hal=amdgpu]
  B -->|virtio_gpu, or 1af4:1050| D[hal=virtio]
  B -->|neither, and the firmware's framebuffer is free| L[hal=efifb]
  B -->|nothing usable| E[hal=none]
  C --> P["init: the driver is loaded, then anybook_gpu_probe --pin"]
  D --> P
  P -->|one supported GPU, no firmware framebuffer left| Q[pins that GPU]
  P -->|otherwise: asks each supported GPU's outputs through KMS| R{second decision}
  R -->|a connected output, or nothing known for sure| Q
  R -->|no GPU has one, and the firmware's framebuffer is free| L
  R -->|no GPU has one, and no framebuffer to use| Q
  R -->|the driver bound nothing, and no framebuffer to use| E
  L --> M["init: load efidrm, then anybook_gpu_probe --pin<br/>checks the card it made"]
  M -->|usable| N["early-fs: ro.hardware.vulkan=pastel, egl=angle,<br/>gralloc=minigbm, hwcomposer=drm<br/>minigbm on the system dma-buf heap"]
  M -->|not usable: decides again without the framebuffer| R
  E --> K["early-fs: anybook_gpu_probe --none<br/>one line in the kernel log and logcat, no HAL"]
  Q -->|amdgpu| F["early-fs: ro.hardware.vulkan=radv, egl=angle,<br/>gralloc=minigbm, hwcomposer=drm, ro.opengles.version=196610<br/>(androidboot.hardware.* still wins)"]
  Q -->|virtio| G["early-fs: the PC product's virtio values<br/>Cuttlefish: bootconfig + init_graphics.vendor.rc"]
  F --> H[minigbm allocator/mapper: backend from DRM driver name]
  G --> H
  H -->|amdgpu| I[amdgpu.c + dri_gbm.c: GBM tiled, GEM linear]
  H -->|virtio_gpu| J[virtgpu backends, unchanged]
```

- **The probe** (`gpu_probe/`) lists `/sys/class/drm/card*`, following each card's `device` link up to its PCI
  function, and `/sys/bus/pci/devices/*` with class `0x03xxxx`.
  - **The first decision,** at early-init, picks the driver to wait for. A bound DRM card wins over a PCI device
    whose driver has not bound yet, and AMD wins over virtio-gpu. An AMD GPU claimed by `radeon` or `vfio-pci` does
    not count. On a laptop with an ASUS MUX it follows the panel (`docs/nvidia-graphics-modes.md` §3).
  - **The second decision** follows the screen ("Which GPU has the screen" below). `--pin` makes it once the driver
    has loaded, and it is the one the HALs follow.
  - It publishes `vendor.anybook.gpu.{note,pci_id,driver,source,others,hal}`, with `hal` last. A second decision
    writes them all again.
  - **Where the decision is logged.** The early-init run reaches no log: it runs as user `system`, which may not
    open `/dev/kmsg` (mode 0600, root), and logd is not up yet. Later runs say it:
    - `--pin` logs `decided so far: hal=… mode=… source=… note=…`, each GPU it asked with what the outputs
      answered (`kms=…`), `checked: hal=… note=…` when it decided again, and the pins, all to logcat;
    - `--none`, at `early-fs` with `hal=none`, logs one line to the kernel log and to logcat ("Unknown GPUs" below).
  - It takes about 6 ms. In Cuttlefish it decides `hal=virtio pci_id=1af4:1050 driver=virtio-pci source=drm`:
    Cuttlefish's 6.12 kernel parents `card0` on the PCI function, so the driver reads `virtio-pci`, and the
    `1af4:1050` IDs still identify it.
- **Timing.** early-init queues two events: `vendor-anybook-gpu-<hal>` for the first decision, then
  `vendor-anybook-gpu-checked`. init takes both after `late-init`'s own commands and before `early-fs`, and picks
  the second one's action by the property's value at that moment, so a decision changed to `efifb` loads `efidrm`
  there. The `ro.hardware.*` values are set at `early-fs` from the final `hal`: they can be set once, and no HAL or
  SurfaceFlinger starts before.
  - Cuttlefish sets the same properties at early-init from bootconfig, and its probe says `hal=virtio`, so in that
    VM the `hal=amdgpu` action never fires. Forced to fire, init refuses it with "Read-only property was already
    set".
- **Fallback GL.** ANGLE on RADV is the default, as on Google's desktop builds. radeonsi stays installed:
  `setprop persist.graphics.egl mesa` (read first by libEGL) or `androidboot.hardware.egl=mesa` switches to it.
- **Unknown GPUs** (for example NVIDIA-only or Intel) get the basic display when the firmware's framebuffer can be
  used ("The basic display" below). Otherwise they get `hal=none` and no HAL, so such a machine gets no picture
  (`docs/HARDWARE.md`, "PCs without a Radeon GPU"). Products may add their own handling
  (`docs/nvidia-graphics-modes.md` for NVIDIA); none drives a display through such a GPU yet.
  - **It says why.** At `early-fs` with `hal=none`, and when the early probe published nothing at all, init starts
    `anybook_gpu_probe --none`, which writes one line at error level to the kernel log and to logcat: that nothing
    will be drawn, each PCI display controller with the driver bound to it, and the decision's `others`, `dgpu` and
    `note`.
  - The service runs as root, because only root may open `/dev/kmsg`, and with every capability dropped. It needs
    no new SELinux rule: the probe's domain could already write `kmsg_device`.
  - init starts it again each time `vendor.graphics.allocator` goes to `restarting` while `hal=none`, about every
    5 s. The restart loop's own messages would otherwise push a single line off the screen of the stick's "show boot
    messages" entry within seconds, and in time out of the kernel log. Each run is a new process with its own
    `/dev/kmsg` descriptor, so the kernel's per-descriptor rate limit never drops the line.

## Which GPU has the screen (ANAL-551)

A desktop PC often has its monitor on a card OpenBook has no driver for, while the Radeon in its processor has
nothing connected. The first decision cannot tell: before a driver has looked, every output reads `unknown`. So
`anybook_gpu_probe --pin` decides once more after the driver has loaded (`Stage::kChecked` in
`gfx-mode/gfx_select.cpp`), outside Ultimate. What a person gets is in `docs/HARDWARE.md`, "A monitor on a GPU
OpenBook has no driver for". Shown in a VM only: no PC with two GPUs has run it.

- **When it looks.** Only when there is something to weigh: a firmware framebuffer is still there, more than one
  amdgpu or virtio-gpu card is, or the driver that was waited for bound nothing. One supported GPU with no
  framebuffer beside it, the G14 among them, is pinned as before, and none of its outputs is asked.
- **How it asks.** It opens each amdgpu and virtio-gpu card and reads every display output through KMS
  (`ReadOutputs()` in `gpu_probe/kms.cpp`). It is the card's first opener, so the read makes the driver detect.
  sysfs only has what the driver stored, `unknown` until then. Writeback connectors are no screen and are not
  counted: the list is read without asking for them, and what sysfs says about one is not used.
- **The rule,** in order:
  1. amdgpu's card with a connected panel (`eDP`, `LVDS`, `DSI`), then nouveau's in Optimus: a laptop as before;
  2. a card with any connected output, amdgpu before virtio-gpu;
  3. the firmware's framebuffer, when every such card is known to have nothing connected and the framebuffer can
     be used ("The basic display" below). `note` says why the supported GPU was passed over;
  4. the supported GPU, as before.
- **Not knowing is not "nothing connected".** If a read fails or an output answers `unknown`, the supported GPU
  stays chosen and `note` says so. The cases:

  | The card's answer | Counts as | `note` |
  |---|---|---|
  | an output is connected | the screen is here | (empty) |
  | outputs, all disconnected | nothing connected | `no-monitor-on-amdgpu`, `no-monitor-on-virtio` |
  | the driver offers no display on this card (`EOPNOTSUPP`), or no outputs | nothing connected | `no-outputs-on-amdgpu`, `no-outputs-on-virtio` |
  | an output answers `unknown` | not known | `output-state-unknown` |
  | the card could not be opened or read, or its list of outputs kept growing while it was read | not known | `outputs-not-read` |
- **A GPU its driver passed over.** When `amdgpu` has finished loading and an AMD display controller has no
  driver, there is no card to wait for (`PassedOver()`): the wait ends at once and `note` is `amdgpu-did-not-bind`
  (`virtio-gpu-did-not-bind` for a VM's). The firmware's framebuffer is then used if it can be; else `hal=none`.
  That is a Radeon too old for amdgpu. **HYPOTHESIS,** from the driver's source and not run: also one the image
  has no firmware for (`docs/kernel.md`, "Firmware subset"), which amdgpu gives up on before it touches the
  firmware's framebuffer.
- **When the framebuffer cannot be used,** the supported GPU keeps the desktop, without a screen, and `note` names
  what stood in the way: `boot-messages-on-firmware-screen` or `firmware-screen-held-by-a-driver`. So does a
  framebuffer that fails its check: `firmware-fb-…`.
- **The pins follow the final decision.** A second decision publishes every property again, empty ones included,
  and pins the card and render node of the GPU it chose. On the basic display the supported GPU's driver stays
  bound next to `efidrm`: the framebuffer is on another GPU, so that driver never took it over.
- **Limits.**
  - The decision is made once, at boot. A monitor moved to another output afterwards is followed only when that
    output is on the GPU already chosen; otherwise restart.
  - With a monitor on both GPUs, the Radeon's has the desktop and the other card's stays on the firmware's picture.
  - Two Radeons: the display goes to the one with the screen, and minigbm renders on it. ANGLE and RADV take the
    GPU Vulkan lists first, which need not be the same one.
  - Rendering on the Radeon and showing on the other GPU is not done: on the basic display everything is drawn in
    software.
  - A firmware framebuffer the kernel ties to no display controller is used only when no driver holds any display
    controller, as before.

## The basic display (ANAL-546)

A PC whose display no driver in the image drives still has the picture its firmware set up. `hal=efifb` puts a
software-rendered desktop on it. What a person gets, and the limits, are in `docs/HARDWARE.md`, "PCs without a Radeon
GPU". Checked in a VM (QEMU's standard VGA under OVMF), not on such a PC.

- **The kernel.** The GKI keeps the firmware's framebuffer as the platform device `efi-framebuffer.0`, and `efidrm`
  makes a KMS card of it: one CRTC, one plane, one connector, one mode, no render node. OpenBook's patch lets that
  plane take ABGR8888, the format SurfaceFlinger composes in. `efidrm.ko` is blocklisted, so nothing loads it by
  itself (`docs/kernel.md`, "efidrm").
- **The decision** is the selector's last choice (`gfx-mode/gfx_select.cpp`), outside Ultimate. All of this holds:
  - `efi-framebuffer.0` exists. A driver that binds the display's GPU removes it, so it is gone once amdgpu or
    virtio-gpu has bound the GPU the picture is on.
  - At early-init: no AMD or virtio display controller is there, bound or waiting for its driver. Such a driver
    takes the framebuffer over if the picture is on its GPU. After the drivers have loaded: no such GPU has a
    connected output ("Which GPU has the screen" above).
  - `earlycon=efifb` is not on the kernel's command line: the early console of "show boot messages" writes to the
    same memory (`note=boot-messages-on-firmware-screen`).
  - No other driver holds the display controller the framebuffer is on, or any display controller when the kernel
    names none (`note=firmware-screen-held-by-a-driver`).
- **The check.** The decision only saw the firmware's device. On the `checked` event with `hal=efifb` init loads
  `efidrm`, and `anybook_gpu_probe --pin` looks at the result before any graphics service starts:
  - a DRM card whose device is bound to `efi-framebuffer`, within 5 s;
  - read with plain DRM ioctls: one CRTC and one connector, connected, with a mode, and ABGR8888 on the plane.

  If it holds, `--pin` sets `vendor.hwc.drm.device` to the card, `vendor.minigbm.dma_heap=system`,
  `vendor.anybook.gpu.driver=efidrm` and `vendor.anybook.gpu.density`. If not, it decides again without the
  framebuffer, with the reason in `note` (`firmware-fb-driver-not-bound`, `firmware-fb-not-connected`,
  `firmware-fb-no-mode`, `firmware-fb-no-abgr8888`, …): a supported GPU that was passed over for the framebuffer
  gets the desktop back with its pins, and with none the result is `hal=none`, as for any PC with no picture.
- **The HALs** are set at `early-fs`, which init takes after that check: `ro.hardware.vulkan=pastel` (SwiftShader),
  `egl=angle`, `gralloc=minigbm`, `hwcomposer=drm`, `ro.opengles.version=196609` (GLES 3.1). They are fixed: nothing
  else can draw here, so `androidboot.hardware.*` from the loader is not followed.
- **Density.** The framebuffer tells no screen size. `androidboot.lcd_density` wins when the loader passes one.
  Otherwise the rule is by pixels (`FirmwareDensity()`): 160 up to 2048 on the long side, 240 up to 3200, 320
  beyond, 120 below 720 on the short side. init puts it in `qemu.sf.lcd_density`, which SurfaceFlinger and the
  framework read before the product's `ro.sf.lcd_density`.
- **Gralloc** (minigbm patch 0003). The card node cannot serve gralloc: its first opener becomes DRM master, which
  has to be the composer, and apps, where the mapper runs, may not open card nodes.
  - With `vendor.minigbm.dma_heap=system`, minigbm creates its driver on the `dma_heap` backend with no DRM device.
    Buffers come from `/dev/dma_heap/system`, opened read-only at the first allocation, so a process that only
    maps buffers never opens it.
  - Formats and uses are those of virtgpu's 2D mode, all linear. ABGR8888, XBGR8888 and XRGB8888 can be scanned
    out. Protected buffers are refused. CPU access goes through `DMA_BUF_IOCTL_SYNC`.
- **The composer** imports the client target, a full-screen ABGR8888 buffer, and presents it with atomic commits;
  every layer is composed by the client. Patch 0003 stops it asking for framebuffers of buffers smaller than the
  screen, which `efidrm` refuses.
- **No GPU driver next to it.** `openbook-pc-setup` loads neither NVIDIA's driver at boot nor the lab's
  `nvidia-load` and `nouveau-load` while `hal=efifb`: a driver that binds the GPU behind the picture could take it
  away.
- **SELinux.** The probe may read `/proc/cmdline` and open a card (`graphics_device`), for that check and to ask a
  supported GPU's outputs. `vendor.minigbm.dma_heap` is a pin property, like `vendor.minigbm.render_node`.
  `vendor_init` may set `qemu.sf.lcd_density`, and `openbook_pc_setup` may read the probe's properties. System apps
  may read them too (`gfx-mode/sepolicy/vendor/readers.te`): the Graphics app says when the desktop is on the
  basic display.

## NVIDIA's driver for the firmware's screen (ANAL-547)

A PC whose monitor is on an NVIDIA graphics card gets the basic display above. `hal=nvidia` is the same
software-rendered desktop shown by NVIDIA's own open driver (`nvidia-drm`) instead of `efidrm`: the driver sets the
mode, so the limits of the firmware's one mode can go. Nothing is rendered on the GPU.

**It is switched off.** No product sets `ro.vendor.openbook.gfx.nvidia_display`, and that property is the only
switch: the image's GSP firmware is that of RTX 30 and newer cards ([`nvidia-open.md`](nvidia-open.md)), so those
cards would be taken once it is set, and GTX 16 and RTX 20 cards not before their firmware is added. It has not
run on an NVIDIA card. In a VM, with the VM's display controller taken for an NVIDIA one by a test build, the steps
below ran up to the load, which fails there, and the fallback after it.

- **The decision** (`gfx_select.cpp`, `NvidiaDisplay`). Where the answer would be `hal=efifb`, it is `hal=nvidia`
  when all of this holds, at early-init or when `--pin` decides again:
  - the image takes the path (`ro.vendor.openbook.gfx.nvidia_display=1`);
  - the firmware's framebuffer is on an NVIDIA display controller, and the kernel says which;
  - the card is one the open driver takes (GTX 16, RTX 20 or newer, by PCI device ID), and the image has the GSP
    firmware of its family under `/vendor/firmware/nvidia/<version>/`: `gsp_ga10x.bin` with `ucodes_ga10x.bin`,
    or the `tu10x` pair for GTX 16 and RTX 20. The driver cannot start a card with either file missing;
  - nothing refuses: the attempt record says `clear`, and the loader did not pass
    `androidboot.openbook.display=basic` (the stick's "basic display" entry).

  `vendor.anybook.gpu.nvidia` says `chosen` or why not: `card-too-old`, `no-firmware`, `screen-not-located`,
  `basic-display-asked`, `no-record-check`, or the record's word.
- **The attempt record** (`gfx-mode/nvidia_display.cpp`, kept by `openbook-gfx-mode nvidia-display …` in
  `/metadata/openbook/gfx/nvidia-display`). Loading the driver onto the card with the picture can end with no
  picture, and a boot that hangs there cannot say so. So the attempt is written down before the load and taken back
  only when the desktop is known to be on the screen.
  - `check`, at early-init before the selector: `clear`, or `tried-and-failed` (a record is left over; one still
    marked as loading becomes failed), `record-unreadable`, or `no-record-store` (`/metadata` is not a mounted,
    writable filesystem of its own). Only `clear` lets the selector choose the driver.
  - `arm`, before the load: the record is written to a new file, synced, renamed, the directory synced, and read
    back. Only then is `vendor.openbook.gfx.nvidia_display` `loading`.
  - The record is removed when both have happened, in either order: the composer's `flip_completed` report for the
    pinned card, and boot completion.
  - A failed attempt stays on record. `openbook-gfx-mode nvidia-display reset` as root lets the next boot try again.
  - On the first boot of a new stick or a new installation `/metadata` is still blank at early-init and is
    formatted later in that boot, so that boot answers `no-record-store` and takes the basic display.
- **The steps in init** (`init.openbook.rc`). init cannot decide inside an action, so each step is an event queued
  at early-init, and each tests the properties the step before it set:
  - `checked`, with `hal=nvidia`: `arm`.
  - `attempt`: only with the record at `loading`, `modprobe nvidia-drm modeset=1 fbdev=1`. Then
    `anybook_gpu_probe --pin` looks at the result before any graphics service starts.
  - `settled`: what a failed attempt needs (below).
- **The check.** `--pin` wants the `nvidia_drm` module loaded and a DRM card on the chosen controller within 5 s,
  and reads it with plain DRM ioctls (`ReadCardKms()`): NVIDIA's DRM driver, an output that is connected and has a
  mode, and ABGR8888, XBGR8888, ARGB8888 or XRGB8888 on a primary plane. The kernel hands out a list of modes or
  of formats only whole, so each is asked for at its reported size and no part of a list is used. A mode list that
  grew meanwhile is asked for again, and one that keeps growing fails the check (`nvidia-modes-changed`). A plane
  whose number of formats changed between the two calls is not asked again: it counts as having none. The read of
  the firmware's framebuffer (`ReadKms()`) follows the same rules. If the check holds, it pins the composer to the
  card with `vendor.hwc.drm.copy_to_dumb_buffers=1` (the driver shows only its own memory; "The copy mode" below),
  gralloc to the system heap, and the density by the rule of the basic display.
- **A failed attempt** is recorded as failed, whatever the reason (`nvidia-not-armed`, `nvidia-not-loaded`,
  `nvidia-no-card`, `nvidia-not-connected`, `nvidia-no-mode`, `nvidia-no-rgb32`, …), and then:
  - no driver holds the controller and the firmware's framebuffer is still there and on it
    (`vendor.anybook.gpu.nvidia_attempt=failed`): `--pin` has decided again without NVIDIA's driver, and the boot
    goes on from that decision, which is the basic display on such a PC;
  - anything else (`restart`): the picture is gone, and the PC restarts. The next boot reads the record and takes
    the basic display.
- **What nothing here recovers.** A kernel that hangs in the load needs a reset by hand; the boot after it takes
  the basic display. A card that passes the check and then never shows a frame leaves the screen dark until
  someone restarts the PC, and the boot after that takes the basic display too.
- **The HALs** are those of the basic display, set at `early-fs`.
- **The lab** does not unload NVIDIA's driver while `hal=nvidia` (`openbook-pc-setup`): the screen is on it.
- **SELinux.** The probe may list `/vendor/firmware` and read the switcher's properties. The record is in the
  switcher's directory in `/metadata`, under its own rules.
- **Tests.** `anybook_gpu_probe_test` (the decision, the inputs, the recovery rule, the card check);
  `tests/graphics/kms-read-test.sh` (the card read against a stand-in for the kernel);
  `tests/graphics/nvidia-display-record-test.sh` (the record).

## Components and why

### Mesa: prebuilts from the pinned NDK build

- **Source.** `scripts/mesa-android-build.sh` (ANAL-173) builds upstream Mesa **26.2.5**.
  `scripts/graphics-amd-stage-mesa.sh` copies the result into `vendor/anybook/mesa/` in the AOSP tree.
  - The staging script generates an `Android.bp` with one `cc_prebuilt_library_shared` per library. Each library's
    `shared_libs` come from its `DT_NEEDED`, so Soong's ELF checks and the install graph follow the real
    dependencies.
  - It writes `mesa.mk` with the Vulkan version the staged RADV reports, which `graphics-amd.mk` includes.
  - It also writes `PROVENANCE.txt`: versions, the exact options and sha256 sums. The binaries are never committed.
- **Why not `external/mesa3d`.**
  - AOSP 17's `external/mesa3d` is Google's 26.1.0-devel. Its `Android.bp` files are generated by meson2hermetic and
    only build gfxstream, lavapipe, llvmpipe and zink, not radeonsi or RADV.
  - The generator is public at `github.com/gurchetansingh/mesonbuild`, branch `meson2hermetic`. As of 2026-10-16
    its AOSP project configuration (`hermetic/android/aosp_mesa3d.toml` plus platform and dependency TOMLs) is in
    neither tree. Writing those for radeonsi and RADV is the way to an in-tree Soong build (follow-up).
  - Mesa's own `android/Android.mk` meson wrapper needs Kati, while this product builds Soong-only images.
- **Build options** (all in `scripts/mesa-android-build.sh`):
  - **`-Dgbm=enabled`.** This produces `libgbm_mesa.so` (Mesa's own rename on Android ≥ 30, because minigbm owns
    `libgbm.so`) and its DRI backend `gbm/dri_gbm.so`.
  - **`--datadir=etc`.** libdrm_amdgpu's marketing-name table goes to `/vendor/etc/libdrm/amdgpu.ids`, because Soong
    cannot install into `/vendor/share`.
  - **`LIBELF=shared|static`.** The default is **shared**: libelf ships as `libelf_mesa.so` (LGPL-3.0+, its own
    SONAME). `static` links it into `libgallium_dri.so`. This is the switch pending the owner's libelf decision.
  - **`libdrm_amdgpu` is renamed to `libdrm_amdgpu_mesa.so`.** AOSP's `external/libdrm` (2.4.124, too old for Mesa
    26.2, which needs ≥ 2.4.133) owns that name and install path; without the rename the build fails with "multiple
    rules generate …/libdrm_amdgpu.so". The libdrm core is AOSP's vendor `libdrm.so`, which has every libdrm symbol
    Mesa and libdrm_amdgpu 2.4.133 import.
  - **`ANDROID_STRICT=true|false`** (default false since ANAL-177). With android-strict, RADV reports **Vulkan 1.1**
    on Android (`radv_instance.h`); without it, 1.4. `ANDROID_STRICT=true MESA_VARIANT=-strict` still builds 1.1
    for a comparison or a fallback. The two builds differ in `vulkan.radv.so` only; radeonsi, EGL and GBM are
    byte-identical.

### Gralloc: minigbm, amdgpu backend on GBM

- **The problem.** ChromeOS's `amdgpu.c` (in AOSP's minigbm, but never built: AOSP leaves `dri.c` out) reaches
  radeonsi through the DRI driver interface, `__driDriverGetExtensions_radeonsi`.
  - Mesa 24.3+ no longer exports it. Our `libgallium_dri.so` exports only the private `dri2_*`/`driCreateNewScreen3`
    ABI.
- **The patch** (`aosp/patches/external/minigbm/`, applied by `scripts/aosp-patches.sh` on top of the pinned
  revision, reproducible SHA):
  - **`dri_gbm.c`** implements the small `dri.h` interface on Mesa's public, stable **GBM** API instead. `amdgpu.c`
    keeps its format tables, linear GEM path and SDMA logic unchanged.
    - libgbm is `dlopen`ed `RTLD_LOCAL`. minigbm's own `gbm.h` uses different flag values from Mesa's
      (`GBM_BO_USE_PROTECTED`, `GBM_BO_IMPORT_FD_MODIFIER`), so Mesa's values are restated.
    - The GBM device sits on its own render-node fd, so its GEM handles never alias minigbm's. It is created on
      first use.
    - Imports only take a PRIME handle, so app processes, where the mapper and gralloc0 live, load the gallium
      driver only if they map a tiled buffer.
    - Each mapping of a tiled buffer imports its own GBM bo, so it never depends on the creating bo's lifetime.
      `drv_bo_release` runs before `drv_bo_mapping_destroy`, which bit `dri.c`'s design.
    - GBM has no modifier query, so tiled layouts are the driver's implicit choice (`DRM_FORMAT_MOD_INVALID`, with
      tiling in the kernel BO metadata), as Android-Generic's gbm_mesa backend does.
  - **`amdgpu.c`** falls back to **linear-only** when there is no DRI/GBM allocator, or when
    `debug.minigbm.amdgpu.linear_only=true`. `debug.*` is readable by every domain, so the mapper in apps sees the
    same value.
  - **The generic `libminigbm_gralloc`** gains the amdgpu backend. minigbm matches backends by DRM driver name, so
    in the VM the same allocator (Cuttlefish's `com.google.cf.gralloc` APEX, rebuilt from the patched source) still
    picks `virtgpu_virgl`.
- **Compared with Android-Generic's `gbm_mesa`** (Apache-2.0, read for reference): the same idea. Theirs needs their
  patched minigbm backend API and a wrapper library built inside Mesa. Ours fits AOSP 17's minigbm as is and keeps
  the tested ChromeOS amdgpu logic.
- **Mesa's buffer queries.** The NDK build of Mesa has no IMapper backend (it needs libui), so Mesa's `cros`
  u_gralloc asks minigbm's gralloc0 module (`gralloc.minigbm`, `perform(GET_BUFFER_INFO)`).
  `ro.hardware.gralloc=minigbm` selects it.

### Composer and GLES

- **drm_hwcomposer** (`android.hardware.composer.hwc3-service.drm`) drives amdgpu's DC on the KMS node. The kernel
  has no simpledrm, and `efidrm` loads only for the basic display. The composer opens only the card the probe
  pinned (`vendor.hwc.drm.device`).
  - VM products keep their own composer APEXes: Cuttlefish already ships drm_hwcomposer next to ranchu and picks one
    through bootconfig.
  - VINTF rejects two `IComposer/default` declarations ("Conflicting FqInstance"), so a non-APEX copy cannot sit
    next to Cuttlefish's.
  - Our patch sends the color matrix only when it changes (see "Refresh rate").
- **The copy mode** (patch 0004, `vendor.hwc.drm.copy_to_dumb_buffers`). It is for a card that shows only memory of
  its own, such as NVIDIA's open driver, when the renderer is software and the buffers come from the system heap.
  No product sets the property yet.
  - SurfaceFlinger composes every layer. The composer copies each finished frame into one of three dumb buffers of
    the display's card and flips to it. No client buffer gets a framebuffer.
  - It needs a card whose dumb buffers can be allocated, mapped and shown as ABGR8888, XBGR8888, ARGB8888 or
    XRGB8888. Where the plane takes only the other byte order, the copy swaps red and blue.
  - A buffer is written again only after the present fence of a later frame has signalled without an error. A
    wait that timed out, a failed commit and a fence that signalled an error free nothing. When no buffer is known
    to be off screen, the frame is dropped: a flip that never completes costs frames, not the picture.
  - The composer owns the buffers. When the frames change size or format, the old buffers are kept until a frame in
    the new ones is on screen, because removing a framebuffer that is on screen turns its plane off.
  - The frame is read after its fence, inside `DMA_BUF_IOCTL_SYNC`, and the display's memory is only written.
  - Cost: three buffers per display (95 MiB at 3840x2160) and one whole-frame copy per frame on the composer's
    thread. While the frames change size, up to two replaced sets are kept beside the current one, so for that
    moment it can be three times as much (about 285 MiB at that size).
  - Patch 0005: once a frame drawn this way is known to be on screen (its flip completed without an error), the
    composer sets `vendor.hwc.openbook.flip_completed` to `CARD:CONNECTOR`, for any kind of output.
  - Tests: `drm_hwcomposer_unittests` (`ScanoutRingTest`, `CheckFenceTest`, `ScanoutSetsTest`, `ScanoutFormatTest`,
    `CopyPixelsTest`).
  - To try it on a running `userdebug` image: `setprop vendor.hwc.drm.copy_to_dumb_buffers 1`, `stop`, kill
    `android.hardware.composer.hwc3-service.drm`, `start`. The composer logs "Copy mode: 3 dumb buffers of …" with
    the format it chose.
- **ANGLE** comes from `external/angle`: `/system/lib64/lib{EGL,GLESv1_CM,GLESv2}_angle.so`. AOSP 17 has no
  `packages/modules/ANGLE` (the ANGLE APEX) in its manifest.

### SELinux

`sepolicy/vendor` applies to every product:
- **Mesa and gralloc0.** The Mesa libraries, `gralloc.minigbm.so` and `amdgpu.ids` are labelled
  `same_process_hal_file`, because they load into app processes.
- **The probe.** It runs in its own domain `anybook_gpu_probe`, which reads `sysfs` and `sysfs_gpu` (Cuttlefish
  labels its virtio-gpu's IDs `sysfs_gpu`), sets `vendor_anybook_gpu_prop` and the pins, and writes to the kernel log
  (`kmsg_debug_device` on debuggable builds, for `stdio_to_kmsg`). The policy allows that write to every run, but
  `/dev/kmsg` is mode 0600 and root's, so only `--none`, the one run that is root, gets through.
- **No `vendor.mesa.*` label.** Labelling it caused 17 BootAnimation denials. Mesa reads `debug.mesa.*` first, which
  every domain can read.

## Verification

| Check | How | Result |
|---|---|---|
| Image builds | `scripts/aosp-build.sh anybook_cf_x86_64_pc-cp2a-userdebug droid anybook_gpu_probe_test anybook_gpu_probe` | exit 0; about 3 min incremental; sepolicy and VINTF checks pass |
| VM boot | `CF_GPU=amd CF_GPU_MODE=gfxstream_guest_angle CF_DEVICE=anybook_vsoc_x86_64 scripts/cf-boot.sh` | boot_completed +16–18 s, as without this stack |
| VM rendering | `scripts/desktop-capture.sh` | same desktop and windows; renderer ANGLE → gfxstream → RADV (610M) |
| VM performance | `scripts/cf-gfx-bench.sh` | 0 % janky, 5 ms p50–p99 |
| VM SELinux | `dmesg \| grep avc` | no denial from this stack |
| Probe logic | `anybook_gpu_probe_test` (host); the device binary on every fixture; the host binary on real sysfs | G14 → amdgpu; the G14 before amdgpu binds → amdgpu (pci); 610M + RTX 4090 → amdgpu (others=nvidia); Cuttlefish → virtio; NVIDIA-only / radeon / no GPU / QEMU's standard VGA → none, and the `--none` line for each |
| RADV in the VM | `mesa-smoke` (ANAL-173) | HAL opens, `vkCreateInstance(1.3)=VK_SUCCESS`, 0 devices (no AMD GPU in the VM) |
| minigbm in the VM | `amd-android-hwtest` | backend `virtgpu_virgl`, not amdgpu |
| **Image's AMD stack on real AMD silicon** | `scripts/amd-android-hwtest.sh` (610M, RDNA2) | RADV device and a 16 MiB GPU fill with 0 wrong words; radeonsi GLES 3.2 FBO clear with 0 wrong pixels; minigbm picks `amdgpu`, tiled (swizzle mode 27) and linear buffers round-trip through mappings |
| minigbm amdgpu backend, GPU ↔ CPU | `scripts/minigbm-amdgpu-host-test.sh` (Linux, Mesa 26.2 radeonsi, 610M) | 10 usage cases: GPU-rendered content read back through a mapping in another driver instance, a mapping written then sampled by the GPU, linear-only mode, lifetimes |

**Limits of the host GPU checks.** The 610M is RDNA2 (gfx1036). The container has no Android framework, binder or
property service, so these checks exercise the drivers and the allocator code, not the HAL services.
`amd-android-hwtest.sh swapchain` also covers RADV's deferred swapchain bind and its layout for minigbm's
modifier-less buffers (ANAL-176, `docs/g14-desktop.md`).

## Commands

```bash
scripts/mesa-android-build.sh fetch deps setup build install verify -- upstream   # LIBELF=shared, ANDROID_STRICT=false
scripts/graphics-amd-stage-mesa.sh                       # -> ~/anybook/aosp/src/vendor/anybook/mesa (+ mesa.mk, PROVENANCE.txt)
AOSP_JOBS=24 scripts/aosp-docker.sh -d anybook-aosp-build /repo/scripts/aosp-build.sh anybook_cf_x86_64_pc-cp2a-userdebug
docker wait anybook-aosp-build                           # aosp-build.sh applies aosp/patches (scripts/aosp-patches.sh)
CF_GPU=amd CF_GPU_MODE=gfxstream_guest_angle CF_DEVICE=anybook_vsoc_x86_64 scripts/cf-boot.sh up && scripts/cf-boot.sh wait
scripts/amd-android-hwtest.sh                            # the image's AMD stack on this host's AMD GPU
scripts/minigbm-amdgpu-host-test.sh                      # minigbm amdgpu backend, Linux build, same GPU
scripts/gpu-probe-capture.sh > g14.txt                   # probe fixture from any Linux machine (POSIX sh, toybox too)
```

`scripts/aosp-patches.sh --export external/minigbm` writes edited commits back to `aosp/patches/`.

## Known gaps

1. **Scanout of GBM's implicit tiled layout.** HYPOTHESIS: radeonsi picks no DCC for shared surfaces without
   modifiers; otherwise minigbm handles multi-plane layouts.
2. **The G14 product's platform policy.** Only the G14 product uses `sepolicy/platform` (ANAL-199). As of
   2026-10-16 it was expected to need composer policy beyond Cuttlefish's.
3. **Explicit modifiers and DCC.** GBM cannot enumerate modifiers, so buffers use the driver's implicit layout.
   Querying modifiers through EGL (`eglQueryDmaBufModifiersEXT`) in the allocator would allow DCC-capable scanout
   layouts.
4. **YV12 stride on RDNA.** ChromeOS's `amdgpu.c` gives YV12 a chroma stride of 512 for a 640-pixel-wide image (its
   "bad strides" warning). Android CTS YV12 tests may notice.
5. **An in-tree Soong build of Mesa** (meson2hermetic configs for radeonsi/RADV) would give Mesa the IMapper backend
   and drop the prebuilts.
6. **Licensing.** The staged libraries are MIT (Mesa, libdrm) plus LGPL-3.0+ (`libelf_mesa.so`, shared by default).
   See `docs/mesa.md` before shipping images.

## dEQP and CTS on the G14 (ANAL-177)

The graphics check runs dEQP (Vulkan, GLES 2/3/3.1, EGL) and ANGLE's end2end tests on the G14's own drivers,
unattended, as an add-on for an OpenBook live stick. It needs no new image. The same case lists also run on the
build host (the pre-check) and in QEMU and Cuttlefish (plumbing only).

### Results on the G14 (Radeon 890M, gfx1150)

As of 2026-10-17, on a live stick with the add-on, 12 jobs, 834 s in total. The renderer strings show which driver
each pass used: `AMD Radeon 890M Graphics (RADV STRIX1)` for Vulkan, `ANGLE (AMD, Vulkan 1.1.354 (… RADV STRIX1 …),
radv-26.2.5)` for ANGLE, and `AMD Radeon 890M Graphics (radeonsi, strix1, ACO, DRM 3.64, …)` for radeonsi.

| Part | Cases | Pass | Fail | Crash | Not supported | Time |
|---|---|---|---|---|---|---|
| `vk`, RADV 1.1 (android-strict, then shipped) | 66,226 | 43,222 | 8 | 2 | 22,975 | 270 s |
| `vk14`, RADV 1.4 (non-strict) | 66,226 | **45,220** | 5 | 0 | 21,001 | 222 s |
| `gles-angle`, ANGLE on RADV 1.1 | 13,671 | 13,099 | 0 | 0 | 509 | 35 s |
| `gles-mesa`, radeonsi | 13,671 | 13,621 | 0 | 0 | 48 | 33 s |
| `egl`, dEQP app, window surfaces | 1,287 | 847 | 0 | 0 | 438 | 204 s |
| `angle`, ANGLE end2end (CTS helper app) | 2,364 | 1,814 | 2 | 0 | 329 skipped by ANGLE, 219 not in this build | 66 s |

**GPU hangs reset the whole GPU.** With the CP and MES firmware we ship (linux-firmware `38c1a709`, 2026-10-16) and
our 6.18 kernel, GC 11.5 has no working queue or pipe reset ("MES failed to respond to msg=RESET", "The CPFW hasn't
support pipe reset yet"). Any app's GPU hang therefore becomes a full MODE2 reset ("VRAM is lost due to GPU
reset!"): every GPU client loses its device, SurfaceFlinger and SystemUI abort on `EGL_CONTEXT_LOST`, and zygote
restarts the Android UI. One such hang happened in the `vk` pass with 12 concurrent dEQP processes; the same cases
then ran clean under 1.4, so the guilty test is not known (HYPOTHESIS: load-dependent). That is a kernel and firmware
item; what would improve it is in `docs/kernel.md` (ANAL-198 follow-up, item 3).

**Known failures:**

| Case | 1.1 | 1.4 | Cause |
|---|---|---|---|
| `draw.renderpass.ahb.triangle_list` | Fail | Fail | **Real, Android-specific:** rendering into an AHardwareBuffer gives a wrong image (difference 41,493 against a threshold of 0.053). The gralloc (minigbm) and RADV AHB path |
| `info.device_extensions` | Fail | Fail | Mesa 26.2.5 advertises KHR extensions that Android 17's dEQP does not know (`VK_KHR_maintenance11`, `device_fault`, `device_address_commands`, `extended_flags`, `internally_synchronized_queues`, `shader_abort`, `shader_constant_data`). Mesa CI skips this test (`all-skips.txt`) |
| `spirv_assembly.instruction.compute.opfma.fp64.vec4.rte.denorm_flush.float_controls` | Fail | Fail | Wrong result in RADV/ACO; also on RDNA2 |
| `api.copy_and_blit.copy_memory_indirect.size_12.*` (2) | Fail | Fail | Harness: dEQP opens `./vulkan/data/…` relative to its working directory, ignoring `--deqp-archive-dir`. Fixed: `run.sh` runs from the archive directory |
| `api.info.format_properties.{g8_b8r8_2plane_420_unorm, g10x6…, g12x4…}` | Fail | Pass | android-strict only: video format bits without the video extensions |
| `fragment_shading_rate…transfer_queue_concurent…` | Crash | Pass | android-strict only: a null call through `vk::createRenderPass2`, which a 1.1 device does not provide |
| `ray_tracing_pipeline.amber.barycentrics` | Crash | Pass | android-strict only: a null call in `amber::Executor::Execute` |
| ANGLE `MultisampledRenderToTextureWithAdvancedBlendTest.{ClearThenDraw, RenderbufferClearThenDraw}/ES3_1_Vulkan` | — | — | Red 64 where 127 is expected: ANGLE's advanced-blend emulation with multisampled render-to-texture on RADV 1.1. Marked PASS in Android 17's CTS list, so a CTS failure today |

**Compared with the other platforms:**
- radeonsi gives the same result on the 610M and the 890M: 13,621 pass, 0 fail, 48 not supported.
- Cuttlefish's 7 ANGLE end2end `TextureBorderClamp*` failures pass on the G14, so they are gfxstream's.
- None of the G14's failures is in Mesa CI's `radv-fails.txt`, `radv-navi31-fails.txt`,
  `radeonsi-vangogh-fails.txt` or `angle-radv-stoney-fails.txt`. Those RADV and radeonsi lists contain no case of
  the Android mustpass at all. `angle-radv-stoney-fails.txt` lists 92 cases of our GLES subset; the G14 passes all
  92.

### How the run reaches the laptop without a new image

```mermaid title="Graphics check: one boot of the owner's stick"
flowchart TD
  A[boot entry 'OpenBook graphics check'<br/>the stick's own kernel, ramdisks, save-logs bootconfig<br/>+ openbook/gfx/gfx-init.img] --> B[rdinit=/openbook-gfx-init<br/>openbook-live-init from this branch]
  B --> C[logs helper: kernel log to the ESP all along]
  C --> D[Android boots, SELinux permissive<br/>boot_completed + 90 s]
  D --> E[unpack openbook/gfx/payload<br/>into /data/local/tmp/openbook-gfx on the stick<br/>sha256 check of every file]
  E --> F[run.sh, as root, cap 90 min:<br/>blur, vk, vk14, gles-angle, gles-mesa, egl, angle]
  F --> G[run.sh --cleanup: settings back, apps uninstalled]
  G --> H[addon-gfx-out.tar + addon-gfx.txt<br/>+ the usual capture in openbook/logs/live-NNN]
  H --> I[power off]
```

- **The add-on** (`scripts/graphics/make-gfx-check.sh`, then `add-to-live-stick.sh`) only adds files to the
  stick's ESP: `openbook/gfx/` (payload about 88 MB, bzip2; `gfx-init.img`; a README) and
  `loader/entries/openbook-gfx.conf`.
  - The applier writes the entry from the stick's own "save logs" entry, so it always matches the image on the
    stick. It adds `gfx-init.img` before the bootconfig, swaps `rdinit=` and appends
    `androidboot.openbook.addon=gfx androidboot.openbook.addon_timeout=5400 androidboot.openbook.logs_settle=90`.
  - `gfx-init.img` holds `/openbook-gfx-init`, an `openbook-live-init` with the add-on step. The stick's own entries
    keep their own `openbook-live-init`.
- **The add-on step in `openbook-live-init`** (`scripts/installer/live-init.c`, `androidboot.openbook.addon=NAME`),
  in the "save logs" helper:
  - It runs once Android has booted and settled.
  - It streams `openbook/NAME/payload` from the ESP into `tar` inside Android, checks the payload's
    `MANIFEST.sha256`, then runs `run.sh` and `run.sh --cleanup`. The results are tarred back to the ESP, capped at
    32 MiB and at the free space minus 24 MiB.
  - The kernel log keeps flowing to `dmesg.txt` during the long command.
  - On an add-on boot, `openbook-hwtest` and the earlier-boots archive (up to 96 MiB) are skipped, because the ESP is
    shared with the payload. `summary.json` gains an `addon` object.
- **Space on the stick.** A fresh combined image's ESP has about 154.6 MB free; the add-on takes about 89.3 MB.
  - The applier wants 48 MiB to spare for the results and the boot's logs, and refuses otherwise. It names three ways
    out: copy old logs off with `read-stick-logs.sh` and delete them, take the power check off after its run, or
    build the add-on without the two apps (`GFX_APPS=0`, about 40 MB smaller; no EGL or ANGLE end2end).
- **Safety.**
  - The run writes only the stick: its userdata (the payload copy) and its ESP (the results). No internal disk is
    opened.
  - Two settings change: `persist.graphics.egl` (one pass) and keep-screen-on. Two test apps are installed.
    `--cleanup` puts all of it back, and live-init runs `--cleanup` even after a failed or timed-out run.
  - The Vulkan 1.4 driver for `vk14` is bind-mounted only inside its own mount namespace (`gfx-nsbind`: the
    namespace is made a recursive slave first), so nothing else on the system sees it.

### What runs, and why this way

| Part | What | Path | Why |
|---|---|---|---|
| `blur` | the blur check | `scripts/ui/blur-check.sh`, only when the image enables blur | See "Background blur and the renderer properties" |
| `vk` | dEQP-VK | `deqp-binary64` → Android's `libvulkan` → `/vendor/lib64/hw/vulkan.radv.so`, the shipped build | The shipped driver, through the shipped loader, as the CTS reaches it |
| `vk14` | the same cases | RADV built without android-strict, bind-mounted over the shipped file; only for an image that ships 1.1, otherwise it skips itself | The 1.1-or-1.4 comparison |
| `gles-angle` | dEQP-GLES2/3/31 | Android's `libEGL` → ANGLE → RADV (the system driver); pbuffer 256×256, `rgba8888d24s8ms0`, as Mesa CI runs them | What apps get |
| `gles-mesa` | the same cases | `persist.graphics.egl=mesa` for the pass → radeonsi (the "safe graphics" driver) | The fallback driver, and Mesa CI's own comparison point |
| `egl` | dEQP-EGL | AOSP's dEQP app (`com.drawelements.deqp`), window surfaces, through `am instrument`, as the CTS runs it; resumes after a crash | EGL needs a window system: `deqp-binary`'s surfaceless platform has no EGL |
| `angle` | ANGLE end2end | Android 17's CTS helper app (`AngleEnd2EndTestsHelper`, the device side of `CtsAngleEnd2EndTestCases`), with a subset of its expectations file | Android 17's CTS runs these on every new device whose system driver is ANGLE |

- **The runner:** Mesa's deqp-runner 0.23.2 (MIT), the version Mesa 26.2.5's CI pins, built as one static musl
  binary (`build-deqp-runner.sh`). It runs N parallel dEQP processes, restarts after a crash or a 60 s hang, retries
  failures to find flakes, and writes `results.csv` and `failures.csv` in Mesa CI's format.
  - deqp-runner reads dEQP's console output, which dEQP sends to logcat on Android. `libdeqp_stdout.so` (an
    LD_PRELOAD, `deqp-stdout.c`) sends the `dEQP` log tag to stdout instead. The dEQP binary is unchanged.
  - Mesa CI's lists of tests that hang AMD GPUs or take minutes are skipped (`mkskips.sh`: `radv-skips.txt`,
    `radv-slow-skips.txt`, and the dEQP lines of the radeonsi skip lists). Mesa's `all-skips.txt` is deliberately
    not used: it skips `dEQP-VK.info.device_extensions`, which the Android CTS runs.
  - deqp-runner checks the renderer before each pass (`RADV`, `ANGLE` or `radeonsi`), which proves which driver each
    pass used.
- **Jobs:** half the CPUs, at most 12 (12 on the HX 370). Each pass is capped at 20 minutes, and the whole run at
  90.
- **The two apps:**
  - `am instrument` runs Java (`app_process`), which needs init's classpath exports. live-init's environment is
    minimal, so `run.sh` imports them from `/data/system/environ/classpath`; without them it exits 134.
  - dEQP-EGL resumes after a crash with the cases not begun yet. dEQP runs a list in its own tree order, so "behind
    the last case" would re-run cases.
  - ANGLE's own per-test watchdog runs only in its child-process mode, never in the app, so one hanging test blocks
    the whole part. `run.sh` stops the app when gtest's `out.txt` has not grown for 2 minutes (`ANGLE_STALL`), and
    the next round runs the PASS tests not started yet. The test that hung counts as a time-out, at most 8 rounds.
  - The helper app's files live on `/sdcard`, MediaProvider's FUSE view of `/data/media/0`. They are created and
    deleted only through `/sdcard` as the shell user. A file deleted underneath FUSE leaves a stale entry, after
    which the app cannot create `/sdcard/out.txt` ("No such file or directory"); `drop_caches` clears it.
- **Built in our tree:** `scripts/aosp-docker.sh -d … /repo/scripts/aosp-build.sh anybook_g14_x86_64-cp2a-userdebug
  deqp-binary com.drawelements.deqp AngleEnd2EndTestsHelper` builds all three (about 8 minutes, 50 GB cgroup memory
  peak). AOSP 17's `external/angle/android/cts` has the helper app, its JNI library
  `libangle_end2end_tests__library` and the CTS expectations (4,728 tests marked PASS).

### Case lists

- **Source:** the Android CTS mustpass in AOSP 17's `external/deqp` (`android/cts/main`, deqp `eae519aaa698`). For
  each suite, the union of the dated lists a new Android 17 device runs: `*-main-2020-03-01.txt` through
  `*-2026-03-01.txt`, plus the `vk-main-2019…2026-03-01/` directories. That is 3,848 EGL, 14,371 GLES2, 42,804
  GLES3, 37,653 GLES3.1 and 1,760,314 Vulkan cases.
- **Subset:** every Nth case of each source file, so every area keeps its share.
  - Strides: EGL 3, GLES 1 (in full), Vulkan 15, ANGLE end2end 1 (in full). The first G14 run (the results above)
    used EGL 3, GLES2 4, GLES3 8, GLES3.1 8, Vulkan 30 and ANGLE end2end 2; each current list contains those cases.
  - Always kept: the driver-identity groups (`dEQP-VK.info.*`, `api.smoke`, `api.version_check`, `api.info`,
    `*.info.*`).
  - Dropped: `dEQP-VK.wsi.*` (15,245 cases), which needs a native window. The desktop exercises RADV's Android
    swapchain path, and `amd-android-hwtest.sh swapchain` covers its deferred binding.
- **To regenerate:** `scripts/graphics/mkcaselists.py <aosp>/external/deqp/android/cts/main OUT
  --angle-expectations <aosp>/external/angle/android/cts/angle_end2end_tests_expectations.txt`. The output is gzip;
  `caselists.json` holds the sha256 of every source and output.
- **Time on the G14:** the first run's lists took 834 s, about 16.5 minutes from power-on to power-off. The current
  lists (GLES 94,828 cases, Vulkan 124,117, ANGLE end2end 4,728, EGL 1,287) are estimated from the measured rates at
  about 24 minutes with boot when the image ships Vulkan 1.4 (`vk14` skips itself), about 31 while it ships 1.1.

### Pre-check on the build host (Radeon 610M, gfx1036)

`scripts/graphics/pre-check.sh <caselists>` runs the lists with the image's own bionic, `deqp-binary64` and Mesa in
a container, as `amd-android-hwtest.sh` does. There is no property service there, so the path differs from the G14:
- Vulkan goes through `libvk_hal_shim.so` (`vk-hal-shim.c`: it opens RADV's HAL as Android's loader does and exports
  `vkGetInstanceProcAddr`), not Android's `libvulkan`. RADV's Android build exports only its HAL symbol.
- GLES goes through Android's own `libEGL`, which finds radeonsi by its exact file name.
- **ANGLE cannot run there:** it spins in user space right after loading (no system call for 25 s). So `gles-angle`,
  `egl` and `angle` run on the laptop only.
- **The shim adds failures the laptop does not have.** Under 1.1, 47 Amber-based cases fail with "Unable to load
  vkGetBufferDeviceAddress pointer", because the shim hands out RADV's own entry points without the loader's
  mapping; they pass on the G14. Under 1.4, `api.info.android.no_unknown_extensions` and `info.instance_extensions`
  fail because the shim shows RADV's raw extension lists, including `VK_ANDROID_native_buffer`, which Android's
  loader hides (HYPOTHESIS: `api.version_check.entry_points` has the same cause).
- Transfer-queue cases report not supported, because we do not set `RADV_EXPERIMENTAL=transfer_queue` as Mesa CI
  does.

### Plumbing tests off the laptop

These test the add-on, the runner and the two apps, not the G14's drivers.
- **QEMU** (`gfx-qemu.sh`): the add-on on a copy of a live image, 40 cases per list, SwiftShader (no AMD GPU). One
  boot covers the whole chain: unpack and sha256 check, `run.sh`, cleanup, results on the ESP, `live-report.py`'s
  `gfx_*` verdicts and power-off. `vk14` and `gles-mesa` skip themselves without an AMD GPU.
- **Cuttlefish:** our VM product with ANGLE over gfxstream, SELinux set permissive by hand as the stick's entry boots
  it, runs `run.sh`'s two app parts with the full lists.

### Baselines: Mesa CI expectations

- **No gfx1150 files.** Mesa 26.2.5's `src/amd/ci/` has none, and neither does Mesa main at `335d5698` (as of
  2026-10-17).
- **The closest files** (cited by path in Mesa 26.2.5):

| Driver on the G14 (gfx1150, RDNA 3.5) | Closest Mesa CI expectation | Why |
|---|---|---|
| RADV | `radv-navi31-{fails,flakes,skips}.txt` (gfx1100, RDNA3) + `radv-fails.txt` | The nearest architecture; `radv-gfx1201-*` (RDNA4) is the next one |
| radeonsi | `radeonsi-vangogh-*` (gfx1033) and `radeonsi-mendocino-*` (gfx1037) | Mesa CI runs radeonsi only on these RDNA2 APUs; there is no RDNA3 radeonsi job |
| ANGLE | `angle-radv-stoney-*` (GCN, ANGLE on RADV) | The only ANGLE-on-AMD job; architecturally far |

- For the 610M, `radv-raphael-*` is its own GPU (gfx1036) and `radeonsi-mendocino-*` is gfx1037.
- **Differences from Mesa CI** (so the comparison is a guide, not a verdict):
  - Mesa CI runs VK-GL-CTS `vulkan-cts-1.4.6.1`, `opengl-es-cts-3.2.14.0` and main `634a3fc6` on Linux, with the
    Khronos loader and a different list (`vk-main.txt`).
  - We run Android 17's dEQP through Android's loader with the Android mustpass.
  - deqp-runner itself says it "is not a valid way to produce a VK/GL conformance result". These runs measure driver
    behaviour; they are not a CTS submission.
- `scripts/graphics/gfx-report.py DIR --mesa-ci <mesa>/src/amd/ci --radv-gpu navi31 --radeonsi-gpu vangogh` writes
  this comparison for any run: our failures that Mesa CI lists, new ones, and listed ones we pass. `live-report.py`
  calls it for a live-NNN folder with graphics results.

### Vulkan 1.1 or 1.4 (ANAL-174's question): decided, 1.4

**Decision: ship RADV without android-strict, reporting Vulkan 1.4.** From the G14's run (same 66,226 cases, through
Android's loader):
- **Passes:** 1.4 passes 1,998 more cases than 1.1 (45,220 against 43,222). These are cases 1.1 reports as not
  supported.
- **No new failure:** no case fails under 1.4 that passes under 1.1, and 1.4 had no crash and no flake.
- **What 1.4 fixes:** 5 cases that fail only under 1.1 (the video format bits, the transfer-queue crash, the Amber
  ray-tracing crash).
- **Stability:** the GPU hang happened in the 1.1 pass and did not recur with the same cases under 1.4.
- **Parity:** Google's Intel Googlebook ships newer Vulkan than 1.1.

**How it is applied:**
- `scripts/mesa-android-build.sh` builds non-strict by default. `ANDROID_STRICT=true MESA_VARIANT=-strict` builds
  1.1, and `graphics-amd-stage-mesa.sh upstream-strict` stages it.
- `graphics-amd-stage-mesa.sh` writes `vendor/anybook/mesa/mesa.mk` with the version the staged RADV reports.
  `graphics-amd.mk` includes it, so `android.hardware.vulkan.version` is 1.4 with a non-strict build, 1.1 with a
  strict one, and 1.1 without the file.
- `make-gfx-check.sh` puts the second RADV (`vk14`) into the payload only for an image that declares 1.1.
- **Fallback** if 1.4 regresses: `ANDROID_STRICT=true scripts/mesa-android-build.sh setup build install verify --
  upstream`, stage, rebuild. `mesa.mk` brings the 1.1 declaration back with it.

### Owner checklist (until the device agent can do it)

These steps add the check to a live stick that doesn't already carry it.

1. On the build host, build or reuse the add-on: `scripts/graphics/make-gfx-check.sh [NAME]` (default
   `openbook-gfxcheck-<UTC date>`). The output is in `<data dir>/installer/out/NAME-addon/`.
2. Plug in the live stick and find its name: `ls -l /dev/disk/by-id/ | grep usb-`.
3. **Add the check (this writes to the stick's ESP; name the exact device in your reply first):**
   `scripts/graphics/add-to-live-stick.sh /dev/disk/by-id/usb-<stick> <data dir>/installer/out/NAME-addon`. If it
   says there is not enough room, follow its hint (copy the logs off first, or remove the power check after its run).
4. Boot the G14 from the stick, on AC power with the lid open, and pick **"OpenBook graphics check"**. Leave it alone
   for about 30 minutes. Test windows flash now and then. It powers off by itself. If you set a screen-lock PIN or
   password on this stick, remove it first (Settings → Security): the two app parts need an unlocked screen. A swipe
   lock is fine.
5. Back on the build host: `scripts/installer/read-stick-logs.sh /dev/disk/by-id/usb-<stick>`. It copies
   `openbook/logs/` read-only and runs `live-report.py`, which runs `gfx-report.py`.
6. Attach to the issue the newest `live-NNN/` folder: `summary.json`, `report.md`, `addon-gfx.txt`,
   `addon-gfx-out.tar`, `dmesg.txt`, and `logcat-final.txt`. Or reply "stick attached".
7. Optional: `scripts/graphics/add-to-live-stick.sh --remove /dev/disk/by-id/usb-<stick>` takes the add-on off
   again.

**For the device agent (ANAL-193):** the same payload runs by hand, unattended, on an installed or live OpenBook:
`su 0 sh /data/local/tmp/openbook-gfx/run.sh OUT` and then `run.sh --cleanup`. The machine-readable results are
`OUT/parts.jsonl`, each part's `run/results.csv.gz` and `failures.csv`, `egl/egl-*.qpa.gz` and `angle/output.json`.
`gfx-report.json` (schema `openbook-gfx-report/1`) and `report.json`'s `gfx_*` verdicts summarise them. `GFX_PARTS`,
`GFX_JOBS` and `GFX_QUICK` choose what runs.

### Open items

1. **ANGLE, the EGL app and ANGLE end2end on RADV 1.4.** The first G14 run had them on the 1.1 build, because the
   second build reaches only native processes through `gfx-nsbind`. A run on an image with 1.4 covers them.
2. **AHardwareBuffer rendering:** `draw.renderpass.ahb.triangle_list` renders a wrong image under both builds. Apps
   and media that hand AHBs to Vulkan depend on this path; the next step is a small reproducer with the image's
   minigbm and RADV on the 610M.
3. **GPU hang recovery:** GC 11.5 has no per-queue reset with our firmware and kernel. Kernel and firmware lane: check
   newer MES/CP firmware and amdgpu queue reset for GC 11.5.
4. ANGLE `MultisampledRenderToTextureWithAdvancedBlendTest` (2 cases, ES 3.1): a CTS failure today. Re-check on
   RADV 1.4 before looking further.
5. `info.device_extensions`: hide Mesa's newer KHR extensions on Android with a Mesa patch, or accept this CTS
   failure.
6. `android.software.vulkan.deqp.level` and `opengles.deqp.level` are undeclared; declare them once the full lists
   pass.
7. ANGLE off the laptop: its user-space spin without a property service is not understood. A property area in the
   pre-check container could fix it.
8. `dEQP-VK.wsi.*` is not covered. A window-backed Vulkan run would need the dEQP app with the Vulkan lists, which
   is slow: one process.
9. Strict mode's `format_properties` video bits are a possible Mesa issue under android-strict, moot with 1.4. Report
   upstream only with the owner's OK (outward-facing).
10. These are subsets of the CTS lists, not a CTS run: no tradefed and no `CtsDeqpTestCases` module. A full CTS
    needs a host-driven run over adb, which the live stick does not offer yet.

## Background blur and the renderer properties (ANAL-203)

As of 2026-10-17. The UI side is in `googlebook-ui.md` §2.3.

### Who draws what

| | OpenBook G14 (`anybook_g14_x86_64`) | OpenBook Cuttlefish (`anybook_cf_x86_64_pc`, `gfxstream_guest_angle`) | Googlebook (`ruby`) |
|---|---|---|---|
| SurfaceFlinger's RenderEngine | **SkiaGL**, threaded, on ANGLE → Vulkan → RADV (C: logcat on the G14 shows `Threaded RenderEngine with SkiaGL Backend (Ganesh)`) | SkiaGL on ANGLE → gfxstream → the host's RADV (C) | Skia **Graphite** on Vulkan (inferred from its properties and flags, below; not observed running) |
| HWUI (apps, SystemUI, Launcher) | **SkiaGL** (`ro.hwui.use_vulkan` unset) on ANGLE | **SkiaVk**: Cuttlefish's launcher sets `debug.hwui.renderer=skiavk` for gfxstream | SkiaVk (`ro.hwui.use_vulkan=true`) |
| Background blur | **on**; on the G14, `Background Blurs Enabled (Kawase dual-filtering V2 algorithm)`, radius 51 px behind the shade | on (inherited from `device/google/cuttlefish`) | on |
| Blur algorithm | `KawaseDualFilterV2`, AOSP 17's default (`debug.renderengine.blur_algorithm` unset) | the same (C: `RenderEngine chosen blur algorithm`) | not read |

The blur itself is drawn by RenderEngine, on the GPU, when SurfaceFlinger composes a frame that has a blurred layer.
A blurred layer forces GPU composition for that frame. In Cuttlefish, SurfaceFlinger composed none of the shade's
frames on the GPU with blur off and about two thirds with it on (the composer HAL handles the rest). On the G14,
drm_hwcomposer uses only the primary plane (`ro.vendor.hwc.use_overlay_planes=false`), so SurfaceFlinger composes
most frames on the GPU anyway and blur adds only its own passes (HYPOTHESIS until the G14 blur part reports).

### What the three Googlebook properties do in AOSP 17 (C, read from the source)

| Property | What it does | Our G14 today |
|---|---|---|
| `ro.hwui.use_vulkan=true` | HWUI's default pipeline in every app process becomes SkiaVulkan (`frameworks/base/libs/hwui/Properties.cpp`, `peekRenderPipelineType`). `debug.hwui.renderer=skiagl\|skiavk` overrides it | unset: SkiaGL, i.e. GLES through ANGLE on RADV |
| `debug.renderengine.vulkan=true` | Debug override of the read-only aconfig flag `com.android.graphics.surfaceflinger.flags.vulkan_renderengine` (`FlagManager`): RenderEngine on Skia Ganesh over Vulkan, if `RenderEngine::canSupport(Vk)` can create a Vulkan device when SurfaceFlinger starts; GL otherwise | flag off, property unset: GL |
| `debug.renderengine.graphite_desktop_optin=true` | RenderEngine on Skia **Graphite** over Vulkan, when the flag `graphite_renderengine_desktop_rollout` is also on (`SurfaceFlinger.cpp`, `shouldUseGraphiteIfSupported`). Graphite implies Vulkan | **the flag is already on in our build**, as in Googlebook's, and AOSP 17 compiles Graphite into `librenderengine` unconditionally, so this one property would switch our RenderEngine to Graphite |

- `debug.renderengine.backend` (`skiagl`, `skiaglthreaded`, `skiavk`, `skiavkthreaded`) overrides all of them.
- SurfaceFlinger reads them once at start, and HWUI once per process. A trial on a userdebug build needs `setprop`,
  then `stop; start`.

### Why they stay off for now (ANAL-177 context)

- On the G14 every path ends on RADV anyway: today through ANGLE (GLES on Vulkan), after a switch directly. Switching
  removes the ANGLE layer, but moves SurfaceFlinger and every app onto RADV paths that dEQP flagged:
  - **`dEQP-VK.draw.renderpass.ahb.triangle_list` fails on the 890M** under both Vulkan builds (the failures table
    above). It renders into an AHardwareBuffer, which is what HWUI's and RenderEngine's Vulkan backends do with every
    gralloc buffer. HYPOTHESIS: either switch would draw wrong pixels on the G14 until that case passes.
  - A GPU hang is a full GPU reset that restarts the UI (open item 3 above). More direct Vulkan use in SurfaceFlinger
    widens that exposure.
- **Evidence to collect before flipping any of them,** one at a time, RenderEngine before HWUI (HWUI touches every
  app):
  1. the AHB case passes on the G14, plus `dEQP-VK.wsi.*` (not covered yet; open item 8);
  2. a desktop soak on the G14 with the property set by hand (`setprop`, `stop; start`): the blur check below plus
     Settings scrolling for an hour, with 0 amdgpu fault or reset lines;
  3. frame stats against the GL path, with the same check.

### The blur part of the graphics check (G14, unattended)

The graphics add-on (`scripts/graphics/gfx-run.sh`) starts with a `blur` part when the image enables blur. It runs
`scripts/ui/blur-check.sh` from the payload, about 7 minutes. The part:
- opens and closes the notification shade and Quick Settings 20 times each, with blur on, off, on and off;
- records SystemUI's `dumpsys gfxinfo` and SurfaceFlinger's TimeStats for each set;
- records the layers SurfaceFlinger blurs behind the open panel, and takes four screenshots;
- counts amdgpu fault and reset lines, and watches the PIDs of SurfaceFlinger, SystemUI and system_server.

`gfx-report.py` passes the part to `scripts/ui/blur-report.py`, and `live-report.py` turns it into the `gfx_blur`
verdict. The thresholds are in `googlebook-ui.md` §2.3.

## Refresh rate on the G14's 120 Hz panel (ANAL-212)

As of 2026-10-18. Two things kept the G14 at 60 frames a second on a 120 Hz scanout, and both are fixed:
- **The render-rate policy.** AOSP's `config_defaultRefreshRate` of 60, which our desktop RRO inherited from the AOSP
  desktop emulator image, capped the render rate at 60. Googlebook sets it to 0; so do we.
- **A full display update on every flip.** drm_hwcomposer registered a new color-matrix blob for every commit, so
  amdgpu re-programmed the planes each frame and every flip landed a vblank late. Our patch sends the matrix only
  when it changes.

### What the panel offers, and what each layer does with it (C)

- **Panel** (Samsung `ATNA40CU05-0`). Two 2880×1800 timings with the same 652.27 MHz pixel clock:
  - 120 Hz in the DisplayID 2.0 block (type 7, marked preferred);
  - 60 Hz in the base EDID, made by stretching the vertical back porch to 1832 lines.
  - The panel also does 48–120 Hz adaptive sync (DisplayID adaptive-sync block, AMD VSDB).
- **amdgpu → KMS:** 13 modes. The two native ones plus 11 scaled ones at 120 Hz, from amdgpu's common-mode list. The
  120 Hz mode comes first.
- **drm_hwcomposer** (`external/drm_hwcomposer`, `hwc/HwcDisplayConfigs.cpp`) gives every mode its own config group,
  and its preferred config is the 120 Hz mode. SurfaceFlinger switches modes only within a group, unless "match
  content frame rate" is set to always. So the panel stays at 120 Hz (`activeMode=… vsyncRate=120.00 Hz`). VRR is
  not exposed: `vrrConfig=N/A` and `hasArrSupport false`, and `hwc3/ComposerClient.cpp` says
  `TODO: Populate vrrConfig`.
- **DisplayModeDirector** (`frameworks/base/services/core/java/com/android/server/display/mode/`) votes
  `PRIORITY_DEFAULT_RENDER_FRAME_RATE` = render rate in [0, `config_defaultRefreshRate`]. This is its lowest
  priority, below the app-request cutoff, so the cap lands in the primary range and not in the app-request range.
  With the AOSP default the G14 shows `primaryRanges={physical=[0, inf], render=[0, 60]}` and
  `appRequestRanges={… render=[0, inf]}`.
  - Touch boost ranks inside the primary range (`RefreshRateSelector.cpp`), so touch boost also stops at 60.
  - Only explicit app votes reach 120.
  - On a 75 Hz QEMU display, the highest divisor at or under 60 is 37.5, so VMs draw at 37.5 frames a second.
  - Before the fix, an hour-long default session on the G14 spent 99.7 % of its screen-on time drawing at 60.

### What the references set

| | `config_defaultRefreshRate` | `config_defaultPeakRefreshRate` | Where |
|---|---|---|---|
| AOSP default | 60 | 0 (no ceiling) | `frameworks/base/core/res/res/values/config.xml` |
| AOSP desktop emulator (`sdk_gdesktop_x86_64`), the source of our desktop RRO | not set (60) | not set | its overlay values |
| Googlebook (`ruby`) | **0** | **1000** | `/product/overlay/FrameworkDesktopOverlay.apk` (read offline with aapt2) |
| Cuttlefish | 0 | 1000 | `device/google/cuttlefish/shared/overlays/core` |

Googlebook's `ruby` image (read offline, nothing copied):
- It also uses drm_hwcomposer (`/vendor/etc/init/hwc3-drm.rc`).
- It sets `ro.surface_flinger.set_idle_timer_ms=1000`.
- It has per-panel display configs (`/vendor/etc/displayconfig/display_id_*.xml`). These cap the refresh rate by
  thermal status: 61 at severe and critical, 31 at emergency and shutdown.
- It shows no "Smooth display" switch (`config_show_smooth_display` is unset).

### The policy change

`device/anybook/common/desktop/overlays/framework/res/values/config.xml`: `config_defaultRefreshRate=0`,
`config_defaultPeakRefreshRate=1000`, the same values as Googlebook. Every AnyBook desktop product gets them:
- 0 removes the default render vote.
- 1000 means no ceiling, so a 144 or 240 Hz laptop panel also gets its top rate. DisplayModeDirector also needs one
  of the two values to be non-zero.

Unchanged behaviour:
- **SurfaceFlinger still picks the render rate from content.** Content detection and the 200 ms touch timer are on
  by default in AOSP 17, because `enable_frame_rate_override` defaults to true. The frame-rate categories are
  `normal=60, high=90`, so content that only asks for "normal" can still draw at 60. This is the same policy
  Googlebook runs.
- **Battery saver** still caps the render rate at 60 (`PRIORITY_LOW_POWER_MODE_RENDER_RATE`).
- **The scanout stays at 120 Hz**, as before.

**Check a stick that predates the fix:** Developer options → "Force peak refresh rate" sets `min_refresh_rate` to
infinity. That vote has priority 3 and conflicts with the default vote at priority 0, so DisplayModeDirector drops
the default vote. The result is a constant 120 Hz render rate, with no lowering for idle content. Use it as a test
only, not as the fix.

### The composer change: send the CTM only when it changes

- **Symptom.** With the policy fixed, SurfaceFlinger runs at 120 Hz, but frames reach the panel only every 16.7 ms:
  drm_hwcomposer commits about 2.2 ms after a vblank, its present fence signals about 14 ms later, and SurfaceFlinger,
  seeing the previous frame still pending, skips every other vsync. RenderEngine needs only about 3 ms a frame, and
  every app shows it, so this is the whole system. Before the policy fix, drawing every other vblank hid it.
- **Cause.**
  - Every flip goes through DC's full `commit_planes_for_stream`, never `commit_planes_for_stream_fast`. Each runs
    the bandwidth step (`dcn35_update_clocks`), waits about 4 ms and programs the flip after the next vblank, so it
    latches one vblank late.
  - amdgpu logs "Disabling DRM plane" then "Enabling DRM plane" for every commit. `should_reset_plane()` returns true
    each frame, because the CRTC's `color_mgmt_changed` is set: "CRTC Degamma changes currently require us to
    recreate planes".
  - drm_hwcomposer passes the color matrix with every frame (the identity when there is none), and
    `SetCtmIfNeeded()` registers a **new CTM blob for every commit**. The kernel counts any new CTM blob as a
    color-management change, even when the matrix is the same.
  - Googlebook avoids this: with `vendor.hwc.drm.enable_color_pipeline=true`, drm_hwcomposer sets the CTM to 0 (no
    blob), which is not a change.
- **Fix:** `aosp/patches/external/drm_hwcomposer/0001-OPENBOOK-drm-send-the-CTM-only-when-it-changes.patch`.
  drm_hwcomposer remembers the last committed matrix (`KmsState::ctm`) and leaves the CRTC's blob alone while the
  matrix is unchanged. A failed or test-only commit doesn't update the cache.
- **Measured on the G14** (Settings scroll, 8 s; as of 2026-10-18):

  | | Unpatched composer | Patched |
  |---|---|---|
  | Present intervals | 16 ms × 477 | **8 ms × 959** |
  | Missed frames | 490 | **0** |
  | DC update types (1.5 s) | full 91 | **fast 181** |
  | Plane re-adds | 182 | **0** |
  | New CTM blobs | 91 | **0** |

- **Gotcha for trying a composer build on the laptop:** a bind-mounted HAL binary must not come from `/data`. `/data`
  is `nosuid`, so init can't enter the HAL's SELinux domain, and the laptop reboots. Stage it on a tmpfs mounted
  without `nosuid`.
- **Separate, minor:** after an idle period, amdgpu allows DCN 3.5 idle optimizations (`amdgpu_dm_ips_status`). DC
  then makes the first commit after idle a full update too. That costs one late frame when motion starts, not a
  steady 60 fps.

### Tests

- **Static (C):** `aapt2` links the RRO against the G14 product's `framework-res.apk`. `idmap2` (policies public and
  product, overlayable checks on) maps both values: `0x010e007a` (`config_defaultRefreshRate`, base 60) and
  `0x010e0077` (`config_defaultPeakRefreshRate`, base 0).
- **QEMU:** `scripts/graphics/refresh-qemu.sh IMG RUN` boots a copy of a live image on its console entry and records
  what the RRO resolves to, DisplayModeDirector's votes, SurfaceFlinger's scheduler dump, and SurfaceFlinger's render
  rate while Settings scrolls under `input swipe`. `scripts/graphics/refresh-report.py` turns that into
  `refresh.json` and `refresh.md`. On the 75 Hz QEMU display the fix moves the scroll render rate from 37.5 to
  75 Hz; with no idle timer set, the VM draws at 75 idle included.
- **Every live boot:** `scripts/installer/live-report.py` has a `refresh_rate` verdict, on both G14 and VM sticks. It
  passes when the active mode is the fastest mode and the primary render range reaches it.
- **On the laptop:** `scripts/graphics/g14-flip-check.sh [--scroll]` gives SurfaceFlinger TimeStats and kernel probe
  counts: DC update types, plane re-adds, new CTM blobs.

### Not done, in order of value

1. **Adaptive sync (VRR / ARR).**
   - What exists: the panel does 48–120 Hz, and amdgpu offers `vrr_capable` and the CRTC's `VRR_ENABLED` (from
     amdgpu's code; not yet read on the G14).
   - What's missing: drm_hwcomposer populates no `VrrConfig` and never sets `VRR_ENABLED`.
   - Exposing it would let SurfaceFlinger pace 24, 30 and 48 fps content without judder, and lower the panel's real
     refresh rate. HYPOTHESIS: that is the main power gain on battery.
   - Size: drm_hwcomposer work (HWC3 VRR configs, the CRTC property, present timing), plus CTS. It needs its own
     issue.
2. **Thermal limits as on Googlebook.** This needs a DisplayDeviceConfig file for the G14 panel,
   `/vendor/etc/displayconfig/display_id_4633223054480985600.xml` (the G14's display ID). That file also needs the
   panel's brightness-to-nits map, so it is its own task.
3. **The idle timer** (`ro.surface_flinger.set_idle_timer_ms=1000`, as on Googlebook). Deferred:
   - Our composer never changes the physical mode, so the timer would only lower the render rate of an idle screen,
     which composes nothing anyway.
   - It can delay the first frame of the next motion.
   - Measure it with VRR, not before.
4. **A physical 60 Hz mode on battery: not worth it before VRR.**
   - The EDID's 60 Hz timing stretches the vertical back porch. amdgpu's seamless path (`is_freesync_video_mode`,
     with the experimental `amdgpu.freesync_video=1`) needs a front-porch stretch.
   - HYPOTHESIS, from reading `amdgpu_dm.c` (not measured): switching 120 → 60 is a full modeset with a visible blank.

## YV12 frames restarting the desktop (ANAL-210)

Before the fix, RADV's Android hardware-buffer properties had no YV12 mapping. A YV12 frame (Photos triggered it
with 384×640 frames) made ANGLE reject the EGLImage with 0x300c, and SurfaceFlinger aborted in
`GaneshBackendTexture`, which restarted the Android UI. Synthetic buffers reproduce it without Photos or microG.

`mesa/patches/upstream/0005-*` maps YV12 to Vulkan's three-plane 4:2:0 format. The existing Mesa layout importer
swaps the U/V offsets and preserves gralloc strides. As of 2026-10-19 the G14 passes 15/15 headless
import-and-colour checks with the patch. No renderer switch, weakened fatal check, app data reset or account change
is needed. `docs/BUILD.md` has the reproducer (`scripts/graphics/ahb-import-check.c`). Full Photos use still needs an
app check.
