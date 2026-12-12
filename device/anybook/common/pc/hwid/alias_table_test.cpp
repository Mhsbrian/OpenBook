// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Host test for the hardware-ID loader's alias table.
//
//   alias_table_test                   the parser and the matcher on built-in cases
//   alias_table_test TABLE FIXTURES    also: for every modalias in FIXTURES, TABLE gives exactly the modules listed
//
// FIXTURES is tab-separated: modalias, expected modules in table order separated by commas ("-" for none), note.
// tests/hwid/alias-table-test.sh runs the second form on the table the image ships.

#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "alias_table.h"

using openbook::hwid::AliasTable;
using openbook::hwid::Normalize;

static int failures = 0;

static std::string Join(const std::vector<std::string>& v) {
    std::string out;
    for (const std::string& s : v) out += (out.empty() ? "" : ",") + s;
    return out.empty() ? "-" : out;
}

static void Expect(const AliasTable& table, const std::string& modalias, const std::string& want,
                   const std::string& note) {
    const std::string got = Join(table.Match(modalias));
    if (got != want) {
        failures++;
        std::cout << "FAIL " << modalias << " (" << note << "): got " << got << ", want " << want << "\n";
    }
}

static void Check(bool ok, const std::string& what) {
    if (!ok) {
        failures++;
        std::cout << "FAIL " << what << "\n";
    }
}

static void BuiltIn() {
    Check(Normalize("platform:acpi-cpufreq") == "platform:acpi_cpufreq", "normalize: '-' becomes '_'");
    Check(Normalize("usb:v13FDp3940d0[0-2]*") == "usb:v13FDp3940d0[0-2]*", "normalize: a set keeps '-'");

    std::istringstream in(
            "# comment\n"
            "\n"
            "alias pci:v00008086d00002725sv*sd*bc*sc*i* iwlwifi\n"
            "alias pci:v00008086d*sv*sd*bc02sc80i* otherwifi\n"
            "alias usb:v0BDAp8153d*dc*dsc*dp*ic*isc*ip*in* r8152\n"
            "alias usb:v*p*d*dc*dsc*dp*ic02isc06ip00in* cdc_ether\n"
            "alias usb:v0BDAp8153d30[0-2]*dc*dsc*dp*ic*isc*ip*in* r8152\n"
            "alias acpi*:PNP0C0A:* battery\n"
            "alias platform:acpi-cpufreq acpi_cpufreq\n"
            "alias serio:ty01pr*id*ex* psmouse\n");
    AliasTable table;
    std::string error;
    Check(table.Parse(in, &error), "parse: " + error);
    Check(table.size() == 8, "parse: 8 aliases");
    // Every match, in table order, each module once.
    Expect(table, "pci:v00008086d00002725sv00008086sd00000024bc02sc80i00", "iwlwifi,otherwifi", "two patterns");
    Expect(table, "usb:v0BDAp8153d3000dc00dsc00dp00ic02isc06ip00in00", "r8152,cdc_ether", "ID and class");
    Expect(table, "usb:v0BDAp8153d3000dc00dsc00dp00icFFiscFFip00in00", "r8152", "one module, two patterns");
    // A wildcard before the first ':' still matches; another bus never does.
    Expect(table, "acpi:PNP0C0A:", "battery", "bus part with a wildcard");
    Expect(table, "pci:v00001022d000015E2sv00001043sd00001024bc04sc80i00", "-", "no pattern");
    Expect(table, "serio:ty06pr00id00ex00", "-", "another serio type");
    // '-' and '_' are one character on both sides.
    Expect(table, "platform:acpi-cpufreq", "acpi_cpufreq", "'-' in both");
    Expect(table, "platform:acpi_cpufreq", "acpi_cpufreq", "'_' in the modalias");
    // A pattern has to cover the whole modalias.
    Expect(table, "serio:ty01pr00id00ex00extra", "psmouse", "trailing text under the last '*'");
    Expect(table, "xserio:ty01pr00id00ex00", "-", "leading text");
    Expect(table, "", "-", "empty");

    std::istringstream bad("alias pci:v* iwlwifi\nsoftdep iwlwifi post: iwlmvm\n");
    AliasTable broken;
    Check(!broken.Parse(bad, &error) && error.find("line 2") != std::string::npos, "parse: a bad line is an error");
    Check(broken.size() == 0 && broken.Match("pci:v00008086").empty(), "parse: a broken table matches nothing");
    std::istringstream three("alias onlytwo\n");
    Check(!broken.Parse(three, &error), "parse: a line with two words is an error");
}

int main(int argc, char** argv) {
    BuiltIn();
    int fixtures = 0;
    if (argc == 3) {
        AliasTable table;
        std::string error;
        if (!table.Load(argv[1], &error)) {
            std::cout << "FAIL " << error << "\n";
            return 1;
        }
        std::ifstream in(argv[2]);
        if (!in) {
            std::cout << "FAIL cannot read " << argv[2] << "\n";
            return 1;
        }
        std::string line;
        while (std::getline(in, line)) {
            if (line.empty() || line[0] == '#') continue;
            std::istringstream cols(line);
            std::string modalias, want, note;
            std::getline(cols, modalias, '\t');
            std::getline(cols, want, '\t');
            std::getline(cols, note);
            if (want.empty()) {
                failures++;
                std::cout << "FAIL fixture without an expectation: " << line << "\n";
                continue;
            }
            fixtures++;
            Expect(table, modalias, want, note);
        }
        std::cout << table.size() << " aliases, " << fixtures << " fixtures\n";
    } else if (argc != 1) {
        std::cerr << "usage: alias_table_test [TABLE FIXTURES]\n";
        return 2;
    }
    std::cout << (failures ? "FAILED" : "PASS") << "\n";
    return failures ? 1 : 0;
}
