// Copyright (C) 2026 The AnyBook Authors
// SPDX-License-Identifier: Apache-2.0

#include "gpu_probe.h"

#include <errno.h>
#include <sys/stat.h>
#include <unistd.h>

#include <chrono>
#include <set>

#include <android-base/file.h>
#include <android-base/strings.h>
#include <gtest/gtest.h>

namespace anybook::gpu_probe {
namespace {

struct Fixture {
    std::vector<Device> devices;
    openbook::gfx::Firmware fw;
    openbook::gfx::FirmwareFb fb;
};

Fixture LoadFixture(const std::string& name) {
    std::string text;
    const std::string path = android::base::GetExecutableDirectory() + "/gpu_probe/testdata/" + name;
    EXPECT_TRUE(android::base::ReadFileToString(path, &text)) << path;
    Fixture f;
    for (const auto& line : android::base::Split(text, "\n")) {
        if (line.empty() || line[0] == '#') continue;
        if (line.rfind("fw ", 0) == 0) {
            auto fw = ParseFirmware(line);
            EXPECT_TRUE(fw) << name << ": " << line;
            if (fw) {
                EXPECT_EQ(FormatFirmware(*fw), line) << "FormatFirmware(ParseFirmware(line)) round trip";
                f.fw = *fw;
            }
            continue;
        }
        if (line.rfind("fb ", 0) == 0) {
            auto fb = ParseFirmwareFb(line);
            EXPECT_TRUE(fb) << name << ": " << line;
            if (fb) {
                EXPECT_EQ(FormatFirmwareFb(*fb), line) << "FormatFirmwareFb(ParseFirmwareFb(line)) round trip";
                f.fb = *fb;
            }
            continue;
        }
        auto d = Parse(line);
        EXPECT_TRUE(d) << name << ": " << line;
        if (!d) continue;
        EXPECT_EQ(Format(*d), line) << "Format(Parse(line)) round trip";
        f.devices.push_back(*d);
    }
    return f;
}

// The same from lines given in the test.
Fixture FromLines(const std::vector<std::string>& lines) {
    Fixture f;
    for (const auto& line : lines) {
        if (line.rfind("fb ", 0) == 0) {
            auto fb = ParseFirmwareFb(line);
            EXPECT_TRUE(fb) << line;
            if (fb) f.fb = *fb;
            continue;
        }
        auto d = Parse(line);
        EXPECT_TRUE(d) << line;
        if (d) f.devices.push_back(*d);
    }
    return f;
}

struct Expectation {
    const char* fixture;
    Result want;
};

void ExpectResult(const Result& r, const Result& want) {
    EXPECT_EQ(r.hal, want.hal);
    EXPECT_EQ(r.pci_id, want.pci_id);
    EXPECT_EQ(r.driver, want.driver);
    EXPECT_EQ(r.source, want.source);
    EXPECT_EQ(r.others, want.others);
    EXPECT_EQ(r.pci_slot, want.pci_slot);
    EXPECT_EQ(r.display_card, want.display_card);
    EXPECT_EQ(r.render_node, want.render_node);
    EXPECT_EQ(r.mode, want.mode);
    EXPECT_EQ(r.dgpu, want.dgpu);
    EXPECT_EQ(r.note, want.note);
    EXPECT_EQ(r.nvidia, want.nvidia);
}

// Captures from real machines (see each file's header) and synthetic corner cases. Fields: hal pci_id driver
// source others pci_slot display_card render_node mode dgpu note.
const Expectation kExpectations[] = {
        {"g14-ga403wr.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "", "0000:65:00.0", "card1", "", "unknown", "absent", ""}},
        {"g14-ga403wr-early.txt",
         {"amdgpu", "1002:150e", "unbound", "pci", "", "0000:65:00.0", "", "", "unknown", "absent", ""}},
        {"g14-ga403wr-nouveau.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "nvidia", "0000:65:00.0", "card0", "", "unknown", "present", ""}},
        {"host-7950x-rtx4090.txt",
         {"amdgpu", "1002:164e", "amdgpu", "drm", "nvidia", "0000:12:00.0", "card0", "", "unknown", "present", ""}},
        {"cuttlefish-virtio.txt",
         {"virtio", "1af4:1050", "virtio-pci", "drm", "", "0000:00:02.0", "card0", "", "unknown", "absent", ""}},
        {"nvidia-only.txt", {"none", "", "", "", "nvidia", "", "", "", "unknown", "present", "no-display-gpu"}},
        {"vm-amd-vfio-virtio.txt",
         {"virtio", "1af4:1050", "virtio_gpu", "drm", "amd", "0000:00:02.0", "card0", "", "unknown", "absent", ""}},
        {"radeon-legacy.txt", {"none", "", "", "", "amd", "", "", "", "unknown", "absent", "no-display-gpu"}},
        {"no-gpu.txt", {"none", "", "", "", "", "", "", "", "unknown", "absent", "no-display-gpu"}},
        {"vm-std-vga.txt", {"none", "", "", "", "0x1234", "", "", "", "unknown", "absent", "no-display-gpu"}},
        // ANAL-246: the G14's MUX states, with connectors and render nodes.
        {"g14-hybrid.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "nvidia", "0000:65:00.0", "card1", "renderD128", "hybrid", "present",
          ""}},
        {"g14-hybrid-nouveau-headless.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "nvidia", "0000:65:00.0", "card0", "renderD128", "hybrid", "present",
          ""}},
        {"g14-eco.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "", "0000:65:00.0", "card1", "renderD128", "eco", "absent", ""}},
        {"g14-ultimate.txt",
         {"nouveau", "10de:2f58", "nouveau", "drm", "amd", "0000:64:00.0", "card1", "renderD129", "ultimate",
          "display", ""}},
        {"g14-ultimate-igpu-hidden.txt",
         {"nouveau", "10de:2f58", "nouveau", "drm", "", "0000:64:00.0", "card0", "renderD128", "ultimate", "display",
          ""}},
        {"g14-ultimate-no-nouveau.txt",
         {"none", "", "", "", "amd,nvidia", "", "", "", "ultimate", "display", "no-display-gpu"}},
        {"g14-ultimate-panel-on-amdgpu.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "nvidia", "0000:65:00.0", "card0", "renderD128", "ultimate",
          "display", "ultimate-but-panel-on-amdgpu"}},
        // The firmware's framebuffer (ANAL-546): the last resort, outside Ultimate, for a display nothing else drives.
        {"efifb-vm-std-vga.txt",
         {"efifb", "1234:1111", "unbound", "firmware", "", "0000:00:01.0", "", "", "unknown", "absent", ""}},
        {"efifb-vm-std-vga-bound.txt",
         {"efifb", "1234:1111", "unbound", "firmware", "", "0000:00:01.0", "", "", "unknown", "absent", ""}},
        {"efifb-intel-nvidia-laptop.txt",
         {"efifb", "8086:7d55", "unbound", "firmware", "nvidia", "0000:00:02.0", "", "", "unknown", "present", ""}},
        {"efifb-no-pci-parent.txt", {"efifb", "", "unbound", "firmware", "nvidia", "", "", "", "unknown", "present", ""}},
        {"efifb-boot-messages.txt",
         {"none", "", "", "", "0x1234", "", "", "", "unknown", "absent", "boot-messages-on-firmware-screen"}},
        {"efifb-held-by-a-driver.txt",
         {"none", "", "", "", "nvidia", "", "", "", "unknown", "present", "firmware-screen-held-by-a-driver"}},
        // A supported GPU always wins: the G14 before amdgpu binds, with the firmware's framebuffer still there.
        {"efifb-g14-early.txt",
         {"amdgpu", "1002:150e", "unbound", "pci", "", "0000:65:00.0", "", "", "unknown", "absent", ""}},
        {"efifb-g14-ultimate-no-nouveau.txt",
         {"none", "", "", "", "amd,nvidia", "", "", "", "ultimate", "display", "no-display-gpu"}},
        // Early init cannot follow the screen (ANAL-551): sysfs has no state for an output nobody has asked, so
        // the first supported GPU is taken, and a Radeon amdgpu will not take still looks as if it were waiting.
        // kChecked below has what --pin makes of the same machines.
        {"g14-hybrid-boot.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "nvidia", "0000:65:00.0", "card0", "renderD128", "hybrid", "present",
          "no-connected-panel"}},
        {"desktop-radeon-nvidia.txt",
         {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
          "present", "no-connected-panel"}},
        {"desktop-two-radeons.txt",
         {"amdgpu", "1002:15bf", "amdgpu", "drm", "amd", "0000:0b:00.0", "card0", "renderD128", "unknown", "absent",
          "no-connected-panel"}},
        {"radeon-unbound-nvidia.txt",
         {"amdgpu", "1002:164e", "unbound", "pci", "nvidia", "0000:12:00.0", "", "", "unknown", "present", ""}},
        {"vm-std-vga-virtio-no-output.txt",
         {"virtio", "1af4:1050", "virtio_gpu", "drm", "0x1234", "0000:00:03.0", "card0", "renderD128", "unknown",
          "absent", ""}},
};

TEST(GpuProbe, Fixtures) {
    for (const auto& e : kExpectations) {
        SCOPED_TRACE(e.fixture);
        const Fixture f = LoadFixture(e.fixture);
        ExpectResult(Decide(f.devices, f.fw, f.fb), e.want);
    }
}

// What --pin decides (ANAL-551) once the drivers have loaded and the cards OpenBook drives were asked for their
// outputs: the screen is followed. Same fields as above.
const Expectation kChecked[] = {
        // The monitor on a graphics card nothing here drives, next to a Radeon with no screen: the basic desktop on
        // the firmware's picture, and the note says what was passed over.
        {"desktop-radeon-nvidia.txt",
         {"efifb", "10de:2684", "unbound", "firmware", "amd", "0000:01:00.0", "", "", "unknown", "present",
          "no-monitor-on-amdgpu"}},
        {"desktop-radeon-arc.txt",
         {"efifb", "8086:56a0", "unbound", "firmware", "amd", "0000:03:00.0", "", "", "unknown", "absent",
          "no-monitor-on-amdgpu"}},
        // A screen on the Radeon wins, whatever else has one.
        {"desktop-radeon-nvidia-on-radeon.txt",
         {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
          "present", ""}},
        {"desktop-radeon-nvidia-on-both.txt",
         {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
          "present", ""}},
        // The firmware's picture is there and cannot be used: the Radeon stays, and the note says why.
        {"desktop-radeon-nvidia-bound.txt",
         {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
          "present", "firmware-screen-held-by-a-driver"}},
        {"desktop-radeon-nvidia-boot-messages.txt",
         {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
          "present", "boot-messages-on-firmware-screen"}},
        // Two Radeons: the one with the monitor, not the first.
        {"desktop-two-radeons.txt",
         {"amdgpu", "1002:7480", "amdgpu", "drm", "amd", "0000:03:00.0", "card1", "renderD129", "unknown", "absent",
          ""}},
        // A Radeon amdgpu did not take is not waited for: the firmware's picture, wherever it is, or nothing.
        {"radeon-unbound-nvidia.txt",
         {"efifb", "10de:2684", "unbound", "firmware", "amd", "0000:01:00.0", "", "", "unknown", "present",
          "amdgpu-did-not-bind"}},
        {"radeon-unbound.txt",
         {"efifb", "1002:6779", "unbound", "firmware", "", "0000:01:00.0", "", "", "unknown", "absent",
          "amdgpu-did-not-bind"}},
        {"radeon-unbound-no-firmware-screen.txt",
         {"none", "", "", "", "amd", "", "", "", "unknown", "absent", "amdgpu-did-not-bind"}},
        // The G14 keeps its GPU: the panel is connected once the card is asked.
        {"g14-hybrid-boot.txt",
         {"amdgpu", "1002:150e", "amdgpu", "drm", "nvidia", "0000:65:00.0", "card0", "renderD128", "hybrid", "present",
          ""}},
        // The virtual machine that stands in for the desktop PC, and the same with a screen on its virtio GPU.
        {"vm-std-vga-virtio-no-output.txt",
         {"efifb", "1234:1111", "unbound", "firmware", "virtio", "0000:00:01.0", "", "", "unknown", "absent",
          "no-outputs-on-virtio"}},
        {"vm-std-vga-virtio.txt",
         {"virtio", "1af4:1050", "virtio_gpu", "drm", "0x1234", "0000:00:03.0", "card0", "renderD128", "unknown",
          "absent", ""}},
};

TEST(GpuProbe, CheckedFixtures) {
    for (const auto& e : kChecked) {
        SCOPED_TRACE(e.fixture);
        const Fixture f = LoadFixture(e.fixture);
        ExpectResult(Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked), e.want);
    }
}

