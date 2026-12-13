// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Host test of the attempt record in nvidia_display.cpp (ANAL-547): the real code on a directory of its own, with
// the kernel's list of mounts played by a file. tests/graphics/nvidia-display-record-test.sh builds and runs it.

#include "nvidia_display.h"

#include <sys/stat.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>

namespace nv = openbook::gfx::nvdisplay;

namespace {

int failures = 0;
std::string root;  // a new directory, given on the command line

void Check(bool ok, const char* what, const char* file, int line) {
    if (ok) return;
    failures++;
    fprintf(stderr, "FAIL %s:%d: %s\n", file, line, what);
}
#define CHECK(x) Check((x), #x, __FILE__, __LINE__)
#define CHECK_EQ(a, b) Check((a) == (b), #a " == " #b, __FILE__, __LINE__)

void Put(const std::string& path, const std::string& text) { std::ofstream(path, std::ios::trunc) << text; }

std::string Get(const std::string& path) {
    std::ifstream in(path);
    if (!in) return "<absent>";
    std::stringstream s;
    s << in.rdbuf();
    return s.str();
}

// A new store whose directory is a mounted ext4 filesystem, as far as the list of mounts says.
struct Fixture {
    nv::Store store;
    std::string record;
    explicit Fixture(const char* name) {
        const std::string base = root + "/" + name, meta = base + "/metadata";
        mkdir(base.c_str(), 0700);
        mkdir(meta.c_str(), 0700);
        store.dir = meta + "/openbook";
        mkdir(store.dir.c_str(), 0700);
        store.mounts = base + "/mounts";
        record = store.dir + "/nvidia-display";
        Mounts("/dev/block/dm-1 " + meta + " ext4 rw,seclabel,noatime 0 0\n");
    }
    void Mounts(const std::string& lines) { Put(store.mounts, "/dev/root / ext4 ro,seclabel 0 0\n" + lines); }
    std::string Meta() const { return store.dir.substr(0, store.dir.rfind('/')); }
};

void TheStore() {
    std::string why;
    Fixture f("store");
    CHECK(nv::StoreIsDurable(f.store, &why));

    // Before /metadata is mounted its directory is part of the root filesystem: it takes no record.
    f.Mounts("");
    CHECK(!nv::StoreIsDurable(f.store, &why));
    CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kNoRecordStore);
    CHECK(!nv::Arm(f.store, &why));
    CHECK_EQ(Get(f.record), "<absent>");

    f.Mounts("tmpfs " + f.Meta() + " tmpfs rw,seclabel 0 0\n");
    CHECK(!nv::StoreIsDurable(f.store, &why));
    f.Mounts("/dev/block/dm-1 " + f.Meta() + " ext4 ro,seclabel 0 0\n");
    CHECK(!nv::StoreIsDurable(f.store, &why));
    // "rootwait" is not "ro".
    f.Mounts("/dev/block/dm-1 " + f.Meta() + " f2fs rootwait,rw 0 0\n");
    CHECK(nv::StoreIsDurable(f.store, &why));
    // The later mount at the same point is the one on top.
    f.Mounts("/dev/block/dm-1 " + f.Meta() + " ext4 rw 0 0\ntmpfs " + f.Meta() + " tmpfs rw 0 0\n");
    CHECK(!nv::StoreIsDurable(f.store, &why));
    // A deeper mount decides, a shallower one does not.
    f.Mounts("tmpfs " + f.Meta() + " tmpfs rw 0 0\n/dev/block/dm-2 " + f.store.dir + " ext4 rw 0 0\n");
    CHECK(nv::StoreIsDurable(f.store, &why));
    // A mount point whose name is only the start of the directory's name is another place.
    f.Mounts("/dev/block/dm-1 " + f.Meta().substr(0, f.Meta().size() - 2) + " ext4 rw 0 0\n");
    CHECK(!nv::StoreIsDurable(f.store, &why));
    // No list of mounts, no answer.
    unlink(f.store.mounts.c_str());
    CHECK(!nv::StoreIsDurable(f.store, &why));
    CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kNoRecordStore);

    Fixture gone("store-gone");
    rmdir(gone.store.dir.c_str());
    CHECK(!nv::StoreIsDurable(gone.store, &why));
    CHECK(!nv::Arm(gone.store, &why));
}

