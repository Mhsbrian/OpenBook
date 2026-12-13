// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// NVIDIA's own driver as the display card (ANAL-547): the record of an attempt, kept across restarts.
//
// Loading NVIDIA's driver onto the card the firmware's picture is on can end with no picture at all, and a boot
// that hangs there cannot say so. So the attempt is written down before the load, on storage that survives a
// restart, and taken back only when the desktop is known to be on the screen. A boot that finds the note of an
// earlier attempt still there does not try again: it starts the basic desktop on the firmware's picture.
//
//   (no record) --Arm--> loading --both signals--> (no record)
//                           |
//                           +--the next boot, or Fail--> failed --Reset--> (no record)
//
// The two signals are the composer's first frame whose flip completed on the chosen output, and the end of the
// boot. They come in either order. Plain C++17 with no Android libraries, so the host test runs the real code.

#pragma once

#include <string>

namespace openbook::gfx::nvdisplay {

struct Store {
    std::string dir;                      // where the record is kept: /metadata/openbook/gfx
    std::string mounts = "/proc/mounts";  // the kernel's list of mounted filesystems
};

// What this boot may do.
enum class Verdict {
    kClear,             // no attempt is on record: one may be made
    kTriedAndFailed,    // an attempt was made and never confirmed
    kRecordUnreadable,  // there is a record and it cannot be read: nothing is known, so nothing is tried
    kNoRecordStore,     // nowhere to keep a record across a restart
};
// clear, tried-and-failed, record-unreadable, no-record-store: the words anybook_gpu_probe passes on as
// NvidiaDisplay::refused (all but clear).
const char* VerdictName(Verdict v);

// DIR is on a mounted filesystem of its own that is writable and on a disk: not the root filesystem, not memory
// (tmpfs, ramfs), not an overlay. A directory that merely exists and takes writes is not enough: before /metadata
// is mounted, it is a directory of the root filesystem. WHY says what was found when the answer is no.
bool StoreIsDurable(const Store& store, std::string* why);

// At the start of a boot, before anything is decided. An attempt still marked as loading was never confirmed: it
// is marked failed, and stays so.
Verdict AtBoot(const Store& store);

// Before the driver is loaded. True only when the record now says loading and that is on the disk: written to a
// new file, synced, renamed over the record, the directory synced, and read back. Anything less is false, and the
// load must not happen.
bool Arm(const Store& store, std::string* error);

enum class Signal { kFrame, kBooted };
// One of the two signals was seen. True when both now have been and the record is gone. Outside an attempt it
// changes nothing.
bool Seen(const Store& store, Signal signal);

// The attempt is over without a desktop (the card failed its check): failed, so that the next boot does not try.
bool Fail(const Store& store);

// Forget the record, whatever it says: the owner asks for another attempt.
bool Reset(const Store& store);

// The record as one line for a log: "none", "loading frame=1 booted=0", "failed", "unreadable".
std::string Describe(const Store& store);

// One point of the boot, as openbook-gfx-mode runs it (`openbook-gfx-mode nvidia-display STEP`):
//   check   early init, before the stack selector decides: AtBoot
//   arm     the selector chose NVIDIA's driver; before the driver is loaded
//   frame   the composer's first frame whose flip completed on the chosen output
//   booted  boot completed
//   fail    the attempt ended without a card Android can draw on, and the boot goes on without NVIDIA's driver
//   restart the same, where the firmware's picture is gone: the PC has to restart to the basic display
//   reset   the owner asks for another attempt
// Returns the exit status: 0 done, 1 refused or failed, 2 no such step, 3 (kRestart) done and the PC must now
// restart, which the caller does. PUBLISH is the new value of
// vendor.openbook.gfx.nvidia_display, or empty to leave it: a verdict's name from check; loading once the attempt
// is on the disk, which is the only value init loads the driver on; confirmed; tried-and-failed; arm-failed.
// LOG is one line saying what happened.
constexpr int kRestart = 3;
int Step(const Store& store, const std::string& step, std::string* publish, std::string* log);

}  // namespace openbook::gfx::nvdisplay