// Where there is nothing to follow, the checked stage decides as early init did: in Ultimate, which has its own
// rule; with no card OpenBook drives and no Radeon or virtio GPU left without one; and with the panel connected.
TEST(GpuProbe, CheckedAgreesWithEarly) {
    for (const char* name :
         {"g14-ultimate.txt", "g14-ultimate-igpu-hidden.txt", "g14-ultimate-no-nouveau.txt",
          "g14-ultimate-panel-on-amdgpu.txt", "efifb-g14-ultimate-no-nouveau.txt", "g14-eco.txt", "g14-hybrid.txt",
          "g14-hybrid-nouveau-headless.txt", "nvidia-only.txt", "radeon-legacy.txt", "no-gpu.txt", "vm-std-vga.txt",
          "efifb-vm-std-vga.txt", "efifb-vm-std-vga-bound.txt", "efifb-intel-nvidia-laptop.txt",
          "efifb-no-pci-parent.txt", "efifb-boot-messages.txt", "efifb-held-by-a-driver.txt"}) {
        SCOPED_TRACE(name);
        const Fixture f = LoadFixture(name);
        ExpectResult(Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked), Decide(f.devices, f.fw, f.fb));
    }
}

// The checked stage, case by case. The PC is desktop-radeon-nvidia.txt's unless a case says otherwise: the
// firmware's picture on an NVIDIA card nothing drives, and a Radeon that amdgpu has bound.
TEST(GpuProbe, CheckedOutputs) {
    const std::string fb = "fb efi-framebuffer.0 pci=0000:01:00.0 console=0";
    const std::string nvidia = "pci 0000:01:00.0 driver=- vendor=0x10de device=0x2684 class=0x030000";
    const std::string radeon = "pci 0000:0b:00.0 driver=amdgpu vendor=0x1002 device=0x15bf class=0x030000";
    const std::string card = "drm card0 driver=amdgpu pci=0000:0b:00.0 vendor=0x1002 device=0x15bf class=0x030000";
    const struct {
        const char* what;
        std::string outputs;  // of the Radeon's card
        const char* hal;
        const char* note;
    } cases[] = {
            {"every output disconnected", " kms=DP-1:disconnected,HDMI-A-1:disconnected", "efifb", "no-monitor-on-amdgpu"},
            {"an output connected", " kms=DP-1:disconnected,HDMI-A-1:connected", "amdgpu", ""},
            {"a panel connected", " kms=DP-1:disconnected,eDP-1:connected", "amdgpu", ""},
            // Not known is not disconnected: the supported GPU stays.
            {"an output unknown", " kms=DP-1:unknown,HDMI-A-1:disconnected", "amdgpu", "output-state-unknown"},
            {"an output without a state", " kms=DP-1:-,HDMI-A-1:disconnected", "amdgpu", "output-state-unknown"},
            {"the read failed", " kms=failed:open-13", "amdgpu", "outputs-not-read"},
            {"the read failed, sysfs says connected", " conn=DP-1:connected kms=failed:connector-22", "amdgpu",
             "outputs-not-read"},
            // No display on the card is an answer.
            {"no modesetting", " kms=none", "efifb", "no-outputs-on-amdgpu"},
            {"no display outputs", " kms=-", "efifb", "no-outputs-on-amdgpu"},
            // A writeback output is no screen: not in what the card answers, whatever sysfs has stored for it, and
            // not when sysfs is all there is.
            {"writeback connected in sysfs", " conn=DP-1:unknown,Writeback-1:connected kms=DP-1:disconnected", "efifb",
             "no-monitor-on-amdgpu"},
            {"only sysfs, writeback connected", " conn=DP-1:disconnected,Writeback-1:connected", "efifb",
             "no-monitor-on-amdgpu"},
            {"only sysfs, nothing asked yet", " conn=DP-1:unknown,Writeback-1:unknown", "amdgpu", "output-state-unknown"},
            {"only sysfs, an output connected", " conn=DP-1:connected,Writeback-1:unknown", "amdgpu", ""},
    };
    for (const auto& c : cases) {
        SCOPED_TRACE(c.what);
        const Fixture f = FromLines({fb, card + c.outputs, nvidia, radeon});
        const Result r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
        EXPECT_EQ(r.hal, c.hal);
        EXPECT_EQ(r.note, c.note);
        EXPECT_EQ(r.pci_slot, std::string(c.hal) == "efifb" ? "0000:01:00.0" : "0000:0b:00.0");
    }

    // Without a firmware framebuffer there is nothing to fall back to: the Radeon, and the note says what it lacks.
    Fixture f = FromLines({card + " kms=DP-1:disconnected", nvidia, radeon});
    Result r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "amdgpu");
    EXPECT_EQ(r.note, "no-monitor-on-amdgpu");
    // A framebuffer the kernel names no display controller for counts as held while any driver has one.
    f = FromLines({"fb efi-framebuffer.0 pci=- console=0", card + " kms=DP-1:disconnected", nvidia, radeon});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "amdgpu");
    EXPECT_EQ(r.note, "firmware-screen-held-by-a-driver");

    // Two cards OpenBook drives. One that could not be read keeps the choice off the firmware's screen, even when
    // the other is known to have nothing connected; a screen on either one is followed all the same.
    const std::string second = "drm card1 driver=amdgpu pci=0000:03:00.0 vendor=0x1002 device=0x7480 class=0x030000";
    const std::string second_pci = "pci 0000:03:00.0 driver=amdgpu vendor=0x1002 device=0x7480 class=0x030000";
    const std::string elsewhere = "fb efi-framebuffer.0 pci=0000:01:00.0 console=0";
    f = FromLines({elsewhere, card + " kms=DP-1:disconnected", second + " kms=failed:open-2", nvidia, second_pci, radeon});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "amdgpu");
    EXPECT_EQ(r.pci_slot, "0000:0b:00.0");
    EXPECT_EQ(r.note, "outputs-not-read");
    f = FromLines({elsewhere, card + " kms=failed:open-2", second + " kms=DP-2:connected", nvidia, second_pci, radeon});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "amdgpu");
    EXPECT_EQ(r.pci_slot, "0000:03:00.0");
    EXPECT_EQ(r.note, "");
    // With nothing connected anywhere, the card that has outputs is the one a monitor can still go on.
    f = FromLines({card + " kms=none", second + " kms=DP-2:disconnected", nvidia, second_pci, radeon});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.pci_slot, "0000:03:00.0");
    EXPECT_EQ(r.note, "no-monitor-on-amdgpu");

    // A Radeon with no screen and a virtio GPU with one (a VM with a GPU passed through): the screen wins. And
    // amdgpu's card before virtio-gpu's when both have one.
    const std::string vio = "drm card1 driver=virtio_gpu pci=0000:00:03.0 vendor=0x1af4 device=0x1050 class=0x038000";
    const std::string vio_pci = "pci 0000:00:03.0 driver=virtio-pci vendor=0x1af4 device=0x1050 class=0x038000";
    f = FromLines({card + " kms=DP-1:disconnected", vio + " kms=Virtual-1:connected", vio_pci, radeon});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "virtio");
    EXPECT_EQ(r.pci_slot, "0000:00:03.0");
    f = FromLines({card + " kms=DP-1:connected", vio + " kms=Virtual-1:connected", vio_pci, radeon});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "amdgpu");
    // A virtio GPU whose one output is off, and one whose driver made no card.
    const std::string vga = "pci 0000:00:01.0 driver=- vendor=0x1234 device=0x1111 class=0x030000";
    const std::string vga_fb = "fb efi-framebuffer.0 pci=0000:00:01.0 console=0";
    const std::string vio0 = "drm card0 driver=virtio_gpu pci=0000:00:03.0 vendor=0x1af4 device=0x1050 class=0x038000";
    f = FromLines({vga_fb, vio0 + " kms=Virtual-1:disconnected", vga, vio_pci});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "efifb");
    EXPECT_EQ(r.note, "no-monitor-on-virtio");
    f = FromLines({vga_fb, vga, vio_pci});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "efifb");
    EXPECT_EQ(r.note, "virtio-gpu-did-not-bind");
    f = FromLines({vga, vio_pci});
    r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked);
    EXPECT_EQ(r.hal, "none");
    EXPECT_EQ(r.note, "virtio-gpu-did-not-bind");
}

