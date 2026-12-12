// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Host test of ReadOutputs() in kms.cpp (ANAL-551): the code that asks a card for its display outputs, run against
// a stand-in for the kernel. The linker hands every ioctl() of this program to the model below
// (-Wl,--wrap=ioctl); the node that is opened is /dev/null, so no GPU is touched. Each case also goes through
// Select() as a Radeon beside a card with the firmware's picture, to show what the answer does to the decision.
// tests/graphics/kms-read-test.sh builds and runs it.

#include "gpu_probe.h"

#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <string>
#include <vector>

#include <drm/drm.h>
#include <drm/drm_mode.h>

namespace gp = anybook::gpu_probe;
namespace gfx = openbook::gfx;

namespace {

// One connector of the model card. connection: 1 connected, 2 disconnected, 3 unknown.
struct Conn {
    uint32_t id, type, type_id, connection;
};

// The model card. totals[n] is how many connectors exist at the n-th GETRESOURCES call (the last value repeats);
// the list is the first that-many of `conns`.
struct Model {
    std::vector<Conn> conns;
    std::vector<uint32_t> totals;
    int resources_errno = 0;  // GETRESOURCES fails with this
    uint32_t gone = 0;        // GETCONNECTOR of this ID fails: it went away after it was listed
    int resources_calls = 0;
    std::vector<uint32_t> asked;
} model;

int Resources(drm_mode_card_res* res) {
    const size_t call = model.resources_calls++;
    if (model.resources_errno) {
        errno = model.resources_errno;
        return -1;
    }
    const uint32_t total = model.totals[call < model.totals.size() ? call : model.totals.size() - 1];
    // As drm_mode_getresources() does it: the IDs there is room for, and the real count.
    auto* ids = reinterpret_cast<uint32_t*>(static_cast<uintptr_t>(res->connector_id_ptr));
    for (uint32_t i = 0; i < total && i < res->count_connectors; i++) ids[i] = model.conns[i].id;
    res->count_connectors = total;
    return 0;
}

int Connector(drm_mode_get_connector* c) {
    model.asked.push_back(c->connector_id);
    for (const Conn& k : model.conns) {
        if (k.id != c->connector_id || k.id == model.gone) continue;
        c->connector_type = k.type;
        c->connector_type_id = k.type_id;
        c->connection = k.connection;
        return 0;
    }
    errno = ENOENT;
    return -1;
}

int failures = 0;

void Expect(const char* name, const char* what, const std::string& got, const std::string& want) {
    if (got == want) return;
    failures++;
    printf("    FAIL %s: %s is \"%s\", expected \"%s\"\n", name, what, got.c_str(), want.c_str());
}

const char* StateName(gfx::Outputs o) {
    switch (o) {
        case gfx::Outputs::kStored: return "stored";
        case gfx::Outputs::kRead: return "read";
        case gfx::Outputs::kNoKms: return "no-kms";
        case gfx::Outputs::kFailed: return "failed";
    }
    return "?";
}

struct Want {
    const char* state;
    const char* displays;  // DP-1:disconnected,DP-2:connected
    const char* error;
    int resources_calls;
    const char* hal;
    const char* note;
};

void Run(const char* name, const Model& m, const Want& want, const char* node = "/dev/null") {
    model = m;
    const gp::OutputsRead r = gp::ReadOutputs(node);
    std::string displays;
    for (const auto& d : r.displays) displays += (displays.empty() ? "" : ",") + d.name + ":" + d.status;

    // A Ryzen desktop: the Radeon in the processor, driven by amdgpu, and an NVIDIA card no driver holds, with the
    // firmware's picture on it.
    gfx::Card card;
    card.node = "card0";
    card.driver = "amdgpu";
    card.pci = "0000:0b:00.0";
    card.vendor = 0x1002;
    card.device = 0x164e;
    card.pci_class = 0x030000;
    card.outputs = r.state;
    card.displays = r.displays;
    card.read_error = r.error;
    gfx::FirmwareFb fb;
    fb.device = true;
    fb.pci = "0000:01:00.0";
    const gfx::Selection s = gfx::Select(gfx::Mode::kUnknown, {card}, {},
                                         {{"0000:0b:00.0", 0x1002, 0x164e, 0x030000, "amdgpu"},
                                          {"0000:01:00.0", 0x10de, 0x2684, 0x030000, ""}},
                                         fb, gfx::Stage::kChecked);

    const int before = failures;
    Expect(name, "state", StateName(r.state), want.state);
    Expect(name, "displays", displays, want.displays);
    Expect(name, "error", r.error, want.error);
    Expect(name, "GETRESOURCES calls", std::to_string(model.resources_calls), std::to_string(want.resources_calls));
    Expect(name, "hal", s.hal, want.hal);
    Expect(name, "note", s.note, want.note);
    if (failures == before) {
        printf("    ok   %s (%s, %s%s; hal=%s note=%s)\n", name, StateName(r.state),
               displays.empty() ? "no outputs" : displays.c_str(), r.error.empty() ? "" : (" " + r.error).c_str(),
               s.hal.c_str(), s.note.empty() ? "-" : s.note.c_str());
    }
}

}  // namespace

