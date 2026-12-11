// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// openbook-hwid: loads the kernel modules this PC's hardware IDs ask for (docs/kernel.md, "Loading by hardware ID").
//
//   openbook-hwid cold                 read every modalias under /sys/devices once, load what matches, exit
//   openbook-hwid watch                open the kernel's uevent socket, make the same pass once, then load on every
//                                      "add" event that carries a modalias
//   openbook-hwid match MODALIAS...    print what the table gives for each modalias; loads nothing
//   openbook-hwid load MODALIAS...     load what each modalias asks for, as if a device with that ID had appeared
//                                      (a check of the modules and their dependencies; no device is bound)
//   options: --table FILE (default <modules>/modules.hwid), --modules DIR (default /vendor/lib/modules),
//            --sys DIR (default /sys/devices), --dry-run (cold, watch and load: say what would load, load nothing)
//
// init runs `cold` only after vendor.openbook.dlkm, the fixed list, has exited, and starts `watch` right after it
// (init.openbook.rc). The table holds only the modules that are loaded by ID, so an ID can never load or reorder a
// module of the fixed list: those appear here only as dependencies, and are loaded by then. Dependencies, soft
// dependencies, options and the blocklist are the image's own (libmodprobe on modules.dep and the rest); its
// modules.alias is not used. request_module is off in this kernel, so nothing a driver asks the kernel to fetch
// arrives: such helpers are soft dependencies in modules.softdep.

#include <dirent.h>
#include <errno.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <iostream>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>

#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/strings.h>
#include <android-base/unique_fd.h>
#include <cutils/uevent.h>
#include <modprobe/modprobe.h>
#include <modprobe/module_config.h>

#include "alias_table.h"

using openbook::hwid::AliasTable;

namespace {

struct Options {
    std::string modules = "/vendor/lib/modules";
    std::string table;
    std::string sys = "/sys/devices";
    bool dry_run = false;
};

struct Counts {
    int asked = 0;    // modules a modalias asked for that were not loaded yet
    int loaded = 0;
    int failed = 0;
};

// The modules' canonical names: file names with '-' written as '_', as /sys/module has them.
std::string Canonical(std::string module) {
    std::replace(module.begin(), module.end(), '-', '_');
    return module;
}

// None of the table's modules is built in, so /sys/module/<name> exists exactly while one is loaded.
bool IsLoaded(const std::string& module) {
    return access(("/sys/module/" + Canonical(module)).c_str(), F_OK) == 0;
}

// libmodprobe on the image's own module data, minus its alias file: a module is only ever asked for by name here.
std::unique_ptr<Modprobe> NewModprobe(const Options& opt) {
    ModuleConfig config = ModuleConfig::Parse({opt.modules});
    config.module_aliases.clear();
    return std::make_unique<Modprobe>(std::move(config), /* use_blocklist= */ true);
}

class Loader {
  public:
    Loader(const Options& opt, const AliasTable& table) : opt_(opt), table_(table) {}

    // Loads what `modalias` asks for. `where` is the device's sysfs path, for the log.
    void Handle(const std::string& modalias, const std::string& where, Counts* counts) {
        for (const std::string& module : table_.Match(modalias)) {
            // A module that refused once (acpi-cpufreq where amd-pstate drives the CPU) is not tried again.
            if (IsLoaded(module) || failed_.count(module)) continue;
            counts->asked++;
            LOG(INFO) << modalias << " (" << where << ") asks for " << module;
            if (opt_.dry_run) continue;
            // A fresh view for every request: libmodprobe remembers what it loaded, and a module can be removed
            // again while `watch` runs.
            if (NewModprobe(opt_)->LoadWithAliases(module, /* strict= */ true)) {
                counts->loaded++;
            } else {
                // libmodprobe has logged the module's path and the kernel's error.
                counts->failed++;
                failed_.insert(module);
                LOG(ERROR) << module << " for " << modalias << " did not load; skipped";
            }
        }
    }

    // One pass over every device that exists now. Returns the number of modalias files read.
    int Pass(Counts* counts) {
        std::map<std::string, std::string> found;   // modalias -> the first device that has it
        int unreadable = 0;
        const int files = Walk(opt_.sys, &found, &unreadable);
        if (unreadable) LOG(WARNING) << unreadable << " directories under " << opt_.sys << " could not be read";
        // By device path, so the order is the same on every boot of the same PC.
        std::vector<std::pair<std::string, std::string>> devices;
        for (const auto& [modalias, where] : found) devices.emplace_back(where, modalias);
        std::sort(devices.begin(), devices.end());
        for (const auto& [where, modalias] : devices) Handle(modalias, where, counts);
        return files;
    }

  private:
    int Walk(const std::string& dir, std::map<std::string, std::string>* found, int* unreadable) {
        std::unique_ptr<DIR, int (*)(DIR*)> d(opendir(dir.c_str()), closedir);
        if (!d) {
            (*unreadable)++;
            return 0;
        }
        int files = 0;
        std::vector<std::string> subdirs;
        while (const dirent* e = readdir(d.get())) {
            const std::string name = e->d_name;
            if (name == "." || name == "..") continue;
            // Real directories only: the links (subsystem, driver, device, ...) lead back into the same tree. Every
            // device has a "power" directory of attributes; no device is called that.
            if (e->d_type == DT_DIR) {
                if (name != "power") subdirs.push_back(name);
            } else if (e->d_type == DT_REG && name == "modalias") {
                std::string modalias;
                if (android::base::ReadFileToString(dir + "/modalias", &modalias)) {
                    files++;
                    modalias = android::base::Trim(modalias);
                    if (!modalias.empty()) found->emplace(modalias, dir);
                }
            }
        }
        std::sort(subdirs.begin(), subdirs.end());
        for (const std::string& name : subdirs) files += Walk(dir + "/" + name, found, unreadable);
        return files;
    }