// --pin decides again only where that can change the choice. The slot is the GPU early init chose.
TEST(GpuProbe, NeedsCheck) {
    const struct {
        const char* fixture;
        const char* slot;
        bool want;
    } cases[] = {
            // One GPU OpenBook drives, with its card, and no firmware framebuffer left: pinned without another look.
            {"g14-hybrid-boot.txt", "0000:65:00.0", false},
            {"g14-hybrid.txt", "0000:65:00.0", false},
            {"g14-eco.txt", "0000:65:00.0", false},
            {"g14-ga403wr.txt", "0000:65:00.0", false},
            {"g14-hybrid-nouveau-headless.txt", "0000:65:00.0", false},  // nouveau's card is not one of them
            {"cuttlefish-virtio.txt", "0000:00:02.0", false},
            {"desktop-radeon-nvidia-on-radeon.txt", "0000:0b:00.0", false},
            // Ultimate has its own rule.
            {"g14-ultimate.txt", "0000:64:00.0", false},
            {"g14-ultimate-panel-on-amdgpu.txt", "0000:65:00.0", false},
            {"efifb-g14-ultimate-no-nouveau.txt", "0000:65:00.0", false},
            // The firmware's framebuffer outlived the driver, so it is on another display controller.
            {"desktop-radeon-nvidia.txt", "0000:0b:00.0", true},
            {"vm-std-vga-virtio.txt", "0000:00:03.0", true},
            // A second card OpenBook drives.
            {"desktop-two-radeons.txt", "0000:0b:00.0", true},
            // The chosen GPU has no card.
            {"radeon-unbound-nvidia.txt", "0000:12:00.0", true},
            {"radeon-unbound-no-firmware-screen.txt", "0000:01:00.0", true},
            {"g14-ga403wr-early.txt", "0000:65:00.0", true},
    };
    for (const auto& c : cases) {
        SCOPED_TRACE(c.fixture);
        const Fixture f = LoadFixture(c.fixture);
        EXPECT_EQ(NeedsCheck(f.devices, f.fw, f.fb, c.slot), c.want);
    }
}

