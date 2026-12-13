// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// ReadKms(): what a KMS card says about itself, for the check of the firmware's framebuffer (gpu_probe.h,
// ANAL-546). ReadOutputs(): what is connected to a card OpenBook drives (ANAL-551). ReadCardKms(): the same facts
// as ReadKms() for a card with several outputs and planes, NVIDIA's (ANAL-547). Plain DRM ioctls, so the probe
// needs no libdrm. The host build, which only decides from captures, has no card to read; the host test of
// ReadOutputs() (kms_read_test.cpp) asks for this code with ANYBOOK_GPU_PROBE_KMS and answers its ioctls itself.

#include "gpu_probe.h"

#if defined(__ANDROID__) || defined(ANYBOOK_GPU_PROBE_KMS)

#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <algorithm>
#include <vector>

#include <drm/drm.h>
#include <drm/drm_mode.h>

namespace anybook::gpu_probe {
namespace {

namespace gfx = openbook::gfx;

// drmIoctl()'s retry: these calls can be interrupted.
int Ioctl(int fd, unsigned long request, void* arg) {
    int ret;
    do {
        ret = ioctl(fd, request, arg);
    } while (ret == -1 && (errno == EINTR || errno == EAGAIN));
    return ret;
}

// A connector's name as the kernel builds it for sysfs: the type's name and the number within that type.
std::string ConnectorName(uint32_t type, uint32_t id) {
    static const char* const kTypes[] = {"Unknown", "VGA",       "DVI-I",  "DVI-D", "DVI-A", "Composite", "SVIDEO",
                                         "LVDS",    "Component", "DIN",    "DP",    "HDMI-A", "HDMI-B",   "TV",
                                         "eDP",     "Virtual",   "DSI",    "DPI",   "Writeback", "SPI",   "USB"};
    const size_t count = sizeof(kTypes) / sizeof(kTypes[0]);
    return std::string(type < count ? kTypes[type] : "Unknown") + "-" + std::to_string(id);
}

// How often a list is asked for before one that keeps growing counts as no answer.
constexpr int kListReads = 4;
// No monitor has this many modes: a count above it is a driver's mistake, and no room is made for it.
constexpr uint32_t kMaxModes = 1024;

// The modes of connector ID, of which the call before said there are COUNT (not 0). Unlike the lists of IDs, the
// kernel copies a connector's modes only when all of them fit (drm_mode_getconnector()), and returns the real count
// either way. So the room is the count of the call before, and an answer that reports more than its room has put
// nothing in it: that is asked again with the new count, and never looked at. *CONN is the last answer, *MODES the
// whole list, empty if the output lost its modes meanwhile. Returns what failed, or null.
const char* ReadModes(int fd, uint32_t id, uint32_t count, drm_mode_get_connector* conn,
                      std::vector<drm_mode_modeinfo>* modes) {
    for (int read = 0; read < kListReads; read++) {
        if (count > kMaxModes) break;
        modes->assign(count, drm_mode_modeinfo{});
        *conn = {};
        conn->connector_id = id;
        conn->count_modes = count;
        conn->modes_ptr = reinterpret_cast<uintptr_t>(modes->data());
        if (Ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, conn)) {
            modes->clear();
            return "no-connector";
        }
        if (conn->count_modes <= count) {
            modes->resize(conn->count_modes);
            return nullptr;
        }
        count = conn->count_modes;
    }
    modes->clear();
    return count > kMaxModes ? "too-many-modes" : "modes-changed";
}

// The formats of plane ID. The kernel copies them as it copies modes, all or none (drm_mode_getplane()): the count
// first, then the list, and a list whose count changed between the two is no answer (*FORMATS empty). False when
// the call fails.
bool ReadFormats(int fd, uint32_t id, std::vector<uint32_t>* formats) {
    formats->clear();
    for (int read = 0; read < 2; read++) {
        drm_mode_get_plane plane = {};
        plane.plane_id = id;
        plane.count_format_types = formats->size();
        plane.format_type_ptr = reinterpret_cast<uintptr_t>(formats->data());
        if (Ioctl(fd, DRM_IOCTL_MODE_GETPLANE, &plane)) {
            formats->clear();
            return false;
        }
        if (read == 0) {
            formats->assign(plane.count_format_types, 0);
        } else if (plane.count_format_types != formats->size()) {
            formats->clear();
        }
    }
    return true;
}

}  // namespace

