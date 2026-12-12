// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

#include "alias_table.h"

#include <fnmatch.h>

#include <algorithm>
#include <fstream>
#include <sstream>

namespace openbook::hwid {

std::string Normalize(const std::string& alias) {
    std::string out = alias;
    bool in_set = false;
    for (char& c : out) {
        if (c == '[') {
            in_set = true;
        } else if (c == ']') {
            in_set = false;
        } else if (c == '-' && !in_set) {
            c = '_';
        }
    }
    return out;
}

// The bus part of a pattern, or "" when a wildcard comes before the first ':' (or there is no ':').
static std::string Bus(const std::string& pattern) {
    for (size_t i = 0; i < pattern.size(); i++) {
        const char c = pattern[i];
        if (c == ':') return pattern.substr(0, i);
        if (c == '*' || c == '?' || c == '[' || c == '\\') return "";
    }
    return "";
}

bool AliasTable::Parse(std::istream& in, std::string* error) {
    by_bus_.clear();
    any_.clear();
    size_ = 0;
    std::string line;
    for (size_t n = 1; std::getline(in, line); n++) {
        std::istringstream words(line);
        std::string keyword, pattern, module, extra;
        if (!(words >> keyword) || keyword[0] == '#') continue;
        if (keyword != "alias" || !(words >> pattern >> module) || (words >> extra)) {
            by_bus_.clear();
            any_.clear();
            size_ = 0;
            if (error) *error = "line " + std::to_string(n) + ": not \"alias <pattern> <module>\"";
            return false;
        }
        Entry entry{size_++, Normalize(pattern), module};
        const std::string bus = Bus(entry.pattern);
        (bus.empty() ? any_ : by_bus_[bus]).push_back(std::move(entry));
    }
    return true;
}

bool AliasTable::Load(const std::string& path, std::string* error) {
    std::ifstream in(path);
    if (!in) {
        if (error) *error = "cannot read " + path;
        return false;
    }
    return Parse(in, error);
}

std::vector<std::string> AliasTable::Match(const std::string& modalias) const {
    const std::string wanted = Normalize(modalias);
    std::vector<std::pair<size_t, std::string>> hits;
    auto scan = [&](const std::vector<Entry>& entries) {
        for (const Entry& e : entries) {
            if (fnmatch(e.pattern.c_str(), wanted.c_str(), 0) == 0) hits.emplace_back(e.order, e.module);
        }
    };
    const size_t colon = wanted.find(':');
    if (colon != std::string::npos) {
        const auto it = by_bus_.find(wanted.substr(0, colon));
        if (it != by_bus_.end()) scan(it->second);
    }
    scan(any_);
    std::sort(hits.begin(), hits.end());
    std::vector<std::string> modules;
    for (const auto& [order, module] : hits) {
        if (std::find(modules.begin(), modules.end(), module) == modules.end()) modules.push_back(module);
    }
    return modules;
}

}  // namespace openbook::hwid