// hal=none: the line `anybook_gpu_probe --none` writes to the kernel log and logcat. It says that nothing will be
// drawn, names each display controller by PCI ID and driver, and carries the decision's others, dgpu and note.
TEST(GpuProbe, NoDisplayLine) {
    const std::string lead =
            "No usable GPU: this system draws only on AMD Radeon (amdgpu) and virtio GPUs, or on the picture the "
            "firmware left on the screen, and found none it can use. Nothing will be drawn on the screen. Display "
            "controllers: ";
    const struct {
        const char* fixture;
        const char* tail;
    } cases[] = {
            {"nvidia-only.txt", "10de:2684 (driver nvidia). others=nvidia dgpu=present note=no-display-gpu"},
            {"vm-std-vga.txt", "1234:1111 (no driver). others=0x1234 dgpu=absent note=no-display-gpu"},
            {"no-gpu.txt", "none. others=- dgpu=absent note=no-display-gpu"},
            {"radeon-legacy.txt", "1002:6779 (driver radeon). others=amd dgpu=absent note=no-display-gpu"},
            {"g14-ultimate-no-nouveau.txt",
             "10de:2f58 (no driver), 1002:150e (driver amdgpu). others=amd,nvidia dgpu=display note=no-display-gpu"},
            // The firmware's framebuffer is there, and why it was not used is in the note.
            {"efifb-boot-messages.txt",
             "1234:1111 (no driver). others=0x1234 dgpu=absent note=boot-messages-on-firmware-screen"},
            {"efifb-held-by-a-driver.txt",
             "10de:2684 (driver nvidia). others=nvidia dgpu=present note=firmware-screen-held-by-a-driver"},
    };
    for (const auto& c : cases) {
        SCOPED_TRACE(c.fixture);
        const Fixture f = LoadFixture(c.fixture);
        const Result r = Decide(f.devices, f.fw, f.fb);
        ASSERT_EQ(r.hal, "none");
        EXPECT_EQ(NoDisplayLine(f.devices, r.others, r.dgpu, r.note), lead + c.tail);
    }
    // One kernel log record holds about 1000 characters: a machine with many controllers names the first 8.
    std::vector<Device> many;
    for (int i = 0; i < 11; i++) {
        many.push_back({.source = "pci", .node = "0000:0" + std::to_string(i % 10) + ":00.0", .vendor = 0x10de,
                        .device = static_cast<uint32_t>(0x2000 + i), .pci_class = 0x030000});
    }
    const std::string line = NoDisplayLine(many, "nvidia", "present", "no-display-gpu");
    EXPECT_NE(line.find("10de:2007 (no driver) and 3 more. others=nvidia"), std::string::npos) << line;
    EXPECT_EQ(line.find("10de:2008"), std::string::npos) << line;
    EXPECT_LT(line.size(), 900u);
    // DRM cards and render nodes are the same GPUs again: only the PCI functions are named.
    EXPECT_NE(NoDisplayLine({{.source = "drm", .node = "card0", .vendor = 0x10de, .device = 0x2684}}, "", "", "")
                      .find("Display controllers: none. others=- dgpu=- note=-"),
              std::string::npos);
}

TEST(GpuProbe, ParseRejectsGarbage) {
    EXPECT_FALSE(Parse("usb 1-1 driver=x"));
    EXPECT_FALSE(Parse("drm card0 driver"));
    EXPECT_FALSE(Parse("drm card0 vendor=amd"));
    EXPECT_FALSE(Parse("drm card0 color=red"));
    EXPECT_FALSE(Parse("drm card0 conn=:connected"));
    EXPECT_FALSE(Parse("drm card0 conn=eDP-1"));
    EXPECT_FALSE(Parse("pci 0000:65:00.0 conn=eDP-1:connected"));
    EXPECT_FALSE(Parse("drm card0 kms=DP-1"));
    EXPECT_FALSE(Parse("drm card0 kms=failed:"));
    EXPECT_FALSE(Parse("drm card0 kms=none kms=none"));
    EXPECT_FALSE(Parse("render renderD128 kms=none"));
    EXPECT_FALSE(Parse("pci 0000:65:00.0 kms=none"));
    EXPECT_FALSE(ParseFirmware("fw mux=2 dgpu=0"));
    EXPECT_FALSE(ParseFirmware("fw mux=1 dgpu=0 extra"));
    EXPECT_FALSE(ParseFirmware("fw mux=1"));
}

// A card that was asked for its outputs says so in its line: the outputs, none at all, no display, or the failure.
TEST(GpuProbe, OutputsLine) {
    using openbook::gfx::Outputs;
    const std::string card = "drm card0 driver=amdgpu pci=0000:0b:00.0 vendor=0x1002 device=0x15bf class=0x030000";
    const struct {
        const char* tail;
        Outputs state;
        size_t displays;
        const char* error;
    } cases[] = {
            {"", Outputs::kStored, 0, ""},
            {" conn=DP-1:unknown", Outputs::kStored, 0, ""},
            {" conn=DP-1:unknown,Writeback-1:connected kms=DP-1:disconnected", Outputs::kRead, 1, ""},
            {" kms=DP-1:disconnected,HDMI-A-1:connected", Outputs::kRead, 2, ""},
            {" kms=-", Outputs::kRead, 0, ""},
            {" kms=none", Outputs::kNoKms, 0, ""},
            {" kms=failed:open-13", Outputs::kFailed, 0, "open-13"},
    };
    for (const auto& c : cases) {
        SCOPED_TRACE(c.tail);
        const auto d = Parse(card + c.tail);
        ASSERT_TRUE(d);
        EXPECT_EQ(d->outputs, c.state);
        EXPECT_EQ(d->displays.size(), c.displays);
        EXPECT_EQ(d->read_error, c.error);
        EXPECT_EQ(Format(*d), card + c.tail);
    }
    // On the host there is no card to ask, and that is a failed read, never "nothing connected".
    const OutputsRead read = ReadOutputs("/dev/dri/card0");
    EXPECT_EQ(read.state, Outputs::kFailed);
    EXPECT_EQ(read.error, "not-read-on-the-host");
}