OutputsRead ReadOutputs(const std::string& node) {
    OutputsRead r;
    // As in ReadKms() below: the first opener is the card's DRM master, which is what makes the kernel look at each
    // output now. The node is closed again before any graphics service starts.
    const int fd = open(node.c_str(), O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        r.error = "open-" + std::to_string(errno);
        return r;
    }
    auto fail = [&](const char* call) {
        r.error = std::string(call) + "-" + std::to_string(errno);
        r.displays.clear();
        close(fd);
        return r;
    };

    // The count first, then the list. DRM_CLIENT_CAP_WRITEBACK_CONNECTORS is not set, so no writeback output is
    // in it. A driver without modesetting on this card answers EOPNOTSUPP: it has no display, which is an answer
    // and not a failure.
    // The kernel copies only as many IDs as there is room for, and returns how many there are. A list that grew
    // since the count (a dock's outputs appearing) is asked for again with that room; a part of the list is never
    // taken for the whole, and one that is still growing after kListReads is not an answer.
    std::vector<uint32_t> ids;
    bool whole = false;
    for (int read = 0; read < kListReads && !whole; read++) {
        drm_mode_card_res res = {};
        res.count_connectors = ids.size();
        res.connector_id_ptr = reinterpret_cast<uintptr_t>(ids.data());
        if (Ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res)) {
            if (errno != EOPNOTSUPP) return fail("resources");
            r.state = gfx::Outputs::kNoKms;
            close(fd);
            return r;
        }
        whole = res.count_connectors <= ids.size();
        ids.resize(res.count_connectors);
    }
    if (!whole) {
        r.error = "resources-changed";
        close(fd);
        return r;
    }
    for (const uint32_t id : ids) {
        // No room for modes: the master's call makes the driver detect the output, and returns its state.
        drm_mode_get_connector conn = {};
        conn.connector_id = id;
        if (Ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &conn)) return fail("connector");
        if (conn.connector_type == DRM_MODE_CONNECTOR_WRITEBACK) continue;
        r.displays.push_back({ConnectorName(conn.connector_type, conn.connector_type_id),
                              conn.connection == 1   ? "connected"  // DRM_MODE_CONNECTED
                              : conn.connection == 2 ? "disconnected"
                                                     : "unknown"});
    }
    r.state = gfx::Outputs::kRead;
    close(fd);
    return r;
}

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
    std::vector<drm_mode_modeinfo> modes;
    if (conn.count_modes) {
        if (const char* error = ReadModes(fd, connectors[0], conn.count_modes, &conn, &modes)) return fail(error);
    }
    if (!modes.empty()) {
        k.width = modes[0].hdisplay;
        k.height = modes[0].vdisplay;
    }
    k.modes = modes.size();
    k.connected = conn.connection == 1;  // DRM_MODE_CONNECTED

    uint32_t planes[8];
    drm_mode_get_plane_res pres = {};
    pres.count_planes = 8;
    pres.plane_id_ptr = reinterpret_cast<uintptr_t>(planes);
    if (Ioctl(fd, DRM_IOCTL_MODE_GETPLANERESOURCES, &pres) || pres.count_planes < 1) return fail("no-plane");
    if (!ReadFormats(fd, planes[0], &k.formats)) return fail("no-plane");

    close(fd);
    return k;
}

namespace {

// Whether PLANE is a primary plane, by its "type" property. *TYPE_PROP remembers the property's ID from one plane to
// the next: every plane of a card has the same one. False when the plane does not say.
bool IsPrimaryPlane(int fd, uint32_t plane, uint32_t* type_prop) {
    std::vector<uint32_t> ids;
    std::vector<uint64_t> values;
    for (int read = 0; read < 2; read++) {
        drm_mode_obj_get_properties get = {};
        get.obj_id = plane;
        get.obj_type = DRM_MODE_OBJECT_PLANE;
        get.count_props = ids.size();
        get.props_ptr = reinterpret_cast<uintptr_t>(ids.data());
        get.prop_values_ptr = reinterpret_cast<uintptr_t>(values.data());
        if (Ioctl(fd, DRM_IOCTL_MODE_OBJ_GETPROPERTIES, &get)) return false;
        if (read == 0) {
            ids.resize(get.count_props);
            values.resize(get.count_props);
        } else if (get.count_props < ids.size()) {
            ids.resize(get.count_props);
        }
    }
    for (size_t i = 0; i < ids.size(); i++) {
        if (!*type_prop) {
            drm_mode_get_property prop = {};
            prop.prop_id = ids[i];
            if (Ioctl(fd, DRM_IOCTL_MODE_GETPROPERTY, &prop)) continue;
            if (strncmp(prop.name, "type", sizeof(prop.name)) != 0) continue;
            *type_prop = ids[i];
        }
        if (ids[i] == *type_prop) return values[i] == 1;  // DRM_PLANE_TYPE_PRIMARY
    }
    return false;
}

}  // namespace

