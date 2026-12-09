// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// ReadKms(): what a KMS card says about itself, for the check of the firmware's framebuffer (gpu_probe.h,
// ANAL-546). Plain DRM ioctls, so the probe needs no libdrm. The host build, which only decides from captures,
// has no card to read.

#include "gpu_probe.h"

#ifdef __ANDROID__

#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <drm/drm.h>
#include <drm/drm_mode.h>

namespace anybook::gpu_probe {
namespace {

// drmIoctl()'s retry: these calls can be interrupted.
int Ioctl(int fd, unsigned long request, void* arg) {
    int ret;
    do {
        ret = ioctl(fd, request, arg);
    } while (ret == -1 && (errno == EINTR || errno == EAGAIN));
    return ret;
}

}  // namespace

KmsFacts ReadKms(const std::string& node) {
    KmsFacts k;
    // The first opener of a card node is its DRM master until it closes the node. init runs this before any
    // graphics service starts, and the node is closed again below, so the composer finds the card free.
    const int fd = open(node.c_str(), O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        k.error = std::string("open-") + strerror(errno);
        return k;
    }
    auto fail = [&](const char* what) {
        k.error = what;
        close(fd);
        return k;
    };

    char name[64] = "";
    drm_version ver = {};
    ver.name = name;
    ver.name_len = sizeof(name) - 1;
    if (Ioctl(fd, DRM_IOCTL_VERSION, &ver)) return fail("no-version");
    k.driver.assign(name, strnlen(name, sizeof(name)));

    drm_set_client_cap cap = {.capability = DRM_CLIENT_CAP_UNIVERSAL_PLANES, .value = 1};
    if (Ioctl(fd, DRM_IOCTL_SET_CLIENT_CAP, &cap)) return fail("no-universal-planes");

    uint32_t crtcs[8], connectors[8], encoders[8];
    drm_mode_card_res res = {};
    res.count_crtcs = res.count_connectors = res.count_encoders = 8;
    res.crtc_id_ptr = reinterpret_cast<uintptr_t>(crtcs);
    res.connector_id_ptr = reinterpret_cast<uintptr_t>(connectors);
    res.encoder_id_ptr = reinterpret_cast<uintptr_t>(encoders);
    if (Ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res)) return fail("no-resources");
    k.crtcs = res.count_crtcs;
    k.connectors = res.count_connectors;
    if (k.crtcs != 1 || k.connectors != 1) {
        close(fd);
        return k;
    }

    // Without room for modes the call probes the connector and returns the counts; the second call fetches them.
    drm_mode_get_connector conn = {};
    conn.connector_id = connectors[0];
    if (Ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &conn)) return fail("no-connector");
    drm_mode_modeinfo modes[32];
    const uint32_t count = conn.count_modes < 32 ? conn.count_modes : 32;
    if (count) {
        conn = {};
        conn.connector_id = connectors[0];
        conn.count_modes = count;
        conn.modes_ptr = reinterpret_cast<uintptr_t>(modes);
        if (Ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &conn)) return fail("no-connector");
        k.width = modes[0].hdisplay;
        k.height = modes[0].vdisplay;
    }
    k.modes = count;
    k.connected = conn.connection == 1;  // DRM_MODE_CONNECTED

    uint32_t planes[8];
    drm_mode_get_plane_res pres = {};
    pres.count_planes = 8;
    pres.plane_id_ptr = reinterpret_cast<uintptr_t>(planes);
    if (Ioctl(fd, DRM_IOCTL_MODE_GETPLANERESOURCES, &pres) || pres.count_planes < 1) return fail("no-plane");
    uint32_t formats[64];
    drm_mode_get_plane plane = {};
    plane.plane_id = planes[0];
    plane.count_format_types = 64;
    plane.format_type_ptr = reinterpret_cast<uintptr_t>(formats);
    if (Ioctl(fd, DRM_IOCTL_MODE_GETPLANE, &plane)) return fail("no-plane");
    for (uint32_t i = 0; i < plane.count_format_types && i < 64; i++) k.formats.push_back(formats[i]);

    close(fd);
    return k;
}

}  // namespace anybook::gpu_probe

#else

namespace anybook::gpu_probe {

KmsFacts ReadKms(const std::string&) {
    KmsFacts k;
    k.error = "not-read-on-the-host";
    return k;
}

}  // namespace anybook::gpu_probe

#endif