// Collect() against a sysfs-shaped tree with the symlinks the kernel creates.
class FakeSysfs {
  public:
    FakeSysfs() { root_ = dir_.path; }
    void File(const std::string& path, const std::string& content) {
        Mkdirs(android::base::Dirname(path));
        ASSERT_TRUE(android::base::WriteStringToFile(content, root_ + "/" + path));
    }
    void Link(const std::string& path, const std::string& target) {
        Mkdirs(android::base::Dirname(path));
        ASSERT_EQ(0, symlink(target.c_str(), (root_ + "/" + path).c_str())) << path;
    }
    void Mkdirs(const std::string& path) {
        std::string p = root_;
        for (const auto& part : android::base::Split(path, "/")) {
            if (part.empty() || part == ".") continue;
            p += "/" + part;
            mkdir(p.c_str(), 0755);
        }
    }
    const std::string& root() const { return root_; }

  private:
    TemporaryDir dir_;
    std::string root_;
};

TEST(GpuProbe, CollectFromSysfs) {
    FakeSysfs s;
    // AMD GPU at 0000:65:00.0 with DRM card0, a connector and a render node.
    const std::string amd = "devices/pci0000:00/0000:00:08.1/0000:65:00.0";
    s.File(amd + "/vendor", "0x1002\n");
    s.File(amd + "/device", "0x150e\n");
    s.File(amd + "/class", "0x038000\n");
    s.Mkdirs("bus/pci/drivers/amdgpu");
    s.Link(amd + "/driver", "../../../../bus/pci/drivers/amdgpu");
    s.Mkdirs(amd + "/drm/card0");
    s.Link(amd + "/drm/card0/device", "../../../0000:65:00.0");
    s.Link("class/drm/card0", "../../" + amd + "/drm/card0");
    s.Mkdirs(amd + "/drm/card0/card0-eDP-1");
    s.Link("class/drm/card0-eDP-1", "../../" + amd + "/drm/card0/card0-eDP-1");
    s.Mkdirs(amd + "/drm/renderD128");
    s.Link("class/drm/renderD128", "../../" + amd + "/drm/renderD128");
    s.Link("bus/pci/devices/0000:65:00.0", "../../../" + amd);
    // virtio-gpu with the DRM device below virtio1 (Cuttlefish's 6.12 kernel parents it on the PCI
    // function instead; see testdata/cuttlefish-virtio.txt). Either way the walk finds 0000:00:02.0.
    const std::string vio = "devices/pci0000:00/0000:00:02.0";
    s.File(vio + "/vendor", "0x1af4\n");
    s.File(vio + "/device", "0x1050\n");
    s.File(vio + "/class", "0x038000\n");
    s.Mkdirs("bus/pci/drivers/virtio-pci");
    s.Link(vio + "/driver", "../../../bus/pci/drivers/virtio-pci");
    s.Mkdirs("bus/virtio/drivers/virtio_gpu");
    s.Mkdirs(vio + "/virtio1/drm/card1");
    s.Link(vio + "/virtio1/driver", "../../../../bus/virtio/drivers/virtio_gpu");
    s.Link(vio + "/virtio1/drm/card1/device", "../../../virtio1");
    s.Link("class/drm/card1", "../../" + vio + "/virtio1/drm/card1");
    s.Link("bus/pci/devices/0000:00:02.0", "../../../" + vio);
    // A NIC, which is not a display controller.
    const std::string nic = "devices/pci0000:00/0000:00:1c.0/0000:66:00.0";
    s.File(nic + "/vendor", "0x14c3\n");
    s.File(nic + "/device", "0x7925\n");
    s.File(nic + "/class", "0x028000\n");
    s.Link("bus/pci/devices/0000:66:00.0", "../../../" + nic);

    std::vector<std::string> lines;
    for (const auto& d : Collect(s.root())) lines.push_back(Format(d));
    EXPECT_EQ(android::base::Join(lines, "\n"),
              "drm card0 driver=amdgpu pci=0000:65:00.0 vendor=0x1002 device=0x150e class=0x038000 conn=eDP-1:-\n"
              "drm card1 driver=virtio_gpu pci=0000:00:02.0 vendor=0x1af4 device=0x1050 class=0x038000\n"
              "render renderD128 driver=amdgpu pci=0000:65:00.0 vendor=0x1002 device=0x150e class=0x038000\n"
              "pci 0000:00:02.0 driver=virtio-pci vendor=0x1af4 device=0x1050 class=0x038000\n"
              "pci 0000:65:00.0 driver=amdgpu vendor=0x1002 device=0x150e class=0x038000");
    const Result r = Decide(Collect(s.root()));
    EXPECT_EQ(r.hal, "amdgpu");
    EXPECT_EQ(r.display_card, "card0");
    EXPECT_EQ(r.render_node, "renderD128");

    // The pins: the chosen function's card (it has a connector: a KMS device) and render node, once /dev/dri has
    // them; nothing for a function without nodes.
    TemporaryDir dev;
    for (const char* node : {"card0", "renderD128"}) {
        ASSERT_TRUE(android::base::WriteStringToFile("", std::string(dev.path) + "/" + node));
    }
    const Pins p = FindPins(s.root(), dev.path, "0000:65:00.0", 0);
    EXPECT_EQ(p.card, "card0");
    EXPECT_EQ(p.render, "renderD128");
    EXPECT_TRUE(p.kms);
    const Pins v = FindPins(s.root(), dev.path, "0000:00:02.0", 0);  // card1 is not under /dev/dri here
    EXPECT_EQ(v.card, "");
    EXPECT_EQ(v.render, "");

    // A Radeon amdgpu has no card for. While the module has not finished loading, or is not there at all, its card
    // may still come and is waited for. Once the module is live and the Radeon has no driver, none will: the wait
    // ends at once.
    const std::string old = "devices/pci0000:00/0000:00:01.0/0000:01:00.0";
    s.File(old + "/vendor", "0x1002\n");
    s.File(old + "/device", "0x6779\n");
    s.File(old + "/class", "0x030000\n");
    s.Link("bus/pci/devices/0000:01:00.0", "../../../" + old);
    EXPECT_FALSE(PassedOver(s.root(), "0000:01:00.0"));
    s.File("module/amdgpu/initstate", "coming\n");
    EXPECT_FALSE(PassedOver(s.root(), "0000:01:00.0"));
    s.File("module/amdgpu/initstate", "live\n");
    EXPECT_TRUE(PassedOver(s.root(), "0000:01:00.0"));
    EXPECT_FALSE(PassedOver(s.root(), "0000:65:00.0"));  // bound
    EXPECT_FALSE(PassedOver(s.root(), "0000:00:02.0"));  // not a Radeon
    EXPECT_FALSE(PassedOver(s.root(), "0000:09:00.0"));  // not there
    const auto start = std::chrono::steady_clock::now();
    const Pins none = FindPins(s.root(), dev.path, "0000:01:00.0", 5000);
    EXPECT_LT(std::chrono::steady_clock::now() - start, std::chrono::seconds(2));
    EXPECT_EQ(none.card, "");
    EXPECT_EQ(none.render, "");
}

