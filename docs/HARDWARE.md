# Hardware

The hardware OpenBook targets, the driver and firmware for each component, and how far each one works. The first
target is the ASUS ROG Zephyrus G14 (2025). The topic docs linked from the tables have the details.

## Target device: ASUS ROG Zephyrus G14 (2025)

- **Board `GA403WR`** (BIOS `GA403WR.309`), not GA403WP: Ryzen AI 9 HX 370 (Zen 5), Radeon 890M, and the RTX 5070 Ti
  Laptop GPU (GB205, 12 GB, 110 W; ASUS G14 2025 spec page, checked 2026-10-16 in ANAL-187). The RTX 5070 Laptop
  (GB206) is the GA403WP/GA403UP.
- The facts below come from the laptop's own inventory (2026-10-16), its kernel logs and our G14 sessions.

Labels: C = confirmed (inventory from the laptop, kernel source, or linux-firmware contents), R = reported (ASUS,
reviews or community), U = unknown.

| Component | Part | Linux driver | Firmware | Label |
|---|---|---|---|---|
| CPU | Ryzen AI 9 HX 370: 4× Zen 5 + 8× Zen 5c, 24 threads; AVX-VNNI and AVX-512 (incl. VNNI, BF16) present | amd-pstate | — | C (inventory) |
| RAM | 32 GB LPDDR5(X) at 8000 MT/s, 4× 8 GiB Samsung `K3KL9L90DM-MGCU` (dmidecode) | — | — | C |
| iGPU | Radeon 890M, RDNA 3.5, gfx1150, `1002:150e` rev c1 | amdgpu, Mesa radeonsi/RADV | `amdgpu/gc_11_5_0*`, `dcn_3_5*`, `psp_14_0_0*`, `sdma_6_1_0`, `vcn_4_0_5` | C |
| dGPU | RTX 5070 Ti Laptop: GB205M `10de:2f58`, HDMI audio `10de:2f80`, at `64:00.0` behind `00:03.1`, PCIe 4.0 x8 | NVIDIA's open kernel driver 615.78.08, loaded after boot in Hybrid for runtime power management; nouveau (GB20x since 6.16) built but blocklisted (`docs/nvidia-open.md`) | GSP firmware from NVIDIA's 615.78.08 driver package, `/vendor/firmware/nvidia/615.78.08/`; nouveau would use linux-firmware's `nvidia/gb202/gsp/*-570.144` (`gb205`/`gb206` link to it) | C (`dmesg`). Apps use it through OpenBook NVK since 0.1.0-preview.3 (`docs/nvk-openbook.md`) |
| Display | 14" 2880×1800 OLED, Samsung `ATNA40CU05-0` (EDID `SDC` product 16796): 120 Hz (DisplayID, preferred) and 60 Hz (base EDID) timings, 48–120 Hz adaptive sync, HDR static metadata, max 617 cd/m² | amdgpu DC. On Linux 7.2 amdgpu leaves PSR off for this panel (`PSR support 0`; sink PSR version 1). Android scans out and draws at 120 Hz (`docs/graphics-amd.md`, "Refresh rate"). No VRR in drm_hwcomposer yet | — | C (EDID; G14 dumps) |
| Graphics switching | MUX + NVIDIA Advanced Optimus; today Hybrid: `gpu_mux_mode=1` (Optimus), `dgpu_disable=0` | asus-wmi `dgpu_disable`/`gpu_mux_mode` (6.18), asus-armoury (6.19+) | — | C. Modes and their safety rules: `docs/nvidia-graphics-modes.md` |
| Backlight | `amdgpu_bl1` (raw, max 400000) on `card1-eDP-1` in Optimus/Integrated mode on Linux; `amdgpu_bl0` (0–399000) on OpenBook's kernel. `nvidia_wmi_ec_backlight` loads but registers no device | amdgpu | — | C. A dGPU-only MUX mode would likely switch to nvidia-wmi-ec-backlight (hypothesis) |
| NPU | XDNA 2, `1022:17f0` rev 10 | amdxdna | `amdnpu/17f0_10/*` | C |
| Wi-Fi / BT | MediaTek MT7925 `14c3:7925`; BT `0489:e11e` on USB | mt7925e, btusb + btmtk | `mediatek/mt7925/*` (build `20260414`) | C |
| Audio | Realtek ALC285, codec SSID **1043:1024**, plus 2× Cirrus CS35L56 on I2C (`CSC3556`) | snd-hda-intel with quirk `ALC285_FIXUP_ASUS_GA403U_HEADSET_MIC` (mainline cbd46cbc5470, backported to OpenBook's 6.18), cs35l56-hda-i2c, serial-multi-instantiate | `cirrus/cs35l56-b0-dsp1-misc-10431024-spkid1{.wmfw,-amp1.bin,-amp2.bin}`: WHENCE links to the 10431044 tuning and `CS35L56_Rev3.11.16.wmfw` | C. The laptop loads the spkid1 set (`dmesg`). Headset mic broken upstream (R) |
| Internal mic | On the HDA codec: `ALC285 Analog` is the only capture device. ACP 7.0 (`1022:15e2` rev 70) binds `snd_acp_pci` but registers no capture PCM | snd-hda-intel | — | C (inventory) |
| Touchpad | ELAN `ASCE1206:00 04F3:3315`, I2C HID on AMDI0010: five slots, X 0–3905, Y 0–2382, 31 units/mm, palm tool type, no pressure or contact-size axes | i2c-hid-acpi, i2c-designware, pinctrl-amd, hid-multitouch | — | C |
| Keyboard | ASUS N-KEY `0b05:19b6` | hid-asus, asus-wmi | — | C |
| Webcam | `3277:0060` FHD UVC | uvcvideo | — | C |
| Card reader | Realtek RTS525A `10ec:525a` | rtsx_pci, rtsx_pci_sdmmc | — | C |
| Storage | SK hynix PVC10 NVMe | nvme | — | C |
| Ports | USB4 router `1022:151c`, UCSI (`USBC000`), USB-C 3.2, 2× USB-A, HDMI 2.1 | thunderbolt, ucsi_acpi | — | C USB4/UCSI, C spec rest. **HDMI is on the dGPU:** amdgpu exposes eDP and 8 DP connectors but no HDMI-A, so without the dGPU's display, external displays go through USB-C |
| Power | `AMDI000A` amd_pmc, `AMDI0103` amd-pmf, `AMDI0104` amd_hfi; s2idle only; battery A32-K55, about 65 Wh at full charge (4.063 of 4.580 Ah design, as of 2026-10-17) | amd_pmc, amd-pmf, amd_hfi, battery, ac | — | C |
| Security | TPM2 `MSFT0101` (Pluton, firmware 10.6.0.4), Secure Boot disabled, UEFI 2.90. db/KEK hold the Microsoft 2023 CAs (UEFI CA, Windows UEFI CA, KEK CA) and ASUS 2023 keys; dbx 20260402 | tpm_crb | — | C. Whether the 2011 Microsoft CAs are also in db is U |

### Collecting the inventory
Run this on the laptop, as your normal user, from its installed Linux or a live USB:
```bash
git clone https://github.com/Mhsbrian/OpenBook && cd OpenBook
scripts/hw-inventory.sh               # installs the tools, then collects everything (asks for your sudo password)
scripts/hw-inventory.sh --no-install  # same, with the tools already installed
scripts/hw-inventory.sh --no-root     # no sudo: no dmesg, dmidecode or ACPI tables, no install
```
By default it installs read-only diagnostic tools with pacman, apt-get or dnf: pciutils, usbutils, alsa-utils, iw, dmidecode, vulkan-tools, mesa-utils, edid-decode (`v4l-utils` on Arch), acpica (`iasl`) and fwupd. A package that fails to install is skipped. Apart from those packages it changes nothing on the machine. Through sudo it reads `dmesg`, `dmidecode` and the ACPI tables, minus MSDM/SLIC, which hold the Windows product key. It also decodes the tables to `.dsl` with `iasl`.

It writes `anybook-hw-<board>-<date>.tar.gz`, with serials, UUIDs and MAC addresses redacted, and the panel EDID with its serial number and date replaced. Attach that file to the device's hardware issue (ANAL-175 for the G14).

### Bring-up notes and risks
1. **Android runs on the Radeon 890M.** Keep the MUX in Hybrid (iGPU) mode. In dGPU-only MUX mode the internal panel is wired to the NVIDIA GPU, which OpenBook cannot drive yet.
   - With no driver bound, the dGPU stays in D0 for the whole session: the PCI core keeps an unbound device in D0, and `snd_hda_intel` holds its HDMI-audio function awake (`docs/nvidia.md` §1).
   - OpenBook powers it down two ways: NVIDIA's open driver takes it to runtime D3cold in Hybrid (`docs/nvidia-open.md`); without the driver, the early-boot `dgpu-pm` hook lets the unbound GPU reach D3cold. `dgpu_disable=1` (Eco) removes it entirely, but darkens HDMI.
   - `scripts/dgpu-power-check.sh` verifies the state on Linux and on OpenBook.
2. **AVX-VNNI.** The CPU is the HX 370 (Zen 5), so Google's Panther Lake-tuned binaries meet their ISA baseline (`docs/PLAN.md` §3, "CPU ISA"). The Zen 4 risk applies only to a Zen 4 build host.
3. **Audio needs several pieces:** the HDA Realtek codec with the 1043:1024 quirk, and the cs35l56 amplifiers. The internal mic is on the HDA codec. linux-firmware has the amps' tuning for 10431024 as links to the 10431044 files; the speaker-ID GPIO selects the spkid1 set on this unit. The codec's ALSA card number changes with the dGPU's presence (`docs/g14-audio-net.md` §2).
4. **Fan and power tuning:** mainline `asus-armoury` has a power-limit table for the GA403WR (6.19+). The 6.18 kernel has the older `asus-wmi` `ppt_*` attributes.
5. **Panel power saving on Linux 7.2** (as of 2026-10-16): 4 s2idle cycles completed with no amd_pmc errors, and amdgpu kept PSR off for the panel. One `WARNING` in `dc_dmub_srv_apply_idle_power_optimizations` (`dc_dmub_srv.c:1710`) appeared after about 23 hours. If the display hangs on idle on our 6.18, turning off DCN idle power states is the first thing to try (hypothesis).
6. **Safety:** nothing on the internal NVMe or the firmware gets flashed, repartitioned or wiped without explicit confirmation that names the device.
7. **No USB device mode.** `/sys/class/udc` is empty and all USB controllers are xHCI hosts; the USB4 router (`67:00.5`) has no driver in our kernel. adb therefore runs over IP only (tcp:5555, Wireless debugging); a USB cable to the build host carries nothing. A USB-Ethernet adapter's driver (the GKI's `r8152`, `ax88179_178a`, `asix`, `aqc111`, `cdc_ether`, `cdc_ncm`) loads when the adapter is plugged in, after 0.1.0-preview.4 ("Network cards and pointers of other laptops"); adb over such an adapter has not been tried on the G14. See `docs/adb-debug.md` (ANAL-222).

