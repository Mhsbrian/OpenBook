// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Host test of ReadCardKms() in kms.cpp (ANAL-547): the code that asks the card NVIDIA's driver made for its
// outputs, modes and plane formats, run against a stand-in for the kernel, and of what CheckNvidiaKms() makes of
// the answer. ReadKms(), the same read for the firmware's framebuffer, gets the cases its lists need. The linker hands every ioctl() of this program to the model below (-Wl,--wrap=ioctl); the node that
// is opened is /dev/null, so no GPU is touched. The model answers as the kernel does: a list of IDs or properties
// is copied only as far as there is room, a connector's modes and a plane's formats only if all of them fit
// (drm_mode_getconnector(), drm_mode_getplane()), and the real count always comes back.
// tests/graphics/kms-read-test.sh builds and runs it. No NVIDIA card has answered these calls for this test.

#include "gpu_probe.h"

#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

#include <drm/drm.h>
#include <drm/drm_mode.h>

namespace gp = anybook::gpu_probe;

namespace {

constexpr uint32_t kAb24 = 0x34324241, kXr24 = 0x34325258, kAr24 = 0x34325241, kRg16 = 0x36314752;
constexpr uint32_t kTypeProp = 900;  // the planes' "type" property; other properties are 901, 902

struct Conn {
    uint32_t id, connection;                 // 1 connected, 2 disconnected, 3 unknown
    std::vector<std::pair<int, int>> modes;  // width x height, the preferred one first
};
struct Plane {
    uint32_t id;
    int type;  // 0 overlay, 1 primary, 2 cursor, -1: the plane has no "type" property
    std::vector<uint32_t> formats;
};
struct Model {
    std::string driver = "nvidia-drm";
    int crtcs = 4;
    std::vector<Conn> conns;
    std::vector<Plane> planes;
    unsigned long fails = 0;  // this request fails with EIO
    // How many of its modes a connector has at its 1st, 2nd, ... GETCONNECTOR (the last entry from then on); empty:
    // all of them, always. A list that changes between the count and the read.
    std::vector<size_t> mode_counts;
    int unplugged_from = -1;  // from this GETCONNECTOR on, every output is disconnected and has no modes
    bool stale_modes = false;  // ... but still lists the modes it had
    std::vector<size_t> format_counts;  // the same for a plane's formats, by GETPLANE
    int calls = 0;
    int connector_calls = 0;
    int plane_calls = 0;
} model;

template <typename T>
void CopyList(uint64_t ptr, uint32_t room, const std::vector<T>& list) {
    auto* out = reinterpret_cast<T*>(static_cast<uintptr_t>(ptr));
    for (uint32_t i = 0; i < list.size() && i < room; i++) out[i] = list[i];
}

int Answer(unsigned long request, void* arg) {
    model.calls++;
    if (request == model.fails) {
        errno = EIO;
        return -1;
    }
    if (request == DRM_IOCTL_VERSION) {
        auto* v = static_cast<drm_version*>(arg);
        if (v->name && v->name_len) snprintf(v->name, v->name_len + 1, "%s", model.driver.c_str());
        v->name_len = model.driver.size();
        return 0;
    }
    if (request == DRM_IOCTL_SET_CLIENT_CAP) return 0;
    if (request == DRM_IOCTL_MODE_GETRESOURCES) {
        auto* r = static_cast<drm_mode_card_res*>(arg);
        std::vector<uint32_t> crtcs, conns;
        for (int i = 0; i < model.crtcs; i++) crtcs.push_back(40 + i);
        for (const Conn& c : model.conns) conns.push_back(c.id);
        CopyList(r->crtc_id_ptr, r->count_crtcs, crtcs);
        CopyList(r->connector_id_ptr, r->count_connectors, conns);
        r->count_crtcs = crtcs.size();
        r->count_connectors = conns.size();
        r->count_encoders = r->count_fbs = 0;
        return 0;
    }
    if (request == DRM_IOCTL_MODE_GETCONNECTOR) {
        auto* c = static_cast<drm_mode_get_connector*>(arg);
        for (const Conn& k : model.conns) {
            if (k.id != c->connector_id) continue;
            const int call = model.connector_calls++;
            const bool unplugged = model.unplugged_from >= 0 && call >= model.unplugged_from;
            size_t count = k.modes.size();
            if (!model.mode_counts.empty()) {
                const size_t at = static_cast<size_t>(call) < model.mode_counts.size() ? call : model.mode_counts.size() - 1;
                if (model.mode_counts[at] < count) count = model.mode_counts[at];
            }
            if (unplugged && !model.stale_modes) count = 0;
            auto* out = reinterpret_cast<drm_mode_modeinfo*>(static_cast<uintptr_t>(c->modes_ptr));
            // All of them or none: with less room than modes the kernel copies nothing.
            for (size_t i = 0; c->count_modes >= count && i < count; i++) {
                out[i] = {};
                out[i].hdisplay = k.modes[i].first;
                out[i].vdisplay = k.modes[i].second;
            }
            c->count_modes = count;
            c->connection = unplugged ? 2 : k.connection;
            c->connector_type = DRM_MODE_CONNECTOR_DisplayPort;
            c->connector_type_id = k.id;
            return 0;
        }
        errno = ENOENT;
        return -1;
    }
    if (request == DRM_IOCTL_MODE_GETPLANERESOURCES) {
        auto* r = static_cast<drm_mode_get_plane_res*>(arg);
        std::vector<uint32_t> ids;
        for (const Plane& p : model.planes) ids.push_back(p.id);
        CopyList(r->plane_id_ptr, r->count_planes, ids);
        r->count_planes = ids.size();
        return 0;
    }
    if (request == DRM_IOCTL_MODE_GETPLANE) {
        auto* g = static_cast<drm_mode_get_plane*>(arg);
        for (const Plane& p : model.planes) {
            if (p.id != g->plane_id) continue;
            const size_t call = model.plane_calls++;
            size_t count = p.formats.size();
            if (!model.format_counts.empty()) {
                const size_t at = call < model.format_counts.size() ? call : model.format_counts.size() - 1;
                if (model.format_counts[at] < count) count = model.format_counts[at];
            }
            // All of them or none, as with modes.
            if (g->count_format_types >= count) CopyList(g->format_type_ptr, count, p.formats);
            g->count_format_types = count;
            return 0;
        }
        errno = ENOENT;
        return -1;
    }
    if (request == DRM_IOCTL_MODE_OBJ_GETPROPERTIES) {
        auto* g = static_cast<drm_mode_obj_get_properties*>(arg);
        for (const Plane& p : model.planes) {
            if (p.id != g->obj_id || g->obj_type != DRM_MODE_OBJECT_PLANE) continue;
            std::vector<uint32_t> ids = {901, 902};
            std::vector<uint64_t> values = {7, 1};  // a 1 that is not the type's
            if (p.type >= 0) {
                ids.insert(ids.begin() + 1, kTypeProp);
                values.insert(values.begin() + 1, p.type);
            }
            CopyList(g->props_ptr, g->count_props, ids);
            CopyList(g->prop_values_ptr, g->count_props, values);
            g->count_props = ids.size();
            return 0;
        }
        errno = ENOENT;
        return -1;
    }
    if (request == DRM_IOCTL_MODE_GETPROPERTY) {
        auto* g = static_cast<drm_mode_get_property*>(arg);
        const char* name = g->prop_id == kTypeProp ? "type" : g->prop_id == 901 ? "rotation" : "typewriter";
        memset(g->name, 0, sizeof(g->name));
        snprintf(g->name, sizeof(g->name), "%s", name);
        return 0;
    }
    errno = EINVAL;
    return -1;
}

int failures = 0;

std::string Facts(const gp::KmsFacts& k);

// "connected 3840x2160 modes=2 crtcs=4 outputs=4 formats=3" or "error=...", then what CheckNvidiaKms() says.
void Run(const char* name, const Model& m, const std::string& want_facts, const std::string& want_check) {
    model = m;
    const gp::KmsFacts k = gp::ReadCardKms("/dev/null");
    const std::string facts = Facts(k);
    const std::string check = gp::CheckNvidiaKms(k);
    const bool ok = facts == want_facts && check == want_check;
    if (!ok) failures++;
    auto word = [](const std::string& c) { return c.empty() ? "passes" : c.c_str(); };
    printf("    %s %s (%s; check: %s)\n", ok ? "ok  " : "FAIL", name, facts.c_str(), word(check));
    if (!ok) printf("         expected (%s; check: %s)\n", want_facts.c_str(), word(want_check));
}

// The same for ReadKms(), the read of the firmware's framebuffer: one CRTC, one output, its first plane.
void RunFirmware(const char* name, const Model& m, const std::string& want_facts) {
    model = m;
    const std::string facts = Facts(gp::ReadKms("/dev/null"));
    const bool ok = facts == want_facts;
    if (!ok) failures++;
    printf("    %s firmware-fb-%s (%s)\n", ok ? "ok  " : "FAIL", name, facts.c_str());
    if (!ok) printf("         expected (%s)\n", want_facts.c_str());
}

std::string Facts(const gp::KmsFacts& k) {
    std::string facts;
    if (!k.error.empty()) {
        facts = "error=" + k.error;
    } else {
        facts = std::string(k.connected ? "connected" : "not-connected") + " " + std::to_string(k.width) + "x" +
                std::to_string(k.height) + " modes=" + std::to_string(k.modes) + " crtcs=" + std::to_string(k.crtcs) +
                " outputs=" + std::to_string(k.connectors) + " formats=" + std::to_string(k.formats.size());
    }
    return facts;
}

}  // namespace