// hal=efifb is only a candidate until the framebuffer's driver has made a card Android can draw on.
TEST(GpuProbe, FirmwareKms) {
    constexpr uint32_t kXrgb = 0x34325258, kXbgr = 0x34324258, kAbgr = 0x34324241, kRgb565 = 0x36314752;
    KmsFacts good{.driver = "efidrm", .crtcs = 1, .connectors = 1, .connected = true, .modes = 1, .width = 1280,
                  .height = 800, .formats = {kXrgb, kXbgr, kAbgr}};
    EXPECT_EQ(CheckFirmwareKms(good), "");

    KmsFacts k = good;
    k.error = "open-Permission denied";
    EXPECT_EQ(CheckFirmwareKms(k), "firmware-fb-open-Permission denied");
    k = good;
    k.connectors = 2;
    EXPECT_EQ(CheckFirmwareKms(k), "firmware-fb-not-one-output");
    k = good;
    k.connected = false;
    EXPECT_EQ(CheckFirmwareKms(k), "firmware-fb-not-connected");
    k = good;
    k.modes = 0;
    k.width = k.height = 0;
    EXPECT_EQ(CheckFirmwareKms(k), "firmware-fb-no-mode");
    // Mainline's plane: the firmware's own format and XRGB8888. And a 16-bit firmware framebuffer.
    k = good;
    k.formats = {kXrgb};
    EXPECT_EQ(CheckFirmwareKms(k), "firmware-fb-no-abgr8888");
    k.formats = {kRgb565, kXrgb};
    EXPECT_EQ(CheckFirmwareKms(k), "firmware-fb-no-abgr8888");
}

TEST(GpuProbe, FirmwareDensity) {
    EXPECT_EQ(FirmwareDensity(640, 480), 120);
    EXPECT_EQ(FirmwareDensity(800, 600), 120);
    EXPECT_EQ(FirmwareDensity(1024, 768), 160);
    EXPECT_EQ(FirmwareDensity(1280, 800), 160);
    EXPECT_EQ(FirmwareDensity(1920, 1080), 160);
    EXPECT_EQ(FirmwareDensity(1920, 1200), 160);
    EXPECT_EQ(FirmwareDensity(2560, 1440), 240);
    EXPECT_EQ(FirmwareDensity(2880, 1800), 240);  // the G14's panel, as its product sets it
    EXPECT_EQ(FirmwareDensity(3840, 2160), 320);
    EXPECT_EQ(FirmwareDensity(1080, 1920), 160);  // a rotated panel counts by its long side
}

TEST(GpuProbe, FirmwareFbLine) {
    EXPECT_EQ(FormatFirmwareFb({}), "fb absent");
    ASSERT_TRUE(ParseFirmwareFb("fb absent"));
    EXPECT_FALSE(ParseFirmwareFb("fb absent")->device);
    const auto fb = ParseFirmwareFb("fb efi-framebuffer.0 pci=- console=1");
    ASSERT_TRUE(fb);
    EXPECT_TRUE(fb->device);
    EXPECT_TRUE(fb->console);
    EXPECT_EQ(fb->pci, "");
    for (const char* bad : {"fb", "fb vesa-framebuffer.0 pci=- console=0", "fb efi-framebuffer.0 console=0",
                            "fb efi-framebuffer.0 pci=- console=2", "fb efi-framebuffer.0 pci=- console=0 more"}) {
        EXPECT_FALSE(ParseFirmwareFb(bad)) << bad;
    }
}

// NVIDIA's own driver as the display card (ANAL-547). An image that offers it, with the firmware of both families.
const openbook::gfx::NvidiaDisplay kNvidiaOffered{.offered = true, .gsp_ga10x = true, .gsp_tu10x = true, .refused = ""};

// It takes the place of the firmware's framebuffer on an NVIDIA card, at whichever stage that was the answer.
// Same fields as above, then what was decided about NVIDIA's driver.
TEST(GpuProbe, NvidiaDisplay) {
    using openbook::gfx::Stage;
    const struct {
        const char* fixture;
        Stage stage;
        Result want;
    } cases[] = {
            // The only GPU is an NVIDIA card: decided at early init, and the same when --pin decides again.
            {"nvidia-only-firmware-screen.txt", Stage::kEarly,
             {"nvidia", "10de:2684", "unbound", "pci", "", "0000:01:00.0", "", "", "unknown", "display", "", "chosen"}},
            {"nvidia-only-firmware-screen.txt", Stage::kChecked,
             {"nvidia", "10de:2684", "unbound", "pci", "", "0000:01:00.0", "", "", "unknown", "display", "", "chosen"}},
            // The monitor on the NVIDIA card, a Radeon with no screen beside it: early init still takes the Radeon,
            // and --pin, which knows that nothing is connected to it, takes the card. The note is as with efifb.
            {"desktop-radeon-nvidia.txt", Stage::kEarly,
             {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
              "present", "no-connected-panel", ""}},
            {"desktop-radeon-nvidia.txt", Stage::kChecked,
             {"nvidia", "10de:2684", "unbound", "pci", "amd", "0000:01:00.0", "", "", "unknown", "display",
              "no-monitor-on-amdgpu", "chosen"}},
            {"radeon-unbound-nvidia.txt", Stage::kChecked,
             {"nvidia", "10de:2684", "unbound", "pci", "amd", "0000:01:00.0", "", "", "unknown", "display",
              "amdgpu-did-not-bind", "chosen"}},
            // The firmware's picture is on another vendor's controller: NVIDIA's driver is not in question.
            {"efifb-intel-nvidia-laptop.txt", Stage::kEarly,
             {"efifb", "8086:7d55", "unbound", "firmware", "nvidia", "0000:00:02.0", "", "", "unknown", "present", "",
              ""}},
            {"desktop-radeon-arc.txt", Stage::kChecked,
             {"efifb", "8086:56a0", "unbound", "firmware", "amd", "0000:03:00.0", "", "", "unknown", "absent",
              "no-monitor-on-amdgpu", ""}},
            // The kernel does not say which controller has the picture: not tried, and the reason is given.
            {"efifb-no-pci-parent.txt", Stage::kEarly,
             {"efifb", "", "unbound", "firmware", "nvidia", "", "", "", "unknown", "present", "",
              "screen-not-located"}},
            // A driver already has the card, or the boot messages are on its screen: as without the offer.
            {"desktop-radeon-nvidia-bound.txt", Stage::kChecked,
             {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
              "present", "firmware-screen-held-by-a-driver", ""}},
            {"desktop-radeon-nvidia-boot-messages.txt", Stage::kChecked,
             {"amdgpu", "1002:15bf", "amdgpu", "drm", "nvidia", "0000:0b:00.0", "card0", "renderD128", "unknown",
              "present", "boot-messages-on-firmware-screen", ""}},
            {"nvidia-only.txt", Stage::kEarly, {"none", "", "", "", "nvidia", "", "", "", "unknown", "present",
                                                "no-display-gpu", ""}},
    };
    for (const auto& c : cases) {
        SCOPED_TRACE(std::string(c.fixture) + (c.stage == Stage::kEarly ? " early" : " checked"));
        const Fixture f = LoadFixture(c.fixture);
        ExpectResult(Decide(f.devices, f.fw, f.fb, c.stage, kNvidiaOffered), c.want);
    }
}

// Whatever refuses, the firmware's framebuffer is the answer, as it was before, and the reason is passed on.
TEST(GpuProbe, NvidiaDisplayRefused) {
    const Fixture f = LoadFixture("nvidia-only-firmware-screen.txt");
    const Result efifb = Decide(f.devices, f.fw, f.fb);
    ASSERT_EQ(efifb.hal, "efifb");
    ASSERT_EQ(efifb.nvidia, "");
    for (const char* why : {"tried-and-failed", "record-unreadable", "basic-display"}) {
        SCOPED_TRACE(why);
        openbook::gfx::NvidiaDisplay nv = kNvidiaOffered;
        nv.refused = why;
        Result want = efifb;
        want.nvidia = why;
        ExpectResult(Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kEarly, nv), want);
        ExpectResult(Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked, nv), want);
    }
}

