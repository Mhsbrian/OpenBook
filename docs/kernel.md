# Kernel: reproducing the Googlebook OS GKI build

OpenBook's kernel is Google's GKI for `android17-6.18`, rebuilt with Kleaf from the exact sources Googlebook OS
ships, plus OpenBook's vendor modules (AMD, NVIDIA and the laptop's platform drivers), packaged for the G14. This doc
covers:

- [What Googlebook OS ships](#what-googlebook-os-ships-anal-170) and how to reproduce it bit for bit (ANAL-170);
- [AMD laptop enablement](#amd-laptop-enablement-anal-171): the vendor modules, the symbol list, the deviations
  from GKI, firmware (ANAL-171), and the nouveau, NVIDIA and efidrm additions (ANAL-239, ANAL-297, ANAL-546);
- [Booting in Cuttlefish](#booting-in-cuttlefish-with-our-aosp-17-userspace-anal-172) with our AOSP 17 userspace
  (ANAL-172);
- [Bare-metal packaging for the G14](#bare-metal-packaging-for-the-g14-anal-198) and its
  [follow-up](#follow-up-2026-10-17-system-dma-buf-heap-efivarfs-gpu-reset) (ANAL-198).

Facts are dated where they may change. Guesses are labelled **HYPOTHESIS**.

## Building it, in short

```bash
scripts/kernel-sync.sh              # the exact Googlebook kernel sources (manifests/kernel/gbos-16302624.xml) -> ~/anybook/kernel/src
scripts/kernel-g14-package.sh       # OpenBook's patches and modules, Kleaf build, list/signing checks, firmware, QEMU check
G14_NVIDIA_FIRMWARE=<dir>|none scripts/g14-stage-kernel.sh   # into the AOSP tree for anybook_g14_x86_64
```

- Everything runs in Docker without sudo. Plan for 53 GB of sources, 9 GB of Bazel cache, 0.6 GB per dist, and
  about 6 min per cold build on 32 threads.
- The firmware step needs a linux-firmware git clone at `~/anybook/kernel/firmware/linux-firmware` (a `--no-checkout`
  clone is enough) and the subset copy from `scripts/kernel-firmware-subset.py` ([Firmware subset](#firmware-subset)).
- NVIDIA's GSP firmware and the `G14_NVIDIA_FIRMWARE` choice are in [`nvidia-open.md`](nvidia-open.md), "Build it".
- The product build, image and tests that follow are in [`BUILD.md`](BUILD.md).

## What Googlebook OS ships (ANAL-170)

As of 2026-10-15:

- **Googlebook OS ships the public GKI kernel, unmodified.** The ruby `boot_a` kernel (from M0) is byte-identical to
  the `bzImage` of ci.android.com build **16302624**, target `kernel_x86_64`, branch
  `aosp_kernel-common-android17-6.18-2026-06`. Both have sha256 `7816c5d5…7f41`. The shipped `.config` is also
  byte-identical to that build's `kernel_x86_64_dot_config`: sha256 `046971f3…be40`.
- **The branch.** `kernel/manifest` `common-android17-6.18` exists; it is the development tip. The shipped kernel comes
  from the monthly GKI release branch **`common-android17-6.18-2026-06`**. CI published that build's repo manifest,
  which is `manifests/kernel/gbos-16302624.xml`. It pins `common` at `3938c8d97142d5cf31543aa96f864a2cf832dda0` and
  `build/kernel` at `5877a401…`.
- **Is `3938c8d97142` reachable?** Yes from `android17-6.18-2026-06`. No from the `android17-6.18` tip and no from
  `android17-6.18-2026-09`.
  - It sits 330 commits past the merge-base with `android17-6.18` (`0a24e2b8d9a0`, 2026-06-01). Most of those are
    backports: pKVM GSMI mediation, fuse-bpf fixes, LTS picks.
  - The `-2026-06` branch was 80 commits past the shipped SHA on 2026-10-15.
- **Our local Kleaf build matches.** Built from the pinned manifest with
  `tools/bazel run --config=stamp //common:kernel_x86_64_dist`:
  - The `.config` is byte-identical to the shipped one.
  - `vmlinux.symvers` (KMI CRCs), `abi_symbollist`, `modules.builtin` and `system_dlkm.modules.load` are identical to
    CI's.
  - The default build has release string `6.18.21-android17-5-g3938c8d97142`. CI appends `-ab16302624` because it sets
    `BUILD_NUMBER`.
  - A comparison build with `BUILD_NUMBER=16302624` (for measurement only, never published or flashed) has an
    identical `System.map`, and its decompressed `vmlinux` differs from Google's in **1,098 of 62,561,848 bytes**:
    - 1,078 bytes in `system_certificate_list`, the module-signing certificate each build generates;
    - 20 bytes of GNU build ID.
  - Everything else, including code, data and layout, is bit-for-bit the same.
- **Config diff: Google turned nothing on or off beyond `gki_defconfig`.** A build from `gki_defconfig` alone gives the
  shipped config: 0 symbols differ, and all 749 `gki_defconfig` lines stick. `//common:kernel_x86_64` uses no
  defconfig fragments (`common/BUILD.bazel:323`), and CI passed no `--gki_build_config_fragment`.
  - **`CONFIG_PKVM_INTEL=y` is set in the GKI defconfig.** It is `gki_defconfig:100`, added by `002e9fb54954`
    "ANDROID: GKI: x86: Enable pKVM support on Intel" (2026-02-14). It only compiles pKVM in. The hypervisor starts
    only with `kvm-intel.pkvm=1`, which Googlebook's vendor cmdline sets. pKVM exists only for Intel VMX
    (`arch/x86/kvm/pkvm/`); `arch/x86/kvm/svm/` has no pKVM code.
  - **`CONFIG_X86_FRED=y` is in neither the defconfig nor a fragment.** It is selected by `KVM_INTEL`
    (`arch/x86/kvm/Kconfig:99`, `select X86_FRED if X86_64`). That line comes from upstream Linux commit
    `28d11e4548b7` "x86/fred: KVM: VMX: Always use FRED for IRQs when CONFIG_X86_FRED=y". `gki_defconfig:99` sets
    `KVM_INTEL=y`. FRED needs CPU support. The Ryzen 9 7950X doesn't advertise it (no `fred` flag in
    `/proc/cpuinfo`), so on that CPU the code is compiled in but the hardware path stays unused, even with `fred=on`
    on the cmdline.
- **It boots.** Our bzImage booted under QEMU/KVM `-cpu host` on the Ryzen 9 7950X with Googlebook's ramdisks:
  - Version line `Linux version 6.18.21-android17-5-g3938c8d97142`.
  - The same 31 services start as with the stock kernel, and boot stalls at the same `keystore2` point (blocker 1 in
    `docs/PLAN.md`).
  - There were no `invalid opcode` traps and no panic.
- **Google's GKI modules don't load on our kernel.** `rust_binder` and `zsmalloc` from the shipped image fail with
  `Unresolved symbol … (err -13)`:
  - Each build trusts only its own signing key. Under `MODULE_SIG_PROTECT`, a GKI module signed by another build
    counts as unsigned, and unsigned modules can't use protected symbols. Init falls back to the built-in C binder.
  - Google's vendor modules (`pinctrl-intel`, `i2c-i801`, `intel_rapl_msr` and others) do load. They are unprotected,
    and their KMI CRCs match.
  - So **boot, `system_dlkm` and our own vendor modules must ship from the same build.** This confirms `docs/PLAN.md`.
- **The tip moves on.** `android17-6.18` at `70a231d0d37b` (2026-10-15) is Linux 6.18.32 and builds as
  `6.18.32-android17-5-g70a231d0d37b`.
  - Its config differs from the shipped one in 15 symbols: 8 new `gki_defconfig` lines (`ANDROID_WRAPFD`,
    `CGROUP_FAVOR_DYNMODS`, `EFIVAR_FS`, `HID_HAPTIC`, `NET_APF`, `NINTENDO_FF`, `PAGE_PINNER`, `SW_SYNC`) plus
    symbols derived from them.
  - None of the 4,038 symbols on the shipped KMI list changed CRC or disappeared. The 10 changed and 3 removed exports
    are Rust `kernel`-crate symbols outside the list.

## Build steps

Host requirements: Docker, with no sudo. `tools/Dockerfile.kernel` is Ubuntu 24.04 with repo, git and python3. Kleaf
brings its own clang 22.0.1, Rust, Bazel and build tools from the synced prebuilts.

```bash
scripts/kernel-sync.sh                      # default target gbos-16302624: the exact shipped sources
scripts/kernel-sync.sh android17-6.18       # or the branch tip (any kernel/manifest common-<X> works)
scripts/kernel-build.sh                     # -> ~/anybook/kernel/dist/<target>/
BUILD_NUMBER=16302624 scripts/kernel-build.sh   # comparison only: same release string as Google's CI build

scripts/kernel-fetch-ci.sh 16302624         # Google's public CI artifacts -> ~/anybook/kernel/ci/16302624/
scripts/kernel-compare.py ~/anybook/kernel/dist/gbos-16302624-ab16302624 ~/anybook/kernel/ci/16302624 \
    ~/anybook/work/gbos-ruby/boot_a/kernel  # artifact identity, System.map, vmlinux byte attribution
scripts/kernel-info.py ~/anybook/work/gbos-ruby/boot_a/kernel ~/anybook/work/gbos-ruby/kernel-info   # writes config (IKCONFIG)
scripts/kernel-config-diff.py ~/anybook/kernel/dist/gbos-16302624/dot_config \
    ~/anybook/work/gbos-ruby/kernel-info/config \
    ~/anybook/kernel/src/common/arch/x86/configs/gki_defconfig ~/anybook/kernel/src/common > config-diff.md
scripts/kernel-kmi-diff.py OLD/vmlinux.symvers NEW/vmlinux.symvers OLD/abi_symbollist
```

`~/anybook/work/gbos-ruby` is M0's unpacked Googlebook OS image (`BUILD.md`, "Reference").

- **How the scripts run.** `kernel-sync.sh` and `kernel-build.sh` re-run themselves inside the `anybook-kernel`
  container through `scripts/kernel-docker.sh`. That builds the image on first use. It mounts `~/anybook/kernel` and
  `~/anybook/logs/kernel` at the same paths, and uses `~/anybook/kernel/home` as `HOME`.
- **Long steps.** Set `KERNEL_DETACH=<name>` to run a step as a detached container, so it survives a shell timeout.
  Collect it with `docker wait <name>; docker rm <name>`.
- **Resuming.** Both scripts can be rerun after an interruption. `repo sync` resumes, and Bazel keeps its action cache
  in `src/out`.
- **Layout.** One source tree: `~/anybook/kernel/src`. Switching targets is a `repo init` plus sync, which takes
  seconds once the objects are present. `src/.anybook-target` names the current target.
- **Pins.** `~/anybook/kernel/pins/<target>.xml` holds the `repo manifest -r` of what was synced. Each dist dir records
  it again, together with `common-provenance.txt`, `linux_banner.txt`, `dot_config` (the IKCONFIG extracted from the
  built bzImage), `build-time.txt` and `sha256.txt`.
- **Dist contents.** Each `dist/<label>/` holds `bzImage`, `vmlinux`, `boot.img`, `system_dlkm.*.img`, 100 GKI
  modules, `abi_symbollist`, `vmlinux.symvers`, `kernel-headers.tar.gz` and DDK archives. That is 613 MB per build.
- **googlesource rate limiting.** It answers HTTP 503 at times. The sync retries with backoff; `SYNC_JOBS=2` gets
  through.

### Timings and resources (Ryzen 9 7950X, 32 threads, 61 GB RAM)

| Step | Wall time | Notes |
|---|---|---|
| `kernel-sync.sh gbos-16302624`, cold | 597 s | 44 GB tree, `-j8` |
| `kernel-sync.sh android17-6.18` after that | 83 s | incremental, `-j2` |
| `kernel-build.sh` gbos-16302624, cold Bazel cache | 337 s | 1,412 actions; critical path 324 s, almost all of it the single `Building kernel (trim)` action |
| `kernel-build.sh` gbos-16302624 with `BUILD_NUMBER=16302624` | 431 s | 18 actions; the stamp change reruns the kernel action |
| `kernel-build.sh` android17-6.18 | 307 s | 35 actions |

- **For comparison:** Google's CI spent 785 s on `kernel_x86_64_abi_dist` plus tests, 1,966 actions (`logs/build.log`
  of build 16302624). That is a bigger target than ours.
- **Disk:** the source tree is 53 GB with both targets fetched (`.repo` 22 GB, `prebuilts` 19 GB). The Bazel cache in
  `src/out` is 8.7 GB, plus 0.6 GB per dist.
- **RAM:** peak use is not measured. GNU time only sees the Bazel client. The host had about 44 GB available
  throughout, with no swapping noticed.
- **Sandbox:** Bazel uses `processwrapper-sandbox`, because linux-sandbox's namespaces are not available in Docker's
  default profile. CI uses `linux-sandbox`. The outputs still match.
- **Benign warnings:** `diff: Unknown option 'I'` warnings in `modules_prepare` come from the hermetic toybox `diff`.
  They appear in Google's CI log too.

## KMI symbol list (for the AMD stage)

- **Location.** The lists live in `common/gki/x86_64/symbols/`. At 3938c8d97142 these are:
  - `base` (5 lines)
  - `desktop` (3,725), the list Googlebook's Intel vendor modules use; the tip has 3,803
  - `kunit` (41)
  - `virtual_device` (1,341)

  The build merges them into `dist/abi_symbollist`. The ABI definition is `common/gki/x86_64/abi.stg`, with approved
  breaks in `abi.stg.allowed_breaks`.
- **Wiring.** `common/BUILD.bazel` sets the following on `kernel_x86_64`:
  - `kmi_symbol_list = "gki/x86_64/symbols/base"`
  - `additional_kmi_symbol_lists = [":x86_64_additional_kmi_symbol_lists"]`, a filegroup listing `desktop`, `kunit`
    and `virtual_device`
  - `trim_nonlisted_kmi = True`, which is `CONFIG_TRIM_UNUSED_KSYMS`
  - `kmi_symbol_list_strict_mode = True`
  - `kmi_enforced = True`

  Only listed symbols are exported. That is why an out-of-tree amdgpu cannot load on the stock kernel.
- **How OpenBook extends it** (what `anybook_amd` is):
  1. Create `common/gki/x86_64/symbols/anybook_amd` and add it to the `x86_64_additional_kmi_symbol_lists` filegroup
     (patch 0003).
  2. Generate its contents from the real modules rather than by hand. The model is `virtual_device_x86_64` plus
     `virtual_device_x86_64_abi` in `common-modules/virtual-device/BUILD.bazel`:
     - Define a device `kernel_build` with `base_kernel = "//common:kernel_x86_64"` and
       `kmi_symbol_list = "//common:gki/x86_64/symbols/anybook_amd"`.
     - Add a `kernel_abi` whose `kernel_modules` are the vendor modules.
     - Run `tools/bazel run //<pkg>:<name>_abi_update_symbol_list` (Kleaf docs: `build/kernel/kleaf/docs/abi_device.md`).
  3. Rebuild the GKI with `scripts/kernel-build.sh`, so the new symbols are exported. Then refresh the ABI with
     `tools/bazel run //common:kernel_x86_64_abi_update` and check it with `//common:kernel_x86_64_abi_dist`, which is
     what CI runs. Adding symbols only adds exports, so existing vendor modules keep loading. Changing an exported
     struct is a KMI break and needs an entry in `abi.stg.allowed_breaks`.
  4. For quick experiments only: `tools/bazel run --notrim //common:kernel_x86_64_dist` turns off trimming and
     exports everything.
- **Release string.** With `CONFIG_MODVERSIONS`, `same_magic()` (`kernel/module/version.c:97`) skips the
  release-string part of vermagic. Modules therefore load across builds with different `-g<sha>`/`-ab<N>` suffixes,
  as long as the CRCs match. Google's vendor modules loading on our build shows this.

## Open issues

- **Signing key.** Our GKI cannot load Google-signed GKI modules, so OpenBook always ships its own `system_dlkm` with
  its kernel. With its own `system_dlkm`, Android 17 boots to `boot_completed` with timings close to the stock 6.12
  kernel's ([Booting in Cuttlefish](#booting-in-cuttlefish-with-our-aosp-17-userspace-anal-172)).
- **Release-branch choice.** Track B KMI compatibility favours staying on `android17-6.18-2026-06` at the shipped SHA,
  or on a later monthly release branch. For new AMD features, the tip (6.18.32) or `android-mainline-desktop` is
  better. The AMD fragment should be checked against both.
- **Unconfirmed upstream version.** `28d11e4548b7` is upstream (no `ANDROID:` prefix) and in mainline before the
  `android-mainline-6.18` tag. Which Linux release first shipped it is not confirmed.

## AMD laptop enablement (ANAL-171)

As of 2026-10-16. The checks in this section ran on the build host and under QEMU/KVM. What the G14 showed is in the
[follow-up](#follow-up-2026-10-17-system-dma-buf-heap-efivarfs-gpu-reset), [`HARDWARE.md`](HARDWARE.md) and the
topic docs (`graphics-amd.md`, `g14-audio-net.md`, `power-input.md`). The current module set is
`kernel/devices/anybook/g14/modules.tsv`; the counts below are from this stage.

### Results

- **The build works.** `//devices/anybook:anybook_amd_x86_64_dist` builds on the shipped tree (target
  `gbos-16302624`, `common` 3938c8d97142 plus 3 OpenBook patches, which gave `44a90255c95f`).
  - Release string: `6.18.21-android17-5-g44a90255c95f`.
  - The dist holds `bzImage`, `boot.img`, the `system_dlkm` images with the 100 GKI modules signed by this build's
    key, and **138 vendor modules**.
  - A full rebuild of the GKI plus all vendor modules took 996–1,178 s while an AOSP build loaded the host (load
    average 50–100). The GKI alone takes 337 s on an idle host.
- **vermagic and modinfo match the kernel.** Every one of the 138 vendor modules:
  - has vermagic `6.18.21-android17-5-g44a90255c95f SMP preempt mod_unload modversions`, the same as the kernel and
    the GKI modules;
  - reports `intree: Y`;
  - has every `__versions` CRC equal to `vmlinux.symvers`;
  - resolves every import from vmlinux, a GKI module or another vendor module;
  - imports from vmlinux and GKI modules only symbols on the KMI list. That matters because the vendor modules are
    unsigned, so under `MODULE_SIG_PROTECT` they may use KMI-listed symbols only.
- **The modules load on the running kernel.** Setup: our `bzImage` under QEMU/KVM on a q35 machine with an emulated
  AMD IOMMU, virtio-gpu and virtio input, with a busybox initramfs that runs `modprobe` on each vendor module
  (`scripts/kernel-modload-test.sh`).
  - **137 modules load. 1 returns -ENODEV:** `asus-nb-wmi`, because QEMU has no ASUS WMI GUID.
  - **0 errors** of any kind: symbol, CRC, format or signature. 144 modules are live afterwards, and the taint flag
    is 0.
  - The built-in AMD IOMMU starts: `AMD-Vi: Interrupt remapping enabled`.
  - virtio-gpu binds to the emulated device: `[drm] Initialized virtio_gpu 0.1.0 for 0000:00:04.0 on minor 0`, which
    creates `card0` and `renderD128`. virtio input binds too.
  - The VM has no AMD GPU, NPU, Wi-Fi or audio hardware, so amdgpu, amdxdna, mt7925e, the HDA driver and the rest only
    load and register their drivers there.
- **Symbol list.** `common/gki/x86_64/symbols/anybook_amd` held 1,887 symbols, generated by Kleaf
  (`anybook_amd_x86_64_abi_update_symbol_list`). Of those, 1,673 are already on the stock KMI list, and **214 are
  new**.
  - 199 of the new ones are vmlinux exports. The other 15 were already exported by GKI modules such as
    `bluetooth.ko` and are now listed.
  - **amdgpu alone imports 129 symbols the stock GKI does not export.** GBRUNCH reported 131. **HYPOTHESIS:** the gap
    of 2 comes from a different kernel release or config.
  - 22 of the 138 modules need at least one new export. After amdgpu: amdxdna needs 25, asus-wmi 16, ACPI thermal 13
    and amd-pmc 10.
- **The KMI is unchanged for existing symbols.** Comparing stock `vmlinux.symvers` with ours: 0 CRCs changed,
  0 symbols removed, 199 added. Every one of the 4,038 entries on the stock KMI list keeps its CRC. **HYPOTHESIS:**
  modules built for the stock GKI would therefore also load on this kernel. That is untested; it is relevant to
  Track B.
- **The vendor fragment changes no GKI value.** `scripts/kernel-config-check.py` compares the device `.config` with
  the GKI `.config` and finds:
  - 147 new modules;
  - 35 new options that only the new modules read, such as `DRM_AMD_DC=y` and `BT_HCIBTUSB_MTK=y`;
  - 6 build-only symbols that Kleaf sets for mixed builds;
  - **0 GKI values changed.**
- **Equivalence build: vmlinux differs in 5 places, all harmless.** The check (`scripts/kernel-amd-integrity.sh`)
  rebuilds the GKI with the vendor fragment applied on top, then compares it symbol by symbol with the real GKI.
  Built-in code can test a vendor option with `IS_ENABLED(CONFIG_X)`, which no `.config` comparison shows. The vendor
  modules are compiled with the option, and the shipped vmlinux without it.
  - `vmlinux.symvers`, `abi_symbollist` and `modules.builtin` are identical, so no exported interface or CRC changes.
  - 79 of 80 `system_dlkm` modules are identical once the signature, build ID and `.BTF` are dropped. `.BTF` is split
    BTF whose type IDs follow vmlinux. The 80th, `kheaders.ko`, embeds the config, so its `.rodata` and
    allocation-tag section differ.
  - The 5 vmlinux differences are listed in [Equivalence differences](#equivalence-differences). Adding the card
    reader and backlight modules added no new ones. Each is the same pattern Google's own Intel vendor build has,
    since that build ships `i2c-smbus.ko`, `snd-ctl-led.ko`, `snd-hda-intel.ko` and HID vendor modules too.
- **Firmware subset: 394 files, 138.1 MB, all redistributable.** It began with 131 files; ANAL-175 added the GA403WR
  speaker tuning (137), ANAL-564 the Radeon firmware of the other Ryzen APU families back to Ryzen 2000 (230), and
  ANAL-557 the firmware of the network cards whose drivers load by hardware ID (394).
  Source: linux-firmware `38c1a709` (2026-10-16). Each file's licence is recorded from WHENCE. Details are in
  [Firmware](#firmware-subset).

### Checked against the GA403WR inventory

The laptop's inventory (`scripts/hw-inventory.sh`, 2026-10-16) showed **the board is a GA403WR, not the GA403WP
assumed before.** Every device it lists has a driver in this kernel, and the inventory changed three things:

- **Audio quirk backported.** The codec is an ALC285 with SSID 1043:1024. The 6.18 tree had no entry for it; mainline
  commit cbd46cbc5470 adds one, and patch 0002 carries it. The built `snd-hda-codec-alc269.ko` contains the 1043:1024
  table entry. The internal mic is on the HDA codec, not on ACP.
- **Card reader added.** The Realtek RTS525A needs `rtsx_pci`, `rtsx_pci_sdmmc` and, through them, `mfd-core`.
- **Backlight module added.** `nvidia-wmi-ec-backlight` is loaded on the laptop under Linux, and the built-in
  `video_detect.c` would choose it when the EC owns brightness. On the G14 in Optimus/Integrated mode the active
  backlight is `amdgpu_bl1`; `nvidia_wmi_ec_backlight` loads but registers no device (`HARDWARE.md`).

Already matched without changes:

| Inventory | Our kernel |
|---|---|
| NPU rev 10 | `17f0_10` firmware |
| MT7925 Wi-Fi and Bluetooth `0489:e11e` | the btusb table has that ID |
| ELAN I2C HID touchpad on AMDI0010 | i2c-designware and i2c-hid-acpi |
| ASUS N-KEY keyboard `0b05:19b6` | hid-asus |
| 2× CS35L56 amps (`CSC3556`) | serial-multi-instantiate and cs35l56-hda |
| `MSFT0101` TPM | tpm_crb |
| UCSI | ucsi_acpi |
| UVC webcam, NVMe, USB4 | already in the GKI |

Not covered:
- `AMD_HFI` (`AMDI0104`, Zen 5/Zen 5c core ranking). It is bool, so it would be another built-in.
- amd-pmf, which the laptop does use under Linux. It is blocked, see [Blocked and open](#blocked-and-open).

### Layout

The OpenBook kernel is the shipped GKI tree plus the following. `scripts/kernel-amd-apply.sh` puts everything in
place (and runs `kernel-nouveau-apply.sh` and `kernel-nvidia-open-apply.sh`). Rerun it after every `kernel-sync.sh`,
because `repo sync` resets `common` to the pin. `scripts/kernel-g14-package.sh` runs it as its first step.

| Path in this repo | Goes to | What it is |
|---|---|---|
| `kernel/patches/common/0001-…` | commit on `common` | 3 built-in options in `gki_defconfig` (see [Deviations](#deviations-from-gki)) |
| `kernel/patches/common/0002-…` | commit on `common` | Backport of mainline cbd46cbc5470, the ALC285 quirk for the G14 2025 (codec SSID 1043:1024). It only changes `snd-hda-codec-alc269.ko`, a vendor module |
| `kernel/patches/common/0003-…` | commit on `common` | `gki/x86_64/symbols/anybook_amd`, added to `x86_64_additional_kmi_symbol_lists` |
| `kernel/patches/common/0004-…`, `0005-…` | commits on `common` | the symbols nouveau and NVIDIA's open modules need ([nouveau](#nouveau-and-the-33-kmi-symbols-it-needs-anal-239-2026-10-24), [NVIDIA](#nvidias-open-kernel-modules-and-the-61-kmi-symbols-they-need-anal-297-in-openbook-since-anal-319)) |
| `kernel/patches/common/0006-…`, `0007-…`, `0008-…` | commits on `common` | the firmware framebuffer: its device and the aperture helpers built in, Android's pixel formats in the sysfb drivers, and the symbols efidrm needs ([efidrm](#efidrm-and-the-26-kmi-symbols-it-needs-anal-546-2026-12-09)) |
| `kernel/patches/common/0009-…` | commit on `common` | the symbols the drivers loaded by hardware ID need ([below](#the-drivers-loaded-by-hardware-id-and-the-304-kmi-symbols-they-need-anal-557-2026-12-11)) |
| `kernel/patches/build-kernel/0001` | commit on `build/kernel` | the deny-list exception NVIDIA's modules need (below) |
| `kernel/patches/nouveau/`, `kernel/patches/nvidia-open/` | the external module trees | pins and patches for nouveau and NVIDIA's open modules |
| `kernel/devices/anybook/BUILD.bazel` | `devices/anybook/` | Kleaf mixed build: `kernel_build` with `base_kernel = //common:kernel_x86_64`, plus `kernel_abi`, `kernel_modules_install`, the G14 images and dist |
| `kernel/devices/anybook/anybook_amd.fragment`, `anybook_nvidia.fragment` | `devices/anybook/` | the vendor-module fragments (`post_defconfig_fragments`); Kleaf checks every line after `olddefconfig` |
| `kernel/devices/anybook/g14/` | `devices/anybook/g14/` | the G14 module set (`modules.tsv`) and the lists generated from it, the soft dependencies (`modules.softdep`), a copy of the hardware-ID alias table (`modules.hwid`), `vendor_dlkm` packing and labels ([Module set](#module-set-1), [Loading by hardware ID](#loading-by-hardware-id)) |
| `kernel/devices/anybook/nvidia/`, `nvidia_open/` | `devices/anybook/` | Kleaf build files for nouveau and NVIDIA's open modules |
| `kernel/devices/anybook/lid_guard/` | `devices/anybook/` | `openbook_lid_guard`: keeps a closed laptop dark across suspend-to-idle resumes (ANAL-235) |
| `kernel/devices/anybook/sleep_diag/` | `devices/anybook/` | `openbook_sleep_diag`: S0i3 diagnostics, test only (ANAL-257) |
| `kernel/firmware/anybook-amd.rules`, `anybook-amd-subset.tsv` | — | which linux-firmware files the modules need, and the resulting subset with sizes, hashes and licences |
| `kernel/firmware/anybook-nvidia-open.tsv` | — | the pinned NVIDIA GSP firmware |

`git am` runs with a fixed committer and date, and keeps each patch's author, including the upstream author of the
backport. So the patched SHA, and with it the `-g<sha>` release string, is the same on every machine.

### Deviations from GKI

The GKI rules allow vendor modules and partner symbol lists. Anything else in vmlinux is a deviation. OpenBook has
four, all bool options that upstream does not offer as modules:

| Change | Why it cannot be a module | Effect on the GKI |
|---|---|---|
| `CONFIG_AMD_IOMMU=y` | bool. DMA and interrupt remapping on AMD; `DRM_ACCEL_AMDXDNA` depends on it; USB4/Thunderbolt DMA protection needs an IOMMU. The x86 GKI already has `INTEL_IOMMU=y` | Adds `IOMMU_IO_PGTABLE=y`. Everything else it selects (`PCI_MSI`, `PCI_ATS/PRI/PASID`, `IOMMU_SVA/IOPF`, `MMU_NOTIFIER`, `IRQ_MSI_LIB`) was already `y` |
| `CONFIG_PINCTRL_AMD=y` | bool upstream. The AMD GPIO controller (AMDI0030) supplies the I2C HID touchpad interrupt and many ACPI GPIO events | GPIO driver only |
| `CONFIG_X86_AMD_PLATFORM_DEVICE=y` | bool. Adds the AMD ACPI IDs (AMDI0010 I2C, AMDI0020 UART, …) to `drivers/acpi/acpi_apd.c`, which gives the DesignWare I2C controller its clock. The Intel counterpart `X86_INTEL_LPSS=y` is already set | Table entries and clock setup in `acpi_apd.c` |
| `CONFIG_GKI_HIDDEN_SYSFB_CONFIGS=y` (since ANAL-546) | A new hidden option, like the GKI's other `GKI_HIDDEN_*` ones: it selects `SYSFB` and `APERTURE_HELPERS`, which are bool without a prompt. `efidrm.ko` selects both, and a vendor module cannot bring built-in code | `SYSFB=y`, `APERTURE_HELPERS=y`, `BOOT_VESA_SUPPORT=y`. The firmware's framebuffer becomes the platform device `efi-framebuffer.0` at boot, and amdgpu, virtio-gpu and nouveau remove it when they bind ([efidrm](#efidrm-and-the-26-kmi-symbols-it-needs-anal-546-2026-12-09)) |
| `anybook_amd` KMI list | Part of the normal GKI process: partners send symbol lists to ACK. OpenBook keeps it local | +214 KMI entries at this stage, 199 of them new vmlinux exports; no existing CRC changes |

`gki_defconfig` also loses its explicit `CONFIG_PCI_MSI=y` and `CONFIG_GPIOLIB=y` lines. AMD_IOMMU and PINCTRL_AMD now
select them, so `savedefconfig` drops the lines, which Kleaf requires. Both values stay `y`. The resulting `.config`
differs from the shipped one in 5 symbols: the 3 AMD options above, `IOMMU_IO_PGTABLE`, and `DRM_ACCEL_AMDXDNA` going
from absent to visible-but-unset. Since ANAL-546 there are 4 more: `GKI_HIDDEN_SYSFB_CONFIGS` and the three it brings.

Since ANAL-297 there is one owner-approved exception outside vmlinux: `kernel/patches/build-kernel/0001` lets vendor
modules use three symbols on Google's deny list ([NVIDIA](#nvidias-open-kernel-modules-and-the-61-kmi-symbols-they-need-anal-297-in-openbook-since-anal-319)).

### The AMD fragment

Everything below is `=m` unless stated otherwise.

| Area | Options | Why |
|---|---|---|
| GPU | `DRM_AMDGPU`, `DRM_AMD_DC=y`, `DRM_AMDGPU_USERPTR=y`; SI, CIK, ACP, secure display off; `HSA_AMD` (KFD) off | Radeon 890M (gfx1150, DCN 3.5) and other RDNA 2/3 APUs. DC is needed for the display. Android does not use KFD, and `HSA_AMD_SVM` would need `ZONE_DEVICE` in vmlinux. amdgpu selects `HWMON`, so `hwmon.ko` becomes a vendor module (Google's Intel build has no HWMON); `k10temp` is added for CPU temperatures |
| NPU | `DRM_ACCEL_AMDXDNA` | XDNA 2 on Ryzen AI 300 |
| VM | `DRM_VIRTIO_GPU`, `VIRTIO_INPUT` | QEMU/crosvm test target |
| Basic display | `DRM_EFIDRM` | The UEFI firmware's framebuffer as a KMS device, for a PC whose GPU has no driver here. Adds `efidrm.ko` and `drm_sysfb_helper.ko`, both blocklisted ([efidrm](#efidrm-and-the-26-kmi-symbols-it-needs-anal-546-2026-12-09)) |
| Power | `AMD_PMC`, `AMD_SFH_HID`, `ACPI_PLATFORM_PROFILE`, `ACPI_AC`, `ACPI_BATTERY`, `ACPI_FAN`, `ACPI_THERMAL` | s2idle (amd_pmc), sensor hub, battery, AC adapter, fan, thermal zones. `X86_AMD_PSTATE=y` is already in the GKI. **amd-pmf is off**, see Blocked |
| Input | `I2C_DESIGNWARE_CORE`/`_PLATFORM`, `I2C_HID_ACPI`, `I2C_PIIX4`, `SPI_AMD`, `HID_ASUS` | I2C HID touchpad on AMDI0010; SMBus; the ASUS N-KEY keyboard. `HID_MULTITOUCH=y` is already in the GKI |
| Platform | `ACPI_WMI`, `ACPI_VIDEO`, `NVIDIA_WMI_EC_BACKLIGHT`, `ASUS_WMI`, `ASUS_NB_WMI`, `INPUT_SPARSEKMAP`, `SERIAL_MULTI_INSTANTIATE` | ASUS hotkeys, fan profiles, `dgpu_disable`, `gpu_mux_mode`, `ppt_*` limits. serial-multi-instantiate creates the two CS35L56 I2C devices. Backlight: on MUX laptops, the built-in `acpi/video_detect.c` picks `nvidia_wmi_ec` when the EC owns brightness, and then only nvidia-wmi-ec-backlight provides a backlight device |
| Storage | `MISC_RTSX_PCI`, `MMC_REALTEK_PCI` | The GA403WR's RTS525A SD card reader. These select `MFD_CORE`, so `mfd-core.ko` becomes a vendor module, as in Google's Intel build. `MMC=y` and the NVMe driver are already in the GKI |
| Ports, security | `UCSI_ACPI`, `TCG_TPM`, `TCG_CRB` | USB-C role and alt mode; firmware TPM (Pluton/fTPM over CRB). `thunderbolt.ko` (USB4) already ships as a GKI module |
| Audio, HDA | `SND_HDA_INTEL`, `SND_HDA_GENERIC`, `SND_HDA_CODEC_REALTEK`/`ALC269`, `SND_HDA_CODEC_HDMI`/`_ATI`, `SND_HDA_SCODEC_CS35L56_I2C`, `SND_HDA_PATCH_LOADER=y` | ALC285 (the ALC269 family module), 2× CS35L56 amplifiers, HDMI/DP audio. The menu builds the other Realtek codec modules too, as Google's Intel build does |
| Audio, ACP | `SND_SOC_AMD_PS`/`_PS_MACH`, `SND_SOC_AMD_ACP_COMMON`/`_ACP_PCI`, `SND_AMD_ASOC_ACP70`, `SND_SOC_AMD_LEGACY_MACH`, `SND_SOC_SOF_TOPLEVEL=y`, `SND_SOC_SOF_PCI`, `SND_SOC_SOF_AMD_TOPLEVEL`/`REMBRANDT`/`ACP63`/`ACP70`, `SND_SOC_AMD_SOF_MACH` | Internal DMIC on ACP 7.x. `snd_pci_ps` binds when `acp-config` has no DMI quirk for the machine; quirked machines use the SOF or generic ACP driver, so all three are built. The machine drivers pull in a few Chromebook codec modules (rt5682, nau8821, max98357a, …) |
| Wi-Fi, BT | `CFG80211`, `MAC80211`, `MT7921E`, `MT7925E`, `RTW89` with 8851BE/8852AE/8852BE/8852CE/8922AE, `BT_HCIBTUSB` with `_MTK=y` | MT7925 (GA403WR), MT7921/MT7922 and the Realtek Wi-Fi 6/6E/7 cards that ship in other AMD laptops. cfg80211, mac80211 and btusb are vendor modules, as in Google's own Intel build; `bluetooth.ko` and `rfkill.ko` come from the GKI |
| Other laptops' Wi-Fi | `IWLWIFI`, `IWLMVM`, `IWLMLD`; `ATH10K`, `ATH10K_PCI`, `ATH11K`, `ATH11K_PCI`, `ATH12K`; `RTW88` with 8822BE/8822CE/8723DE/8821CE | Intel AX200 to BE200, Qualcomm QCA6174 to WCN7850, Realtek's Wi-Fi 5 cards. Not in the fixed list: loaded where the card is ([Loading by hardware ID](#loading-by-hardware-id)). The ath drivers bring `mhi`, `qrtr`, `qrtr-mhi`, `qmi_helpers` and `michael_mic`. `IWLDVM` stays off |
| Other laptops' Ethernet | `R8169`, `REALTEK_PHY` | RTL8111/8168, RTL8125, RTL8126. Loaded by ID. The USB adapters' drivers are GKI modules already |
| Other laptops' pointers | `MOUSE_PS2` with `MOUSE_PS2_ELANTECH=y`; `RMI4_CORE`, `RMI4_SMB` with F03, F11, F12, F30 and F3A | PS/2 touchpads and TrackPoints; Synaptics RMI4 over SMBus, which no AMD laptop can use yet (same section). Loaded by ID |
| CPU frequency | `X86_ACPI_CPUFREQ` | For CPUs that amd-pstate does not drive: Zen and Zen+ laptops, and firmware without CPPC. Loaded by ID; refuses to load where amd-pstate runs |
| Memory, firmware | `DMABUF_HEAPS_SYSTEM`, `EFIVAR_FS` | the system DMA-BUF heap and efivarfs as vendor modules ([follow-up](#follow-up-2026-10-17-system-dma-buf-heap-efivarfs-gpu-reset)) |
| Signing | `# CONFIG_MODULE_SIG_ALL is not set` | Build-time only. The device build's key would mean nothing to the GKI's vmlinux anyway |

**Not needed in the kernel for bring-up: asus-armoury.** asus-armoury landed in 6.19, and `asus-wmi` in this 6.18
tree already exposes `dgpu_disable`, `gpu_mux_mode` and the `ppt_*` power limits (`drivers/platform/x86/asus-wmi.c`).
That is enough to keep the RTX 5070 off and the MUX in hybrid mode. A backport only matters for the
firmware-attributes interface.

### Equivalence differences

Built-in code that tests a vendor option. The real GKI is built without these options, so it behaves as described in
the last column.

| Symbol in vmlinux | Option the vendor build sets | Effect on the shipped GKI |
|---|---|---|
| `i2c_setup_smbus_alert` (absent) and `i2c_register_adapter` (+10 bytes) | `I2C_SMBUS=m`, which `I2C_PIIX4` selects | Adapters do not set up an SMBus-alert IRQ from a firmware `interrupt-names = "smbus_alert"` property. No vendor module calls the function; the module check and the load test would have caught it |
| `hid_have_special_driver` (+192 bytes) | `HID_ASUS=m` | ASUS HID devices lack `HID_QUIRK_HAVE_SPECIAL_DRIVER`, so hid-generic may bind first. When hid-asus registers, the HID bus re-probes and hands the device over |
| `input_leds_connect` (+37 bytes) | `SND_CTL_LED=m`, which the HDA codec LED support selects | Keyboard mute/mic-mute LEDs get no default `audio-mute` trigger. Userspace can set it through sysfs |
| `snd_intel_dsp_driver_probe` (+3 bytes) | `SND_HDA_INTEL=m` | Only Intel PCI audio devices are affected; the function returns before this point for AMD |

### Firmware subset

`scripts/kernel-firmware-subset.py` reads `modinfo -F firmware` from the built modules and filters it with
`kernel/firmware/anybook-amd.rules`. It adds files that drivers load by runtime-built names, then copies everything
plus the cited licence files and `WHENCE` to `~/anybook/kernel/firmware/anybook-amd/`. The repo holds only the list
(`kernel/firmware/anybook-amd-subset.tsv`); the blobs are never committed.

| Licence (WHENCE) | Files | MB | For |
|---|---|---|---|
| `LICENSE.amdgpu` (redistributable) | 165 | 29.6 | Radeon graphics of the Ryzen APU families from Raven (Ryzen 2000) to Strix Halo and Krackan Point: the table below |
| `LICENCE.rtlwifi_firmware.txt` (redistributable) | 50 | 27.6 | rtw89 and rtw88 Wi-Fi, the matching `rtl_bt` Bluetooth files, and r8152's `rtl_nic` files |
| `LICENSE.amdnpu` (redistributable) | 12 | 4.2 | XDNA NPU (1502_00, 17f0_10, 17f0_11) |
| `LICENCE.mediatek` (redistributable) | 11 | 6.2 | MT7925, MT7921, MT7922 Wi-Fi and BT |
| `LICENSE.cirrus` (redistributable) | 12 | 0.2 | CS35L56 tuning for SSIDs 1043:1b13 (GA403U) and 1043:1024 (GA403WR, WHENCE links to the 10431044 files) |
| `LICENSE.QualcommAtheros_ath10k` (redistributable) | 29 | 42.4 | ath10k (QCA6174, QCA9377), ath11k (QCA6390, WCN6855) and ath12k (WCN7850) Wi-Fi, each with the notice file next to it |
| `LICENSE.QualcommAtheros_ath10k` and `NOTICE.qca` (redistributable) | 38 | 1.1 | Qualcomm Bluetooth on USB: `qca/rampatch_usb_*`, `nvm_usb_*` |
| `LICENCE.ibt_firmware` (redistributable) | 34 | 13.6 | Intel Bluetooth of the AX200, AX201, AX210, AX211 and BE200 |
| `LICENCE.iwlwifi_firmware` (redistributable) | 11 | 13.1 | Intel Wi-Fi: one firmware per chip for the AX200, AX201, AX210, AX211 and BE200, and their `.pnvm` |
| `LICENSE.r8169` (redistributable) | 32 | 0.1 | Realtek Ethernet (r8169) |

**Network cards loaded by hardware ID (ANAL-557): 164 files, 71.2 MB.** Most of these drivers declare patterns or
names linux-firmware does not have, so every rule is an `extra` with the reasoning next to it in the rules file.
- **One Wi-Fi firmware per Intel chip:** the newest file linux-firmware has inside the API range this 6.18 driver
  accepts: 77 for the AX200 and the AX201 on older platforms, 89 for the AX210, AX211 and the AX201 on newer ones,
  101 for the BE200. The names the driver declares (API 100, core 99) are above what linux-firmware carries for most
  of them; it walks down to these.
- **One per Qualcomm chip too:** ath10k's highest firmware API, and no SDIO files; ath11k and ath12k without the
  `nfa765` and `ncm865` variants, which the drivers pick from a device tree.
- **Links cost their size.** WCN6855 hw2.1 is four links to hw2.0 (12.8 MB) and the AX201's Bluetooth is nine links
  to one file (7.2 MB); staging copies them as files.
- **Checked against the drivers:** every name of `modinfo -F firmware` for `ath10k_pci`, the four `rtw88` chip
  modules, `r8169` and `r8152` that linux-firmware has for these chips is in the list, apart from the older
  firmware APIs left out on purpose.
- **38 of them reach the image as AOSP's copy,** not as the listed bytes: see
  [Firmware staging](#firmware-staging).

**Radeon firmware, by line of the rules file.** Each line keeps what the built `amdgpu.ko` declares
(`modinfo -F firmware`) for its families. The families and their IP versions are the kernel's own table,
`Documentation/gpu/amdgpu/apu-asic-info-table.csv` in the pinned tree. A family's laptop and desktop chips load the
same files.

| Families (AMD's names for the chips) | Files the driver asks for | Files | MB |
|---|---|---|---|
| Phoenix and Hawk Point (Ryzen 7040, 8040), Strix Point (Ryzen AI 300), Strix Halo (Ryzen AI Max 300), Krackan Point (Ryzen AI 350, 330) | by IP version: `gc_11_0_{1,4}`, `gc_11_5_{0..3}`, `psp_13_0_{4,11}`, `psp_14_0_{0,1,4,5}`, `sdma_6_0_1`, `sdma_6_1_{0..3}`, `vcn_4_0_{2,5,6}`, `dcn_3_1_4`, `dcn_3_5`, `dcn_3_5_1`, `dcn_3_6`, `vpe_6_1_*`, `umsch_mm_4_0_0` | 73 | 15.8 |
| Raphael, Granite Ridge and Dragon Range (Ryzen 7045); Mendocino (Ryzen 7020) | `gc_10_3_6`, `psp_13_0_5`, `sdma_5_2_6`, `dcn_3_1_5`, `vcn_3_1_2`; `gc_10_3_7`, `psp_13_0_8`, `sdma_5_2_7`, `dcn_3_1_6` | 21 | 4.6 |
| Rembrandt (Ryzen 6000, 7035, 7036) | `yellow_carp_*`. Mendocino's VCN 3.1.1 takes `yellow_carp_vcn.bin` too | 11 | 2.6 |
| Cezanne and Barcelo (Ryzen 5000, 7030); Renoir and Lucienne (Ryzen 4000, and Ryzen 5000 with Zen 2 cores) | `green_sardine_*`; `renoir_*` | 21 | 2.7 |
| Picasso (Ryzen 3000), Raven (Ryzen 2000), Raven2 (Dali and Pollock: the Ryzen 3 3250U and Athlon laptops of 2020) | `picasso_*`, `raven_*`, `raven2_*` | 39 | 3.8 |

- **Only Strix Point has been run,** on the G14. For every other family the files are in the image and nothing more is
  known (`HARDWARE.md`, "Other AMD laptops").
- **`dcn_3_6_dmcub.bin` was missing until ANAL-564.** Krackan Point with GC 11.5.3 (Ryzen AI 330) has DCN 3.6, and the
  driver requires that file in early init (`dm_init_microcode`). The image carried the chip's other firmware but not
  this one.
- **Raven and Picasso are in,** although they are older than 2020: Raven2 chips were still put into new laptops in 2020,
  and the three families cost 3.8 MB.
- **Left out,** of the 583 names `amdgpu.ko` declares (575 exist in linux-firmware, 103.9 MB): discrete Radeon cards,
  RX 5000 to RX 9000 (172 files, 43.2 MB) and older (159 files, 17.5 MB); server and special-purpose chips, MI100 to
  MI300 and Cyan Skillfish (50 files, 9.4 MB); the Steam Deck's Van Gogh (11 files, 2.4 MB); the pre-Ryzen APUs
  Carrizo and Stoney (18 files, 1.8 MB). amdgpu cannot start a GPU whose firmware is not there.
- **GA403WR set (Strix Point), all present:** `gc_11_5_0_{imu,pfp,me,mec,rlc,mes_2,mes1}`, `psp_14_0_0_{toc,ta}`,
  `dcn_3_5_dmcub`, `sdma_6_1_0`, `vcn_4_0_5`, `vpe_6_1_0`, `umsch_mm_4_0_0`, `mediatek/mt7925/*`, `amdnpu/17f0_1x/*`.
- **amdxdna declares `amdnpu/17f0_20/npu.sbin`, which linux-firmware does not have.** It is not needed here: the
  GA403WR's NPU is `1022:17f0` rev 10, so it uses `17f0_10`.
- **Install the files uncompressed.** The GKI has `FW_LOADER_COMPRESS` off, so `.zst`/`.xz` files from distro
  packages will not load.
- **SOF firmware for ACP is not included.** It comes from sof-bin, not linux-firmware, and `snd_pci_ps`, the expected
  path for the G14, needs none.

### Build steps

```bash
scripts/kernel-sync.sh                      # gbos-16302624
scripts/kernel-amd-apply.sh                 # patches -> common, kernel/devices/anybook -> devices/anybook
KERNEL_TARGET=//devices/anybook:anybook_amd_x86_64_dist scripts/kernel-build.sh anybook-amd-gbos-16302624

D=~/anybook/kernel/dist/anybook-amd-gbos-16302624
L=<modules.txt>                             # one vendor module file name per line (amdgpu.ko ...)
scripts/kernel-config-check.py $D/kernel_x86_64_dot_config DEVICE_CONFIG   # from //devices/anybook:anybook_amd_x86_64_config
scripts/kernel-modules-check.py $D $L
scripts/kernel-symlist-diff.py ~/anybook/kernel/src/common/gki/x86_64/symbols/anybook_amd \
    ~/anybook/kernel/dist/gbos-16302624/abi_symbollist $D $L
scripts/kernel-modload-test.sh $D $L        # QEMU/KVM, tools/Dockerfile.modtest
scripts/kernel-amd-integrity.sh $D          # second GKI build with the fragment on top, then compare
scripts/kernel-firmware-subset.py --fw ~/anybook/kernel/firmware/linux-firmware --modules $D \
    --rules kernel/firmware/anybook-amd.rules --out ~/anybook/kernel/firmware/anybook-amd
```

- The Python checks need `modinfo`/`modprobe` (kmod) and `nm`. The `anybook-kernel` image has them:
  `scripts/kernel-docker.sh python3 scripts/…`.
- **Changing the firmware set.** Edit `kernel/firmware/anybook-amd.rules`, then rerun the last command with
  `--list kernel/firmware/anybook-amd-subset.tsv`, which rewrites the list. `git diff` should show the earlier rows
  untouched. The staging directory then has the new files, which `kernel-g14-package.sh`'s firmware step copies
  and checks. A packaging made before the change still has the old set, and `g14-stage-kernel.sh` refuses it: make
  its firmware again with `G14_LABEL=<label> scripts/kernel-g14-package.sh --only firmware`.
- **Changing the module set.** Edit the fragment, then:
  1. Build once with `--notrim --allow_undeclared_modules`. Kleaf prints the module list for `module_outs`.
  2. Reset `anybook_amd` to its `[abi_symbol_list]` header.
  3. Run `tools/bazel run //devices/anybook:anybook_amd_x86_64_abi_update_symbol_list`.
  4. Amend the list into the last `common` commit and run `scripts/kernel-amd-apply.sh --export`.
  5. Rebuild. Kleaf refuses to build the trimmed GKI while a vendor module still imports an unlisted symbol.
  6. For the G14, add the module to `kernel/devices/anybook/g14/modules.tsv` and regenerate the lists
     ([Commands](#commands-1)).

### Blocked and open

- **Blocked: amd-pmf.** `AMD_PMF` needs `AMDTEE`, which needs `CRYPTO_DEV_SP_PSP`. With that option set, `ccp.ko`
  always links `sev-dev.o`, and `sev-dev.o` calls `kernel_read`/`kernel_write`. `build/kernel/abi/symbols.deny`
  forbids both for GKI vendor modules, and Kleaf fails the build. There are three ways forward, and this needs an
  owner decision:
  1. Keep PMF off. ASUS power profiles still work through asus-wmi and `platform_profile`.
  2. Carry a patch that splits SEV out of `ccp.ko` behind its own Kconfig symbol. That code is outside GKI.
  3. Waive the deny-list entry locally. That breaks a GKI rule. (The NVIDIA exception, `build-kernel/0001`, waives
     it for `filp_open`, `kernel_read` and `kernel_write`; whether that settles amd-pmf is not decided.)
- **GA403WR speaker tuning.** The codec SSID is 1043:1024 and the kernel quirk is backported (patch 0002). linux-firmware
  has no files named `cirrus/cs35l56-b0-dsp1-misc-10431024-*`, but WHENCE creates them as `Link:` entries to the
  10431044 files and `CS35L56_Rev3.11.16.wmfw`, and the laptop loads the `spkid1` set. `anybook-amd.rules` includes
  10431024 (ANAL-175). Upstream notes that the headset-jack mic does not work on this model yet.
- **Not built yet:** the `android17-6.18` tip (6.18.32) with this fragment, and an ABI definition update
  (`//common:kernel_x86_64_abi_update`). Kleaf's strict-mode and symbol-violation checks pass. `abi.stg` is not
  regenerated.
- **Left out on purpose:** KFD (`HSA_AMD`); `AMD_WBRF` (bool, Wi-Fi/GPU RF-band mitigation, would be another built-in
  deviation); `X86_MCE_AMD` (the GKI has no `X86_MCE`); the camera ISP (the G14 webcam is UVC).
- **Unsigned vendor modules leave the taint flag at 0 on this kernel.** Upstream would set `E`. **HYPOTHESIS:**
  Android's `MODULE_SIG_PROTECT` change skips that taint. The same holds inside Android: in the Cuttlefish boot, no
  OpenBook module sets a taint flag.

### nouveau and the 33 KMI symbols it needs (ANAL-239, 2026-10-24)

- **Patch 0004** adds 33 symbols to `anybook_amd` for the external `nouveau.ko` (`kernel/devices/anybook/nvidia/`).
  - They are on no x86_64 list yet: DRM GEM core, maple tree, KMS property/plane helpers, LED suspend, three
    exports that were protected from unsigned modules, and a few more.
  - `common` becomes `be6efe7450a2`, the commit `kernel/patches/nouveau/BASE` names. The kernel, `system_dlkm` and
    all vendor modules are rebuilt.
- **Nothing else changed:** every existing export keeps its CRC, and every module keeps its exports, imports and
  code (checked by a rebuild comparison).
- **The fragment** (`anybook_nvidia.fragment`, through `nvidia/Kconfig.ext`) adds only `drm_gpuvm.ko`.
- **Module lists:** nouveau is in `vendor_dlkm` with `g14/modules.options` (`runpm=1 modeset=2`), **blocklisted
  since 2026-10-27**: the owner chose NVIDIA's open driver only, so nothing loads nouveau. Its symbols stay, so the
  OpenBook and Googlebook tracks build the same kernel.
- Details: GoodBook `docs/nouveau-ruby.md`.

### NVIDIA's open kernel modules and the 61 KMI symbols they need (ANAL-297, in OpenBook since ANAL-319)

- **What:** `nvidia.ko`, `nvidia-modeset.ko` and `nvidia-drm.ko` from NVIDIA's open-gpu-kernel-modules 615.78.08
  (`kernel/patches/nvidia-open/PIN`, seven patches), built by Kleaf as external vendor modules
  (`kernel/devices/anybook/nvidia_open/`). `scripts/kernel-amd-apply.sh` prepares the tree through
  `scripts/kernel-nvidia-open-apply.sh`.
- **Patch 0005** adds the 61 symbols to `anybook_amd`: 53 new exports, and 8 that were protected from unsigned
  modules. No existing export or CRC changes. Release string `6.18.21-android17-5-g9b44ee6e3b4b`.
  - The previews up to 0.1.0-preview.4 say `-g2461ae8277e6`: the same source tree, committed in the history from
    before this repository went public. The patches here give `9b44ee6e3b4b` on every machine.
- **`kernel/patches/build-kernel/0001`** keeps `filp_open`, `kernel_read` and `kernel_write` on the AnyBook list
  despite Google's denylist: NVIDIA's runtime D3 and video-memory saving need them. The owner approved it for own use
  (2026-10-26).
- **Firmware:** `kernel/firmware/anybook-nvidia-open.tsv` pins the GSP firmware (117.0 MB, for GTX 16 and RTX 20 GPUs and newer), which
  `scripts/g14-stage-kernel.sh` stages next to the kernel.
- Details, hardening and the G14 results: [`nvidia-open.md`](nvidia-open.md).

### efidrm and the 26 KMI symbols it needs (ANAL-546, 2026-12-09)

The basic display: a desktop on the framebuffer the UEFI firmware set up, for a PC whose GPU has no driver here
([`HARDWARE.md`](HARDWARE.md), "PCs without a Radeon GPU"; the Android side is in
[`graphics-amd.md`](graphics-amd.md), "The basic display").

- **Patch 0006** adds `GKI_HIDDEN_SYSFB_CONFIGS` and sets it in the x86 `gki_defconfig`
  ([Deviations](#deviations-from-gki)). With `SYSFB`, the kernel registers `efi-framebuffer.0` from the boot
  loader's `screen_info`. With `APERTURE_HELPERS`, a native driver that binds the same GPU removes that device
  first, so the framebuffer's memory has one owner. amdgpu, virtio-gpu and nouveau ask for this. NVIDIA's open
  modules do not, unless their fbdev support is on, which it is not here.
- **Patch 0007** is in `drm_sysfb_helper.ko`. The sysfb drivers offer the firmware's own format and emulate XRGB8888
  only, and Android has no XRGB8888 path: SurfaceFlinger composes into RGBA_8888 buffers, which drm_hwcomposer
  presents as ABGR8888. On a 32-bit device the plane now also lists XBGR8888 and ABGR8888 and converts in the plane
  update: a copy to a native XBGR8888 framebuffer, a red/blue swap to a native XRGB8888 one. Alpha is not blended.
  16, 24 and 30-bit framebuffers get no new format. Mainline says XRGB8888 should stay the only emulated format, so
  this is not a backport.
- **Patch 0008** adds 27 symbols to `anybook_amd`. 26 are for the two modules: 12 new vmlinux exports and 14 that
  other x86_64 lists had. The last is `aperture_remove_conflicting_pci_devices`: with `APERTURE_HELPERS` built in
  it is a function and no longer an inline stub, and amdgpu, virtio-gpu and nouveau call it when they bind. That
  makes 13 new exports. No existing export or CRC changes. Release string `6.18.21-android17-5-g80d224e85bfa`.
- **The modules** are `efidrm.ko` and its helper `drm_sysfb_helper.ko`, in `vendor_dlkm` and blocklisted in both
  variants. init loads `efidrm` only after the GPU probe found no GPU the image can drive, so it never sits next to
  a native driver.
- **Not built:** `simpledrm` and `vesadrm`. OpenBook boots through UEFI, where the firmware's framebuffer is the
  EFI one.

### The drivers loaded by hardware ID and the 304 KMI symbols they need (ANAL-557, 2026-12-11)

Drivers for the network cards and pointers of other laptops: 31 vendor modules, none of them in the fixed list
([Loading by hardware ID](#loading-by-hardware-id) has the modules and how they load).

- **Fragment only.** Every option goes from unset to `m`, or is a bool inside one of those modules. The GKI's own
  `.config` (the dist's `dot_config`) is identical to the one before.
  - **One existing module changes:** `IWLWIFI_LEDS` (no prompt, default y) selects `MAC80211_LEDS`, so `mac80211.ko`
    registers its LED triggers on every PC, the G14 included.
- **Patch 0009** adds 304 symbols to `anybook_amd`: 300 for the 31 modules and 4 LED trigger calls for mac80211.
  - 34 become exports of the trimmed GKI: 15 for psmouse (PS/2, serio, input and attribute-group calls), 7
    device-tree calls the ath drivers reference, and 12 socket, crypto, locking and device calls for qrtr, mhi,
    michael_mic and the rest.
  - 270 were exported already: 245 are on other x86_64 lists, 25 the GKI keeps because its own modules use them.
  - No existing export is removed and no CRC changes (`vmlinux.symvers`: 4817 exports before, 4851 after).
  - The list is add-only, as before: Kleaf's regenerated list also gains 48 symbols that only NVIDIA's modules use
    when built without trimming, and those are not taken.
- Release string `6.18.21-android17-5-g6b1cf82c74a0`.

## Booting in Cuttlefish with our AOSP 17 userspace (ANAL-172)

As of 2026-10-16. This is a VM: no AMD driver probes real hardware here.

### Results

- **The OpenBook kernel boots Android 17.** The ANAL-171 `bzImage` (`6.18.21-android17-5-g44a90255c95f`) and its own
  signed GKI modules run under the `aosp_cf_x86_64_pc-cp2a-userdebug` userspace ([`aosp-build.md`](aosp-build.md),
  M1b).
  - `sys.boot_completed=1` comes 30–33 s after `cvd create`.
  - From kernel start, the screen is up at 7.8–8.1 s; the stock 6.12 kernel's warm boots took 9.1–9.3 s, so the two
    are close. Host load differed between those runs, so treat that as indicative.
  - The initramfs is reproducible; a control boot with only the Cuttlefish board modules boots too.
- **All 169 modules that the OpenBook image asks init to load are live.** Init loads 18 in first stage; `dlkm_loader`
  loads 154 more, including 3 GKI dependencies. That covers 137 of the 138 OpenBook vendor modules (5 in first stage,
  132 from `vendor_dlkm`).
  - 0 `Unknown symbol`, 0 CRC (`disagrees about version`) and 0 signature errors; no Oops or WARNING.
  - `vendor.dlkm.modules.ready=true`. No OpenBook module taints the kernel.
- **The 138th, `asus-nb-wmi`, returns -ENODEV.** crosvm has no ASUS WMI GUID. Left in `dlkm_loader`'s list, that one
  failure makes the loader's final `CHECK` fail before it sets `vendor.dlkm.modules.ready`. Cuttlefish's virtual
  Bluetooth (`bt_vhci_forwarder`) waits for that property. So the VM image blocklists the module, and the boot script
  loads it by hand after boot to record the error.
- **Display: virtio-gpu.** OpenBook's `virtio-gpu.ko` loads in first stage and binds `0000:00:02.0` as
  `card0`/`renderD128`. SurfaceFlinger shows the lock screen at 1920×1080.
- **amd-pstate does not register in the VM:** `amd_pstate: the _CPC object is not present in SBIOS or ACPI disabled`.
  The guest CPU has the CPPC flag, but crosvm's ACPI tables have no `_CPC` object. Testing it needs bare metal.
- **amdgpu loads for symbol resolution only.** It is `live` and its PCI driver is registered with no device bound.
  amdxdna, amd_pmc, amd_sfh, the MT7921/MT7925 and rtw89 Wi-Fi drivers, ACP/SOF and HDA load the same way.
- **The VM has no virtual Wi-Fi with the OpenBook module set.** The board's `mac80211_hwsim`, `virt_wifi` and 7 mt76
  USB modules are left out, because they disagree on CRCs with OpenBook's cfg80211, mac80211 and mt76. The cause is
  in [Module set](#module-set). The board-only control boot keeps virtual Wi-Fi.

### How the kernel is swapped

Android is not rebuilt, and nothing under `~/anybook/aosp` is written. Cuttlefish's own kernel-developer path does the
work:

- `cvd create --kernel_path=<bzImage> --initramfs_path=<initramfs>`. `assemble_cvd`
  (`device/google/cuttlefish/host/commands/assemble_cvd/vendor_dlkm_utils.cc`) unpacks the initramfs, which must hold
  `lib/modules/<release>/` with `modules.load` and `modules.dep`, and sorts the modules:
  - Its fixed list of first-stage virtio, vsock and Wi-Fi modules, plus their dependencies, stays in the vendor
    ramdisk.
  - Signed modules go to `system_dlkm`; unsigned ones go to `vendor_dlkm`.
- It then rebuilds both DLKM images as ext4. The fstab has ext4 and erofs entries for both partitions. It also
  rebuilds their vbmeta images, repacks `super.img` and repacks `boot`/`vendor_boot`.
- The device is unlocked (`orange`).

`scripts/kernel-cf-boot.sh` wraps that around `scripts/cf-boot.sh`:
1. On the first run, it snapshots the product images and `cvd-host_package.tar.gz` into `~/anybook/kernel/cf/snapshot/`
   as reflink copies and writes their sha256 to `provenance.txt`. It refuses while an `anybook-aosp-build` container is
   running.
2. It builds the module set with `scripts/kernel-cf-modset.py`, in the `anybook-kernel` image.
3. It boots in its own container with its own ports and vsock CID: `anybook-cf-kernel`, adb `127.0.0.1:16572`, WebRTC
   `127.0.0.1:11472`, guest CID 172. vhost-vsock CIDs are global to the host, and other Cuttlefish runs use CID 3.
4. After `boot_completed`, it captures `/proc/modules`, driver bindings, cpufreq, DRM, the PCI list and the
   hand-loaded blocklisted modules, on top of `cf-boot.sh`'s captures. Then it tears the VM down.
5. `scripts/kernel-cf-modstatus.py` turns the logs into `modload-status.md`: every expected module, whether it is
   live, and the log lines for any that are not.

### Module set

`kernel-cf-modset.py` merges three sources:

| Source | From | Count |
|---|---|---|
| GKI | the ANAL-171 dist's `system_dlkm_staging_archive.tar.gz`, signed by that build | 100 |
| OpenBook vendor modules | the same dist | 138 |
| Cuttlefish board modules | `//common-modules/virtual-device:virtual_device_x86_64_dist`, built on the same patched tree | 45 |

- **Board modules come from source.** `KERNEL_TARGET=//common-modules/virtual-device:virtual_device_x86_64_dist
  scripts/kernel-build.sh anybook-vdev-gbos-16302624` takes about 6 min.
- **Only their unsigned modules are used.** That build compiles the GKI again with a new random module-signing key.
  Its `bzImage` therefore differs, but `vmlinux.symvers`, `Module.symvers`, `System.map` and `abi_symbollist` are
  byte-identical.
  - **Rule: a `bzImage` and its `system_dlkm` must come from the same dist.** `MODULE_SIG_PROTECT` rejects GKI modules
    signed by any other build.
- **Name clashes keep the OpenBook module.** It is the product.
- **Every import is checked against the provider actually chosen,** repeating until nothing more drops out:
  - Each `__versions` CRC must match the provider's `__kcrctab` or `vmlinux.symvers`.
  - Each undefined symbol must resolve.
  - Unsigned modules may import only KMI-listed symbols from vmlinux and GKI modules.
- **That check drops 9 board modules.** Cuttlefish's `virtual_device.fragment` sets `CONFIG_NL80211_TESTMODE=y`, and
  the OpenBook fragment does not. The option adds `testmode_*` members to `struct cfg80211_ops`, `struct ieee80211_ops`
  and the mt76 structs, so the CRCs differ:
  - cfg80211: `wiphy_new_nm`;
  - mac80211: `ieee80211_alloc_hw_nm`;
  - mt76: 83 of 128 exports.

  Without the check, `mac80211_hwsim` would fail in first stage, where any module failure is fatal.
- **Blocklist:** the image ships Cuttlefish's `shared/modules.blocklist` (vkms, vivid, snd-aloop, ptp_kvm), not
  Kleaf's copy, which lacks snd-aloop. `--block` appends VM-only entries; the default is `asus-nb-wmi.ko`.
- **Output:** a reproducible `initramfs.img` (fixed mtimes and owners, sorted cpio, lz4 legacy format), plus
  `modset.md`/`modset.tsv` listing each module's source, where `assemble_cvd` will put it, and the reason for each
  exclusion.

### Commands

```bash
# Once: the Cuttlefish board modules on our GKI (6 min). The ANAL-171 dist must already exist.
KERNEL_TARGET=//common-modules/virtual-device:virtual_device_x86_64_dist scripts/kernel-build.sh anybook-vdev-gbos-16302624
# Boot, capture, tear down: about 1.5 min on a quiet host. Logs: ~/anybook/logs/kernel/cf-<mode>-<ts>/
scripts/kernel-cf-boot.sh               # anybook: GKI + OpenBook 138 + compatible board modules
scripts/kernel-cf-boot.sh board         # control: GKI + Cuttlefish board modules only
KCF_RESNAP=1 scripts/kernel-cf-boot.sh  # take a new snapshot of ~/anybook/aosp/src/out first
```

- **The snapshot is not refreshed automatically.** `PRODUCT_OUT` (`vsoc_x86_64_only`) is shared by every Cuttlefish
  x86_64-only product built in the tree, so a `KCF_RESNAP=1` run picks up whichever was built last. `provenance.txt`
  names every fingerprint file it finds and warns when there is more than one. The device's `ro.*.build.fingerprint`
  values in `getprop.txt` settle which build booted. `KCF_AOSP_OUT` points it at another `out/`.
- **Disk:** the snapshot is 4.1 GB of reflinks, so it shares blocks with `out/`. Each boot stages a 3.3 GB product copy
  in `~/anybook/kernel/cf/product`; it has 12 GB apparent size, because `assemble_cvd` de-sparses `super.img`.
- **Guest:** 4 vCPUs and 8 GiB of RAM.

### Open items

- **Virtual Wi-Fi with the OpenBook set.** Build `mac80211_hwsim` and `virt_wifi` against the OpenBook config, for
  example as a VM-only Kleaf target on `anybook_amd.fragment` without `NL80211_TESTMODE`. `kernel-cf-modset.py` would
  then check their CRCs against OpenBook's cfg80211/mac80211. **HYPOTHESIS:** they link cleanly, because both use
  testmode only when the option is set.
- **`adb shell dmesg` loses the first ~3 s of boot,** because audit messages wrap the ring buffer. Use `kernel.log`,
  the host-side console capture.

## Bare-metal packaging for the G14 (ANAL-198)

As of 2026-10-16, with the [follow-up](#follow-up-2026-10-17-system-dma-buf-heap-efivarfs-gpu-reset) of 2026-10-17.
The checks here run under QEMU/KVM. The first delivery (PR #26) had 138 vendor modules; the follow-up added
`system_heap` and `efivarfs` and rebuilt the GKI with 26 more KMI symbols. Later stages added nouveau, NVIDIA's
modules and OpenBook's own; `kernel/devices/anybook/g14/modules.tsv` is the current set.

### Results

- **One script builds and checks everything:** `scripts/kernel-g14-package.sh`. It is resumable: each step leaves a
  stamp holding a hash of its inputs, so a rerun skips finished steps. All images come from one Kleaf invocation,
  `//devices/anybook:anybook_g14_dist`.
- **Images** (`images.md`; bare metal unless marked; sizes from the first delivery):

  | Image | MiB | Contents |
  |---|---|---|
  | `vendor_boot.img` | 0.1 | boot image v4: one DLKM ramdisk fragment, `dlkm`, with `lib/modules/<release>/` and an empty `modules.load`; vendor cmdline `firmware_class.path=/vendor/firmware log_buf_len=1M` |
  | `vendor_boot-ramdisk.lz4` | 0.1 | that fragment alone, for a product-built `vendor_boot` |
  | `vendor_dlkm.img` | 50.9 | erofs, hashtree footer; the vendor modules in Googlebook's layout |
  | `system_dlkm.img` | 17.3 | erofs (Kleaf's `system_dlkm.flatten.erofs.img`); the 100 GKI modules, signed by this build's key |
  | `bzImage`, `boot.img` | 25.6 | the kernel these modules belong to |
  | `vm/vendor_boot.img`, `vm/vendor_dlkm.img` | 0.3, 50.9 | VM variants |

- **First-stage mount works over USB storage and over NVMe** with Android 17's own first-stage init and the bare-metal
  `vendor_boot`:

  | Run | Disk | Boot device from | First stage: switch root → `/system` mounted | by-name links |
  |---|---|---|---|---|
  | `usb` | usb-storage (bulk-only) on qemu-xhci behind a PCIe root port | `boot_devices = "pci0000:00/0000:00:08.0"` | 0.69 s → 2.04 s | all on `sda` |
  | `uas` | the same disk on usb-uas | the same | 1.12 s → 1.45 s | all on `sda` |
  | `nvme` | NVMe behind a PCIe root port | `boot_devices = "pci0000:00/0000:00:02.0"` | 1.26 s → 1.32 s | all on `nvme0n1` |
  | `both-uuid` | NVMe and USB attached together, same partition names | `boot_part_uuid` of `boot_a` on the USB disk | 0.70 s → 2.06 s; "Boot device …/usb2/2-1/… found via partition UUID" | all on `sda`, none on the NVMe |
  | `vm` | VM images on NVMe | `boot_devices` | 0.65 s → 0.68 s | all on `nvme0n1` |

  In every run, the 8 logical partitions in `super` (system, system_ext, product, vendor, odm, vendor_dlkm, odm_dlkm,
  system_dlkm) are created, verified with dm-verity from one signed vbmeta (`avb_handle` status `Success`), and
  mounted. Second stage formats `/data` (f2fs, metadata encryption) and the console comes up 7–9 s after power-on.
  SELinux stays enforcing.
- **The vendor_dlkm modules load with no symbol, CRC, signature or format error.**
  - Bare metal: all listed modules are live except `asus-nb-wmi`, which returns -ENODEV because QEMU has no ASUS WMI
    GUID. That is expected, and it is why the VM variant blocklists it.
  - The GKI modules the vendor set links against (`bluetooth`, `btbcm`, `libarc4`, `rfkill`) are loaded from
    `/system/lib/modules`, i.e. from our `system_dlkm`, through `vendor_dlkm`'s `modules.dep`.
  - VM: Cuttlefish's `dlkm_loader` loads all listed modules and sets `vendor.dlkm.modules.ready=true`. Taint is 0 in
    every run.
- **`system_dlkm` is signed with the build's own key** (`sigcheck.md`). All 100 modules carry a PKCS#7 signature with
  the "Build time autogenerated kernel key". That certificate's DER bytes are in `vmlinux`, and the kernel logs it at
  boot (`Loaded X.509 cert '…'`). The vendor modules are unsigned, as they must be under `MODULE_SIG_PROTECT` (they may
  use only KMI-listed symbols). The `bzImage` and `system_dlkm` come from the same Kleaf action.
- **Firmware: 394 files in the `/vendor/firmware` layout, plus the 10 licence files WHENCE cites**
  (`firmware/firmware-manifest.md`). See [Firmware staging](#firmware-staging).

### Module set

The source of truth is `kernel/devices/anybook/g14/modules.tsv`: one row per module, with its stage in each variant,
the GA403WR device it drives and why. `scripts/kernel-g14-modlists.py gen` writes the list files next to it; `check`
regenerates them, fails if they are stale, and checks against a dist that each module's dependencies load before it
(`modlists.md`).

**First stage (vendor_boot), bare metal: no modules.** Everything first-stage init needs to reach `super` is built
into the GKI:

| Needed for | Provided by (all `=y` in our `.config`) |
|---|---|
| NVMe | `BLK_DEV_NVME`, `NVME_CORE` |
| USB boot | `USB_XHCI_PCI` (and EHCI), `USB_STORAGE`, `USB_UAS`, `SCSI`, `BLK_DEV_SD` |
| `super`, verity, metadata encryption | `BLK_DEV_DM` (linear), `DM_VERITY`, `DM_DEFAULT_KEY`, `DM_USER`, `EROFS_FS`, `EXT4_FS`, `F2FS_FS` |
| Keyboard for a first-stage console | `USB_HID`, `HID_GENERIC` (the N-KEY keyboard is USB), `SERIO_I8042` |
| What Googlebook's Intel first stage loads as modules (pinctrl-intel, intel-lpss, 8250_dw, intel_iommu_vendor_hooks) | the AMD counterparts are already built in: `PINCTRL_AMD`, `X86_AMD_PLATFORM_DEVICE` (I2C/UART clocks), `AMD_IOMMU` |

- **No I2C or HID module early.** The ELAN touchpad needs `i2c-designware` and `i2c-hid-acpi`, but nothing reads it
  before Android's input stack, which starts after `vendor_dlkm` has loaded. `hid-asus` only adds hotkeys and the
  keyboard backlight.
- **amdgpu loads in second stage, from `vendor_dlkm`.**
  - There is nothing to show earlier: the kernel has no VT or fbcon, and `efidrm` is blocklisted, loaded only for
    the basic display. So the firmware or bootloader splash simply stays on the GOP framebuffer until amdgpu takes
    over, and bootanimation needs SurfaceFlinger, which starts after the `vendor_dlkm` load anyway.
  - In first stage it would cost about 27 MB of module plus 14 firmware files (3.2 MB) inside `vendor_boot`, because
    `/vendor/firmware` is not mounted yet. Also, any first-stage module failure is fatal.
  - Googlebook does the same: ruby's vendor ramdisk carries `xe.ko`, but lists it only in `modules.load.recovery`,
    never in the first-stage `modules.load`.
- **Recovery is not covered.** A recovery or fastbootd UI would need amdgpu and its firmware in the vendor ramdisk
  under `modules.load.recovery`, as Googlebook does with xe.
- **`vendor_dlkm` load order:** ACPI and platform (wmi, video, battery, thermal, SMBus, SPI, amd-pmc, TPM, UCSI) →
  input → ASUS → GPU → NPU → card reader → HDA → ACP/SOF → Wi-Fi and Bluetooth.
  - Within HDA, codec drivers come before `snd-hda-intel`. Android disables `request_module`, so a codec whose driver
    isn't loaded when the controller probes falls back to the generic parser.
  - The non-G14 drivers (rtw89, MT7921, other Realtek codecs, Chromebook ASoC codecs) stay in the list: they only bind
    on a match, and the image is meant for other AMD laptops too.

| | Bare metal (`bm`) | VM (`vm`) |
|---|---|---|
| First stage | none | `virtio_pci_legacy_dev`, `virtio_pci_modern_dev`, `virtio_pci`, `virtio_blk` (GKI) and `virtio_dma_buf`, `virtio-gpu`, `virtio_input` |
| `vendor_dlkm` `modules.load` | everything except the VM drivers and the modules loaded by hardware ID | the same minus the virtio ones (first stage) and `asus-nb-wmi` |
| `modules.blocklist` | `virtio-gpu`, `virtio_dma_buf`, `virtio_input` | `asus-nb-wmi` (-ENODEV without the ASUS WMI GUID) |

Both variants also blocklist the modules that init or the lab load on purpose: nouveau and NVIDIA's
(`docs/nvidia-open.md`), and `efidrm` with `drm_sysfb_helper`, which init loads only after the GPU probe chose the
basic display.

### Loading by hardware ID

The fixed list above is the G14's. Drivers for other laptops' network cards and pointers load only where the
hardware is, by its ID, and only after the fixed list is done. Two loaders, one after the other:

| | Fixed list | By hardware ID |
|---|---|---|
| Service (`init.openbook.rc`) | `vendor.openbook.dlkm`: `modprobe -a` on `modules.load` | `vendor.openbook.hwid-cold`, then `vendor.openbook.hwid`: `/vendor/bin/openbook-hwid` |
| What it loads | every module of `modules.load`, in that order, on every PC | a module of `modules.hwid` when a device's modalias matches one of its aliases |
| Modules | 137 (state `load` in `modules.tsv`) | 37 (state `id`): 31 vendor, 6 GKI |
| When | `early-init`, blocking | cold pass: blocking, right after the fixed list's service has exited; hot pass: from then on |

- **`modules.hwid` is the loader's own alias table.** `pack_vendor_dlkm.py` writes it from depmod's aliases of the
  `id` modules only (`g14/vendor_dlkm.hwid.list`): 508 lines. `modules.alias` keeps the fixed-list modules'
  aliases and nothing of these, so nothing else that reads it (`modprobe` by alias) can reach them. The table has no
  alias of a fixed-list module, so an ID can never load or reorder one: those are loaded already when the cold pass
  starts, and appear here only as dependencies.
- **ueventd is not involved.** It loads no modules on OpenBook, as before.
- **The cold pass** reads every `modalias` file under `/sys/devices`, sorts the devices by path, and asks libmodprobe
  for each matching module by name. Dependencies, soft dependencies, options and the blocklist are the image's own
  (`modules.dep`, `modules.softdep`, `modules.options`, `modules.blocklist`). init waits for it, so the network
  drivers are in before the Wi-Fi and Bluetooth HALs start.
- **The hot pass** opens the kernel's uevent socket, makes the same pass once (a device that appeared in between is
  seen by one of the two), then loads on every `add` event that carries a `MODALIAS`: a USB Ethernet adapter, a
  dock, a device a just-loaded driver created (`mhi` channels for `qrtr-mhi`). When the socket overflows it reads
  every device again.
- **A module that fails is logged and skipped:** libmodprobe's line with the path and the kernel's error, then
  `openbook-hwid: <module> for <modalias> did not load; skipped`. The same process does not try it again. Nothing
  else stops.
- **`request_module` is off** (`CONFIG_MODPROBE_PATH=""`, Android's default), so what a driver asks the kernel to
  fetch never arrives. Each such helper has its own path:

  | Driver | Asks for | Gets it by |
  |---|---|---|
  | `iwlwifi` | its op mode, `iwlmvm` or `iwlmld` (`iwl-drv.c`) | `softdep iwlwifi post: iwlmvm iwlmld` |
  | `ath11k`, `ath12k` | `net-pf-42`: the QMI socket's family, `qrtr` (`net/socket.c`) | `softdep … pre: qrtr-mhi`, which depends on `qrtr` and `mhi` |
  | `ath11k`, `ath12k` | `crypto-michael_mic` for TKIP (`dp_rx.c`) | `softdep … pre: michael_mic` |
  | `r8169` | the PHY's driver, by phylib; without it the probe fails | its own `MODULE_SOFTDEP("pre: realtek")`, which depmod writes to `modules.softdep` |

  The soft dependencies are `g14/modules.softdep`, appended to depmod's own. `modlists check` fails when one names a
  module the image does not carry.
- **SELinux:** the loader runs as `openbook_hwid` (`sepolicy/vendor/openbook_hwid.te`): load modules from
  `/vendor/lib/modules` and `/system/lib/modules`, read sysfs, hold the uevent socket, write the kernel log.
- **Capabilities: `SYS_MODULE`, and `NET_ADMIN` for one module.** A module's init runs as the process that loads
  it. `qrtr`'s binds the QRTR control port, which the kernel gives only to `CAP_NET_ADMIN`; without it `qrtr.ko`
  fails with `EACCES` and ath11k and ath12k never reach their firmware. The VM's `load` check found this. The
  loader itself opens no network socket.
- **Where the lines are.** Everything is in the kernel log, tag `openbook-hwid`:
  `<modalias> (<sysfs path>) asks for <module>`, libmodprobe's `Loaded kernel module <path>`, and one summary per
  pass: `cold pass: N modaliases read, A modules asked for, L loaded, F failed, T ms`.
- **Try an ID by hand:** `openbook-hwid match <modalias>…` prints the modules the table gives and loads nothing;
  `--dry-run cold` says what a pass would load; `openbook-hwid load <modalias>…` (root) loads what the ID asks for
  as if the device were there, which checks the modules and their dependencies without the hardware.
- **The VM check** is `scripts/g14-qemu.sh <img> <run> scripts/installer/expect-g14-hwid.json`: the state after
  boot, QEMU's PS/2 mouse, a USB network adapter plugged in through QEMU's monitor, a replayed `add` event after
  `rmmod psmouse`, and `load` with one ID per card in the loader's own SELinux domain. `scripts/installer/hwid-order.py`
  reads a boot's kernel log: the fixed list's lines in order, the loader's first line after that service's exit, and,
  with `--before`, the same list as an image without the loader.
  - Run on 2026-12-12 on two images of the same tree: the fixed list's 140 `Loaded kernel module` lines are the
    same, in the same order, with and without the loader, and the only module more after boot is `psmouse`. The cold
    pass took 15 ms for 73 modaliases, and the service 27 ms as init counts it. No SELinux denial names the loader.

**What is loaded by ID.**

| Hardware | Modules | Notes |
|---|---|---|
| Intel Wi-Fi 6/6E/7: AX200, AX201, AX210, AX211, BE200 | `iwlwifi`, then `iwlmvm` and `iwlmld` | `iwlmld` is the op mode for BE200 and newer; `iwldvm` (pre-2013 cards) is not built. `IWLWIFI_LEDS` selects `MAC80211_LEDS`, so `mac80211.ko` gains its LED triggers on every PC |
| Qualcomm Wi-Fi 5: QCA6174, QCA9377 | `ath10k_pci` (`ath10k_core`, `ath`) | |
| Qualcomm Wi-Fi 6/6E: QCA6390, WCN6855 | `ath11k_pci` (`ath11k`, `mhi`, `qmi_helpers`, `qrtr`, `qrtr-mhi`, `michael_mic`) | |
| Qualcomm Wi-Fi 7: WCN7850 | `ath12k` (the same helpers) | |
| Realtek Wi-Fi 5: RTL8822BE, RTL8822CE, RTL8821CE, RTL8723DE | `rtw88_<chip>e` (`rtw88_<chip>`, `rtw88_pci`, `rtw88_core`) | |
| Realtek Ethernet: RTL8111/8168, RTL8125, RTL8126 | `r8169`, `realtek` | |
| USB Ethernet adapters and docks | `r8152`, `ax88179_178a`, `asix`, `cdc_ether`, `cdc_ncm`, `aqc111` | GKI modules, in `system_dlkm`; nothing loaded them before |
| PS/2 touchpads and TrackPoints | `psmouse` | Synaptics, ALPS, Elantech, TrackPoint and the rest of its protocols |
| Synaptics RMI4 over SMBus | `rmi_smbus`, `rmi_core` | **Cannot bind on an AMD laptop yet:** psmouse creates the SMBus device only on an adapter with host notify, and `i2c-piix4` has none (`i2c-i801` is Intel's). Such touchpads stay in PS/2 mode. The same holds for Elantech's SMBus mode |
| CPUs that amd-pstate does not drive | `acpi-cpufreq` | Asked for on every PC, by the `acpi-cpufreq` platform device. Where amd-pstate is the cpufreq driver it refuses with `-ENODEV` and nothing stays loaded: one logged failure per pass, cold and hot. Expected on the G14 |

- **Not taken: serial Qualcomm Bluetooth (`hci_uart`).** The UART of an AMD laptop (AMDI0020) needs
  `SERIAL_8250_DW`, which this kernel does not build, so it would need more than a load by ID. USB Bluetooth of the
  same cards goes through `btusb`, which is in the fixed list.
- **Not run on hardware.** None of these cards is in the G14 or the build host, so each is "driver and firmware
  present" ([`HARDWARE.md`](HARDWARE.md), "Other AMD laptops"). Checked in a VM: the two loaders' order, `psmouse`
  for QEMU's PS/2 mouse in the cold pass, `cdc_ether` for a hot-added USB network adapter, and `iwlwifi` bringing
  `iwlmvm` and `iwlmld` with it.
- **Host test:** `tests/hwid/alias-table-test.sh` runs the loader's matcher on `g14/modules.hwid`, the committed
  copy of the table, with real modaliases (`tests/hwid/modaliases.tsv`): each card gives exactly its module, and
  the G14's own IDs give nothing but `acpi-cpufreq`. `modlists check` fails when the copy is not the table the dist
  built.

### How the images are built

`kernel/devices/anybook/BUILD.bazel` adds, per variant: `initramfs` (`trim_unused_modules`), `vendor_boot_image`
(header v4, DLKM fragment `dlkm`) and `vendor_dlkm_image` (`dedup_dlkm_modules` against
`//common:kernel_x86_64_system_dlkm_image`, staging archive only). Then a `hermetic_genrule` runs
`g14/pack_vendor_dlkm.py` on that staging. `system_dlkm` is the GKI's own image target. Three Kleaf gotchas:

1. **Kleaf's flattened `vendor_dlkm` is not what Android mounts.** It copies all modules of the mixed build, the 100
   GKI ones included, and drops `modules.blocklist`. The genrule writes what Googlebook's `vendor_dlkm` holds instead:
   - only the vendor `.ko` files, flat in `lib/modules/`;
   - a `modules.dep` with absolute paths, `/vendor/lib/modules/x.ko` for vendor modules and `/system/lib/modules/x.ko`
     for the GKI modules they need;
   - `modules.load`, `modules.blocklist` and `modules.alias`;
   - `modules.softdep`, depmod's with `g14/modules.softdep` appended, and `modules.hwid`, the aliases of the modules
     loaded by hardware ID, which `modules.alias` leaves out ([Loading by hardware ID](#loading-by-hardware-id)).

   The image shrank from 68.2 to 50.9 MiB.
2. **Kleaf's default labels make every vendor module fail under enforcing SELinux.** Kleaf labels `.ko` files
   `vendor_kernel_modules`. AOSP's policy grants `module_load` on `vendor_file` (to `vendor_modprobe` and `ueventd`)
   and on `vendor_kernel_modules` to nobody, so every vendor module gets "Permission denied".
   `g14/vendor_dlkm.file_contexts` uses the platform's own labels (`system/sepolicy/private/file_contexts`:
   `vendor_file`, and `vendor_configs_file` for `etc/`).
3. **`kernel_vendor_cmdline` loses everything after its first space.** `boot_images.bzl` writes
   `KERNEL_VENDOR_CMDLINE={value}` unquoted into a shell script. The value in `BUILD.bazel` therefore carries its own
   single quotes.

`vendor_boot` carries no bootconfig. The product build adds its static `androidboot.*` values, and the loader adds the
per-boot ones (slot, AVB state, `boot_part_uuid`), as in `docs/installer.md` §2.

### Firmware staging

`scripts/kernel-g14-firmware.py` copies the subset into `vendor/firmware/<linux-firmware path>`. WHENCE links become
regular files, because `PRODUCT_COPY_FILES` copies files. It checks every file's sha256 against the subset list and its
git blob against linux-firmware `38c1a709`, copies the 10 licence files the WHENCE entries cite to
`vendor/firmware/LICENSES/`, and writes `firmware.mk` and the manifest (`firmware-manifest.{md,tsv,json}`: path,
size, sha256, source path and URL, WHENCE driver, licence, requesting module, used by the GA403WR or not).

- **394 files, 138.1 MB.** The GA403WR uses 24 of them (6.9 MB): GC 11.5.0, PSP 14.0.0, DCN 3.5, SDMA 6.1.0, VCN 4.0.5,
  VPE 6.1.0, UMSCH 4.0.0, NPU `17f0_10`, MT7925 Wi-Fi and Bluetooth, and the CS35L56 `10431024-spkid1` set. The 93
  files ANAL-564 added are 14.3 MB on disk and made `vendor.img` 6.6 MB larger (erofs compresses them).
- **What ANAL-557 added to the image,** measured on two builds of the same tree, with and without it:
  `/vendor/firmware` 66.6 → 137.8 MB on disk; `vendor.img` 165.4 → 203.1 MB (+37.7 MB); `vendor_dlkm.img` 94.8 →
  108.2 MB (+13.4 MB, the 31 modules); `system_dlkm.img` the same size; the sparse `super.img` 1489.6 → 1540.3 MB
  (+50.6 MB).
- **47 of the paths are AOSP's in the image.** AOSP 17 imports some linux-firmware files itself
  (`external/linux-firmware`, linux-firmware `0d347a3f`, 2026-04-23), and Soong owns their `/vendor/firmware`
  paths whether or not a product installs them: a `PRODUCT_COPY_FILES` entry for the same path stops the build.
  The product (`device/anybook/g14/anybook_g14_x86_64.mk`) drops the staged copy of those paths and takes AOSP's
  modules:
  - 9 MediaTek files (ANAL-179), all different from the list's;
  - 38 of ANAL-557's: Intel Bluetooth (22), iwlwifi for the AX201 on QuZ, the AX211 and the BE200 with their
    `.pnvm` (5), RTL8822CU Bluetooth (2), r8152 (7) and rtw88's 8822C (2). 22 are the same bytes as the list's; 16
    are older builds under the same names, so the same firmware API: the 11 Intel Bluetooth `.sfi`, 3 iwlwifi
    files, `rtl_bt/rtl8822cu_fw.bin` and `rtl_nic/rtl8153a-4.fw`.

  So the image has 369 files with the list's sha256 and 25 with AOSP's, plus what AOSP's layout adds: the five
  iwlwifi files under `intel/iwlwifi/` with a link at the name the driver asks for, and `rtl_bt/rtl8761bu_config.bin`,
  which `rtl8822cu_config.bin` links to. With the regulatory database that is 402 files in `/vendor/firmware`. The
  live image's licence check (`scripts/installer/mklive.py`) knows these paths and found no file without a licence.
- **The CS35L56 `10431024` tuning is not missing.** linux-firmware's git tree has no files by that name, but WHENCE
  (lines 9731–9736) creates them as links to the `10431044` tuning and `CS35L56_Rev3.11.16.wmfw`. They are staged. A
  fresh fetch of linux-firmware on 2026-10-16 still ended at `38c1a709`.
- **Still absent:** `amdnpu/17f0_20/npu.sbin`, which amdxdna declares. The GA403WR's NPU is rev 10, so it is not
  needed.
- **First stage needs no firmware,** because it loads no modules.

### The QEMU check

`scripts/kernel-g14-qemu.sh` runs `scripts/kernel-g14-qemu.py` in the `anybook-qemu` image. It reads the dist and an
existing Cuttlefish product (by default the snapshot `kernel-cf-boot.sh` takes); nothing in the AOSP tree is built or
written.

- **The loader is emulated the way a boot image v4 loader works.**
  - QEMU starts our `bzImage` directly. The initrd is assembled from our `vendor_boot.img` fragments, then a test
    fragment with the fstab, then the generic ramdisk from `init_boot.img`, then a bootconfig trailer.
  - The trailer carries the per-boot values a loader adds: slot `_a`, `orange`/`unlocked`, the vbmeta digest and size,
    and `boot_devices` or `boot_part_uuid`.
  - The command line is the GKI's built-in one, plus `vendor_boot`'s, plus a serial console.
- **The disk is GPT, laid out like Googlebook's:** `misc`, `boot_a` (our `boot.img`), `init_boot_a`, `vendor_boot_a`
  (ours), `vbmeta_a`, `metadata` (ext4), `super` and `userdata`.
  - `super` holds the product's partitions plus our `vendor_dlkm` and `system_dlkm`.
  - One vbmeta, signed with AOSP's AVB test key, carries all 8 hashtree descriptors.
  - A second copy of the disk gets new GUIDs. Every run boots from a throwaway overlay.
- **Test glue, not product:** `kernel/devices/anybook/g14/test/fstab.qemu`, modeled on Googlebook's
  `fstab.android-desktop`. It is installed under Cuttlefish's fstab suffix, so the reused Cuttlefish userspace finds
  its own second-stage fstab.
- **What it records:** the kernel log from the serial console. Then a root shell (the userdebug console service, then
  `su`) lists `/dev/block/by-name`, `/sys/class/block`, mounts, dm devices, props and `/proc/modules`. Each run's
  verdict is in `qemu/<run>.json`.
- **Gotchas:**
  - QEMU's `amd-iommu` stops xHCI and NVMe controllers behind a PCIe root port from completing any command, so the
    check runs without it (`--iommu` turns it back on).
  - The GKI's 8250 driver has no runtime UARTs, so a serial console needs `8250.nr_uarts=1`, as Cuttlefish passes.

**On the laptop, use `androidboot.boot_part_uuid`.** With `boot_devices`, init matches only the first PCI level of a
block device's path: the root port. On the GA403WR the NVMe (bus `61`) sits behind a `00:02.x` GPP bridge, and the
xHCI controllers (`65:00.4`, `67:00.0/.3/.4`) behind `00:08.1` and `00:08.3`. The exact bridges are a **HYPOTHESIS**
from the bus numbers in the inventory's `lspci -nnk`. A USB stick and the internal disk would then match different
strings, but two Android disks on the same controller cannot be told apart. `boot_part_uuid` uses the full NVMe or
SCSI path and strict mode, and the `both-uuid` run shows it picks the right disk. `docs/installer.md` makes it the
loader's job.

### Hand-off to ANAL-199 (G14 product)

```make
# Paths are to the packaging output (~/anybook/kernel/g14/<label>/images), which is never committed.
BOARD_PREBUILT_VENDOR_DLKMIMAGE := $(G14_KERNEL_IMAGES)/vendor_dlkm.img
BOARD_PREBUILT_SYSTEM_DLKMIMAGE := $(G14_KERNEL_IMAGES)/system_dlkm.img
BOARD_VENDOR_RAMDISK_FRAGMENTS += dlkm
BOARD_VENDOR_RAMDISK_FRAGMENT.dlkm.PREBUILT := $(G14_KERNEL_IMAGES)/vendor_boot-ramdisk.lz4
BOARD_VENDOR_RAMDISK_FRAGMENT.dlkm.MKBOOTIMG_ARGS := --ramdisk_type DLKM
BOARD_KERNEL_CMDLINE += firmware_class.path=/vendor/firmware log_buf_len=1M
# kernel: $(G14_KERNEL_IMAGES)/bzImage (or boot.img); firmware: firmware/firmware.mk with ANYBOOK_G14_FIRMWARE_DIR
```

`scripts/g14-stage-kernel.sh` copies these into the AOSP tree (`vendor/anybook/g14-kernel/`) and checks them against
the dist's `images.json`.

- **Use one dist for everything.** The `bzImage` and `system_dlkm` must come from the same packaging run
  (`MODULE_SIG_PROTECT`).
- **No other vendor ramdisk fragment may carry a flat `/lib/modules/modules.load`.** When the release directory loads
  zero modules, first-stage init falls back to that flat list, and a vermagic error there is fatal
  (`first_stage_init.cpp`; ANAL-189 hit this).
- **Something must load the modules.** The product's init has to load `/vendor/lib/modules/modules.load` early, as
  Googlebook's `init.insmod.sh` and Cuttlefish's `dlkm_loader` do. That loader's domain needs `module_load` on
  `vendor_file` and `system_dlkm_file`. GKI dependencies are resolved through `modules.dep`.
- **The fstab and the static bootconfig are the product's.** `test/fstab.qemu` shows a working Googlebook-style
  layout.

### Commands

```bash
scripts/kernel-g14-package.sh                       # all steps; about 3 min with a warm Bazel cache
scripts/kernel-g14-package.sh --evidence DIR        # also copy the reports (no images, no blobs) to DIR, outside the checkout
scripts/kernel-g14-package.sh --from qemu           # rerun the boot check and what follows
scripts/kernel-g14-qemu.sh "" --runs usb,nvme --force   # single runs; logs in ~/anybook/kernel/g14/qemu/<dist>
python3 scripts/kernel-g14-modlists.py gen          # after editing g14/modules.tsv
```

- **Outputs:** `~/anybook/kernel/dist/<label>/` (the Kleaf dist) and `~/anybook/kernel/g14/<label>/` (`images/`,
  `lists/`, `firmware/`, `qemu/`, `results.json`). The label defaults to `anybook-g14-<synced target>`; set
  `G14_LABEL` for another.
- **Build cost.** A warm build takes about 10 s; a cold one 6–16 min. While an `anybook-aosp-build` container runs,
  the script caps Bazel at 16 jobs and 16 GiB and records the setting in `build-settings.txt`.
- **QEMU cost.** The 5 runs take about 2.5 min, with 6 GiB of RAM each, one at a time. The first one per variant
  spends about 30 s writing 3.8 GiB sparse disk images to `~/anybook/kernel/g14/qemu-work` (about 9 GB in all).

### Open items

- **Debugging the laptop without a serial port.** **HYPOTHESIS:** `earlycon=efifb keep_bootcon` would show the kernel
  log on the GOP framebuffer until amdgpu takes over (`EFI_EARLYCON=y`), and efi-pstore (`EFI_VARS_PSTORE=y`) would
  keep a panic log across a reboot. Neither has been tried.
- **A recovery module list** (amdgpu and input), if the product ships a recovery or fastbootd UI.
- **A fixed module-signing key.** Each GKI rebuild generates a new key, so a dist's `bzImage` and `system_dlkm` cannot
  be mixed with another build's. `kernel_build` has `module_signing_key`, but `common_kernel()` in
  `build/kernel/kleaf/common_kernels.bzl` does not pass it through. It needs a small `build/kernel` patch plus a key
  kept outside the repo. Until then, every cold GKI rebuild gets a new key, and the whole dist has to ship together.
- **The QEMU check reuses the Cuttlefish userspace.** It can run against the G14 product by pointing `G14_PRODUCT` at
  its `PRODUCT_OUT`, with the product's fstab in place of `test/fstab.qemu`. The product's own QEMU checks are
  `scripts/g14-qemu.sh` (`BUILD.md`).

### Follow-up (2026-10-17): system DMA-BUF heap, efivarfs, GPU reset

The product checks ran in QEMU/OVMF on the G14 product (`anybook_g14_x86_64`); the G14 results are from the laptop
(2026-10-18). Regression check for items 1 and 2: `scripts/g14-qemu.sh <img> <run> $PWD/scripts/installer/expect-g14-media.json`
(heap, Codec2 decode, efivarfs; about 75 s).

**1. The system DMA-BUF heap ships, and a Vorbis ringtone decodes.**
- **How Googlebook does it:** ruby's `vendor_dlkm` carries `system_heap.ko` (line 451 of its `modules.load`). The GKI
  has `DMABUF_HEAPS=y` but not the heap, in Google's 16302624 and in the `android17-6.18` tip alike.
- **What OpenBook does:** `CONFIG_DMABUF_HEAPS_SYSTEM=m` in `anybook_amd.fragment`, and `system_heap.ko` in the module
  set and in both `modules.load` lists. All 46 symbols it imports were already on the KMI, so this alone needs no GKI
  change.
- **Effect** (same product, only the kernel differs):

  | | Without the heap | With it |
  |---|---|---|
  | `/dev/dma_heap/` | missing | `system`, `system-uncached` |
  | `Could not open DMA-BUF heap named: system` | 64 times | 0 |
  | `stagefright -a -D out.pcm Atria.ogg` (Codec2 `c2.android.vorbis.decoder`) | aborts: `source->start()` = -12 (ENOMEM) | exit 0, the whole 13.5 s ringtone decoded |

- **Two userspace bugs hid behind the heap.** Both sit in `device/anybook/common/pc`:
  - **Codec2 HAL selection.** Clients default to HIDL (`media.c2.hal.selection`), and the product runs no
    `hwservicemanager`. So `MediaCodecList` saw only the in-process `__ApexCodecs__` store, which has AAC and no
    Vorbis: "No matching decoder". `pc.mk` sets `media.c2.hal.selection=aidl`, as Cuttlefish, the emulator and
    dragonboard do.
  - **Codec2's FMQ memfds under SELinux.** AOSP grants them as `memfd_file` objects, which needs the `memfd_class`
    policy capability that AOSP 17 leaves off. On this kernel each memfd is a tmpfs file with its creator's type.
    `mediaswcodec` had no tmpfs type and could not write its own queues, nor map those of `mediaserver`,
    `system_server` or the shell: "Codec2Client: queue -- bad input". `sepolicy/system_ext/mediaswcodec.te` gives it
    `mediaswcodec_tmpfs` (an `mlstrustedobject`, for apps) and access to its clients' queues. This is the same
    pattern as the audio HAL rule (`g14-audio-net.md` §5).
- **`stagefright` is in the userdebug image** (`PRODUCT_PACKAGES_DEBUG`), so the laptop can run the same check. It
  exercises the Codec2 component but not playback: it decodes to a file and opens no AudioTrack.
- **The same `memfd_class` gap, for audio.**
  - **SoundPool (SystemUI's UI sounds):** `audioserver` could not map SystemUI's SoundPool shared memory
    (`appdomain_tmpfs`). Fixed with one TE rule in the audio lane (ANAL-179); AOSP's `private/mls` exempts
    `appdomain_tmpfs` from its read and write constraints, so MLS is not in the way (`g14-audio-net.md` §5).
  - **MediaPlayer (ringtones, notification and low-battery sounds, Settings' ringtone previews, any app that plays
    through MediaPlayer):** `mediaserver`'s AudioTrack could not map the control block AudioFlinger gave it, a memfd
    labelled `audioserver_tmpfs`: "Could not get control block", MediaPlayer error (1, -19), no sound. Apps with their
    own AudioTrack (Chrome, ExoPlayer) are not affected. The fix is `sepolicy/system_ext/mediaserver.te`:
    `allow mediaserver audioserver_tmpfs:file { getattr map read write };`. With it, the low-battery and notification
    sounds play to the end with 0 denials (QEMU, enforcing), and AOSP's `secilc` compiles the product's policy with all
    neverallows. Regression check: `QEMU_AUDIO=1 scripts/g14-qemu.sh <image> <run>
    scripts/installer/expect-g14-mediaplayer.json`. It plays both sounds about 165 s after boot, because Android's
    120 s "avalanche" mute after `BOOT_COMPLETED` silences notification sounds before that. It reports `plays`,
    `control_block_failures`, `player_errors` and `mediaserver_denials`.
  - **`system_server` has the same gap.** AOSP also grants `system_server audioserver:memfd_file`, with no tmpfs form.
    It matters only for audio `system_server` plays itself, such as touch sounds, which are off by default. Not
    observed; left to the audio lane. Turning on `memfd_class` would be the general fix.
- **On the G14 (2026-10-18):** `system_heap.ko` is loaded and in use on every boot, `Could not open DMA-BUF heap`
  occurs 0 times, and the Vorbis decoder is created normally under enforcing. The MediaPlayer failure above was found
  there.

**2. efivarfs: a vendor module plus 26 KMI symbols. This keeps Google's GKI configuration.**
- **What it needs.** A trial build failed at modpost on 10 symbols the trimmed GKI does not export. Kleaf's
  symbol-list update then listed 26 imports that are not on the KMI:
  - `efivar_*` (lock, get, set, query, …), `efivar_ops_nh` and `efi_status_to_err`;
  - the `ucs2_*` helpers;
  - VFS helpers: `d_alloc`, `get_tree_single`, `simple_recursive_removal`, `find_next_child`, `get_next_ino`,
    `try_lookup_noperm`, `inode_just_drop`, …

  21 of the 26 are not exported by today's GKI at all; 5 are exported but protected from unsigned modules. None is on
  `build/kernel/abi/symbols.deny`.
- **Decision: a module.** `CONFIG_EFIVAR_FS=m` in the vendor fragment, `efivarfs.ko` in `vendor_dlkm`, and the 26
  symbols added to `anybook_amd` (patch 0003; 1,887 → 1,949 entries), the same partner-symbol-list mechanism as the
  AMD modules. Reason: it needs neither of the alternatives below.
  - The GKI `.config` is unchanged.
  - The rebuilt GKI exports 21 more symbols. 0 CRCs changed and 0 removed, and all 4,038 stock KMI symbols are intact.
    Release `6.18.21-android17-5-gfbfdd65b0fd1`.
  - Because the GKI was rebuilt, the module-signing key changed. The whole dist is new and must ship together, as
    always.
- **Alternatives, both owner decisions:**
  - `CONFIG_EFIVAR_FS=y` in `gki_defconfig`, as the `android17-6.18` tip has it. That would be another built-in
    deviation from Google's 16302624 configuration.
  - Moving the base to the tip (6.18.32). That switches bases.
- **What works (QEMU/OVMF):**
  - The module loads on every boot; init only registers the filesystem, nothing mounts it.
  - `mount -t efivarfs` works, the firmware's variables are listed, and `BootOrder` reads correctly.
  - With SELinux permissive, a variable is created, read back and deleted.
- **On the G14 (2026-10-18):** the module loads on every boot, and `openbook-installd.rc` mounts efivarfs read-write,
  with no efivarfs denial.
- **What the installer needs on top (ANAL-191):**
  - **SELinux policy.** Under enforcing, creating a variable fails: efivarfs is `unlabeled` and `associate` is
    denied, because AOSP 17's policy has no `genfscon` for it. **Done** (`openbook_efivarfs`, `docs/installer.md`
    §12.11).
  - **`chattr -i` for test variables.** efivarfs makes variables under unknown GUIDs immutable. The `Boot####` entries
    under the EFI global GUID stay removable.

**3. GPU hang recovery on gfx1150 (investigation; HYPOTHESIS where marked).**
- **What the G14 showed** (2026-10-17, `docs/graphics-amd.md`):
  1. amdgpu tried a per-queue reset: "Starting gfx_0.0.0 ring reset" through MES.
  2. MES did not answer within 2 s: `MES failed to respond to msg=RESET`, -110, then the same for `REMOVE_QUEUE`.
  3. The pipe-reset fallback was refused: "The CPFW hasn't support pipe reset yet".
  4. MODE2 full reset, and VRAM was lost.
- **What our kernel supports:**
  - In 6.18, `gfx_v11_0.c` turns on `AMDGPU_RESET_TYPE_PER_QUEUE` for every GC 11 part except 11.0.0/2/3, which need
    ME ≥ 2280 and MEC ≥ 2410. So GC 11.5 does get the MES queue reset.
  - `gfx_v11_pipe_reset_support()` returns false unconditionally, for every firmware version.
  - The `android17-6.18` tip (6.18.32) has the same code (as of 2026-10-17).
- **What our firmware is:** linux-firmware `38c1a709`, and the GC 11.5.0 CP/MES files were last updated in that very
  merge. There was nothing newer upstream to try (2026-10-17).
- **HYPOTHESIS:** the hung GFX pipe also stalled MES, so a MES-driven queue reset cannot succeed. Only a CP/MMIO pipe
  reset, which is disabled, or a full reset can recover.
- **What would improve it:**
  1. Upstream amdgpu work. Our 6.18 already has an MMIO queue-reset path in `gfx_v11_0_reset_kgq()`, but hard-wires
     `use_mmio = false`. Upstream is adding a pipe-reset fallback. Track both in `android-mainline`, and enable pipe
     reset once AMD's CP firmware supports it on GC 11.5.
  2. Newer MES/CP firmware from AMD.
  3. Userspace: SurfaceFlinger and SystemUI survive context loss instead of aborting on `EGL_CONTEXT_LOST`. That is
     the only lever that limits a full reset to the guilty app.
  4. Read `/sys/kernel/debug/dri/0/amdgpu_firmware_info` for the MES version. Android does not mount debugfs; the
     live stick's "save logs" boot (`scripts/installer/live-init.c`) mounts it and reads the file into its `GPUFW`
     section, and lists `/dev/dma_heap` in `DMAHEAP`. Already in dmesg: DMUB `0x09005700`, and VCN ENC 1.24 / DEC 9
     rev 34.
- **Exposure:** the hang came under Vulkan 1.1 with 12 concurrent dEQP clients. Vulkan 1.4, which ships now, ran the
  same cases clean.

**Commands**

```bash
scripts/kernel-g14-package.sh                       # kernel images, checks, firmware, kernel QEMU (5/5)
scripts/g14-stage-kernel.sh && touch <AOSP>/vendor/anybook/g14-kernel/*  # older images keep older mtimes: touch, or the incremental build keeps the old copies
scripts/aosp-docker.sh -d anybook-aosp-build /repo/scripts/aosp-build.sh anybook_g14_x86_64-cp2a-userdebug droid && docker wait anybook-aosp-build
scripts/g14-image.sh --label <name>
scripts/g14-qemu.sh <img> <run> $PWD/scripts/installer/expect-g14-media.json   # heap, Codec2 decode, efivarfs; ~75 s
```
