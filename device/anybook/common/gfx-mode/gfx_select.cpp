// Copyright (C) 2026 The AnyBook Authors
// SPDX-License-Identifier: Apache-2.0

#include "gfx_select.h"

#include <stdio.h>

#include <algorithm>

#include "gfx_util.h"

namespace openbook::gfx {
namespace {

using namespace util;

constexpr unsigned kVendorAmd = 0x1002;
constexpr unsigned kVendorNvidia = 0x10de;
constexpr unsigned kVendorRedHat = 0x1af4;  // virtio
constexpr unsigned kDeviceVirtioGpu = 0x1050;
constexpr unsigned kClassDisplay = 0x03;  // PCI base class: display controller

bool IsDisplay(const PciFn& f) { return (f.pci_class >> 16) == kClassDisplay; }

std::string Hex4(unsigned v) {
    char buf[8];
    snprintf(buf, sizeof(buf), "%04x", v & 0xffff);
    return buf;
}

std::string Kind(const Card& c) {
    if (c.driver == "amdgpu" || c.driver == "nouveau") return c.driver;
    return IsVirtioGpu(c.driver, c.vendor, c.device) ? "virtio" : "";
}

// A writeback output hands frames back to a program and shows them to no one. sysfs lists it with the others.
bool IsWriteback(const std::string& c) { return c.rfind("Writeback-", 0) == 0; }

// What a card shows, as far as it is known (the checked stage).
struct Screens {
    bool panel = false;      // a connected internal panel
    bool connected = false;  // a connected display output
    bool outputs = false;    // it has display outputs
    bool known = true;       // every output's state is known, so "nothing connected" is a fact
};

Screens ScreensOf(const Card& c) {
    Screens v;
    if (c.outputs == Outputs::kFailed) v.known = false;
    if (c.outputs == Outputs::kFailed || c.outputs == Outputs::kNoKms) return v;
    for (const auto& k : c.outputs == Outputs::kRead ? c.displays : c.connectors) {
        if (IsWriteback(k.name)) continue;
        v.outputs = true;
        if (k.status == "connected") {
            v.connected = true;
            v.panel |= IsPanel(k.name);
        } else if (k.status != "disconnected") {
            v.known = false;
        }
    }
    return v;
}

}  // namespace

const char kFirmwareFbDevice[] = "efi-framebuffer.0";
const char kFirmwareFbDriver[] = "efi-framebuffer";

const char* ModeName(Mode m) {
    switch (m) {
        case Mode::kEco: return "eco";
        case Mode::kHybrid: return "hybrid";
        case Mode::kUltimate: return "ultimate";
        case Mode::kInvalid: return "invalid";
        default: return "unknown";
    }
}

std::optional<Mode> ParseMode(const std::string& s) {
    if (s == "eco") return Mode::kEco;
    if (s == "hybrid") return Mode::kHybrid;
    if (s == "ultimate") return Mode::kUltimate;
    return std::nullopt;
}

Mode ModeOf(const Firmware& fw) {
    if (!fw.present) return Mode::kUnknown;
    if (fw.mux == 1) return fw.dgpu == 1 ? Mode::kEco : Mode::kHybrid;
    return fw.dgpu == 1 ? Mode::kInvalid : Mode::kUltimate;  // the kernel refuses to make mux=0 dgpu=1
}

std::string FwString(const Firmware& fw) {
    if (!fw.present) return "absent";
    return "mux=" + std::to_string(fw.mux) + ",dgpu=" + std::to_string(fw.dgpu);
}

Firmware ReadFirmware(const std::string& fw_dir) {
    Firmware fw;
    std::string mux, dgpu;
    if (ReadFile(fw_dir + "/gpu_mux_mode", &mux) && ReadFile(fw_dir + "/dgpu_disable", &dgpu) &&
        ParseInt(mux, &fw.mux) && ParseInt(dgpu, &fw.dgpu) && (fw.mux == 0 || fw.mux == 1) &&
        (fw.dgpu == 0 || fw.dgpu == 1)) {
        fw.present = true;
    } else {
        fw = Firmware{};
    }
    return fw;
}

bool IsPanel(const std::string& c) {
    return c.rfind("eDP-", 0) == 0 || c.rfind("LVDS-", 0) == 0 || c.rfind("DSI-", 0) == 0;
}

bool IsVirtioGpu(const std::string& driver, unsigned vendor, unsigned device) {
    return driver == "virtio_gpu" || (vendor == kVendorRedHat && device == kDeviceVirtioGpu && !driver.empty());
}

bool CanDrive(const Card& card) {
    const std::string kind = Kind(card);
    return kind == "amdgpu" || kind == "virtio";
}

NvidiaGsp NvidiaGspOf(unsigned device) {
    if (device < 0x1e00) return NvidiaGsp::kNone;
    return device < 0x2200 ? NvidiaGsp::kTu10x : NvidiaGsp::kGa10x;
}

std::string VendorName(unsigned vendor) {
    switch (vendor) {
        case kVendorAmd: return "amd";
        case kVendorNvidia: return "nvidia";
        case 0x8086: return "intel";
        case kVendorRedHat: return "virtio";
        default: return "0x" + Hex4(vendor);
    }
}

Selection Select(Mode mode, const std::vector<Card>& cards, const std::vector<Card>& render_nodes,
                 const std::vector<PciFn>& pci, const FirmwareFb& fb, Stage stage, const NvidiaDisplay& nv) {
    auto panel = [](const Card& c) {
        return std::any_of(c.connectors.begin(), c.connectors.end(),
                           [](const Connector& k) { return IsPanel(k.name) && k.status == "connected"; });
    };
    auto kind = [](const Card& c) { return Kind(c); };
    auto find = [&](const std::string& k, bool need_panel) -> const Card* {
        for (const auto& c : cards) {
            if (kind(c) == k && (!need_panel || panel(c))) return &c;
        }
        return nullptr;
    };
    // The firmware's picture is there to draw on unless the early console writes to it, or a driver this system
    // has no HALs for holds its display controller (any display controller, if the kernel does not say which one
    // the picture is on).
    bool held = false;
    for (const auto& f : pci) {
        held |= IsDisplay(f) && !f.driver.empty() && (fb.pci.empty() || f.slot == fb.pci);
    }
    Selection s;
    const Card* chosen = nullptr;
    const PciFn* unbound = nullptr;
    bool firmware = false;
    if (mode == Mode::kUltimate) {
        if ((chosen = find("nouveau", true))) {
            s.hal = "nouveau";
        } else if ((chosen = find("amdgpu", true))) {
            s.hal = "amdgpu";
            s.note = "ultimate-but-panel-on-amdgpu";
        } else if ((chosen = find("nouveau", false))) {
            s.hal = "nouveau";
            s.note = "no-connected-panel";
        } else {
            s.note = "no-display-gpu";
        }
    } else if (stage == Stage::kChecked) {
        // The first card of KIND that WANTS: a connected panel, a connected output, any output, or anything.
        enum { kPanel, kConnected, kOutputs, kAny };
        auto pick = [&](const char* k, int wants) -> const Card* {
            for (const auto& c : cards) {
                if (kind(c) != k) continue;
                const Screens v = ScreensOf(c);
                if (wants == kAny || (wants == kPanel && v.panel) || (wants == kConnected && v.connected) ||
                    (wants == kOutputs && (v.outputs || !v.known))) {
                    return &c;
                }
            }
            return nullptr;
        };
        if ((chosen = pick("amdgpu", kPanel))) {
            s.hal = "amdgpu";
        } else if ((chosen = find("nouveau", true))) {
            s.hal = "nouveau";
            s.note = "panel-on-nouveau-in-optimus";
        } else if ((chosen = pick("amdgpu", kConnected))) {
            s.hal = "amdgpu";
        } else if ((chosen = pick("virtio", kConnected))) {
            s.hal = "virtio";
        } else {
            // No screen on a GPU OpenBook drives. The supported GPU is the one a monitor could still be connected
            // to: a card with outputs before one without, amdgpu's before virtio-gpu's.
            const Card* supported = nullptr;
            for (const char* k : {"amdgpu", "virtio"}) {
                if (!supported) supported = pick(k, kOutputs);
                if (!supported) supported = pick(k, kAny);
            }
            // Why it shows nothing. A state that is not known settles nothing, whichever card it is on.
            std::string why, unknown;
            for (const auto& c : cards) {
                if (!CanDrive(c) || ScreensOf(c).known || !unknown.empty()) continue;
                unknown = c.outputs == Outputs::kFailed ? "outputs-not-read" : "output-state-unknown";
            }
            if (supported) {
                why = (ScreensOf(*supported).outputs ? "no-monitor-on-" : "no-outputs-on-") + kind(*supported);
            } else {
                for (const auto& f : pci) {
                    if (!IsDisplay(f)) continue;
                    if (f.vendor == kVendorAmd && (f.driver.empty() || f.driver == "amdgpu")) {
                        why = "amdgpu-did-not-bind";
                        break;
                    }
                    if (f.vendor == kVendorRedHat && f.device == kDeviceVirtioGpu) why = "virtio-gpu-did-not-bind";
                }
            }
            const std::string blocked = !fb.device   ? (why.empty() ? "no-display-gpu" : why)
                                        : fb.console ? "boot-messages-on-firmware-screen"
                                        : held       ? "firmware-screen-held-by-a-driver"
                                                     : "";
            if (!unknown.empty()) {
                chosen = supported;
                s.note = unknown;
            } else if (blocked.empty()) {
                firmware = true;
                s.hal = "efifb";
                s.note = why;
            } else {
                chosen = supported;
                s.note = blocked;
            }
            if (chosen) s.hal = kind(*chosen);
        }
    } else {
        if ((chosen = find("amdgpu", true))) {
            s.hal = "amdgpu";
        } else if ((chosen = find("nouveau", true))) {
            s.hal = "nouveau";
            s.note = "panel-on-nouveau-in-optimus";
        } else if ((chosen = find("amdgpu", false))) {
            s.hal = "amdgpu";
            if (!chosen->connectors.empty()) s.note = "no-connected-panel";
        } else if ((chosen = find("virtio", false))) {
            s.hal = "virtio";
        } else {
            // No card yet: a display controller its driver has not bound (amdgpu still loading, or virtio-gpu,
            // whose module the VM fallback loads later). Not one claimed by radeon, vfio-pci or nvidia.
            for (const auto& f : pci) {
                if (IsDisplay(f) && f.vendor == kVendorAmd && (f.driver.empty() || f.driver == "amdgpu")) {
                    unbound = &f;
                    s.hal = "amdgpu";
                    break;
                }
            }
            for (const auto& f : pci) {
                if (unbound) break;
                if (IsDisplay(f) && f.vendor == kVendorRedHat && f.device == kDeviceVirtioGpu) {
                    unbound = &f;
                    s.hal = "virtio";
                }
            }
            // Nothing in the image drives this display. The firmware's picture is still there to draw on, unless
            // the early console writes to it or a driver holds its display controller (above).
            if (unbound) {
                // amdgpu or virtio-gpu takes the firmware's framebuffer over when it binds.
            } else if (!fb.device) {
                s.note = "no-display-gpu";
            } else if (fb.console) {
                s.note = "boot-messages-on-firmware-screen";
            } else if (held) {
                s.note = "firmware-screen-held-by-a-driver";
            } else {
                firmware = true;
                s.hal = "efifb";
            }
        }
    }
    // The firmware's picture it is. NVIDIA's own driver takes its place when the picture is on a card that driver
    // can show, and stays the fallback when it is not tried.
    const PciFn* nvidia = nullptr;
    if (firmware && nv.offered) {
        const PciFn* screen = nullptr;
        bool any = false;
        for (const auto& f : pci) {
            if (!IsDisplay(f) || f.vendor != kVendorNvidia) continue;
            any = true;
            if (!fb.pci.empty() && f.slot == fb.pci) screen = &f;
        }
        const NvidiaGsp gsp = screen ? NvidiaGspOf(screen->device) : NvidiaGsp::kNone;
        if (!screen) {
            // The kernel did not say which controller has the picture: with an NVIDIA card there, say that.
            if (any && fb.pci.empty()) s.nvidia = "screen-not-located";
        } else if (gsp == NvidiaGsp::kNone) {
            s.nvidia = "card-too-old";
        } else if (!(gsp == NvidiaGsp::kTu10x ? nv.gsp_tu10x : nv.gsp_ga10x)) {
            s.nvidia = "no-firmware";
        } else if (!nv.refused.empty()) {
            s.nvidia = nv.refused;
        } else {
            s.nvidia = "chosen";
            s.hal = "nvidia";
            nvidia = screen;
            firmware = false;
        }
    }
    if (chosen) {
        s.source = "drm";
        s.display_card = chosen->node;
        s.pci = chosen->pci;
        s.vendor = chosen->vendor;
        s.device = chosen->device;
        s.driver = chosen->driver;
        for (const auto& r : render_nodes) {
            if (!chosen->pci.empty() && r.pci == chosen->pci) {
                s.render_node = r.node;
                break;
            }
        }
    } else if (unbound) {
        s.source = "pci";
        s.pci = unbound->slot;
        s.vendor = unbound->vendor;
        s.device = unbound->device;
        s.driver = unbound->driver.empty() ? "unbound" : unbound->driver;
    } else if (nvidia) {
        s.source = "pci";
        s.pci = nvidia->slot;
        s.vendor = nvidia->vendor;
        s.device = nvidia->device;
        s.driver = "unbound";
    } else if (firmware) {
        // The controller behind the firmware's framebuffer is named, but nothing drives it: the driver here is the
        // one for the framebuffer, loaded after this decision.
        s.source = "firmware";
        s.driver = "unbound";
        for (const auto& f : pci) {
            if (!fb.pci.empty() && f.slot == fb.pci) {
                s.pci = f.slot;
                s.vendor = f.vendor;
                s.device = f.device;
            }
        }
    }
    std::set<std::string> others;
    bool dgpu = false;
    for (const auto& f : pci) {
        if (!IsDisplay(f)) continue;
        dgpu |= f.vendor == kVendorNvidia;
        if (!s.pci.empty() && f.slot == s.pci) continue;
        others.insert(VendorName(f.vendor));
    }
    for (const auto& o : others) s.others += (s.others.empty() ? "" : ",") + o;
    s.dgpu = !dgpu                                                                   ? "absent"
             : s.hal == "nouveau" || s.hal == "nvidia" || mode == Mode::kUltimate ? "display"
                                                                                  : "present";
    return s;
}

std::vector<Card> ReadCards(const std::string& sysfs, bool render) {
    std::vector<Card> out;
    const std::string drm = sysfs + "/class/drm";
    const std::vector<std::string> names = ListDir(drm);
    const std::string prefix = render ? "renderD" : "card";
    for (const auto& name : names) {
        if (name.rfind(prefix, 0) != 0 || name.size() == prefix.size()) continue;
        if (!std::all_of(name.begin() + prefix.size(), name.end(), ::isdigit)) continue;  // skip card0-eDP-1
        Card c;
        c.node = name;
        const std::string dev = drm + "/" + name + "/device";
        c.driver = LinkBasename(dev + "/driver");
        // Walk up from the device (virtio1 under 0000:00:02.0, for instance) to its PCI function; without a
        // device link, from the node's own directory, which sits below that function too.
        char real[PATH_MAX];
        if (realpath(dev.c_str(), real) || realpath((drm + "/" + name).c_str(), real)) {
            for (std::string p = real; p.size() > 1; p = p.substr(0, p.find_last_of('/'))) {
                if (IsPciSlot(Basename(p))) {
                    c.pci = Basename(p);
                    c.vendor = ReadHex(p + "/vendor");
                    c.device = ReadHex(p + "/device");
                    c.pci_class = ReadHex(p + "/class");
                    if (c.driver.empty()) c.driver = LinkBasename(p + "/driver");
                    break;
                }
                if (p.find('/') == std::string::npos) break;
            }
        }
        if (!render) {
            for (const auto& conn : names) {
                if (conn.rfind(name + "-", 0) != 0) continue;
                std::string status;
                ReadFile(drm + "/" + conn + "/status", &status);
                c.connectors.push_back({conn.substr(name.size() + 1), Trim(status)});
            }
        }
        out.push_back(c);
    }
    return out;
}

FirmwareFb ReadFirmwareFb(const std::string& sysfs, const std::string& cmdline) {
    FirmwareFb fb;
    const std::string dev = sysfs + "/bus/platform/devices/" + kFirmwareFbDevice;
    char real[PATH_MAX];
    if (!realpath(dev.c_str(), real)) return fb;
    fb.device = true;
    // The kernel parents the device on the PCI function whose memory holds the framebuffer, when it finds one.
    for (std::string p = real; p.size() > 1; p = p.substr(0, p.find_last_of('/'))) {
        if (IsPciSlot(Basename(p))) {
            fb.pci = Basename(p);
            break;
        }
        if (p.find('/') == std::string::npos) break;
    }
    std::string text;
    if (ReadFile(cmdline, &text)) {
        for (size_t at = 0; (at = text.find("earlycon=efifb", at)) != std::string::npos; at++) {
            const size_t end = at + sizeof("earlycon=efifb") - 1;
            const bool starts = at == 0 || isspace(static_cast<unsigned char>(text[at - 1]));
            const bool ends = end >= text.size() || isspace(static_cast<unsigned char>(text[end])) || text[end] == ',';
            if (starts && ends) fb.console = true;
        }
    }
    return fb;
}

std::vector<PciFn> ReadPci(const std::string& sysfs) {
    std::vector<PciFn> out;
    const std::string dir = sysfs + "/bus/pci/devices";
    for (const auto& slot : ListDir(dir)) {
        PciFn f;
        f.slot = slot;
        f.vendor = ReadHex(dir + "/" + slot + "/vendor");
        f.device = ReadHex(dir + "/" + slot + "/device");
        f.pci_class = ReadHex(dir + "/" + slot + "/class");
        f.driver = LinkBasename(dir + "/" + slot + "/driver");
        out.push_back(f);
    }
    return out;
}

}  // namespace openbook::gfx