// The card's family decides which firmware it needs, and a card older than Turing is never tried.
TEST(GpuProbe, NvidiaDisplayFirmware) {
    using openbook::gfx::NvidiaGsp;
    using openbook::gfx::NvidiaGspOf;
    EXPECT_EQ(NvidiaGspOf(0x1b80), NvidiaGsp::kNone);   // GTX 1080 (GP104)
    EXPECT_EQ(NvidiaGspOf(0x1d81), NvidiaGsp::kNone);   // TITAN V (GV100)
    EXPECT_EQ(NvidiaGspOf(0x1dff), NvidiaGsp::kNone);
    EXPECT_EQ(NvidiaGspOf(0x1e00), NvidiaGsp::kTu10x);
    EXPECT_EQ(NvidiaGspOf(0x1f08), NvidiaGsp::kTu10x);  // RTX 2060 (TU106)
    EXPECT_EQ(NvidiaGspOf(0x2182), NvidiaGsp::kTu10x);  // GTX 1660 Ti (TU116)
    EXPECT_EQ(NvidiaGspOf(0x20b0), NvidiaGsp::kTu10x);  // A100 (GA100)
    EXPECT_EQ(NvidiaGspOf(0x21ff), NvidiaGsp::kTu10x);
    EXPECT_EQ(NvidiaGspOf(0x2200), NvidiaGsp::kGa10x);
    EXPECT_EQ(NvidiaGspOf(0x2204), NvidiaGsp::kGa10x);  // RTX 3090 (GA102)
    EXPECT_EQ(NvidiaGspOf(0x2684), NvidiaGsp::kGa10x);  // RTX 4090 (AD102)
    EXPECT_EQ(NvidiaGspOf(0x2f58), NvidiaGsp::kGa10x);  // RTX 5070 Ti Laptop (GB205), the G14's

    const struct {
        const char* device;
        bool ga10x, tu10x;
        const char* hal;
        const char* nvidia;
    } cases[] = {
            {"0x2684", true, false, "nvidia", "chosen"},  // today's image: the newer families' firmware only
            {"0x2684", false, true, "efifb", "no-firmware"},
            {"0x1f08", true, false, "efifb", "no-firmware"},
            {"0x1f08", true, true, "nvidia", "chosen"},
            {"0x1f08", false, true, "nvidia", "chosen"},
            {"0x1b80", true, true, "efifb", "card-too-old"},
    };
    for (const auto& c : cases) {
        SCOPED_TRACE(std::string(c.device) + (c.ga10x ? " ga10x" : "") + (c.tu10x ? " tu10x" : ""));
        const Fixture f = FromLines({"fb efi-framebuffer.0 pci=0000:01:00.0 console=0",
                                     std::string("pci 0000:01:00.0 driver=- vendor=0x10de device=") + c.device +
                                             " class=0x030000"});
        const openbook::gfx::NvidiaDisplay nv{.offered = true, .gsp_ga10x = c.ga10x, .gsp_tu10x = c.tu10x,
                                              .refused = ""};
        const Result r = Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kEarly, nv);
        EXPECT_EQ(r.hal, c.hal);
        EXPECT_EQ(r.nvidia, c.nvidia);
        EXPECT_EQ(r.source, std::string(c.hal) == "nvidia" ? "pci" : "firmware");
        EXPECT_EQ(r.pci_slot, "0000:01:00.0");
    }
}

// The offer changes the answer only where it was the firmware's framebuffer on an NVIDIA card. Every other fixture
// decides as it did, the G14's in each of its modes among them, and nothing is said about NVIDIA's driver.
TEST(GpuProbe, NvidiaDisplayLeavesTheRestAlone) {
    const std::set<std::string> changed_early = {"efifb-no-pci-parent.txt"};
    const std::set<std::string> changed_checked = {"desktop-radeon-nvidia.txt", "radeon-unbound-nvidia.txt"};
    for (const auto& e : kExpectations) {
        if (changed_early.count(e.fixture)) continue;
        SCOPED_TRACE(std::string(e.fixture) + " early");
        const Fixture f = LoadFixture(e.fixture);
        ExpectResult(Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kEarly, kNvidiaOffered), e.want);
    }
    for (const auto& e : kChecked) {
        if (changed_checked.count(e.fixture)) continue;
        SCOPED_TRACE(std::string(e.fixture) + " checked");
        const Fixture f = LoadFixture(e.fixture);
        ExpectResult(Decide(f.devices, f.fw, f.fb, openbook::gfx::Stage::kChecked, kNvidiaOffered), e.want);
    }
}

TEST(GpuProbe, NvidiaLine) {
    EXPECT_EQ(FormatNvidia({}), "nv absent");
    ASSERT_TRUE(ParseNvidia("nv absent"));
    EXPECT_FALSE(ParseNvidia("nv absent")->offered);
    for (const char* line :
         {"nv offered=1 ga10x=1 tu10x=0 refused=-", "nv offered=1 ga10x=0 tu10x=1 refused=tried-and-failed"}) {
        const auto nv = ParseNvidia(line);
        ASSERT_TRUE(nv) << line;
        EXPECT_TRUE(nv->offered);
        EXPECT_EQ(FormatNvidia(*nv), line);
    }
    EXPECT_EQ(ParseNvidia("nv offered=1 ga10x=1 tu10x=0 refused=-")->refused, "");
    EXPECT_TRUE(ParseNvidia("nv offered=1 ga10x=1 tu10x=0 refused=-")->gsp_ga10x);
    EXPECT_FALSE(ParseNvidia("nv offered=1 ga10x=1 tu10x=0 refused=-")->gsp_tu10x);
    for (const char* bad : {"nv", "nv offered=0 ga10x=1 tu10x=0 refused=-", "nv offered=1 ga10x=2 tu10x=0 refused=-",
                            "nv offered=1 ga10x=1 refused=-", "nv offered=1 ga10x=1 tu10x=0 refused=",
                            "nv offered=1 ga10x=1 tu10x=0 refused=- more"}) {
        EXPECT_FALSE(ParseNvidia(bad)) << bad;
    }
}