extern "C" int __wrap_ioctl(int, unsigned long request, ...) {
    va_list args;
    va_start(args, request);
    void* arg = va_arg(args, void*);
    va_end(args);
    return Answer(request, arg);
}

int main() {
    // A graphics card with four heads: per head a primary, a cursor and an overlay plane.
    std::vector<Plane> planes;
    for (uint32_t head = 0; head < 4; head++) {
        planes.push_back({100 + head * 3, 1, {kXr24, kAr24, kAb24}});
        planes.push_back({101 + head * 3, 2, {kAr24}});
        planes.push_back({102 + head * 3, 0, {kXr24, kAr24, kRg16}});
    }
    const Conn dp1_off = {11, 2, {}}, dp2_4k = {12, 1, {{3840, 2160}, {1920, 1080}}}, dp3_off = {13, 2, {}};
    const Conn hdmi_fhd = {14, 1, {{1920, 1080}}};

    Run("one-monitor", {.conns = {dp1_off, dp2_4k, dp3_off, {14, 2, {}}}, .planes = planes},
        "connected 3840x2160 modes=2 crtcs=4 outputs=4 formats=3", "");
    Run("two-monitors-the-first-gives-the-size", {.conns = {dp1_off, hdmi_fhd, dp2_4k}, .planes = planes},
        "connected 1920x1080 modes=1 crtcs=4 outputs=3 formats=3", "");
    Run("nothing-connected", {.conns = {dp1_off, dp3_off}, .planes = planes},
        "not-connected 0x0 modes=0 crtcs=4 outputs=2 formats=3", "nvidia-not-connected");
    Run("unknown-is-not-connected", {.conns = {{11, 3, {{1024, 768}}}}, .planes = planes},
        "not-connected 0x0 modes=0 crtcs=4 outputs=1 formats=3", "nvidia-not-connected");
    Run("connected-without-a-mode", {.conns = {{11, 1, {}}}, .planes = planes},
        "connected 0x0 modes=0 crtcs=4 outputs=1 formats=3", "nvidia-no-mode");
    Run("the-second-connected-output-has-the-mode", {.conns = {{11, 1, {}}, hdmi_fhd}, .planes = planes},
        "connected 1920x1080 modes=1 crtcs=4 outputs=2 formats=3", "");
    Run("no-outputs", {.conns = {}, .planes = planes}, "not-connected 0x0 modes=0 crtcs=4 outputs=0 formats=3",
        "nvidia-not-connected");
    Run("no-crtc", {.crtcs = 0, .conns = {dp2_4k}, .planes = planes},
        "connected 3840x2160 modes=2 crtcs=0 outputs=1 formats=3", "nvidia-no-crtc");

    // Only a cursor or an overlay plane has a 32-bit RGB format: the frame goes on a primary plane.
    Run("rgb32-on-the-cursor-plane-only",
        {.conns = {dp2_4k}, .planes = {{100, 1, {kRg16}}, {101, 2, {kAr24}}, {102, 0, {kXr24, kAb24}}}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=1", "nvidia-no-rgb32");
    Run("no-plane-says-its-type", {.conns = {dp2_4k}, .planes = {{100, -1, {kAb24}}, {101, -1, {kAr24}}}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=0", "nvidia-no-rgb32");
    Run("no-planes", {.conns = {dp2_4k}, .planes = {}}, "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=0",
        "nvidia-no-rgb32");
    Run("xrgb-is-enough", {.conns = {dp2_4k}, .planes = {{100, 1, {kRg16, kXr24}}}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=2", "");
    // A plane's formats changed between the count and the read: what came is not taken for its formats.
    Run("formats-grew", {.conns = {dp2_4k}, .planes = {{100, 1, {kXr24, kAr24, kAb24}}}, .format_counts = {1, 3}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=0", "nvidia-no-rgb32");
    Run("formats-shrank", {.conns = {dp2_4k}, .planes = {{100, 1, {kXr24, kAr24, kAb24}}}, .format_counts = {3, 1}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=0", "nvidia-no-rgb32");
    // The first plane without a type must not hide the others.
    Run("a-primary-plane-after-one-without-a-type",
        {.conns = {dp2_4k}, .planes = {{100, -1, {kRg16}}, {101, 2, {kAr24}}, {102, 1, {kAb24}}}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=1", "");

    // Long lists are read whole: the only connected output is the 12th, the only primary plane the 30th.
    Model big;
    for (uint32_t i = 0; i < 11; i++) big.conns.push_back({20 + i, 2, {}});
    big.conns.push_back({60, 1, {{2560, 1440}}});
    for (uint32_t i = 0; i < 29; i++) big.planes.push_back({200 + i, i % 2 ? 2 : 0, {kRg16}});
    big.planes.push_back({300, 1, {kAb24}});
    big.crtcs = 12;
    Run("long-lists", big, "connected 2560x1440 modes=1 crtcs=12 outputs=12 formats=1", "");
    // A long mode list is read whole: the kernel gives no part of one.
    Conn many = {11, 1, {}};
    for (int i = 0; i < 100; i++) many.modes.push_back({3840 - i, 2160});
    Run("a-hundred-modes", {.conns = {many}, .planes = planes},
        "connected 3840x2160 modes=100 crtcs=4 outputs=1 formats=3", "");
    // The mode list changes between the count and the read. It grew: the kernel copied nothing into the room of the
    // old count, and the list is asked for again.
    Run("mode-list-grew", {.conns = {many}, .planes = planes, .mode_counts = {1, 2}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=3", "");
    Run("mode-list-grew-twice", {.conns = {many}, .planes = planes, .mode_counts = {1, 70, 100}},
        "connected 3840x2160 modes=100 crtcs=4 outputs=1 formats=3", "");
    // It grows with every call: nothing was ever copied, and nothing is taken for a mode.
    Run("mode-list-keeps-growing", {.conns = {many}, .planes = planes, .mode_counts = {1, 2, 3, 4, 5, 6}},
        "error=modes-changed", "nvidia-modes-changed");
    Run("mode-list-shrank", {.conns = {many}, .planes = planes, .mode_counts = {3, 2}},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=3", "");
    Run("unplugged-between-the-count-and-the-read", {.conns = {dp2_4k}, .planes = planes, .unplugged_from = 1},
        "connected 0x0 modes=0 crtcs=4 outputs=1 formats=3", "nvidia-no-mode");
    Run("unplugged-with-its-old-modes-still-listed",
        {.conns = {dp2_4k}, .planes = planes, .unplugged_from = 1, .stale_modes = true},
        "connected 0x0 modes=0 crtcs=4 outputs=1 formats=3", "nvidia-no-mode");
    Conn absurd = {11, 1, {}};
    for (int i = 0; i < 1025; i++) absurd.modes.push_back({1920, 1080});
    Run("more-modes-than-any-monitor-has", {.conns = {absurd}, .planes = planes}, "error=too-many-modes",
        "nvidia-too-many-modes");

    Run("another-driver", {.driver = "simpledrm", .conns = {dp2_4k}, .planes = planes},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=3", "nvidia-other-driver");
    for (const auto& [request, error] : std::vector<std::pair<unsigned long, const char*>>{
                 {DRM_IOCTL_VERSION, "no-version"},
                 {DRM_IOCTL_SET_CLIENT_CAP, "no-universal-planes"},
                 {DRM_IOCTL_MODE_GETRESOURCES, "no-resources"},
                 {DRM_IOCTL_MODE_GETCONNECTOR, "no-connector"},
                 {DRM_IOCTL_MODE_GETPLANERESOURCES, "no-plane"},
                 {DRM_IOCTL_MODE_GETPLANE, "no-plane"}}) {
        Run(error, {.conns = {dp2_4k}, .planes = planes, .fails = request}, std::string("error=") + error,
            std::string("nvidia-") + error);
    }
    // A plane whose properties cannot be read is not a primary plane; the others still count.
    Run("properties-not-readable", {.conns = {dp2_4k}, .planes = planes, .fails = DRM_IOCTL_MODE_OBJ_GETPROPERTIES},
        "connected 3840x2160 modes=2 crtcs=4 outputs=1 formats=0", "nvidia-no-rgb32");

    // ReadKms(): the firmware's framebuffer as a card. The same rules for its mode list and its plane's formats.
    const Conn panel = {31, 1, {{2880, 1800}}};
    const std::vector<Plane> one_plane = {{100, 1, {kXr24, kAr24}}};
    RunFirmware("one-mode", {.driver = "efidrm", .crtcs = 1, .conns = {panel}, .planes = one_plane},
                "connected 2880x1800 modes=1 crtcs=1 outputs=1 formats=2");
    RunFirmware("a-hundred-modes", {.driver = "efidrm", .crtcs = 1, .conns = {many}, .planes = one_plane},
                "connected 3840x2160 modes=100 crtcs=1 outputs=1 formats=2");
    RunFirmware("mode-list-grew",
                {.driver = "efidrm", .crtcs = 1, .conns = {many}, .planes = one_plane, .mode_counts = {1, 2}},
                "connected 3840x2160 modes=2 crtcs=1 outputs=1 formats=2");
    RunFirmware("mode-list-keeps-growing",
                {.driver = "efidrm", .crtcs = 1, .conns = {many}, .planes = one_plane,
                 .mode_counts = {1, 2, 3, 4, 5, 6}},
                "error=modes-changed");
    Plane wide = {100, 1, {}};
    for (uint32_t i = 0; i < 70; i++) wide.formats.push_back(i == 69 ? kXr24 : kRg16 + i);
    RunFirmware("seventy-formats", {.driver = "efidrm", .crtcs = 1, .conns = {panel}, .planes = {wide}},
                "connected 2880x1800 modes=1 crtcs=1 outputs=1 formats=70");
    RunFirmware("two-outputs-are-not-a-firmware-fb",
                {.driver = "efidrm", .crtcs = 1, .conns = {panel, dp1_off}, .planes = one_plane},
                "not-connected 0x0 modes=0 crtcs=1 outputs=2 formats=0");

    if (failures) {
        printf("kms-card-test: %d case(s) failed\n", failures);
        return 1;
    }
    printf("kms-card-test: ok\n");
    return 0;
}
