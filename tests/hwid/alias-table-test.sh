#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The hardware-ID loader's alias table against real device IDs (ANAL-557, docs/kernel.md "Loading by hardware ID").
#
# Compiles the loader's own parser and matcher (device/anybook/common/pc/hwid/alias_table.cpp) with the host
# compiler and runs it on kernel/devices/anybook/g14/modules.hwid, the copy of the table the image ships
# (scripts/kernel-g14-modlists.py check keeps it equal to what the kernel build produced), with the modaliases in
# tests/hwid/modaliases.tsv: each must give exactly the modules listed, and the G14's own IDs give nothing but
# acpi-cpufreq. No device, no kernel build, no Soong. CI runs it through tests/run.sh.
#
# usage: alias-table-test.sh [TABLE]     TABLE default kernel/devices/anybook/g14/modules.hwid
# env: CXX (default c++)
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
S="$R/device/anybook/common/pc/hwid"
W=$(mktemp -d "${TMPDIR:-/tmp}/hwid-test.XXXXXX")
trap 'rm -rf "$W"' EXIT
"${CXX:-c++}" -std=c++17 -Wall -Werror -o "$W/alias_table_test" "$S/alias_table.cpp" "$S/alias_table_test.cpp"
"$W/alias_table_test" "${1:-$R/kernel/devices/anybook/g14/modules.hwid}" "$R/tests/hwid/modaliases.tsv"
