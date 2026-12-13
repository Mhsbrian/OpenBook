#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Host test of the record of an attempt to start the desktop on NVIDIA's driver
# (device/anybook/common/gfx-mode/nvidia_display.cpp, ANAL-547): the real code on a directory of its own. No GPU,
# no device, no Soong. CI runs it through tests/run.sh.
#
# Needs a C++17 compiler ($CXX, else g++, else clang++).
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
S="$R/device/anybook/common/gfx-mode"
CXX="${CXX:-$(command -v g++ || command -v clang++ || true)}"
if [[ -z "$CXX" ]]; then
  echo "nvidia-display-record-test: no C++ compiler (set CXX)" >&2
  exit 2
fi
W=$(mktemp -d "${TMPDIR:-/tmp}/nvidia-display.XXXXXX")
trap 'chmod -R u+w "$W" 2>/dev/null; rm -rf "$W"' EXIT
mkdir "$W/store"
"$CXX" -std=c++17 -O1 -Wall -Wextra -Werror -I "$S" "$S/nvidia_display_test.cpp" "$S/nvidia_display.cpp" \
  -o "$W/nvidia-display-record-test"
"$W/nvidia-display-record-test" "$W/store"