## Enablement checklist: G14 2025

"On the G14" means shown on the laptop with logs. The dates are in each row's topic doc.

| Area | Kernel / driver | Userspace | Status |
|---|---|---|---|
| GPU | amdgpu, linux-firmware `amdgpu/*` | Mesa radeonsi/RADV (Vulkan 1.4), minigbm, drm_hwcomposer, ANGLE | **On the G14:** amdgpu binds the 890M; SMU, DCN 3.5 and DMUB firmware load; the desktop runs on the panel through ANGLE on RADV, minigbm and drm_hwcomposer at 120 Hz. dEQP and ANGLE end2end ran on the 890M. Known gaps: AHardwareBuffer rendering in RADV, and a GPU hang means a full GPU reset (no per-queue reset on GC 11.5 with our firmware). YV12 buffers needed a RADV format mapping (Mesa patch 0005; a driver defect, not a hardware fault). `docs/graphics-amd.md` |
| CPU power | amd-pstate (EPP) | power HAL | Built into the kernel (`X86_AMD_PSTATE=y`). **On the G14:** `amd-pstate-epp`, status active, max 5.16 GHz; the power HAL's EPP hints work. `docs/power-input.md` |
| Suspend | amd_pmc (s2idle) | system_suspend | **On the G14:** s2idle works under Android (screen timeout or lid, then wake by key, touch or lid), but **S0i3 is never reached**. The dGPU, `\_SB_.PCI0.GPP0.SWUS` and the driverless PSP are ruled out; the SMU points at MPM or the USB4 routers (hypothesis). The laptop's own Linux 7.2 shows no S0i3 failure. `docs/power-input.md` §1 |
| Touchpad / touch | i2c-hid-acpi, pinctrl-amd, hid-multitouch | gestures library (`TouchpadInputMapper`) | `PINCTRL_AMD=y` and `X86_AMD_PLATFORM_DEVICE=y` in OpenBook GKI. **On the G14:** the ELAN touchpad registers as Touchpad + Mouse input devices, and the gestures library drives it. Its descriptor's vendor page `0xFF01` makes hid-input set `EV_REP`, so the kernel autorepeats `BTN_TOOL_FINGER`; Android turns that off (EventHub patch, `docs/power-input.md` §2). Tap dragging is on; a reported tap-drag/scroll failure is not yet reproduced (`docs/touchpad-behavior.md`) |
| Audio | snd-hda-intel (ALC285, SSID 1043:1024 quirk backported), cs35l56-hda-i2c; internal mic on HDA | AOSP's AIDL example HAL, primary module on the codec's card (OpenBook patches + `openbook-audio-setup`) | **On the G14:** speakers, built-in mic, browser and Bluetooth audio work under enforcing, with clean Android playback and capture. Not yet shown: the headphone jack, MediaPlayer sounds with the current SELinux rule. `docs/g14-audio-net.md` |
| Wi-Fi / BT | mt7925e, btmtk | wpa_supplicant + the framework's nl80211 (no vendor HAL, no wificond); AOSP's AIDL Bluetooth HAL on the HCI user channel | **On the G14:** Wi-Fi connects on 2.4 and 5 GHz (DFS included), validates internet and runs PNO; Bluetooth pairs and streams A2DP. Not yet measured: throughput. `docs/g14-audio-net.md` |
| NPU | amdxdna (XDNA 2) | — | Module built; binds on the G14 (`accel0`); userspace later |
| dGPU | NVIDIA's open driver 615.78.08 (nouveau blocklisted) | OpenBook NVK (`org.openbook.nvk`) for apps, since 0.1.0-preview.3 (`docs/nvk-openbook.md`) | Loaded after boot in Hybrid; runtime D3cold when idle, waking for clients, shown on the G14 on OpenBook builds from 2026-11-02 (staying off through sleep: shown on the Googlebook images only, which share this kernel and vendor). Display through the RTX (HDMI, Ultimate) not yet. `docs/nvidia-open.md` |
| Platform | asus-wmi, asus-armoury, hid-asus | — | asus-wmi/hid-asus built. 6.18 asus-wmi has `dgpu_disable` and `gpu_mux_mode`; asus-armoury (6.19) not needed for bring-up. The graphics-mode switcher reads them; firmware writes stay off (`docs/nvidia-graphics-modes.md`) |
| Virtualization (the Linux environment) | kvm_amd, vhost_vsock, tun (all built in: `KVM_AMD=y`, `VHOST_VSOCK=y`, `TUN=y` in the G14 kernel's `dot_config`) | AVF: crosvm, virtmgr, the Terminal app and its Debian guest (ANAL-218) | In both images since Q4. `openbook-pc-setup kvm` sets AVF's `ro.boot.hypervisor.*` properties only when KVM registered its device, so the firmware's SVM switch decides whether the Linux environment is offered. **On the G14** (test build `20261019.quire2`, 2026-10-19, `scripts/quire/q4-device-check.sh`): KVM registered `/dev/kvm` with `kvm_amd`, the Terminal app installed the guest, the guest was running after 21 s, and an agent in it answered Quire. That guest image was pushed to the laptop from a build host: no release includes OpenBook's guest image yet |
| IOMMU | amd_iommu | — | `AMD_IOMMU=y` in OpenBook GKI; starts with interrupt remapping on QEMU's emulated AMD-Vi |
| Boot | UEFI, GPT; EFI loader with bootconfig | AVB orange | systemd-boot, GRUB and GBL boot our kernel and userspace from a USB GPT image in QEMU/OVMF. **On the G14:** systemd-boot boots our kernel from USB with Secure Boot off, and Android's first and second stage run from the stick. OpenBook has also run installed on the internal disk, first installed 2026-10-18 and updated A/B since (`docs/installer.md`) |

## Other AMD laptops

OpenBook has run on one laptop, the G14. For other AMD laptops the image carries the Radeon firmware of the
Ryzen APU families in the kernel's table, back to Ryzen 2000, so that amdgpu can start on them. **Only Strix Point
has been run.** For every other row, "in the image" means that the files the driver asks for are in
`/vendor/firmware` with linux-firmware's hashes, and nothing more: no such chip has started OpenBook yet.

| APU family | Chips, by AMD's names | Graphics IP | Radeon firmware in the image | Run with OpenBook |
|---|---|---|---|---|
| Strix Point | Ryzen AI 300 | GC 11.5.0 | yes | **yes, the G14** |
| Strix Halo | Ryzen AI Max 300 | GC 11.5.1 | yes | no |
| Krackan Point | Ryzen AI 350; Ryzen AI 330 | GC 11.5.2; GC 11.5.3 | yes; for the AI 330 complete only after 0.1.0-preview.4, which lacks its display firmware (DCN 3.6) | no |
| Phoenix, Hawk Point | Ryzen 7040, 8040 | GC 11.0.1, 11.0.4 | yes | no |
| Dragon Range | Ryzen 7045 | GC 10.3.6 | after 0.1.0-preview.4 | no |
| Mendocino | Ryzen 7020 | GC 10.3.7 | after 0.1.0-preview.4 | no |
| Rembrandt | Ryzen 6000, 7035, 7036 | GC 10.3.3 | after 0.1.0-preview.4 | no |
| Cezanne, Barcelo | Ryzen 5000, 7030 | GC 9.3 (Vega) | after 0.1.0-preview.4 | no |
| Renoir, Lucienne | Ryzen 4000, and Ryzen 5000 with Zen 2 cores | GC 9.3 (Vega) | after 0.1.0-preview.4 | no |
| Picasso, Raven, Raven2 | Ryzen 3000 and 2000, and the Ryzen 3 3250U and Athlon laptops of 2020 (Dali, Pollock) | GC 9.1, 9.2.2 (Vega) | after 0.1.0-preview.4 | no |

- **Where the table comes from.** The families, their chip series and their IP versions are the kernel's own table
  (`Documentation/gpu/amdgpu/apu-asic-info-table.csv` in the pinned tree). That table does not name Raven's
  Ryzen 2000, Lucienne, Dali or Pollock: those are AMD's product names, matched to the driver's device IDs. The file
  names are what the built `amdgpu.ko` declares, and each file's hash and licence come from linux-firmware
  (`docs/kernel.md`, "Firmware subset").
- **0.1.0-preview.4 and older** carry the firmware of the first four rows only. On the other chips amdgpu cannot
  start without its files, so the laptop gets no accelerated desktop. Read from the driver's source, not run.
- **Desktop chips of the same families** load the same files: Raphael and Granite Ridge (Ryzen 7000 and 9000 on AM5)
  with Dragon Range, the Ryzen G processors with their laptop families.
- **Chips newer than the kernel's table** have not been looked at. Fire Range (Ryzen 9000HX) is one.
  **HYPOTHESIS:** it is Granite Ridge in a laptop and loads Dragon Range's files. The image has every APU file this
  kernel's driver declares for the families above, so a chip that asks for another file needs a newer kernel too.
- **Above the kernel,** Mesa's radeonsi and RADV cover these graphics generations, and nothing in the display stack
  names the G14's GPU. Read from the source, not run. **HYPOTHESIS:** Vega graphics (GC 9.x) takes paths in Mesa
  and minigbm that the G14 never runs, so faults would show there first.
- **A picture is not a working laptop.** Wi-Fi has run on the G14's MediaTek MT7925 only. The image also has
  drivers and firmware for MT7921 and MT7922, Realtek rtw89 and, after 0.1.0-preview.4, the Intel, Qualcomm and
  older Realtek cards of "Network cards and pointers of other laptops" below; none of those has been run. The
  screen density is the G14's, and sound and vendor keys were set up for the G14 and are untested elsewhere.
- **Discrete Radeon cards** have no firmware in the image, so amdgpu cannot start them. A laptop whose screen is
  wired to one gets no accelerated desktop. **HYPOTHESIS:** beside a Radeon APU that drives the screen, such a card
  only stays unused.
- **Not covered:** the Steam Deck (Van Gogh) and the pre-Ryzen A-series APUs (Carrizo, Stoney).

## PCs without a Radeon GPU

They get a **basic display**: a desktop drawn in software on the picture the firmware set up, enough to look around
and to install. The GPU itself stays unused. New after 0.1.0-preview.4, where such a PC shows no picture. Checked in
a VM whose display adapter has no driver in the image (QEMU's standard VGA under OVMF), not yet on such a PC.

A PC that has a Radeon too, with the monitor on the other GPU, is the next section.

- **What draws.**
  - The kernel keeps the firmware's framebuffer as a device, and its `efidrm` driver makes a display of it
    (`docs/kernel.md`, "efidrm").
  - Android renders on the CPU, with ANGLE on SwiftShader. minigbm takes its buffers from the system dma-buf heap
    and drm_hwcomposer puts the result on that one screen.
  - `anybook_gpu_probe` chooses this, `hal=efifb`, only when nothing else in the image can drive a connected
    screen (`docs/graphics-amd.md`, "The basic display").
  - The installer does not say so: it has no hardware check and says nothing about graphics. What to expect is in
    `docs/INSTALL.md` §8, item 8.
- **Limits.**
  - **Resolution:** the one mode the firmware set. It cannot be changed.
  - **Size of text and windows:** the framebuffer tells no screen size, so the density follows the pixels: 160 up
    to 2048 pixels on the long side, 240 up to 3200, 320 beyond, and 120 where the short side is below 720.
    `androidboot.lcd_density` on the loader's entry overrides it.
  - **One screen:** the one the firmware lit. No second display, no hotplug.
  - **Speed:** everything is drawn on the CPU, so animations, video and games are slow.
  - **Tearing:** the picture is copied to the screen as it changes, not in step with the refresh.
  - **Display sleep** blanks the picture. The panel and its backlight stay on: no driver here can power them down.
  - **Brightness:** `efidrm` has no backlight. The lights HAL uses whichever backlight device the kernel registers
    (ACPI video or a laptop's own driver); whether one appears on such a PC is unknown.
  - **Suspend.** **HYPOTHESIS:** after suspend-to-RAM (S3) nothing reprograms the GPU, so the picture may not come
    back; suspend-to-idle leaves it alone. Not tried on hardware.
  - **32 bits per pixel, 8 per colour.** A firmware framebuffer in another format (16 or 24 bits per pixel, or 10
    bits per colour) is not used.
  - **The rest of the machine** depends on the drivers in the image, which were chosen for AMD laptops: an Intel
    laptop's touchpad or Wi-Fi may have none.
- **When it is not used,** and the PC shows no picture as before:
  - a GPU the image has a driver for has a screen connected, or cannot say whether it has (next section);
  - another driver holds the display's GPU;
  - the stick's "show boot messages" entry is in use: the early console writes to the same framebuffer;
  - Ultimate mode on a laptop with an ASUS MUX (`docs/nvidia-graphics-modes.md`);
  - `efidrm` does not bind, or its display has no connected output, no mode or not Android's pixel format.

  The probe's `note` names the reason in the line below.
- **No GPU driver is loaded on the basic display.** A driver that binds the GPU behind the firmware's picture can
  reprogram or blank it, and nothing would bring it back. So NVIDIA's driver is not loaded at boot, and the lab's
  `nvidia-load` and `nouveau-load` refuse (`openbook-pc-setup`). "Safe graphics" makes no difference here: it picks
  Mesa's GL, which needs a GPU. A Radeon with no monitor on it keeps its driver: the picture is not on that GPU.
- **NVIDIA's own driver for such a screen is not in use yet.** The code for it is there (`docs/graphics-amd.md`,
  "NVIDIA's driver for the firmware's screen"): the same software-rendered desktop, with the mode set by NVIDIA's
  open driver. No image switches it on, public images carry no GSP firmware for it, and it has not run on an
  NVIDIA card. The stick's "basic display" entry keeps the firmware's picture where it would be tried.
- **With no picture, it says why.** With `hal=none`, init runs `anybook_gpu_probe --none`, which writes one line to
  the kernel log and to logcat: that nothing will be drawn, each PCI display controller with the driver bound to it,
  and the probe's `others`, `dgpu` and `note`. init repeats it after each failed start of the allocator, about every
  5 s, so it stays among the latest messages (`docs/graphics-amd.md`, "Unknown GPUs").
- **Boot messages on the screen.** The stick's "OpenBook - show boot messages" entry adds
  `earlycon=efifb keep_bootcon` to the kernel's options (the kernel has `CONFIG_EFI_EARLYCON=y`). The kernel and init
  log then scroll on the firmware's screen, that line among them, and no desktop is drawn over them. It is not the
  default entry: the early console goes on writing to the firmware framebuffer's address after a GPU driver has
  taken that memory over, and every line it scrolls is slow, so the start takes longer.
- **The firmware's display GPU stays powered.** `openbook-pc-setup dgpu-pm` powers down an NVIDIA GPU that no driver
  drives (`docs/g14-product.md`, "dGPU"), except a card whose `boot_vga` reads 1: the firmware's picture, and the
  boot messages on it, may need that card's power. A precaution, not confirmed on hardware. `boot_vga` exists only
  on VGA-class devices, so a GPU of the 3D-controller class is power-managed as before.
- **NVIDIA.** The image carries NVIDIA's open driver, but loads it only after boot, in Hybrid mode, for apps
  (`docs/nvidia-open.md`). Nothing drives a display through it yet.
  - That driver covers Turing and later: GTX 16, RTX 20 and newer (NVIDIA's `README.md` at 615.78.08). It cannot
    start a GPU without NVIDIA's firmware for its family, and the image has both sets: one for RTX 30 and newer, one
    for GTX 16 and RTX 20 (0.1.0-preview.4 and older have the first only). Only the G14's RTX 5070 Ti has been run.
  - On an older card it refuses to bind, because the card has no GSP. NVIDIA supports those cards only in its closed
    580, 470 and 390 branches.
- **Intel.** The kernel builds no i915 or xe module.

## A monitor on a GPU OpenBook has no driver for

Most Ryzen desktops with a graphics card are this PC: the monitor is on the card (NVIDIA, Intel Arc), and the
Radeon in the processor has nothing connected. OpenBook follows the screen. Shown in a VM with two display
adapters, not yet on such a PC.

- **What you get.** The basic display of the section above, on the card's monitor, with the same limits. The
  Radeon's driver is loaded, but nothing is drawn with it.
- **The better option:** connect the monitor to a video output on the motherboard, if it has one, and restart. The
  Radeon then drives it, with full graphics. Settings › Display › OpenBook Graphics says so, and only when the
  Radeon's driver is running and has an output to connect to; some boards have none, and some processors no
  Radeon.
- **The rule** (`docs/graphics-amd.md`, "Which GPU has the screen"). After the drivers have loaded, OpenBook asks
  each GPU it can drive what is connected:
  1. a GPU with a connected screen gets the desktop, a laptop's panel first;
  2. if none has one, and the firmware's picture is on a GPU no driver holds: the basic display, on that picture;
  3. otherwise the GPU it can drive, as before.

  When a GPU cannot say what is connected, it keeps the desktop: not knowing is not taken for "nothing connected".
- **A Radeon amdgpu does not start** (too old for it; **HYPOTHESIS,** not run: or without firmware in the image)
  no longer keeps the screen dark while OpenBook waits for it: the firmware's picture is used instead, where there
  is one.
- **Limits.**
  - Decided once, at boot. After moving the monitor from one GPU to the other, restart.
  - A monitor on both: the Radeon's gets the desktop, and the other card's keeps the firmware's last picture.
  - No rendering on the Radeon for a monitor on the other card.
  - "Show boot messages" and a GPU held by another driver rule the basic display out, as above. The Radeon then
    keeps the desktop, and the monitor on the other card shows none.
  - Laptops with an ASUS MUX in Ultimate mode are not part of this (`docs/nvidia-graphics-modes.md`).
- **Where it says so.** `vendor.anybook.gpu.note`: `no-monitor-on-amdgpu`, `no-outputs-on-amdgpu`,
  `amdgpu-did-not-bind`, and when it could not tell, `output-state-unknown` or `outputs-not-read`. `logcat -s
  anybook_gpu_probe` has each GPU's answer.

## Network cards and pointers of other laptops

Every card below is **driver and firmware present, not run on hardware**: none of them is in the G14, so no
OpenBook image has bound one, brought up an interface, scanned or held a link. New after
0.1.0-preview.4. The drivers are not loaded on the G14: each loads only where a device with a matching ID exists
(`docs/kernel.md`, "Loading by hardware ID"), and the firmware is in the list of `docs/kernel.md`, "Firmware subset".

| Card | PCI or USB IDs the driver takes | Driver | Firmware | Driver bound | Interface | Scan or link |
|---|---|---|---|---|---|---|
| Intel Wi-Fi 6 AX200 | `8086:2723` | iwlwifi + iwlmvm | `iwlwifi-cc-a0-77` | not run | not run | not run |
| Intel Wi-Fi 6E AX210 | `8086:2725` | iwlwifi + iwlmvm | `iwlwifi-ty-a0-gf-a0-89`, `.pnvm` | not run | not run | not run |
| Intel Wi-Fi 7 BE200 | `8086:272b` | iwlwifi + iwlmld | `iwlwifi-gl-c0-fm-c0-101`, `.pnvm` | not run | not run | not run |
| Intel AX201, AX211 (CNVi: Intel laptops only) | the PCH's Wi-Fi function, e.g. `8086:a0f0`, `8086:51f0` | iwlwifi + iwlmvm | `Qu`/`QuZ` `-77`, `so-a0-*-89` | not run | not run | not run |
| Qualcomm QCA6174, QCA9377 | `168c:003e`, `168c:0041`, `168c:0042` | ath10k_pci | `ath10k/QCA6174`, `ath10k/QCA9377` | not run | not run | not run |
| Qualcomm QCA6390, WCN6855 (FastConnect 6800, 6900) | `17cb:1101`, `17cb:1103` | ath11k_pci | `ath11k/QCA6390`, `ath11k/WCN6855` | not run | not run | not run |
| Qualcomm WCN7850 (FastConnect 7800) | `17cb:1107` | ath12k | `ath12k/WCN7850` | not run | not run | not run |
| Realtek RTL8822CE | `10ec:c822`, `10ec:c82f` | rtw88_8822ce | `rtw88/rtw8822c_fw`, `_wow_fw` | not run | not run | not run |
| Realtek RTL8821CE | `10ec:c821`, `10ec:b821` | rtw88_8821ce | `rtw88/rtw8821c_fw` | not run | not run | not run |
| Realtek RTL8822BE | `10ec:b822` | rtw88_8822be | `rtw88/rtw8822b_fw` | not run | not run | not run |
| Realtek RTL8723DE | `10ec:d723` | rtw88_8723de | `rtw88/rtw8723d_fw` | not run | not run | not run |
| Realtek Ethernet RTL8111/8168, RTL8125, RTL8126 | `10ec:8168`, `10ec:8125`, `10ec:8126` and the rest of r8169's table | r8169 + realtek | `rtl_nic/rtl8168*`, `rtl8125*`, `rtl8126*` | not run | not run | not run |
| USB Ethernet: RTL8152/8153/8156, AX88179, AX88772, AQC111, CDC Ethernet and NCM | by USB ID or class | r8152, ax88179_178a, asix, aqc111, cdc_ether, cdc_ncm (GKI modules) | `rtl_nic/rtl8153*`, `rtl8156*` for r8152; the others need none | not run; cdc_ether bound QEMU's emulated adapter | in a VM only | not run |
| PS/2 touchpad or TrackPoint | `serio` port type 1 or 5 | psmouse | none | not run; bound QEMU's PS/2 mouse | in a VM only | — |
| Synaptics RMI4 over SMBus | `i2c:rmi4_smbus` | rmi_smbus | none | cannot bind on an AMD laptop yet (below) | — | — |

- **Bluetooth** of these cards is USB and goes through btusb, which the fixed list loads. The image carries the
  firmware: Intel `intel/ibt-*` for the AX200, AX201, AX210, AX211 and BE200, Realtek `rtl_bt/` for the four rtw88
  cards, Qualcomm `qca/rampatch_usb_*` and `nvm_usb_*`. Not run.
  - **Not covered:** Qualcomm Bluetooth on a serial port (QCA6390 in some laptops). It needs `hci_uart` and the
    DesignWare UART driver, which this kernel does not build.
- **Some of the firmware is AOSP's copy.** 38 of these files (Intel Bluetooth, the Wi-Fi files of the AX201 on
  QuZ, the AX211 and the BE200, the RTL8822CE's, r8152's) are the ones AOSP 17 imports itself, 16 of them older
  builds than linux-firmware's of 2026-10 under the same names (`docs/kernel.md`, "Firmware staging").
- **iwlwifi, ath10k_pci, ath11k_pci and ath12k also take older or other cards** whose firmware is not in the image
  (Intel 7260 to 9560; QCA988x, QCA99x0, QCN9074, QCN9274). Such a card gets its driver and stops at the firmware.
- **A touchpad that wants SMBus stays a PS/2 touchpad.** psmouse hands Synaptics and Elantech touchpads to an SMBus
  driver only when the SMBus adapter has host notify. AMD's `i2c-piix4` has none, and `i2c-i801` is Intel's and not
  built. So on an AMD laptop such a touchpad works through psmouse, without the SMBus mode's extra precision. Read
  from the source, not run.
- **acpi-cpufreq** is there for CPUs that amd-pstate does not drive (Zen and Zen+ laptops, firmware without CPPC).
  Not run on one. On the G14 it is expected to be asked for and to refuse, as it should next to amd-pstate; that
  has not been seen on the G14 yet.
- **Where the limits are.** In a VM: psmouse for QEMU's PS/2 mouse at boot, cdc_ether and an interface for a USB
  network adapter plugged in later, and iwlwifi bringing iwlmvm and iwlmld with it. That shows the loading, not a
  card.

## Reference build host

The machine the project's build and VM numbers come from (confirmed 2026-10-15). `docs/BUILD.md` has the minimum
requirements.

| Item | Value |
|---|---|
| CPU | AMD Ryzen 9 7950X, Zen 4, 16C/32T. Has AVX-512, AVX512-VNNI, GFNI, VAES, SHA-NI. **No AVX-VNNI (VEX)** |
| iGPU | AMD Raphael, Radeon 610M (RDNA2, 2 CU) |
| dGPU | NVIDIA RTX 4090 (AD102) |
| RAM | 61 GiB plus 123 GiB swap |
| Wi-Fi | Intel AX210 |
| OS | Arch Linux (Omarchy), kernel 7.2.8. KVM (AMD-V, AVIC) usable without sudo; Docker 29 |