extern "C" int __wrap_ioctl(int, unsigned long request, ...) {
    va_list args;
    va_start(args, request);
    void* arg = va_arg(args, void*);
    va_end(args);
    if (request == DRM_IOCTL_MODE_GETRESOURCES) return Resources(static_cast<drm_mode_card_res*>(arg));
    if (request == DRM_IOCTL_MODE_GETCONNECTOR) return Connector(static_cast<drm_mode_get_connector*>(arg));
    errno = EINVAL;
    return -1;
}

int main() {
    const uint32_t kDp = DRM_MODE_CONNECTOR_DisplayPort, kHdmi = DRM_MODE_CONNECTOR_HDMIA;
    const Conn dp1_off = {11, kDp, 1, 2}, hdmi_off = {12, kHdmi, 1, 2}, hdmi_on = {12, kHdmi, 1, 1};
    const Conn dp2_on = {13, kDp, 2, 1}, dp3_off = {14, kDp, 3, 2}, dp4_off = {15, kDp, 4, 2};

    Run("nothing-connected", {.conns = {dp1_off, hdmi_off}, .totals = {2}},
        {"read", "DP-1:disconnected,HDMI-A-1:disconnected", "", 2, "efifb", "no-monitor-on-amdgpu"});
    Run("one-connected", {.conns = {dp1_off, hdmi_on}, .totals = {2}},
        {"read", "DP-1:disconnected,HDMI-A-1:connected", "", 2, "amdgpu", ""});
    // The list grew between the count and the list, and the new output has the monitor: all of it is read.
    Run("list-grew", {.conns = {dp1_off, hdmi_off, dp2_on}, .totals = {2, 3}},
        {"read", "DP-1:disconnected,HDMI-A-1:disconnected,DP-2:connected", "", 3, "amdgpu", ""});
    Run("list-grew-nothing-connected", {.conns = {dp1_off, hdmi_off, dp3_off}, .totals = {2, 3}},
        {"read", "DP-1:disconnected,HDMI-A-1:disconnected,DP-3:disconnected", "", 3, "efifb", "no-monitor-on-amdgpu"});
    // It grows with every call: no part of it is taken for the whole, and the supported GPU stays.
    Run("list-keeps-growing", {.conns = {dp1_off, hdmi_off, dp3_off, dp4_off, dp2_on}, .totals = {1, 2, 3, 4, 5}},
        {"failed", "", "resources-changed", 4, "amdgpu", "outputs-not-read"});
    Run("list-shrank", {.conns = {dp1_off, hdmi_off}, .totals = {2, 1}},
        {"read", "DP-1:disconnected", "", 2, "efifb", "no-monitor-on-amdgpu"});
    Run("no-outputs", {.conns = {}, .totals = {0}}, {"read", "", "", 1, "efifb", "no-outputs-on-amdgpu"});
    Run("no-kms", {.resources_errno = EOPNOTSUPP}, {"no-kms", "", "", 1, "efifb", "no-outputs-on-amdgpu"});
    Run("not-permitted", {.resources_errno = EACCES},
        {"failed", "", "resources-13", 1, "amdgpu", "outputs-not-read"});
    Run("output-went-away", {.conns = {dp1_off, hdmi_off}, .totals = {2}, .gone = 12},
        {"failed", "", "connector-2", 2, "amdgpu", "outputs-not-read"});
    Run("state-unknown", {.conns = {dp1_off, {12, kHdmi, 1, 3}}, .totals = {2}},
        {"read", "DP-1:disconnected,HDMI-A-1:unknown", "", 2, "amdgpu", "output-state-unknown"});
    Run("writeback-not-counted", {.conns = {dp1_off, {16, DRM_MODE_CONNECTOR_WRITEBACK, 1, 1}}, .totals = {2}},
        {"read", "DP-1:disconnected", "", 2, "efifb", "no-monitor-on-amdgpu"});
    Run("no-such-card", {.conns = {dp1_off}, .totals = {1}}, {"failed", "", "open-2", 0, "amdgpu", "outputs-not-read"},
        "/nonexistent/card9");

    if (failures) {
        printf("    %d failure(s)\n", failures);
        return 1;
    }
    return 0;
}