// What the probe tells the selector about NVIDIA's driver as the display card, from what it reads on the device.
TEST(GpuProbe, NvidiaInputs) {
    TemporaryDir fw;
    const std::string dir = fw.path;
    auto put = [&](const std::string& file, const std::string& text) {
        ASSERT_EQ(mkdir((dir + "/615.78.08").c_str(), 0755) == 0 || errno == EEXIST, true);
        ASSERT_TRUE(android::base::WriteStringToFile(text, dir + "/615.78.08/" + file));
    };
    auto in = [&](bool offered, const char* record, const char* asked = "") {
        return NvidiaInputs({.offered = offered, .firmware = dir, .record = record, .asked = asked});
    };

    // Not offered: nothing else is looked at.
    put("gsp_ga10x.bin", "x");
    put("ucodes_ga10x.bin", "x");
    EXPECT_EQ(FormatNvidia(in(false, "clear")), "nv absent");

    // The firmware of a family: its two files, each with something in it, under one version's directory.
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=1 tu10x=0 refused=-");
    put("gsp_tu10x.bin", "x");  // the driver cannot start a card without the family's ucodes file
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=1 tu10x=0 refused=-");
    ASSERT_EQ(mkdir((dir + "/610.01").c_str(), 0755), 0);  // nor with it under another version
    ASSERT_TRUE(android::base::WriteStringToFile("x", dir + "/610.01/ucodes_tu10x.bin"));
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=1 tu10x=0 refused=-");
    put("ucodes_tu10x.bin", "");
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=1 tu10x=0 refused=-");
    put("ucodes_tu10x.bin", "x");
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=1 tu10x=1 refused=-");
    put("gsp_tu10x.bin", "");
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=1 tu10x=0 refused=-");
    put("gsp_tu10x.bin", "x");
    ASSERT_EQ(unlink((dir + "/615.78.08/ucodes_ga10x.bin").c_str()), 0);
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=0 tu10x=1 refused=-");
    put("ucodes_ga10x.bin", "x");
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=1 tu10x=1 refused=-");
    ASSERT_EQ(unlink((dir + "/615.78.08/gsp_ga10x.bin").c_str()), 0);
    ASSERT_EQ(mkdir((dir + "/615.78.08/gsp_ga10x.bin").c_str(), 0755), 0);  // a directory is not the file
    EXPECT_EQ(FormatNvidia(in(true, "clear")), "nv offered=1 ga10x=0 tu10x=1 refused=-");
    EXPECT_EQ(FormatNvidia(NvidiaInputs({.offered = true, .firmware = dir + "/none", .record = "clear"})),
              "nv offered=1 ga10x=0 tu10x=0 refused=-");

    // The record: only "clear" lets a boot try.
    EXPECT_EQ(in(true, "clear").refused, "");
    EXPECT_EQ(in(true, "").refused, "no-record-check");
    for (const char* word : {"tried-and-failed", "record-unreadable", "no-record-store", "loading", "arm-failed"}) {
        EXPECT_EQ(in(true, word).refused, word);
    }
    for (const char* odd : {"Clear", "clear ", "tried and failed", "x=1", "1"}) {
        EXPECT_EQ(in(true, odd).refused, "record-unknown") << odd;
    }
    // The stick's entry wins over a clear record, and only its exact word counts.
    EXPECT_EQ(in(true, "clear", "basic").refused, "basic-display-asked");
    EXPECT_EQ(in(true, "tried-and-failed", "basic").refused, "basic-display-asked");
    EXPECT_EQ(in(true, "clear", "basics").refused, "");
    EXPECT_EQ(in(true, "clear", "nvidia").refused, "");

    // And the selector acts on it: the fixture's RTX 4090 with the firmware's picture.
    const Fixture f = LoadFixture("nvidia-only-firmware-screen.txt");
    const auto& devices = f.devices;
    const auto& fb = f.fb;
    ASSERT_EQ(rmdir((dir + "/615.78.08/gsp_ga10x.bin").c_str()), 0);
    put("gsp_ga10x.bin", "x");
    EXPECT_EQ(Decide(devices, {}, fb, openbook::gfx::Stage::kEarly, in(true, "clear")).hal, "nvidia");
    EXPECT_EQ(Decide(devices, {}, fb, openbook::gfx::Stage::kEarly, in(true, "")).hal, "efifb");
    EXPECT_EQ(Decide(devices, {}, fb, openbook::gfx::Stage::kEarly, in(true, "")).nvidia, "no-record-check");
    EXPECT_EQ(Decide(devices, {}, fb, openbook::gfx::Stage::kEarly, in(true, "clear", "basic")).hal, "efifb");
    EXPECT_EQ(Decide(devices, {}, fb, openbook::gfx::Stage::kEarly, in(false, "clear")).hal, "efifb");
}

// After a failed attempt: the boot goes on on the firmware's picture only when nothing holds the controller and
// the picture is still there and on it.
TEST(GpuProbe, RecoverFromNvidia) {
    const std::string slot = "0000:01:00.0";
    const Device free_pci{.source = "pci", .node = slot, .driver = "", .pci_slot = slot, .vendor = 0x10de,
                          .device = 0x2684, .pci_class = 0x030000};
    Device held = free_pci;
    held.driver = "nvidia";
    const Device card{.source = "drm", .node = "card0", .driver = "nvidia", .pci_slot = slot, .vendor = 0x10de,
                      .device = 0x2684, .pci_class = 0x030000};
    const Device radeon{.source = "drm", .node = "card1", .driver = "amdgpu", .pci_slot = "0000:0b:00.0",
                        .vendor = 0x1002, .device = 0x164e, .pci_class = 0x030000};
    const openbook::gfx::FirmwareFb on_it{.device = true, .console = false, .pci = slot};

    EXPECT_EQ(RecoverFromNvidia({free_pci}, on_it, slot), NvidiaRecovery::kFirmware);
    EXPECT_EQ(RecoverFromNvidia({radeon, free_pci}, on_it, slot), NvidiaRecovery::kFirmware);
    // A driver has the controller, with or without a card.
    EXPECT_EQ(RecoverFromNvidia({held}, on_it, slot), NvidiaRecovery::kRestart);
    EXPECT_EQ(RecoverFromNvidia({card, held}, on_it, slot), NvidiaRecovery::kRestart);
    EXPECT_EQ(RecoverFromNvidia({free_pci, card}, on_it, slot), NvidiaRecovery::kRestart);
    // The picture is gone, on another controller, or on none the kernel names.
    EXPECT_EQ(RecoverFromNvidia({free_pci}, {}, slot), NvidiaRecovery::kRestart);
    EXPECT_EQ(RecoverFromNvidia({free_pci}, {.device = true, .console = false, .pci = "0000:0b:00.0"}, slot),
              NvidiaRecovery::kRestart);
    EXPECT_EQ(RecoverFromNvidia({free_pci}, {.device = true, .console = false, .pci = ""}, slot),
              NvidiaRecovery::kRestart);
    // The controller itself is not there any more, or was never named.
    EXPECT_EQ(RecoverFromNvidia({radeon}, on_it, slot), NvidiaRecovery::kRestart);
    EXPECT_EQ(RecoverFromNvidia({free_pci}, on_it, ""), NvidiaRecovery::kRestart);
}

TEST(GpuProbe, NvidiaKms) {
    const KmsFacts good{.driver = "nvidia-drm", .crtcs = 4, .connectors = 4, .connected = true, .modes = 2,
                        .width = 3840, .height = 2160, .formats = {0x36314752, 0x34325258}};
    EXPECT_EQ(CheckNvidiaKms(good), "");
    for (uint32_t format : {0x34324241u, 0x34324258u, 0x34325241u, 0x34325258u}) {
        KmsFacts k = good;
        k.formats = {format};
        EXPECT_EQ(CheckNvidiaKms(k), "") << std::hex << format;
    }
    KmsFacts k = good;
    k.error = "open-Permission denied";
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-open-Permission denied");
    k = good;
    k.driver = "nouveau";
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-other-driver");
    k = good;
    k.crtcs = 0;
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-no-crtc");
    k = good;
    k.connected = false;
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-not-connected");
    k = good;
    k.modes = 0;
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-no-mode");
    k = good;
    k.height = 0;
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-no-mode");
    k = good;
    k.formats = {0x36314752, 0x30334241};  // RGB565, ABGR2101010
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-no-rgb32");
    k.formats.clear();
    EXPECT_EQ(CheckNvidiaKms(k), "nvidia-no-rgb32");
}

}  // namespace
}  // namespace anybook::gpu_probe