    const Options& opt_;
    const AliasTable& table_;
    std::set<std::string> failed_;
};

long MsSince(std::chrono::steady_clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count();
}

void LogPass(const char* name, int files, const Counts& c, long ms) {
    LOG(INFO) << name << ": " << files << " modaliases read, " << c.asked << " modules asked for, " << c.loaded
              << " loaded, " << c.failed << " failed, " << ms << " ms";
}

int Cold(const Options& opt, const AliasTable& table) {
    const auto start = std::chrono::steady_clock::now();
    Loader loader(opt, table);
    Counts counts;
    const int files = loader.Pass(&counts);
    LogPass("cold pass", files, counts, MsSince(start));
    return 0;
}

int Load(const Options& opt, const AliasTable& table, const std::vector<std::string>& modaliases) {
    const auto start = std::chrono::steady_clock::now();
    Loader loader(opt, table);
    Counts counts;
    for (const std::string& modalias : modaliases) loader.Handle(modalias, "given by hand", &counts);
    LogPass("load", static_cast<int>(modaliases.size()), counts, MsSince(start));
    return counts.failed ? 1 : 0;
}

// One uevent: "add@/devices/..." then NUL-separated KEY=value fields.
void HandleEvent(const char* msg, ssize_t len, Loader* loader) {
    std::string action, devpath, modalias;
    for (const char* p = msg; p < msg + len; p += strlen(p) + 1) {
        if (!strncmp(p, "ACTION=", 7)) {
            action = p + 7;
        } else if (!strncmp(p, "DEVPATH=", 8)) {
            devpath = p + 8;
        } else if (!strncmp(p, "MODALIAS=", 9)) {
            modalias = p + 9;
        }
    }
    if (action != "add" || modalias.empty()) return;
    Counts counts;
    loader->Handle(modalias, "/sys" + devpath, &counts);
}

int Watch(const Options& opt, const AliasTable& table) {
    // The socket first, the pass second: a device that appears in between is seen by one of them.
    android::base::unique_fd fd(uevent_open_socket(64 * 1024, /* passcred= */ true));
    if (fd < 0) {
        PLOG(ERROR) << "cannot open the uevent socket";
        return 1;
    }
    Loader loader(opt, table);
    bool pass = true;
    for (;;) {
        if (pass) {
            const auto start = std::chrono::steady_clock::now();
            Counts counts;
            const int files = loader.Pass(&counts);
            LogPass("watch pass", files, counts, MsSince(start));
            pass = false;
        }
        char msg[16 * 1024 + 1];
        // Kernel events only: the helper drops anything that is not the kernel's multicast, sent as root.
        const ssize_t len = TEMP_FAILURE_RETRY(uevent_kernel_multicast_recv(fd.get(), msg, sizeof(msg) - 1));
        if (len < 0 && errno == ENOBUFS) {
            LOG(WARNING) << "uevents were lost (socket buffer full); reading every device again";
            pass = true;
            continue;
        }
        if (len <= 0) continue;
        msg[len] = '\0';
        HandleEvent(msg, len, &loader);
    }
}

int Usage() {
    std::cerr << "usage: openbook-hwid [--table FILE] [--modules DIR] [--sys DIR] [--dry-run] cold|watch\n"
                 "       openbook-hwid [--table FILE] match MODALIAS...\n"
                 "       openbook-hwid [--table FILE] [--modules DIR] [--dry-run] load MODALIAS...\n";
    return 2;
}

}  // namespace

int main(int argc, char** argv) {
    Options opt;
    std::vector<std::string> args;
    for (int i = 1; i < argc; i++) {
        const std::string a = argv[i];
        if (a == "--dry-run") {
            opt.dry_run = true;
        } else if ((a == "--table" || a == "--modules" || a == "--sys") && i + 1 < argc) {
            (a == "--table" ? opt.table : a == "--modules" ? opt.modules : opt.sys) = argv[++i];
        } else {
            args.push_back(a);
        }
    }
    if (args.empty()) return Usage();
    if (opt.table.empty()) opt.table = opt.modules + "/modules.hwid";
    const std::string mode = args[0];
    const bool service = mode == "cold" || mode == "watch";
    const bool by_hand = mode == "match" || mode == "load";
    if (!service && (!by_hand || args.size() < 2)) return Usage();

    // Whatever loads modules writes to the kernel log, next to modprobe's lines for the fixed list. `match` answers
    // on stdout.
    android::base::InitLogging(argv, mode == "match" ? &android::base::StderrLogger : &android::base::KernelLogger);
    android::base::SetDefaultTag("openbook-hwid");

    AliasTable table;
    std::string error;
    if (!table.Load(opt.table, &error)) {
        // An image whose kernel has no table (an older vendor_dlkm) loads nothing by ID; that is not a failure.
        LOG(service ? android::base::WARNING : android::base::ERROR) << "no alias table: " << error;
        if (mode == "watch") pause();   // stay up, so init does not count an exit
        return service ? 0 : 1;
    }

    if (mode == "match") {
        for (size_t i = 1; i < args.size(); i++) {
            std::cout << args[i] << ":";
            for (const std::string& module : table.Match(args[i])) std::cout << " " << module;
            std::cout << "\n";
        }
        return 0;
    }
    LOG(INFO) << mode << ": " << table.size() << " aliases in " << opt.table;
    if (mode == "load") return Load(opt, table, {args.begin() + 1, args.end()});
    return mode == "cold" ? Cold(opt, table) : Watch(opt, table);
}