void AnAttemptThatWorks() {
    std::string error;
    for (const bool frame_first : {true, false}) {
        Fixture f(frame_first ? "works-frame-first" : "works-boot-first");
        CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kClear);
        CHECK_EQ(nv::Describe(f.store), "none");
        CHECK(nv::Arm(f.store, &error));
        CHECK_EQ(Get(f.record), "state=loading frame=0 booted=0\n");
        CHECK_EQ(Get(f.store.dir + "/.nvidia-display.tmp"), "<absent>");

        const nv::Signal first = frame_first ? nv::Signal::kFrame : nv::Signal::kBooted;
        const nv::Signal second = frame_first ? nv::Signal::kBooted : nv::Signal::kFrame;
        CHECK(!nv::Seen(f.store, first));
        CHECK_EQ(nv::Describe(f.store), frame_first ? "loading frame=1 booted=0" : "loading frame=0 booted=1");
        CHECK(!nv::Seen(f.store, first));  // one signal twice is still one signal
        CHECK_EQ(nv::Describe(f.store), frame_first ? "loading frame=1 booted=0" : "loading frame=0 booted=1");
        CHECK(nv::Seen(f.store, second));
        CHECK_EQ(Get(f.record), "<absent>");
        CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kClear);
        CHECK(nv::Arm(f.store, &error));  // and the next boot may try again
    }
}

void AnAttemptThatNeverConfirmed() {
    std::string error;
    // The boot stopped at any point after the record was written: with neither signal, or with only one.
    for (const char* left : {"state=loading frame=0 booted=0\n", "state=loading frame=1 booted=0\n",
                             "state=loading frame=0 booted=1\n"}) {
        Fixture f("never-confirmed");
        Put(f.record, left);
        CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kTriedAndFailed);
        CHECK_EQ(Get(f.record), "state=failed\n");
        // It stays so: later boots, a late signal and another Arm change nothing.
        CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kTriedAndFailed);
        CHECK(!nv::Seen(f.store, nv::Signal::kFrame));
        CHECK(!nv::Seen(f.store, nv::Signal::kBooted));
        CHECK(!nv::Arm(f.store, &error));
        CHECK_EQ(Get(f.record), "state=failed\n");
        CHECK_EQ(nv::Describe(f.store), "failed");
        // Until the owner asks for another attempt.
        CHECK(nv::Reset(f.store));
        CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kClear);
        CHECK(nv::Arm(f.store, &error));
    }

    // The card failed its check in the same boot.
    Fixture f("failed-check");
    CHECK(nv::Arm(f.store, &error));
    CHECK(nv::Seen(f.store, nv::Signal::kBooted) == false);
    CHECK(nv::Fail(f.store));
    CHECK_EQ(Get(f.record), "state=failed\n");
    CHECK(!nv::Seen(f.store, nv::Signal::kFrame));
    CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kTriedAndFailed);
}

void ARecordThatCannotBeRead() {
    std::string error;
    for (const char* text :
         {"", "state=loading", "state=loading frame=0 booted=0", "state=loading frame=0 booted=0 ",
          "state=loading frame=2 booted=0\n", "state=loading frame=0 booted=0\n\n", "state=failed", "state=failed\nx",
          "state=clear\n", " state=failed\n", "STATE=FAILED\n"}) {
        Fixture f("unreadable");
        Put(f.record, text);
        CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kRecordUnreadable);
        CHECK_EQ(nv::Describe(f.store), "unreadable");
        CHECK(!nv::Arm(f.store, &error));
        CHECK(!nv::Seen(f.store, nv::Signal::kFrame));
        CHECK(!nv::Seen(f.store, nv::Signal::kBooted));
        CHECK_EQ(Get(f.record), text);  // and it is left as found
        CHECK(nv::Reset(f.store));
        CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kClear);
    }

    // Something that is not a file where the record belongs.
    Fixture f("unreadable-dir");
    mkdir(f.record.c_str(), 0700);
    CHECK_EQ(nv::AtBoot(f.store), nv::Verdict::kRecordUnreadable);
    CHECK(!nv::Arm(f.store, &error));
}

void OutsideAnAttempt() {
    Fixture f("outside");
    CHECK(!nv::Seen(f.store, nv::Signal::kFrame));
    CHECK(!nv::Seen(f.store, nv::Signal::kBooted));
    CHECK_EQ(Get(f.record), "<absent>");
    CHECK(nv::Reset(f.store));  // nothing to forget is not an error
}

void ARecordThatCannotBeWritten() {
    if (geteuid() == 0) return;  // root writes anywhere
    std::string error;
    Fixture f("no-write");
    chmod(f.store.dir.c_str(), 0500);
    CHECK(!nv::Arm(f.store, &error));
    CHECK(!error.empty());
    CHECK_EQ(Get(f.record), "<absent>");
    chmod(f.store.dir.c_str(), 0700);
}

