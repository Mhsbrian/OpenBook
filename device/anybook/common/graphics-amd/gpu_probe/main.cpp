// Copyright (C) 2026 The AnyBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// anybook_gpu_probe: run by init (init.anybook.graphics-amd.rc) at early-init. Publishes
//   vendor.anybook.gpu.hal          amdgpu | virtio | nouveau | efifb | none
//   vendor.anybook.gpu.pci_id       vendor:device of the chosen GPU, e.g. 1002:150e
//   vendor.anybook.gpu.driver       its bound driver, or "unbound"
//   vendor.anybook.gpu.source       drm (bound DRM card) | pci (display controller, driver not bound yet) |
//                                   firmware (the firmware's framebuffer)
//   vendor.anybook.gpu.others       other display controllers, e.g. "nvidia"
//   vendor.anybook.gpu.pci_slot     the chosen GPU's PCI function (ANAL-246)
//   vendor.anybook.gpu.mode         the MUX state it followed: eco | hybrid | ultimate | invalid | unknown
//   vendor.anybook.gpu.dgpu         absent | present | display
//   vendor.anybook.gpu.note         a fallback it took, or "none"
//   vendor.anybook.gpu.nvidia       NVIDIA's driver as the display card (ANAL-547): chosen, or why not
// and init maps vendor.anybook.gpu.hal to the HAL properties.
//
// --pin, after the HAL event (the GPU's driver has bound by then): pins the composer and gralloc to the chosen
// GPU, so neither can move to another one, such as the dGPU in Hybrid (docs/nvidia-graphics-modes.md §3):
//   vendor.hwc.drm.device           /dev/dri/cardN, the chosen GPU's KMS card (drm_hwcomposer opens only it)
//   vendor.minigbm.render_node      renderDN, its render node (minigbm tries it first)
//   vendor.anybook.gpu.display_card, vendor.anybook.gpu.render_node   the same names, or "none"
// It waits up to --wait-ms for them to appear, and pins nothing it cannot find.
//
// Before it pins, --pin follows the screen (ANAL-551). Early init cannot: sysfs does not say what is connected
// until someone asks the hardware. Where the answer can change the choice (gpu_probe.h's NeedsCheck: another card
// OpenBook drives, a firmware framebuffer that outlived the driver, a GPU its driver did not take), it asks each of
// those cards for its outputs and decides again (gfx_select.h's checked stage), publishes that decision over the
// early one, and pins what it chose. A decision for the firmware's framebuffer is only a candidate: init loads its
// driver next and runs --pin again.
//
// --pin with hal=efifb (ANAL-546), after init loaded the firmware framebuffer's driver: the decision only saw the
// firmware's device. The display is used only if that driver bound it and made a card with one connected output,
// a mode, and Android's pixel format on its plane. Then:
//   vendor.hwc.drm.device           /dev/dri/cardN, that card
//   vendor.minigbm.dma_heap         system: gralloc allocates from the system dma-buf heap and opens no DRM node
//   vendor.anybook.gpu.density      the display density: androidboot.lcd_density, or by rule from the mode
// Otherwise it decides once more without the firmware's framebuffer and puts the reason in vendor.anybook.gpu.note:
// back to the supported GPU with its pins, if there is one, and to hal=none if not, where init sets up no HAL, as
// for any other PC it cannot draw on.
//
// --pin with hal=nvidia (ANAL-547), after init put the attempt on record and loaded NVIDIA's driver. The card that
// driver made for the chosen controller is used only if it is NVIDIA's DRM card with a connected output, a mode
// and a 32-bit RGB format on a primary plane. Then it is pinned as the firmware's framebuffer is, and
//   vendor.hwc.drm.copy_to_dumb_buffers   1: the composer shows the card's own buffers and copies each frame
//   vendor.anybook.gpu.nvidia_attempt     ok
// Otherwise the attempt is over, and vendor.anybook.gpu.nvidia_attempt tells init how:
//   failed    no driver holds the controller and the firmware's picture is still on it. The probe decided again
//             without NVIDIA's driver (the reason is in vendor.anybook.gpu.nvidia), and init goes on from there
//   restart   anything else: the picture is gone. init records the failure and restarts to the basic display
//
// --none, at early-fs when the decision is hal=none (or right after an early probe that decided nothing) and again
// after each failed start of the allocator: one plain line in the kernel log and in logcat that says nothing will be
// drawn and what was found (gpu_probe.h's NoDisplayLine). No HAL is chosen in that state, so nothing else would say
// why the screen stays as the firmware left it. init runs it as root, the only user that may write the kernel log,
// and with no capabilities.
//
// usage: anybook_gpu_probe [--sysfs DIR] [--fw DIR] [--dev DIR] [--cmdline FILE]
//                          [--firmware DIR] [--list | --dry-run | --from FILE [--checked] | --pin [--wait-ms N] |
//                           --none]
//   --firmware  where NVIDIA's GSP firmware is looked for (/vendor/firmware/nvidia)
//   --list      print the GPUs found, one per line (the format of gpu_probe/testdata)
//   --dry-run   print the decision instead of setting properties
//   --from FILE decide from a --list capture instead of sysfs (implies --dry-run)
//   --checked   with --from: the decision --pin makes from that capture, whose cards carry kms=