KmsFacts ReadCardKms(const std::string& node) {
    KmsFacts k;
    // As ReadKms(): the first opener is the card's DRM master, so each output is looked at now, and the node is
    // closed again before any graphics service starts.
    const int fd = open(node.c_str(), O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        k.error = std::string("open-") + strerror(errno);
        return k;
    }
    auto fail = [&](const char* what) {
        k = {};
        k.error = what;
        close(fd);
        return k;
    };

    char name[64] = "";
    drm_version ver = {};
    ver.name = name;
    ver.name_len = sizeof(name) - 1;
    if (Ioctl(fd, DRM_IOCTL_VERSION, &ver)) return fail("no-version");
    const std::string driver(name, strnlen(name, sizeof(name)));
    k.driver = driver;

    drm_set_client_cap cap = {.capability = DRM_CLIENT_CAP_UNIVERSAL_PLANES, .value = 1};
    if (Ioctl(fd, DRM_IOCTL_SET_CLIENT_CAP, &cap)) return fail("no-universal-planes");

    // The counts first, then the lists, as in ReadOutputs(): a part of a list is never taken for the whole.
    std::vector<uint32_t> crtcs, connectors;
    bool whole = false;
    for (int read = 0; read < kListReads && !whole; read++) {
        drm_mode_card_res res = {};
        res.count_crtcs = crtcs.size();
        res.crtc_id_ptr = reinterpret_cast<uintptr_t>(crtcs.data());
        res.count_connectors = connectors.size();
        res.connector_id_ptr = reinterpret_cast<uintptr_t>(connectors.data());
        if (Ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res)) return fail("no-resources");
        whole = res.count_crtcs <= crtcs.size() && res.count_connectors <= connectors.size();
        crtcs.resize(res.count_crtcs);
        connectors.resize(res.count_connectors);
    }
    if (!whole) return fail("resources-changed");
    k.crtcs = crtcs.size();
    k.connectors = connectors.size();

    // The first connected output that has a mode gives the size: the composer's choice of an output is its own, and
    // this only asks whether there is one to choose.
    for (const uint32_t id : connectors) {
        drm_mode_get_connector conn = {};
        conn.connector_id = id;
        if (Ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &conn)) return fail("no-connector");
        if (conn.connection != 1) continue;  // DRM_MODE_CONNECTED
        k.connected = true;
        if (k.modes || !conn.count_modes) continue;
        std::vector<drm_mode_modeinfo> modes;
        if (const char* error = ReadModes(fd, id, conn.count_modes, &conn, &modes)) return fail(error);
        if (conn.connection != 1 || modes.empty()) continue;  // unplugged between the calls
        k.modes = modes.size();
        k.width = modes[0].hdisplay;
        k.height = modes[0].vdisplay;
    }

    // The formats of the primary planes, together. A cursor or overlay plane's formats do not count: the composer
    // shows its frame on a primary plane.
    std::vector<uint32_t> planes;
    whole = false;
    for (int read = 0; read < kListReads && !whole; read++) {
        drm_mode_get_plane_res res = {};
        res.count_planes = planes.size();
        res.plane_id_ptr = reinterpret_cast<uintptr_t>(planes.data());
        if (Ioctl(fd, DRM_IOCTL_MODE_GETPLANERESOURCES, &res)) return fail("no-plane");
        whole = res.count_planes <= planes.size();
        planes.resize(res.count_planes);
    }
    if (!whole) return fail("resources-changed");
    uint32_t type_prop = 0;
    for (const uint32_t id : planes) {
        if (!IsPrimaryPlane(fd, id, &type_prop)) continue;
        std::vector<uint32_t> formats;
        if (!ReadFormats(fd, id, &formats)) return fail("no-plane");
        for (const uint32_t f : formats) {
            if (std::find(k.formats.begin(), k.formats.end(), f) == k.formats.end()) k.formats.push_back(f);
        }
    }

    close(fd);
    return k;
}

}  // namespace anybook::gpu_probe

#else

namespace anybook::gpu_probe {

OutputsRead ReadOutputs(const std::string&) {
    OutputsRead r;
    r.error = "not-read-on-the-host";
    return r;
}

KmsFacts ReadKms(const std::string&) {
    KmsFacts k;
    k.error = "not-read-on-the-host";
    return k;
}

KmsFacts ReadCardKms(const std::string&) {
    KmsFacts k;
    k.error = "not-read-on-the-host";
    return k;
}

}  // namespace anybook::gpu_probe

#endif

namespace anybook::gpu_probe {

std::string CheckNvidiaKms(const KmsFacts& k) {
    if (!k.error.empty()) return "nvidia-" + k.error;
    if (k.driver != "nvidia-drm") return "nvidia-other-driver";
    if (k.crtcs < 1) return "nvidia-no-crtc";
    if (!k.connected) return "nvidia-not-connected";
    if (k.modes < 1 || k.width < 1 || k.height < 1) return "nvidia-no-mode";
    // DRM_FORMAT_ABGR8888, XBGR8888, ARGB8888, XRGB8888: what ChooseScanoutFormat() of drm_hwcomposer's copy mode
    // takes for SurfaceFlinger's frame (aosp/patches/external/drm_hwcomposer).
    for (uint32_t f : k.formats) {
        if (f == 0x34324241 || f == 0x34324258 || f == 0x34325241 || f == 0x34325258) return "";
    }
    return "nvidia-no-rgb32";
}

}  // namespace anybook::gpu_probe