void Names() {
    CHECK_EQ(std::string(nv::VerdictName(nv::Verdict::kClear)), "clear");
    CHECK_EQ(std::string(nv::VerdictName(nv::Verdict::kTriedAndFailed)), "tried-and-failed");
    CHECK_EQ(std::string(nv::VerdictName(nv::Verdict::kRecordUnreadable)), "record-unreadable");
    CHECK_EQ(std::string(nv::VerdictName(nv::Verdict::kNoRecordStore)), "no-record-store");
}

// The steps as openbook-gfx-mode runs them: what init is told, and with which exit status.
void Steps() {
    struct {
        std::string publish, log;
        int Run(const nv::Store& store, const char* step) { return nv::Step(store, step, &publish, &log); }
    } s;
    Fixture f("steps");
    CHECK_EQ(s.Run(f.store, "check"), 0);
    CHECK_EQ(s.publish, "clear");
    CHECK_EQ(s.Run(f.store, "arm"), 0);
    CHECK_EQ(s.publish, "loading");
    CHECK_EQ(s.Run(f.store, "arm"), 1);  // not twice
    CHECK_EQ(s.publish, "arm-failed");
    CHECK_EQ(s.Run(f.store, "booted"), 0);
    CHECK_EQ(s.publish, "");
    CHECK_EQ(s.log, "booted: loading frame=0 booted=0 -> loading frame=0 booted=1");
    CHECK_EQ(s.Run(f.store, "frame"), 0);
    CHECK_EQ(s.publish, "confirmed");
    CHECK_EQ(s.Run(f.store, "frame"), 0);  // a later report is not news
    CHECK_EQ(s.publish, "");

    CHECK_EQ(s.Run(f.store, "arm"), 0);
    CHECK_EQ(s.Run(f.store, "fail"), 0);
    CHECK_EQ(s.publish, "tried-and-failed");
    CHECK_EQ(s.Run(f.store, "check"), 0);
    CHECK_EQ(s.publish, "tried-and-failed");
    CHECK_EQ(s.Run(f.store, "arm"), 1);
    CHECK_EQ(s.publish, "arm-failed");
    CHECK_EQ(s.Run(f.store, "reset"), 0);
    CHECK_EQ(s.publish, "");
    CHECK_EQ(s.log, "reset: failed -> none");
    CHECK_EQ(s.Run(f.store, "check"), 0);
    CHECK_EQ(s.publish, "clear");

    Put(f.record, "state=loading frame=1 booted=0\n");
    CHECK_EQ(s.Run(f.store, "check"), 0);
    CHECK_EQ(s.publish, "tried-and-failed");
    Put(f.record, "?");
    CHECK_EQ(s.Run(f.store, "check"), 0);
    CHECK_EQ(s.publish, "record-unreadable");
    CHECK_EQ(s.Run(f.store, "arm"), 1);
    CHECK_EQ(s.publish, "arm-failed");

    f.Mounts("");
    CHECK_EQ(s.Run(f.store, "check"), 0);
    CHECK_EQ(s.publish, "no-record-store");
    CHECK(s.log.find("no filesystem of its own") != std::string::npos);
    CHECK_EQ(s.Run(f.store, "arm"), 1);
    CHECK_EQ(s.publish, "arm-failed");

    CHECK_EQ(s.Run(f.store, "load"), 2);
    CHECK_EQ(s.publish, "");

    // Outside an attempt an ordinary boot completes without any of this.
    Fixture plain("steps-plain");
    CHECK_EQ(s.Run(plain.store, "booted"), 0);
    CHECK_EQ(s.publish, "");
    CHECK_EQ(Get(plain.record), "<absent>");

    // The card failed its check and the firmware's picture is gone.
    Fixture gone("steps-restart");
    CHECK_EQ(s.Run(gone.store, "arm"), 0);
    CHECK_EQ(s.Run(gone.store, "restart"), nv::kRestart);
    CHECK_EQ(s.publish, "tried-and-failed");
    CHECK_EQ(Get(gone.record), "state=failed\n");
    // Even when the failure cannot be written, the PC restarts, and the record left behind still refuses.
    Fixture stuck("steps-restart-no-write");
    stuck.Mounts("");
    CHECK_EQ(s.Run(stuck.store, "restart"), nv::kRestart);
    CHECK_EQ(s.publish, "tried-and-failed");
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s NEW-DIRECTORY\n", argv[0]);
        return 2;
    }
    root = argv[1];
    TheStore();
    AnAttemptThatWorks();
    AnAttemptThatNeverConfirmed();
    ARecordThatCannotBeRead();
    OutsideAnAttempt();
    ARecordThatCannotBeWritten();
    Names();
    Steps();
    if (failures) {
        fprintf(stderr, "nvidia-display-record-test: %d check(s) failed\n", failures);
        return 1;
    }
    puts("nvidia-display-record-test: ok");
    return 0;
}
