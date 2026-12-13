// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

#include "nvidia_display.h"

#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include <sstream>

#include "gfx_util.h"

namespace openbook::gfx::nvdisplay {
namespace {

using util::ReadFile;

const char kName[] = "nvidia-display";

struct Record {
    enum { kNone, kLoading, kFailed, kUnreadable } state = kNone;
    bool frame = false, booted = false;
};

std::string Path(const Store& store) { return store.dir + "/" + kName; }

// Exactly what Text() writes, and nothing else: a record that reads differently is not guessed at.
Record Load(const Store& store) {
    Record r;
    std::string text;
    if (!ReadFile(Path(store), &text)) {
        r.state = errno == ENOENT ? Record::kNone : Record::kUnreadable;
        return r;
    }
    if (text == "state=failed\n") {
        r.state = Record::kFailed;
    } else if (text.size() == sizeof("state=loading frame=0 booted=0\n") - 1 &&
               text.compare(0, 20, "state=loading frame=") == 0 && text.compare(21, 8, " booted=") == 0 &&
               (text[20] == '0' || text[20] == '1') && (text[29] == '0' || text[29] == '1') && text[30] == '\n') {
        r.state = Record::kLoading;
        r.frame = text[20] == '1';
        r.booted = text[29] == '1';
    } else {
        r.state = Record::kUnreadable;
    }
    return r;
}

std::string Text(const Record& r) {
    if (r.state == Record::kFailed) return "state=failed\n";
    return std::string("state=loading frame=") + (r.frame ? "1" : "0") + " booted=" + (r.booted ? "1" : "0") + "\n";
}

bool SyncDir(const std::string& dir) {
    const int fd = open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return false;
    const bool ok = fsync(fd) == 0;
    close(fd);
    return ok;
}

// The new bytes reach the disk before the name points at them, and the name before the caller goes on. As
// gfx_mode.cpp's AtomicWrite, always durable.
bool Write(const Store& store, const Record& r) {
    const std::string tmp = store.dir + "/." + kName + ".tmp", data = Text(r);
    const int fd = open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    if (fd < 0) return false;
    size_t off = 0;
    bool ok = true;
    while (ok && off < data.size()) {
        const ssize_t n = write(fd, data.data() + off, data.size() - off);
        if (n < 0 && errno == EINTR) continue;
        ok = n > 0;
        if (ok) off += n;
    }
    ok = ok && fsync(fd) == 0;
    ok = close(fd) == 0 && ok;
    if (!ok || rename(tmp.c_str(), Path(store).c_str()) != 0) {
        unlink(tmp.c_str());
        return false;
    }
    return SyncDir(store.dir);
}

bool Remove(const Store& store) {
    if (unlink(Path(store).c_str()) != 0 && errno != ENOENT) return false;
    return SyncDir(store.dir);
}

}  // namespace

const char* VerdictName(Verdict v) {
    switch (v) {
        case Verdict::kClear: return "clear";
        case Verdict::kTriedAndFailed: return "tried-and-failed";
        case Verdict::kRecordUnreadable: return "record-unreadable";
        default: return "no-record-store";
    }
}

bool StoreIsDurable(const Store& store, std::string* why) {
    std::string text;
    if (!ReadFile(store.mounts, &text)) {
        *why = "cannot read " + store.mounts;
        return false;
    }
    // The filesystem DIR is on: the mount point that is the longest leading part of its path. Where the same
    // point is mounted twice, the later line is the one on top.
    std::string point, type, options;
    std::istringstream lines(text);
    for (std::string line; std::getline(lines, line);) {
        std::istringstream in(line);
        std::string dev, at, fs, opts;
        if (!(in >> dev >> at >> fs >> opts)) continue;
        const bool under = at == "/" || store.dir == at ||
                           (store.dir.size() > at.size() && store.dir.compare(0, at.size(), at) == 0 &&
                            store.dir[at.size()] == '/');
        if (under && at.size() >= point.size()) {
            point = at;
            type = fs;
            options = opts;
        }
    }
    if (point.empty() || point == "/") {
        *why = "no filesystem of its own is mounted for " + store.dir;
        return false;
    }
    if (type == "tmpfs" || type == "ramfs" || type == "rootfs" || type == "overlay" || type == "devtmpfs") {
        *why = point + " is " + type + ", which a restart does not keep";
        return false;
    }
    if (options == "ro" || options.compare(0, 3, "ro,") == 0) {
        *why = point + " is mounted read-only";
        return false;
    }
    struct stat st;
    if (stat(store.dir.c_str(), &st) != 0 || !S_ISDIR(st.st_mode)) {
        *why = store.dir + " is not a directory";
        return false;
    }
    return true;
}

Verdict AtBoot(const Store& store) {
    std::string why;
    if (!StoreIsDurable(store, &why)) return Verdict::kNoRecordStore;
    Record r = Load(store);
    switch (r.state) {
        case Record::kNone: return Verdict::kClear;
        case Record::kUnreadable: return Verdict::kRecordUnreadable;
        case Record::kLoading:
            // Left over from a boot that never confirmed it. If this write fails the record still says loading,
            // and the next boot reads it the same way.
            r.state = Record::kFailed;
            Write(store, r);
            return Verdict::kTriedAndFailed;
        default: return Verdict::kTriedAndFailed;
    }
}

bool Arm(const Store& store, std::string* error) {
    if (!StoreIsDurable(store, error)) return false;
    const Record before = Load(store);
    if (before.state != Record::kNone) {
        *error = "a record is there already: " + Describe(store);
        return false;
    }
    Record r;
    r.state = Record::kLoading;
    if (!Write(store, r)) {
        *error = std::string("cannot write the record: ") + strerror(errno);
        return false;
    }
    const Record after = Load(store);
    if (after.state != Record::kLoading || after.frame || after.booted) {
        *error = "the record does not read back as written";
        return false;
    }
    return true;
}

bool Seen(const Store& store, Signal signal) {
    Record r = Load(store);
    if (r.state != Record::kLoading) return false;
    (signal == Signal::kFrame ? r.frame : r.booted) = true;
    if (r.frame && r.booted) return Remove(store);
    Write(store, r);
    return false;
}

bool Fail(const Store& store) {
    Record r;
    r.state = Record::kFailed;
    return Write(store, r);
}

bool Reset(const Store& store) { return Remove(store); }

std::string Describe(const Store& store) {
    const Record r = Load(store);
    switch (r.state) {
        case Record::kNone: return "none";
        case Record::kFailed: return "failed";
        case Record::kUnreadable: return "unreadable";
        default: return std::string("loading frame=") + (r.frame ? "1" : "0") + " booted=" + (r.booted ? "1" : "0");
    }
}

int Step(const Store& store, const std::string& step, std::string* publish, std::string* log) {
    publish->clear();
    int status = 0;
    if (step == "check") {
        std::string why;
        const Verdict v = AtBoot(store);
        *publish = VerdictName(v);
        *log = std::string("check: ") + VerdictName(v);
        if (v == Verdict::kNoRecordStore && !StoreIsDurable(store, &why)) *log += " (" + why + ")";
    } else if (step == "arm") {
        std::string error;
        const bool armed = Arm(store, &error);
        *publish = armed ? "loading" : "arm-failed";
        *log = armed ? "arm: the attempt is on record" : "arm: refused, " + error;
        status = armed ? 0 : 1;
    } else if (step == "frame" || step == "booted") {
        const std::string before = Describe(store);
        if (Seen(store, step == "frame" ? Signal::kFrame : Signal::kBooted)) {
            *publish = "confirmed";
            *log = step + ": the desktop is up on NVIDIA's driver, record cleared";
        } else {
            *log = step + ": " + before + " -> " + Describe(store);
        }
    } else if (step == "fail" || step == "restart") {
        // If the write fails the record still says loading, which the next boot reads as a failed attempt too.
        const bool ok = Fail(store);
        *publish = "tried-and-failed";
        *log = step + (ok ? ": recorded" : ": the record could not be written, " + Describe(store));
        status = step == "restart" ? kRestart : ok ? 0 : 1;
    } else if (step == "reset") {
        const std::string before = Describe(store);
        const bool ok = Reset(store);
        *log = "reset: " + before + " -> " + Describe(store);
        status = ok ? 0 : 1;
    } else {
        *log = "no such step: " + step;
        status = 2;
    }
    return status;
}

}  // namespace openbook::gfx::nvdisplay