#include <sys/stat.h>

#include <cstdio>
#include <cstring>
#include <string>

#include <android-base/file.h>
#include <android-base/parseint.h>
#include <android-base/strings.h>
#ifdef __ANDROID__
#include <android-base/properties.h>
#include <android/log.h>
#endif

#include "gfx_util.h"
#include "gpu_probe.h"

using namespace anybook::gpu_probe;
namespace gfx = openbook::gfx;

namespace {

// A line for the record: the kernel log and logcat on Android (gfx_util.h's KernelLog), stdout elsewhere. As user
// system the probe may not open /dev/kmsg itself, and at early init logd is not up yet, so --pin, which runs once it
// is, repeats the early decision, and --none, which runs as root, says what hal=none means.
void Note(const std::string& line, bool error = false) {
#ifdef __ANDROID__
    openbook::gfx::util::KernelLog("anybook_gpu_probe", line, error ? 3 : 6);
    __android_log_write(error ? ANDROID_LOG_ERROR : ANDROID_LOG_INFO, "anybook_gpu_probe", line.c_str());
#else
    (void)error;
    printf("anybook_gpu_probe: %s\n", line.c_str());
#endif
}

// An empty VALUE leaves the property as it is, unless CLEAR: a decision that replaces an earlier one has to.
bool Set(bool dry_run, const char* name, const std::string& value, bool clear = false) {
    if (dry_run) {
        printf("%s=%s\n", name, value.c_str());
        return true;
    }
#ifdef __ANDROID__
    if ((clear || !value.empty()) && !android::base::SetProperty(name, value)) {
        fprintf(stderr, "anybook_gpu_probe: cannot set %s\n", name);
        return false;
    }
#else
    (void)clear;
#endif
    return true;
}

// The decision's properties. hal goes last: init acts on it, and its actions may read the others. AGAIN: this
// decision replaces an earlier one, so what it leaves empty is cleared.
bool Publish(bool dry_run, const Result& r, bool again) {
    const std::pair<const char*, const std::string*> props[] = {
            {"vendor.anybook.gpu.pci_id", &r.pci_id},     {"vendor.anybook.gpu.driver", &r.driver},
            {"vendor.anybook.gpu.source", &r.source},     {"vendor.anybook.gpu.others", &r.others},
            {"vendor.anybook.gpu.pci_slot", &r.pci_slot}, {"vendor.anybook.gpu.mode", &r.mode},
            {"vendor.anybook.gpu.dgpu", &r.dgpu},         {"vendor.anybook.gpu.nvidia", &r.nvidia},
            {"vendor.anybook.gpu.hal", &r.hal},
    };
    if (!Set(dry_run, "vendor.anybook.gpu.note", r.note.empty() ? "none" : r.note)) return false;
    for (const auto& [name, value] : props) {
        if (!Set(dry_run, name, *value, again)) return false;
    }
    return true;
}

std::string DecisionLine(const Result& r) {
    return "hal=" + r.hal + " pci_id=" + r.pci_id + " driver=" + r.driver + " source=" + r.source + " others=" +
           r.others + " mode=" + r.mode + " card=" + (r.display_card.empty() ? "-" : r.display_card) + " render=" +
           (r.render_node.empty() ? "-" : r.render_node) + " dgpu=" + r.dgpu + (r.note.empty() ? "" : " note=" + r.note) +
           (r.nvidia.empty() ? "" : " nvidia=" + r.nvidia);
}

// What the decision is made from.
struct Inputs {
    std::vector<Device> devices;
    gfx::Firmware fw;
    gfx::FirmwareFb fb;
    gfx::NvidiaDisplay nv;
};

// What this image and this boot say about NVIDIA's driver as the display card. Off Android nothing does: a
// capture's own "nv" line is the only way to it there.
gfx::NvidiaDisplay ReadNvidia(const std::string& firmware) {
    NvidiaFacts f;
    f.firmware = firmware;
#ifdef __ANDROID__
    f.offered = android::base::GetBoolProperty("ro.vendor.openbook.gfx.nvidia_display", false);
    f.record = android::base::GetProperty("vendor.openbook.gfx.nvidia_display", "");
    f.asked = android::base::GetProperty("ro.boot.openbook.display", "");
#endif
    return NvidiaInputs(f);
}

// The composer and gralloc pins for the chosen GPU (its PCI function), once P has its card and render node.
int Pin(const std::string& dev, const std::string& slot, const Pins& p, bool dry_run) {
    Note("pin " + slot + ": card " + (p.card.empty() ? "-" : p.card) +
         (p.card.empty() || p.kms ? "" : " (no connectors: not pinned)") + " render " + (p.render.empty() ? "-" : p.render));
    bool ok = true;
    if (!p.card.empty() && p.kms) ok &= Set(dry_run, "vendor.hwc.drm.device", dev + "/" + p.card);
    if (!p.render.empty()) ok &= Set(dry_run, "vendor.minigbm.render_node", p.render);
    ok &= Set(dry_run, "vendor.anybook.gpu.display_card", p.card.empty() ? "none" : p.card);
    ok &= Set(dry_run, "vendor.anybook.gpu.render_node", p.render.empty() ? "none" : p.render);
    return ok ? 0 : 1;
}

// Follow the screen: ask each card OpenBook drives for its outputs, decide again from the answers, publish that
// decision over the earlier one and pin what it chose. FIRMWARE_FAILED: the firmware's framebuffer was tried and
// cannot be used, for this reason, so the decision is made without it and carries the reason as its note.
int Recheck(Inputs in, const std::string& sysfs, const std::string& dev, const std::string& firmware_failed,
            bool dry_run) {
    if (in.nv.offered) Note(FormatNvidia(in.nv));
    for (auto& d : in.devices) {
        if (!CanDrive(d)) continue;
        const OutputsRead read = ReadOutputs(dev + "/" + d.node);
        d.outputs = read.state;
        d.displays = read.displays;
        d.read_error = read.error;
        Note(Format(d));
    }
    if (!firmware_failed.empty()) in.fb = {};
    Result r = Decide(in.devices, in.fw, in.fb, gfx::Stage::kChecked, in.nv);
    if (!firmware_failed.empty()) r.note = firmware_failed;
    Note("checked: " + DecisionLine(r), r.hal == "none");
    if (!Publish(dry_run, r, true)) return 1;
    if (r.hal == "efifb") {
        Note("the firmware's framebuffer is next: its driver loads, and its card is checked before anything is pinned");
        return 0;
    }
    if (r.hal == "nvidia") {
        Note("NVIDIA's driver is next: the attempt goes on record, the driver loads, and its card is checked before "
             "anything is pinned");
        return 0;
    }
    if (r.pci_slot.empty()) {
        bool ok = Set(dry_run, "vendor.anybook.gpu.display_card", "none");
        ok &= Set(dry_run, "vendor.anybook.gpu.render_node", "none");
        return ok ? 0 : 1;
    }
    return Pin(dev, r.pci_slot, FindPins(sysfs, dev, r.pci_slot, 0), dry_run);
}

// hal=efifb: check the card the firmware framebuffer's driver made, then pin the composer to it and gralloc to the
// system heap. Returns why Android cannot draw on that card, empty when it is pinned; *OK is false if a property
// could not be set.
std::string PinFirmware(const std::string& sysfs, const std::string& dev, int wait_ms, bool dry_run, bool* ok) {
    const std::string card = FindFirmwareCard(sysfs, dev, wait_ms);
    KmsFacts k;
    std::string why = "firmware-fb-driver-not-bound";
    if (!card.empty()) {
        k = ReadKms(dev + "/" + card);
        why = CheckFirmwareKms(k);
    }
    if (!why.empty()) {
        Note("the firmware's framebuffer cannot be used (" + why + "): card " + (card.empty() ? "-" : card) +
                     " driver " + (k.driver.empty() ? "-" : k.driver) + " connected " + (k.connected ? "1" : "0") +
                     " modes " + std::to_string(k.modes) + " formats " + std::to_string(k.formats.size()),
             true);
        return why;
    }
    int density = FirmwareDensity(k.width, k.height);
    std::string density_from = "by rule";
#ifdef __ANDROID__
    // The loader's androidboot.lcd_density wins, as on every other display (init.openbook.rc).
    const int asked = android::base::GetIntProperty("ro.boot.lcd_density", 0, 72, 960);
    if (asked) {
        density = asked;
        density_from = "from androidboot.lcd_density";
    }
#endif
    Note("pin the firmware's framebuffer: card " + card + " driver " + k.driver + " mode " + std::to_string(k.width) +
         "x" + std::to_string(k.height) + " density " + std::to_string(density) + " " + density_from +
         "; gralloc on the system dma-buf heap");
    *ok = Set(dry_run, "vendor.hwc.drm.device", dev + "/" + card);
    *ok &= Set(dry_run, "vendor.minigbm.dma_heap", "system");
    *ok &= Set(dry_run, "vendor.anybook.gpu.driver", k.driver);
    *ok &= Set(dry_run, "vendor.anybook.gpu.density", std::to_string(density));
    *ok &= Set(dry_run, "vendor.anybook.gpu.display_card", card);
    *ok &= Set(dry_run, "vendor.anybook.gpu.render_node", "none");
    return "";
}

// hal=nvidia: check the card NVIDIA's driver made for the controller SLOT, then pin the composer to it, in its copy
// mode, and gralloc to the system heap. Returns why Android cannot draw there, empty when it is pinned; *OK is false
// if a property could not be set. ARMED: the attempt is on record (vendor.openbook.gfx.nvidia_display=loading),
// which is the only state init loads the driver in, so without it there is no card to wait for.
std::string PinNvidia(const std::string& sysfs, const std::string& dev, const std::string& slot, bool armed,
                      int wait_ms, bool dry_run, bool* ok) {
    if (!armed) {
        Note("NVIDIA's driver was not loaded: the attempt is not on record", true);
        return "nvidia-not-armed";
    }
    // init waited for the load to end. If the module is not there now, it failed, and no card will come.
    struct stat st;
    if (stat((sysfs + "/module/nvidia_drm").c_str(), &st) != 0) {
        Note("NVIDIA's driver did not load: no nvidia_drm module", true);
        return "nvidia-not-loaded";
    }
    const Pins p = FindPins(sysfs, dev, slot, wait_ms);
    KmsFacts k;
    std::string why = "nvidia-no-card";
    if (!p.card.empty()) {
        k = ReadCardKms(dev + "/" + p.card);
        why = CheckNvidiaKms(k);
    }
    if (!why.empty()) {
        Note("NVIDIA's driver cannot be used (" + why + "): card " + (p.card.empty() ? "-" : p.card) + " driver " +
                     (k.driver.empty() ? "-" : k.driver) + " crtcs " + std::to_string(k.crtcs) + " outputs " +
                     std::to_string(k.connectors) + " connected " + (k.connected ? "1" : "0") + " modes " +
                     std::to_string(k.modes) + " formats " + std::to_string(k.formats.size()),
             true);
        return why;
    }
    int density = FirmwareDensity(k.width, k.height);
    std::string density_from = "by rule";
#ifdef __ANDROID__
    const int asked = android::base::GetIntProperty("ro.boot.lcd_density", 0, 72, 960);
    if (asked) {
        density = asked;
        density_from = "from androidboot.lcd_density";
    }
#endif
    Note("pin NVIDIA's card: " + p.card + " mode " + std::to_string(k.width) + "x" + std::to_string(k.height) +
         " density " + std::to_string(density) + " " + density_from +
         "; the composer copies into the card's buffers, gralloc on the system dma-buf heap");
    *ok = Set(dry_run, "vendor.hwc.drm.device", dev + "/" + p.card);
    *ok &= Set(dry_run, "vendor.hwc.drm.copy_to_dumb_buffers", "1");
    *ok &= Set(dry_run, "vendor.minigbm.dma_heap", "system");
    *ok &= Set(dry_run, "vendor.anybook.gpu.driver", k.driver);
    *ok &= Set(dry_run, "vendor.anybook.gpu.density", std::to_string(density));
    *ok &= Set(dry_run, "vendor.anybook.gpu.display_card", p.card);
    *ok &= Set(dry_run, "vendor.anybook.gpu.render_node", "none");
    *ok &= Set(dry_run, "vendor.anybook.gpu.nvidia_attempt", "ok");
    return "";
}

// The attempt on NVIDIA's driver ended without a card Android can draw on, for the reason WHY. Where nothing has
// the controller and the firmware's picture is still on it, decide again without NVIDIA's driver and let init go on
// from that decision. Otherwise only a restart helps, and init is told so. Either way init marks the attempt failed.
int AfterNvidia(Inputs in, const std::string& sysfs, const std::string& dev, const std::string& slot,
                const std::string& why, bool dry_run) {
    if (RecoverFromNvidia(in.devices, in.fb, slot) == NvidiaRecovery::kRestart) {
        Note("the firmware's picture cannot be gone back to in this boot: the PC restarts to the basic display", true);
        bool ok = Set(dry_run, "vendor.anybook.gpu.nvidia", why);
        ok &= Set(dry_run, "vendor.anybook.gpu.nvidia_attempt", "restart");
        return ok ? 0 : 1;
    }
    in.nv.offered = true;
    in.nv.refused = why;
    if (!Set(dry_run, "vendor.anybook.gpu.nvidia_attempt", "failed")) return 1;
    return Recheck(std::move(in), sysfs, dev, "", dry_run);
}

}  // namespace

