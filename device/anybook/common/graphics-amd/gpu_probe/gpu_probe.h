// Copyright (C) 2026 The AnyBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Picks the graphics HAL family for this boot from the GPUs in sysfs: amdgpu on AMD hardware,
// virtio (gfxstream/virgl, configured by the VM product) on virtio-gpu, efifb (the firmware's framebuffer, a
// basic software-rendered desktop, ANAL-546) on a PC with neither, none otherwise. On a laptop with an
// ASUS MUX it follows the panel (ANAL-246, docs/nvidia-graphics-modes.md §3): the GPU whose card has the
// connected internal panel wins, and nouveau's card only in Ultimate. On a PC with more than one graphics card it
// follows the screen (ANAL-551): once the drivers have loaded, --pin asks the cards OpenBook drives what is
// connected and decides again, and a PC whose monitor is on a card nothing here drives gets the firmware's
// framebuffer. The decision is openbook-gfx-mode's selector (device/anybook/common/gfx-mode/gfx_select.h); this
// file reads and writes its inputs.

#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

#include "gfx_select.h"

namespace anybook::gpu_probe {

// One GPU as sysfs shows it: a DRM card, a render node, or a PCI display controller (class 0x03xxxx).
struct Device {
    std::string source;    // "drm", "render" or "pci"
    std::string node;      // "card0", "renderD128", or the PCI slot for source "pci"
    std::string driver;    // bound kernel driver, empty if none
    std::string pci_slot;  // PCI function behind the device, empty if none
    uint32_t vendor = 0;   // PCI IDs of that function (0 if none)
    uint32_t device = 0;
    uint32_t pci_class = 0;
    std::vector<openbook::gfx::Connector> connectors;  // DRM cards: card1-eDP-1 -> {eDP-1, connected}
    // DRM cards, once --pin has asked the card itself (ReadOutputs below): what it answered.
    openbook::gfx::Outputs outputs = openbook::gfx::Outputs::kStored;
    std::vector<openbook::gfx::Connector> displays;
    std::string read_error;
};

// Reads <sysfs>/class/drm/card* (with their connectors), renderD*, and <sysfs>/bus/pci/devices/*.
std::vector<Device> Collect(const std::string& sysfs);

// One line per device, also the format of the test fixtures (testdata/*.txt):
//   drm card0 driver=amdgpu pci=0000:65:00.0 vendor=0x1002 device=0x150e class=0x038000 conn=eDP-1:connected
//   render renderD128 driver=amdgpu pci=0000:65:00.0 vendor=0x1002 device=0x150e class=0x038000
//   pci 0000:65:00.0 driver=amdgpu vendor=0x1002 device=0x150e class=0x038000
// and the MUX state, when the laptop has one:
//   fw mux=1 dgpu=0
// and the firmware's framebuffer, while the kernel still keeps its device:
//   fb efi-framebuffer.0 pci=0000:00:01.0 console=0
// conn= is what sysfs has stored. A card that was asked for its outputs has kms= as well, the answer:
//   kms=DP-1:disconnected,HDMI-A-1:connected   its display outputs now ("-" for none)
//   kms=none                                   the driver offers no display on this card
//   kms=failed:open-13                         the read failed, with the call and its errno
//   kms=failed:resources-changed               the card's list of outputs kept growing while it was read
std::string Format(const Device& d);
std::optional<Device> Parse(const std::string& line);
std::string FormatFirmware(const openbook::gfx::Firmware& fw);
std::optional<openbook::gfx::Firmware> ParseFirmware(const std::string& line);
std::string FormatFirmwareFb(const openbook::gfx::FirmwareFb& fb);
std::optional<openbook::gfx::FirmwareFb> ParseFirmwareFb(const std::string& line);
// NVIDIA's driver as the display card (ANAL-547), what this image and this boot allow:
//   nv offered=1 ga10x=1 tu10x=0 refused=-
//   nv absent                                  not offered
std::string FormatNvidia(const openbook::gfx::NvidiaDisplay& nv);
std::optional<openbook::gfx::NvidiaDisplay> ParseNvidia(const std::string& line);

struct Result {
    std::string hal;     // "amdgpu", "virtio", "nouveau", "nvidia", "efifb" or "none"
    std::string pci_id;  // "1002:150e" for the chosen GPU, empty for "none"
    std::string driver;  // its bound driver, "unbound" if the PCI device has none yet
    std::string source;  // "drm" (bound DRM card), "pci" (display controller, no card yet) or "firmware" (efifb)
    std::string others;  // other display controllers by vendor, e.g. "nvidia"
    // ANAL-246: where the stack runs.
    std::string pci_slot;      // the chosen GPU's PCI function
    std::string display_card;  // its DRM card (card1), empty before its driver binds
    std::string render_node;   // its render node (renderD128), empty likewise
    std::string mode;          // the MUX state: eco, hybrid, ultimate, invalid, unknown (no MUX)
    std::string dgpu;          // absent, present, display
    std::string note;          // why a fallback was taken, empty if none
    std::string nvidia;        // NVIDIA's driver as the display card: "chosen", why not, or empty (gfx_select.h)
};

// The KMS card and render node of the PCI function SLOT, as they appear in sysfs and under DEV (/dev/dri), waiting
// up to WAIT_MS for the driver to create both. kms: the card has connectors (a display drm_hwcomposer can drive).
// The wait ends at once for a Radeon that amdgpu has loaded for and not taken: no card will come (PassedOver).
struct Pins {
    std::string card, render;
    bool kms = false;
};
Pins FindPins(const std::string& sysfs, const std::string& dev, const std::string& slot, int wait_ms);
// amdgpu has finished loading (its module reads "live") and the AMD display controller SLOT has no driver: it has
// no firmware for this GPU in the image, or does not know it.
bool PassedOver(const std::string& sysfs, const std::string& slot);

// Bound DRM cards win over PCI devices whose driver has not bound yet; AMD wins over virtio-gpu; with a MUX the
// card that drives the connected panel wins. The firmware's framebuffer comes last. STAGE: gfx_select.h.
Result Decide(const std::vector<Device>& devices, const openbook::gfx::Firmware& fw = {},
              const openbook::gfx::FirmwareFb& fb = {},
              openbook::gfx::Stage stage = openbook::gfx::Stage::kEarly,
              const openbook::gfx::NvidiaDisplay& nv = {});

// A DRM card OpenBook renders on and shows a desktop from: amdgpu's or virtio-gpu's (gfx_select.h).
bool CanDrive(const Device& d);

// --pin, once the driver of the GPU chosen at early-init (its PCI function SLOT) has had its turn (ANAL-551):
// whether deciding again can change anything. Not in Ultimate, which has its own rule. Otherwise when the
// firmware's framebuffer is still there, which is so only when it is on a display controller that driver did not
// take; when OpenBook drives a second card; or when the chosen GPU has no card. A laptop with one Radeon and its
// panel on it is none of these, and is pinned without another look.
bool NeedsCheck(const std::vector<Device>& devices, const openbook::gfx::Firmware& fw,
                const openbook::gfx::FirmwareFb& fb, const std::string& slot);

// The display outputs of the KMS card NODE (/dev/dri/card0), asked now. sysfs has only what the last look found,
// "unknown" at boot; the kernel looks again when the card's DRM master asks for a connector without room for its
// modes, and the first program to open a card is its master. Writeback outputs are not asked for, so the kernel
// leaves them out. kNoKms: the driver has no modesetting on this card. On the host it only reports that it cannot.
struct OutputsRead {
    openbook::gfx::Outputs state = openbook::gfx::Outputs::kFailed;
    std::vector<openbook::gfx::Connector> displays;
    std::string error;  // kFailed: the call that failed and its errno (open-13), or resources-changed
};
OutputsRead ReadOutputs(const std::string& node);

// hal=efifb, after init loaded the framebuffer's driver (ANAL-546). The decision above only saw the firmware's
// device; the display is used only if all of this holds, and stays hal=none with the reason otherwise.

// The DRM card the framebuffer's driver made (its device is bound to the efi-framebuffer driver) with its node under
// DEV, waiting up to WAIT_MS for both. Empty if there is none.
std::string FindFirmwareCard(const std::string& sysfs, const std::string& dev, int wait_ms);

// What a KMS card says about itself, read with ReadKms(): the connector's state and first mode, and the pixel
// formats of the primary plane.
struct KmsFacts {
    std::string error;  // why the card could not be read, empty if it was
    std::string driver;
    int crtcs = 0, connectors = 0;
    bool connected = false;
    int modes = 0, width = 0, height = 0;
    std::vector<uint32_t> formats;  // DRM fourccs
};
KmsFacts ReadKms(const std::string& node);  // opens NODE; on the host it only reports that it cannot
// Why Android cannot draw on that card, empty if it can: one connected output with a mode, and ABGR8888, the
// format SurfaceFlinger composes in, on the plane.
std::string CheckFirmwareKms(const KmsFacts& k);
// The display density for a WIDTH x HEIGHT firmware mode. The firmware's framebuffer tells no physical size, so
// the density follows the pixels: 160 up to 2048 on the long side, 240 up to 3200, 320 beyond; and 120 below 720
// on the short side, where 160 would leave the desktop too little room.
int FirmwareDensity(int width, int height);

// NVIDIA's driver as the display card (ANAL-547, gfx_select.h's NvidiaDisplay).

// What the probe reads about it on the device.
struct NvidiaFacts {
    bool offered = false;  // ro.vendor.openbook.gfx.nvidia_display=1: this image takes the path
    std::string firmware;  // where NVIDIA's GSP firmware is, one directory per driver version: /vendor/firmware/nvidia
                           // (per family gsp_<family>.bin and ucodes_<family>.bin; a family counts with both)
    std::string record;    // vendor.openbook.gfx.nvidia_display: what `openbook-gfx-mode nvidia-display check` found
    std::string asked;     // ro.boot.openbook.display: the stick's "basic display" entry sets basic
};
// What the selector is told. A boot may try only when the record says clear. No answer, because the check did not
// run, refuses as no-record-check; the entry refuses as basic-display-asked; anything else refuses in the record's
// own word (tried-and-failed, record-unreadable, no-record-store), or as record-unknown if it is not a plain word.
openbook::gfx::NvidiaDisplay NvidiaInputs(const NvidiaFacts& f);

// `--pin` with hal=nvidia, after init loaded NVIDIA's driver. The same facts as ReadKms() from a card with several
// outputs and planes: whether any output is connected, the first mode of the first connected output that has one,
// and the formats of the primary planes together.
KmsFacts ReadCardKms(const std::string& node);  // opens NODE; on the host it only reports that it cannot
// Why Android cannot draw on that card, empty if it can: NVIDIA's DRM driver, a connected output with a mode, and
// on a primary plane one of the four 32-bit RGB formats the composer's copy mode writes.
std::string CheckNvidiaKms(const KmsFacts& k);

// After an attempt that ended without such a card: what is left for this boot.
//   kFirmware  no driver has the controller SLOT, and the firmware's framebuffer is still there and on it: the
//              boot goes on on the firmware's picture
//   kRestart   anything else: the picture is gone or nobody can say whose it is, and only a restart brings the
//              basic display
enum class NvidiaRecovery { kFirmware, kRestart };
NvidiaRecovery RecoverFromNvidia(const std::vector<Device>& devices, const openbook::gfx::FirmwareFb& fb,
                                 const std::string& slot);

// hal=none in one plain line, for the kernel log and logcat: that nothing will be drawn, and what was found. It
// names the display controllers among DEVICES by PCI ID and bound driver, then the decision's OTHERS, DGPU and NOTE
// (vendor.anybook.gpu.*), "-" for an empty one. The note also tells why the firmware's screen was not used.
std::string NoDisplayLine(const std::vector<Device>& devices, const std::string& others, const std::string& dgpu,
                          const std::string& note);

}  // namespace anybook::gpu_probe
