// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The hardware-ID loader's alias table (docs/kernel.md, "Loading by hardware ID"): which module a device's modalias
// asks for. The table is a file of its own in vendor_dlkm, /vendor/lib/modules/modules.hwid, in modules.alias's
// format, and holds only the modules that are loaded by ID. Standard C++ only, so the host test compiles this file
// as it is (tests/hwid/alias-table-test.sh).

#pragma once

#include <istream>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace openbook::hwid {

// A modalias or pattern as kmod compares them: '-' and '_' are the same character, except inside a [...] set.
std::string Normalize(const std::string& alias);

class AliasTable {
  public:
    // Reads "alias <pattern> <module>" lines; blank lines and '#' comments are skipped. Any other line is an error:
    // false, with the line number and reason in *error. A table that failed to parse matches nothing.
    bool Parse(std::istream& in, std::string* error);
    bool Load(const std::string& path, std::string* error);

    // The modules whose patterns match `modalias` (fnmatch, as kmod and libmodprobe do), each once, in table order.
    std::vector<std::string> Match(const std::string& modalias) const;

    size_t size() const { return size_; }

  private:
    struct Entry {
        size_t order;
        std::string pattern;
        std::string module;
    };
    // Patterns by the bus name before the first ':' ("pci", "usb", ...), so a modalias is compared with its own
    // bus's patterns only. A pattern whose bus part has a wildcard ("acpi*:...") is in any_.
    std::map<std::string, std::vector<Entry>> by_bus_;
    std::vector<Entry> any_;
    size_t size_ = 0;
};

}  // namespace openbook::hwid
