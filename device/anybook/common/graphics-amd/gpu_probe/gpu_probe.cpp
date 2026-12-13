// Copyright (C) 2026 The AnyBook Authors
// SPDX-License-Identifier: Apache-2.0

#include "gpu_probe.h"

#include <sys/stat.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <sstream>
#include <thread>

#include <android-base/parseint.h>
#include <android-base/strings.h>

#include "gfx_util.h"

namespace anybook::gpu_probe {
namespace {

namespace gfx = openbook::gfx;

constexpr uint32_t kClassDisplay = 0x03;  // PCI base class: display controller

std::string Hex(uint32_t v, int width) {
    char buf[16];
    snprintf(buf, sizeof(buf), "0x%0*x", width, v);
    return buf;
}

Device FromCard(const gfx::Card& c, const std::string& source) {
    Device d{.source = source, .node = c.node, .driver = c.driver, .pci_slot = c.pci};
    d.vendor = c.vendor;
    d.device = c.device;
    d.pci_class = c.pci_class;
    d.connectors = c.connectors;
    d.outputs = c.outputs;
    d.displays = c.displays;
    d.read_error = c.read_error;
    return d;
}

gfx::Card ToCard(const Device& d) {
    gfx::Card c;
    c.node = d.node;
    c.driver = d.driver;
    c.pci = d.pci_slot;
    c.vendor = d.vendor;
    c.device = d.device;
    c.pci_class = d.pci_class;
    c.connectors = d.connectors;
    c.outputs = d.outputs;
    c.displays = d.displays;
    c.read_error = d.read_error;
    return c;
}

std::string JoinConnectors(const std::vector<gfx::Connector>& list) {
    std::vector<std::string> out;
    for (const auto& c : list) out.push_back(c.name + ":" + (c.status.empty() ? "-" : c.status));
    return android::base::Join(out, ",");
}

// "eDP-1:connected,DP-1:-" into LIST; false for anything else.
bool SplitConnectors(const std::string& text, std::vector<gfx::Connector>* list) {
    for (const auto& c : android::base::Split(text, ",")) {
        const auto colon = c.find(':');
        if (colon == std::string::npos || colon == 0) return false;
        const std::string status = c.substr(colon + 1);
        list->push_back({c.substr(0, colon), status == "-" ? "" : status});
    }
    return true;
}

}  // namespace

std::vector<Device> Collect(const std::string& sysfs) {
    std::vector<Device> out;
    for (const auto& c : gfx::ReadCards(sysfs, false)) out.push_back(FromCard(c, "drm"));
    for (const auto& c : gfx::ReadCards(sysfs, true)) out.push_back(FromCard(c, "render"));
    for (const auto& f : gfx::ReadPci(sysfs)) {
        if ((f.pci_class >> 16) != kClassDisplay) continue;
        Device d{.source = "pci", .node = f.slot, .driver = f.driver, .pci_slot = f.slot};
        d.vendor = f.vendor;
        d.device = f.device;
        d.pci_class = f.pci_class;
        out.push_back(d);
    }
    return out;
}

std::string Format(const Device& d) {
    // A PCI device's node already is its slot.
    const std::string pci = d.source == "pci" ? "" : " pci=" + (d.pci_slot.empty() ? "-" : d.pci_slot);
    std::string line = d.source + " " + d.node + " driver=" + (d.driver.empty() ? "-" : d.driver) + pci +
                       " vendor=" + Hex(d.vendor, 4) + " device=" + Hex(d.device, 4) + " class=" + Hex(d.pci_class, 6);
    if (!d.connectors.empty()) line += " conn=" + JoinConnectors(d.connectors);
    switch (d.outputs) {
        case gfx::Outputs::kStored: break;
        case gfx::Outputs::kRead: line += " kms=" + (d.displays.empty() ? "-" : JoinConnectors(d.displays)); break;
        case gfx::Outputs::kNoKms: line += " kms=none"; break;
        case gfx::Outputs::kFailed: line += " kms=failed:" + (d.read_error.empty() ? "unknown" : d.read_error); break;
    }
    return line;
}

std::optional<Device> Parse(const std::string& line) {
    std::istringstream in(line);
    Device d;
    if (!(in >> d.source >> d.node) || (d.source != "drm" && d.source != "render" && d.source != "pci")) {
        return std::nullopt;
    }
    if (d.source == "pci") d.pci_slot = d.node;
    for (std::string kv; in >> kv;) {
        auto eq = kv.find('=');
        if (eq == std::string::npos) return std::nullopt;
        std::string k = kv.substr(0, eq), v = kv.substr(eq + 1);
        if (v == "-") v.clear();
        if (k == "driver") {
            d.driver = v;
        } else if (k == "pci") {
            d.pci_slot = v;
        } else if (k == "vendor" || k == "device" || k == "class") {
            uint32_t n = 0;
            if (!android::base::ParseUint(v, &n)) return std::nullopt;
            (k == "vendor" ? d.vendor : k == "device" ? d.device : d.pci_class) = n;
        } else if (k == "conn" && d.source == "drm" && !v.empty()) {
            if (!SplitConnectors(v, &d.connectors)) return std::nullopt;
        } else if (k == "kms" && d.source == "drm" && d.outputs == gfx::Outputs::kStored) {
            if (v == "none") {
                d.outputs = gfx::Outputs::kNoKms;
            } else if (v.rfind("failed:", 0) == 0) {
                if (v.size() == 7) return std::nullopt;
                d.outputs = gfx::Outputs::kFailed;
                d.read_error = v.substr(7);
            } else if (v.empty() || SplitConnectors(v, &d.displays)) {
                d.outputs = gfx::Outputs::kRead;
            } else {
                return std::nullopt;
            }
        } else {
            return std::nullopt;
        }
    }
    return d;
}

std::string FormatFirmware(const gfx::Firmware& fw) {
    return fw.present ? "fw mux=" + std::to_string(fw.mux) + " dgpu=" + std::to_string(fw.dgpu) : "fw absent";
}

std::string FormatFirmwareFb(const gfx::FirmwareFb& fb) {
    if (!fb.device) return "fb absent";
    return std::string("fb ") + gfx::kFirmwareFbDevice + " pci=" + (fb.pci.empty() ? "-" : fb.pci) +
           " console=" + (fb.console ? "1" : "0");
}

std::optional<gfx::FirmwareFb> ParseFirmwareFb(const std::string& line) {
    if (line == "fb absent") return gfx::FirmwareFb{};
    std::istringstream in(line);
    std::string word, name, pci, console;
    if (!(in >> word >> name >> pci >> console) || word != "fb" || name != gfx::kFirmwareFbDevice ||
        pci.rfind("pci=", 0) != 0 || (console != "console=0" && console != "console=1") || (in >> word)) {
        return std::nullopt;
    }
    gfx::FirmwareFb fb{.device = true, .console = console == "console=1", .pci = pci.substr(4)};
    if (fb.pci == "-") fb.pci.clear();
    return fb;
}

std::string FormatNvidia(const gfx::NvidiaDisplay& nv) {
    if (!nv.offered) return "nv absent";
    return std::string("nv offered=1 ga10x=") + (nv.gsp_ga10x ? "1" : "0") + " tu10x=" + (nv.gsp_tu10x ? "1" : "0") +
           " refused=" + (nv.refused.empty() ? "-" : nv.refused);
}

std::optional<gfx::NvidiaDisplay> ParseNvidia(const std::string& line) {
    if (line == "nv absent") return gfx::NvidiaDisplay{};
    std::istringstream in(line);
    std::string word, offered, ga10x, tu10x, refused;
    auto flag = [](const std::string& text, const char* key) {
        return text == std::string(key) + "=0" || text == std::string(key) + "=1";
    };
    if (!(in >> word >> offered >> ga10x >> tu10x >> refused) || word != "nv" || offered != "offered=1" ||
        !flag(ga10x, "ga10x") || !flag(tu10x, "tu10x") || refused.rfind("refused=", 0) != 0 ||
        refused.size() == sizeof("refused=") - 1 || (in >> word)) {
        return std::nullopt;
    }
    gfx::NvidiaDisplay nv{.offered = true, .gsp_ga10x = ga10x.back() == '1', .gsp_tu10x = tu10x.back() == '1',
                          .refused = refused.substr(sizeof("refused=") - 1)};
    if (nv.refused == "-") nv.refused.clear();
    return nv;
}

std::optional<gfx::Firmware> ParseFirmware(const std::string& line) {
    if (line == "fw absent") return gfx::Firmware{};
    int mux = -1, dgpu = -1;
    char tail = 0;
    if (sscanf(line.c_str(), "fw mux=%d dgpu=%d%c", &mux, &dgpu, &tail) != 2 || (mux != 0 && mux != 1) ||
        (dgpu != 0 && dgpu != 1)) {
        return std::nullopt;
    }
    return gfx::Firmware{.present = true, .mux = mux, .dgpu = dgpu};
}

bool PassedOver(const std::string& sysfs, const std::string& slot) {
    using namespace openbook::gfx::util;
    const std::string fn = sysfs + "/bus/pci/devices/" + slot;
    std::string state;
    return ReadHex(fn + "/vendor") == 0x1002 && LinkBasename(fn + "/driver").empty() &&
           ReadFile(sysfs + "/module/amdgpu/initstate", &state) && Trim(state) == "live";
}

Pins FindPins(const std::string& sysfs, const std::string& dev, const std::string& slot, int wait_ms) {
    auto exists = [&](const std::string& node) {
        struct stat st;
        return stat((dev + "/" + node).c_str(), &st) == 0;
    };
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(wait_ms);
    for (;;) {
        Pins p;
        for (const auto& c : gfx::ReadCards(sysfs, false)) {
            if (c.pci == slot && exists(c.node)) {
                p.card = c.node;
                p.kms = !c.connectors.empty();
                break;
            }
        }
        for (const auto& r : gfx::ReadCards(sysfs, true)) {
            if (r.pci == slot && exists(r.node)) {
                p.render = r.node;
                break;
            }
        }
        if ((!p.card.empty() && !p.render.empty()) || std::chrono::steady_clock::now() >= deadline) return p;
        if (p.card.empty() && p.render.empty() && PassedOver(sysfs, slot)) return p;
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
}

bool CanDrive(const Device& d) { return d.source == "drm" && gfx::CanDrive(ToCard(d)); }

bool NeedsCheck(const std::vector<Device>& devices, const gfx::Firmware& fw, const gfx::FirmwareFb& fb,
                const std::string& slot) {
    if (gfx::ModeOf(fw) == gfx::Mode::kUltimate) return false;
    int driven = 0;
    bool has_card = false;
    for (const auto& d : devices) {
        if (!CanDrive(d)) continue;
        driven++;
        has_card |= d.pci_slot == slot;
    }
    return fb.device || driven > 1 || !has_card;
}

std::string FindFirmwareCard(const std::string& sysfs, const std::string& dev, int wait_ms) {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(wait_ms);
    for (;;) {
        for (const auto& c : gfx::ReadCards(sysfs, false)) {
            struct stat st;
            // ReadCards() falls back to the PCI function's driver when the card's own device has none, so read the
            // card's device itself: only the firmware framebuffer's platform driver counts.
            if (openbook::gfx::util::LinkBasename(sysfs + "/class/drm/" + c.node + "/device/driver") ==
                        gfx::kFirmwareFbDriver &&
                stat((dev + "/" + c.node).c_str(), &st) == 0) {
                return c.node;
            }
        }
        if (std::chrono::steady_clock::now() >= deadline) return "";
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
}

std::string CheckFirmwareKms(const KmsFacts& k) {
    constexpr uint32_t kAbgr8888 = 0x34324241;  // DRM_FORMAT_ABGR8888, 'AB24'
    if (!k.error.empty()) return "firmware-fb-" + k.error;
    if (k.crtcs != 1 || k.connectors != 1) return "firmware-fb-not-one-output";
    if (!k.connected) return "firmware-fb-not-connected";
    if (k.modes < 1 || k.width < 1 || k.height < 1) return "firmware-fb-no-mode";
    for (uint32_t f : k.formats) {
        if (f == kAbgr8888) return "";
    }
    // A 16, 24 or 30-bit framebuffer, or a kernel without OpenBook's sysfb patch.
    return "firmware-fb-no-abgr8888";
}

gfx::NvidiaDisplay NvidiaInputs(const NvidiaFacts& f) {
    gfx::NvidiaDisplay nv;
    if (!f.offered) return nv;
    nv.offered = true;
    // nvidia.ko asks for nvidia/<its version>/gsp_*.bin and ucodes_*.bin, and the image carries the one version
    // its module is. A card needs both files of its family: with either missing the driver finds no firmware
    // image and cannot start it (RmFetchGspRmImages() in NVIDIA's osinit.c).
    for (const auto& version : openbook::gfx::util::ListDir(f.firmware)) {
        auto has = [&](const char* file) {
            struct stat st;
            return stat((f.firmware + "/" + version + "/" + file).c_str(), &st) == 0 && S_ISREG(st.st_mode) &&
                   st.st_size > 0;
        };
        nv.gsp_ga10x |= has("gsp_ga10x.bin") && has("ucodes_ga10x.bin");
        nv.gsp_tu10x |= has("gsp_tu10x.bin") && has("ucodes_tu10x.bin");
    }
    const bool plain = !f.record.empty() && std::all_of(f.record.begin(), f.record.end(), [](char ch) {
        return (ch >= 'a' && ch <= 'z') || ch == '-';
    });
    if (f.asked == "basic") {
        nv.refused = "basic-display-asked";
    } else if (f.record.empty()) {
        nv.refused = "no-record-check";
    } else if (!plain) {
        nv.refused = "record-unknown";
    } else if (f.record != "clear") {
        nv.refused = f.record;
    }
    return nv;
}

NvidiaRecovery RecoverFromNvidia(const std::vector<Device>& devices, const gfx::FirmwareFb& fb,
                                 const std::string& slot) {
    if (slot.empty() || !fb.device || fb.pci != slot) return NvidiaRecovery::kRestart;
    bool seen = false;
    for (const auto& d : devices) {
        if (d.pci_slot != slot) continue;
        // A card or a render node on the controller is a driver that has it, whatever sysfs calls it.
        if (d.source != "pci" || !d.driver.empty()) return NvidiaRecovery::kRestart;
        seen = true;
    }
    return seen ? NvidiaRecovery::kFirmware : NvidiaRecovery::kRestart;
}

int FirmwareDensity(int width, int height) {
    const int longer = std::max(width, height), shorter = std::min(width, height);
    if (shorter < 720) return 120;
    if (longer <= 2048) return 160;
    return longer <= 3200 ? 240 : 320;
}

Result Decide(const std::vector<Device>& devices, const gfx::Firmware& fw, const gfx::FirmwareFb& fb,
              gfx::Stage stage, const gfx::NvidiaDisplay& nv) {
    std::vector<gfx::Card> cards, renders;
    std::vector<gfx::PciFn> pci;
    for (const auto& d : devices) {
        if (d.source == "drm") cards.push_back(ToCard(d));
        if (d.source == "render") renders.push_back(ToCard(d));
        if (d.source == "pci") {
            pci.push_back({.slot = d.pci_slot, .vendor = d.vendor, .device = d.device, .pci_class = d.pci_class,
                           .driver = d.driver});
        }
    }
    const gfx::Mode mode = gfx::ModeOf(fw);
    const gfx::Selection s = gfx::Select(mode, cards, renders, pci, fb, stage, nv);
    char id[16] = "";
    if (s.vendor) snprintf(id, sizeof(id), "%04x:%04x", s.vendor, s.device);
    return {.hal = s.hal, .pci_id = id, .driver = s.driver, .source = s.source, .others = s.others,
            .pci_slot = s.pci, .display_card = s.display_card, .render_node = s.render_node,
            .mode = gfx::ModeName(mode), .dgpu = s.dgpu, .note = s.note, .nvidia = s.nvidia};
}

std::string NoDisplayLine(const std::vector<Device>& devices, const std::string& others, const std::string& dgpu,
                          const std::string& note) {
    // A kernel log record holds about 1000 characters: name at most 8 controllers.
    constexpr size_t kMaxNamed = 8;
    std::vector<std::string> found;
    size_t more = 0;
    for (const auto& d : devices) {
        if (d.source != "pci") continue;
        if (found.size() == kMaxNamed) {
            more++;
            continue;
        }
        char id[16];
        snprintf(id, sizeof(id), "%04x:%04x", d.vendor, d.device);
        found.push_back(std::string(id) + (d.driver.empty() ? " (no driver)" : " (driver " + d.driver + ")"));
    }
    auto dash = [](const std::string& s) { return s.empty() ? std::string("-") : s; };
    return "No usable GPU: this system draws only on AMD Radeon (amdgpu) and virtio GPUs, or on the picture the "
           "firmware left on the screen, and found none it can use. Nothing will be drawn on the screen. Display "
           "controllers: " +
           (found.empty() ? std::string("none") : android::base::Join(found, ", ")) +
           (more ? " and " + std::to_string(more) + " more" : "") + ". others=" + dash(others) + " dgpu=" + dash(dgpu) +
           " note=" + dash(note);
}

}  // namespace anybook::gpu_probe
