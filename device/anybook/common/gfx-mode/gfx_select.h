// Copyright (C) 2026 The AnyBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The graphics stack for this boot (ANAL-241/246, docs/nvidia-graphics-modes.md §3): which GPU drives the panel,
// read from asus-wmi's MUX and the DRM connectors, never from the requested mode. Shared by anybook_gpu_probe (the
// selector at early-init) and openbook-gfx-mode (its `select` command, for the fixture tests). Plain C++17 with no
// Android libraries, so the same code runs in the host tests, the QEMU guest and the vendor image.

#pragma once

#include <optional>
#include <set>
#include <string>
#include <vector>

namespace openbook::gfx {

enum class Mode { kUnknown, kEco, kHybrid, kUltimate, kInvalid };

const char* ModeName(Mode m);
// Only the three selectable modes parse; anything else is refused.
std::optional<Mode> ParseMode(const std::string& s);

// asus-wmi's two firmware switches, as its sysfs attributes read.
struct Firmware {
    bool present = false;  // both attributes exist and read as 0 or 1
    int mux = -1;          // gpu_mux_mode: 1 Optimus (iGPU drives the panel), 0 dGPU
    int dgpu = -1;         // dgpu_disable: 1 dGPU off
};
Mode ModeOf(const Firmware& fw);
std::string FwString(const Firmware& fw);  // "mux=1,dgpu=0" or "absent"
Firmware ReadFirmware(const std::string& fw_dir);  // /sys/devices/platform/asus-nb-wmi

// One DRM card or render node, and the PCI function behind it.
struct Connector {
    std::string name;    // eDP-1, HDMI-A-1
    std::string status;  // connected, disconnected, unknown
};
// How much is known about a card's outputs. sysfs only stores what the last look at the hardware found, and reads
// "unknown" until someone has looked; the kernel looks when the card's DRM master asks for a connector.
enum class Outputs {
    kStored,  // not asked: `connectors` is all there is
    kRead,    // asked through KMS: `displays` has every display output and its state now
    kNoKms,   // asked: the driver offers no display on this card (a GPU with no outputs)
    kFailed,  // asked, and the read failed: nothing is known
};
struct Card {
    std::string node;    // card0, renderD128
    std::string driver;  // amdgpu, nouveau, virtio_gpu (the kernel may parent a virtio card on virtio-pci)
    std::string pci;     // 0000:65:00.0
    unsigned vendor = 0, device = 0, pci_class = 0;  // PCI IDs and class of that function
    std::vector<Connector> connectors;  // as sysfs has them, writeback outputs included
    Outputs outputs = Outputs::kStored;
    std::vector<Connector> displays;  // kRead: the outputs a screen can be on (the kernel hides the writeback ones)
    std::string read_error;           // kFailed: what failed
};
struct PciFn {
    std::string slot;
    unsigned vendor = 0, device = 0, pci_class = 0;
    std::string driver;
};

// The picture the firmware left on the screen (ANAL-546), which the kernel keeps as a device until a GPU driver
// takes the display over.
struct FirmwareFb {
    bool device = false;   // that device exists: efi-framebuffer.0 on the platform bus
    bool console = false;  // the kernel's early console writes the boot messages to it (earlycon=efifb)
    std::string pci;       // the display controller it belongs to, when the kernel knows one
};

// NVIDIA's own driver as the display card (ANAL-547): nvidia-drm KMS on a GTX 16, RTX 20 or newer card, still
// software-rendered, with the composer in its copy mode. What the caller knows about this image and this boot.
struct NvidiaDisplay {
    bool offered = false;    // the product has the driver and takes this path
    bool gsp_ga10x = false;  // the image has the GSP firmware of RTX 30 and newer cards, both of its files
    bool gsp_tu10x = false;  // ... and that of GTX 16 and RTX 20 cards
    std::string refused;     // why this boot must not try it, empty if it may (the caller's words, passed on)
};
// The GSP firmware an NVIDIA display controller loads, by PCI device ID. NVIDIA's open driver takes Turing and
// newer; its nv-firmware.h gives TU10x, TU11x and GA100 one file and every later family the other. In pci.ids
// (2026.10.01) NVIDIA's GPUs below 0x1e00 are Volta and older, 0x1e00-0x21ff are those three, the rest is newer.
enum class NvidiaGsp { kNone, kTu10x, kGa10x };
NvidiaGsp NvidiaGspOf(unsigned device);

struct Selection {
    std::string hal = "none";   // amdgpu, nouveau, nvidia, virtio, efifb, none
    std::string source;         // drm (a bound DRM card), pci (a display controller whose driver has not bound) or
                                // firmware (the firmware's framebuffer, hal efifb)
    std::string display_card;   // card1, or empty when no card was chosen
    std::string render_node;    // renderD128, or empty
    std::string pci;            // the chosen GPU's PCI function, or empty
    unsigned vendor = 0, device = 0;
    std::string driver;         // its bound driver, "unbound" for source pci
    std::string others;         // other display controllers by vendor, e.g. "nvidia"
    std::string dgpu = "absent";  // absent, present (not the display GPU), display
    std::string note;           // why a fallback was taken
    // NVIDIA's driver as the display card, where the firmware's picture would otherwise be used: "chosen", or why
    // not (card-too-old, no-firmware, screen-not-located, or NvidiaDisplay::refused). Empty when it was not in
    // question: not offered, or the firmware's picture is not on an NVIDIA card.
    std::string nvidia;
};

bool IsPanel(const std::string& connector);  // eDP, LVDS, DSI
bool IsVirtioGpu(const std::string& driver, unsigned vendor, unsigned device);
std::string VendorName(unsigned vendor);
// A card OpenBook renders on and shows a desktop from: amdgpu's or virtio-gpu's.
bool CanDrive(const Card& card);

// When the decision is made.
enum class Stage {
    kEarly,    // at early-init, from sysfs: a driver may not have bound yet, and no output has been asked
    kChecked,  // once the drivers have loaded and the outputs of the cards OpenBook drives were read
};

// Follow the panel, not the intent. In Ultimate the display GPU is nouveau's card with a connected panel; otherwise
// the card whose panel is connected wins. A fallback is named in note. Without a bound card, a PCI display
// controller amdgpu (or virtio-gpu) has not bound yet is chosen, as anybook_gpu_probe always did.
// Last of all, outside Ultimate, comes the firmware's framebuffer (hal efifb): a basic, software-rendered desktop
// for a PC no driver in the image can drive. Not while the boot messages are being written to that framebuffer,
// and not while some other driver holds its display controller. The caller still has to load the framebuffer's
// driver and check the card (anybook_gpu_probe --pin).
//
// Stage::kChecked, outside Ultimate (ANAL-551), follows the screen too. sysfs cannot tell at early-init whether
// anything is connected, so the caller decides again once it can (anybook_gpu_probe --pin):
//   1. a card with a connected panel, as above;
//   2. else a card OpenBook can drive with any connected display output, amdgpu's before virtio-gpu's;
//   3. else the firmware's framebuffer, on the same terms as above, when every such card is known to have nothing
//      connected. That is the PC with the monitor on a graphics card nothing here drives;
//   4. else the supported GPU, so that a monitor connected later has a desktop after a restart.
// A display controller without a card no longer counts as waiting for its driver: the drivers have had their turn.
// An output whose state is unknown, or a card that could not be read, is not taken for "nothing connected": the
// supported GPU stays, and the note says which of the two it was. The notes of this stage:
//   no-monitor-on-amdgpu, no-monitor-on-virtio    its outputs are all disconnected
//   no-outputs-on-amdgpu, no-outputs-on-virtio    it has no display output
//   amdgpu-did-not-bind, virtio-gpu-did-not-bind  the driver made no card for its display controller
//   outputs-not-read, output-state-unknown        nothing was concluded
// With hal efifb the note is why the supported GPU was passed over; with the supported GPU and a firmware
// framebuffer that could not be used, it is why not (boot-messages-on-firmware-screen,
// firmware-screen-held-by-a-driver).
//
// NVIDIA's driver (ANAL-547) takes the place of the firmware's framebuffer, at either stage, and of nothing else:
// where the decision above is hal efifb, the picture is on an NVIDIA display controller, NV offers the driver with
// that card's firmware, and nothing refuses, the answer is hal nvidia with that controller (source pci, since its
// driver is loaded after this decision). Every condition of efifb holds then, so no driver has the controller and
// the firmware's picture is the fallback. Ultimate and every decision that ends on another GPU are as before. The
// caller loads the driver, checks its card and falls back (anybook_gpu_probe --pin).
Selection Select(Mode mode, const std::vector<Card>& cards, const std::vector<Card>& render_nodes,
                 const std::vector<PciFn>& pci, const FirmwareFb& fb = {}, Stage stage = Stage::kEarly,
                 const NvidiaDisplay& nv = {});

// sysfs readers: <sysfs>/class/drm/card* (with connectors) or renderD*, and <sysfs>/bus/pci/devices/*.
std::vector<Card> ReadCards(const std::string& sysfs, bool render);
std::vector<PciFn> ReadPci(const std::string& sysfs);
// <sysfs>/bus/platform/devices/efi-framebuffer.0, and CMDLINE (/proc/cmdline) for the early console.
FirmwareFb ReadFirmwareFb(const std::string& sysfs, const std::string& cmdline);
// The name of that device, which is also the name of the platform driver that binds it (the DRM driver is efidrm).
extern const char kFirmwareFbDevice[];  // "efi-framebuffer.0"
extern const char kFirmwareFbDriver[];  // "efi-framebuffer"

}  // namespace openbook::gfx
