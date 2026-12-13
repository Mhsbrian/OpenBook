// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Host test of ReadCardKms() in kms.cpp (ANAL-547): the code that asks the card NVIDIA's driver made for its
// outputs, modes and plane formats, run against a stand-in for the kernel, and of what CheckNvidiaKms() makes of
// the answer. The linker hands every ioctl() of this program to the model below (-Wl,--wrap=ioctl); the node that
// is opened is /dev/null, so no GPU is touched. The model answers as the kernel does: a list is copied only as far
// as there is room, a plane's formats only if all of them fit, and the real count always comes back.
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
    int calls = 0;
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
            auto* out = reinterpret_cast<drm_mode_modeinfo*>(static_cast<uintptr_t>(c->modes_ptr));
            for (uint32_t i = 0; i < k.modes.size() && i < c->count_modes; i++) {
                out[i] = {};
                out[i].hdisplay = k.modes[i].first;
                out[i].vdisplay = k.modes[i].second;
            }
            c->count_modes = k.modes.size();
            c->connection = k.connection;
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
            if (g->count_format_types >= p.formats.size()) CopyList(g->format_type_ptr, p.formats.size(), p.formats);
            g->count_format_types = p.formats.size();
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

// "connected 3840x2160 modes=2 crtcs=4 outputs=4 formats=3" or "error=...", then what CheckNvidiaKms() says.
void Run(const char* name, const Model& m, const std::string& want_facts, const std::string& want_check) {
    model = m;
    const gp::KmsFacts k = gp::ReadCardKms("/dev/null");
    std::string facts;
    if (!k.error.empty()) {
        facts = "error=" + k.error;
    } else {
        facts = std::string(k.connected ? "connected" : "not-connected") + " " + std::to_string(k.width) + "x" +
                std::to_string(k.height) + " modes=" + std::to_string(k.modes) + " crtcs=" + std::to_string(k.crtcs) +
                " outputs=" + std::to_string(k.connectors) + " formats=" + std::to_string(k.formats.size());
    }
    const std::string check = gp::CheckNvidiaKms(k);
    const bool ok = facts == want_facts && check == want_check;
    if (!ok) failures++;
    auto word = [](const std::string& c) { return c.empty() ? "passes" : c.c_str(); };
    printf("    %s %s (%s; check: %s)\n", ok ? "ok  " : "FAIL", name, facts.c_str(), word(check));
    if (!ok) printf("         expected (%s; check: %s)\n", want_facts.c_str(), word(want_check));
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
    // A mode list longer than the reader's room still gives the first mode.
    Conn many = {11, 1, {}};
    for (int i = 0; i < 100; i++) many.modes.push_back({3840 - i, 2160});
    Run("a-hundred-modes", {.conns = {many}, .planes = planes},
        "connected 3840x2160 modes=64 crtcs=4 outputs=1 formats=3", "");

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

    if (failures) {
        printf("kms-card-test: %d case(s) failed\n", failures);
        return 1;
    }
    printf("kms-card-test: ok\n");
    return 0;
}