int main(int argc, char** argv) {
    std::string sysfs = "/sys", fw_dir = "/sys/devices/platform/asus-nb-wmi", dev = "/dev/dri", from;
    std::string cmdline = "/proc/cmdline", firmware = "/vendor/firmware/nvidia";
    bool list = false, dry_run = false, pin = false, none = false, checked = false;
    int wait_ms = 5000;
    auto usage = [&]() {
        fprintf(stderr,
                "usage: %s [--sysfs DIR] [--fw DIR] [--dev DIR] [--cmdline FILE] [--firmware DIR] [--list | "
                "--dry-run | --from FILE [--checked] | --pin [--wait-ms N] | --none]\n",
                argv[0]);
        return 2;
    };
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--sysfs") && i + 1 < argc) {
            sysfs = argv[++i];
        } else if (!strcmp(argv[i], "--fw") && i + 1 < argc) {
            fw_dir = argv[++i];
        } else if (!strcmp(argv[i], "--dev") && i + 1 < argc) {
            dev = argv[++i];
        } else if (!strcmp(argv[i], "--cmdline") && i + 1 < argc) {
            cmdline = argv[++i];
        } else if (!strcmp(argv[i], "--firmware") && i + 1 < argc) {
            firmware = argv[++i];
        } else if (!strcmp(argv[i], "--from") && i + 1 < argc) {
            from = argv[++i];
            dry_run = true;
        } else if (!strcmp(argv[i], "--wait-ms") && i + 1 < argc) {
            if (!android::base::ParseInt(argv[++i], &wait_ms, 0, 60000)) return usage();
        } else if (!strcmp(argv[i], "--list")) {
            list = true;
        } else if (!strcmp(argv[i], "--dry-run")) {
            dry_run = true;
        } else if (!strcmp(argv[i], "--pin")) {
            pin = true;
        } else if (!strcmp(argv[i], "--none")) {
            none = true;
        } else if (!strcmp(argv[i], "--checked")) {
            checked = true;
        } else {
            return usage();
        }
    }
    if (checked && from.empty()) return usage();

    auto read_inputs = [&]() {
        return Inputs{Collect(sysfs), gfx::ReadFirmware(fw_dir), gfx::ReadFirmwareFb(sysfs, cmdline),
                      ReadNvidia(firmware)};
    };

    if (pin) {
        std::string slot, hal;
#ifdef __ANDROID__
        auto prop = [](const char* name) { return android::base::GetProperty(name, ""); };
        slot = prop("vendor.anybook.gpu.pci_slot");
        hal = prop("vendor.anybook.gpu.hal");
        Note("decided so far: hal=" + hal + " mode=" + prop("vendor.anybook.gpu.mode") +
             " source=" + prop("vendor.anybook.gpu.source") + " note=" + prop("vendor.anybook.gpu.note"));
#endif
        if (hal == "nvidia") {
            bool armed = false, ok = true;
#ifdef __ANDROID__
            armed = prop("vendor.openbook.gfx.nvidia_display") == "loading";
#endif
            const std::string why = PinNvidia(sysfs, dev, slot, armed, wait_ms, dry_run, &ok);
            if (why.empty()) return ok ? 0 : 1;
            return AfterNvidia(read_inputs(), sysfs, dev, slot, why, dry_run);
        }
        if (hal == "efifb") {
            bool ok = true;
            const std::string why = PinFirmware(sysfs, dev, wait_ms, dry_run, &ok);
            if (why.empty()) return ok ? 0 : 1;
            // Back to what the drivers offer: the supported GPU with its pins, or hal=none.
            return Recheck(read_inputs(), sysfs, dev, why, dry_run);
        }
        if (slot.empty()) {
            Note("pin: no GPU was chosen; nothing pinned");
            return 0;
        }
        const Pins p = FindPins(sysfs, dev, slot, wait_ms);
        if (hal == "amdgpu" || hal == "virtio") {
            Inputs in = read_inputs();
            if (NeedsCheck(in.devices, in.fw, in.fb, slot)) return Recheck(std::move(in), sysfs, dev, "", dry_run);
        }
        return Pin(dev, slot, p, dry_run);
    }

    std::vector<Device> devices;
    gfx::Firmware fw;
    gfx::FirmwareFb fb;
    gfx::NvidiaDisplay nv;
    if (from.empty()) {
        Inputs in = read_inputs();
        devices = std::move(in.devices);
        fw = in.fw;
        fb = in.fb;
        nv = in.nv;
    } else {
        std::string text;
        if (!android::base::ReadFileToString(from, &text)) {
            perror(from.c_str());
            return 1;
        }
        for (const auto& line : android::base::Split(text, "\n")) {
            if (line.empty() || line[0] == '#') continue;
            if (line.rfind("fw ", 0) == 0) {
                auto f = ParseFirmware(line);
                if (!f) {
                    fprintf(stderr, "%s: bad line: %s\n", from.c_str(), line.c_str());
                    return 1;
                }
                fw = *f;
                continue;
            }
            if (line.rfind("fb ", 0) == 0) {
                auto f = ParseFirmwareFb(line);
                if (!f) {
                    fprintf(stderr, "%s: bad line: %s\n", from.c_str(), line.c_str());
                    return 1;
                }
                fb = *f;
                continue;
            }
            if (line.rfind("nv ", 0) == 0) {
                auto n = ParseNvidia(line);
                if (!n) {
                    fprintf(stderr, "%s: bad line: %s\n", from.c_str(), line.c_str());
                    return 1;
                }
                nv = *n;
                continue;
            }
            auto d = Parse(line);
            if (!d) {
                fprintf(stderr, "%s: bad line: %s\n", from.c_str(), line.c_str());
                return 1;
            }
            devices.push_back(*d);
        }
    }

    if (list) {
        if (fw.present) printf("%s\n", FormatFirmware(fw).c_str());
        if (fb.device) printf("%s\n", FormatFirmwareFb(fb).c_str());
        if (nv.offered) printf("%s\n", FormatNvidia(nv).c_str());
        for (const auto& d : devices) printf("%s\n", Format(d).c_str());
        return 0;
    }

    if (none) {
        // What early init decided, which is what init acted on; off Android, the decision from these inputs.
#ifdef __ANDROID__
        auto prop = [](const char* name) { return android::base::GetProperty(name, ""); };
        const std::string hal = prop("vendor.anybook.gpu.hal"), others = prop("vendor.anybook.gpu.others"),
                          dgpu = prop("vendor.anybook.gpu.dgpu"), note = prop("vendor.anybook.gpu.note");
#else
        const Result d = Decide(devices, fw, fb, gfx::Stage::kEarly, nv);
        const std::string hal = d.hal, others = d.others, dgpu = d.dgpu, note = d.note;
#endif
        if (hal.empty()) {
            // The early probe did not get as far as its decision, and init took the event of hal=none all the same.
            Note("The early probe published no decision (vendor.anybook.gpu.hal is unset), so no graphics HAL was "
                 "chosen. Nothing will be drawn on the screen.",
                 true);
            return 0;
        }
        if (hal != "none") {
            Note("--none: hal=" + hal + ", not none; nothing to say");
            return 0;
        }
        Note(NoDisplayLine(devices, others, dgpu, note), true);
        return 0;
    }

    const Result r = Decide(devices, fw, fb, checked ? gfx::Stage::kChecked : gfx::Stage::kEarly, nv);
    // The GPUs seen go to the kernel log at boot, so they are on record.
    if (!dry_run) {
        if (fw.present) Note(FormatFirmware(fw));
        if (fb.device) Note(FormatFirmwareFb(fb));
        if (nv.offered) Note(FormatNvidia(nv));
        for (const auto& d : devices) Note(Format(d));
    }
    if (!Publish(dry_run, r, false)) return 1;
    if (dry_run) {
        printf("display_card=%s\nrender_node=%s\n", r.display_card.c_str(), r.render_node.c_str());
    } else {
        Note(DecisionLine(r));
    }
    return 0;
}
