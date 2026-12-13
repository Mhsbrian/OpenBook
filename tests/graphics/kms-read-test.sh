#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Host test of anybook_gpu_probe's read of a card's display outputs (ReadOutputs() in
# device/anybook/common/graphics-amd/gpu_probe/kms.cpp, ANAL-551) and of the card NVIDIA's driver makes
# (ReadCardKms(), ANAL-547): the real code, with the kernel's side of its ioctls played by kms_read_test.cpp and
# kms_card_test.cpp. No GPU is opened, no device, no Soong. CI runs it through tests/run.sh.
#
# Needs a C++20 compiler ($CXX, else g++, else clang++) and the kernel's DRM headers (<drm/drm.h>: linux-libc-dev
# on Debian and Ubuntu, linux-api-headers on Arch).
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
P="$R/device/anybook/common/graphics-amd/gpu_probe"
S="$R/device/anybook/common/gfx-mode"
CXX="${CXX:-$(command -v g++ || command -v clang++ || true)}"
if [[ -z "$CXX" ]]; then
  echo "kms-read-test: no C++ compiler (set CXX)" >&2
  exit 2
fi
W=$(mktemp -d "${TMPDIR:-/tmp}/kms-read.XXXXXX")
trap 'rm -rf "$W"' EXIT
# -O0 and no fortify: the calls stay plain calls, so the linker can hand ioctl() to the test.
"$CXX" -std=c++20 -O0 -U_FORTIFY_SOURCE -Wall -Werror -DANYBOOK_GPU_PROBE_KMS -I "$P" -I "$S" \
  "$P/kms_read_test.cpp" "$P/kms.cpp" "$S/gfx_select.cpp" -Wl,--wrap=ioctl -o "$W/kms-read-test"
"$W/kms-read-test"
# The read of the card NVIDIA's driver makes (ReadCardKms(), ANAL-547), against its own stand-in.
# Locals nobody wrote hold a pattern, not whatever was on the stack: a read of memory the kernel did not fill shows.
"$CXX" -std=c++20 -O0 -U_FORTIFY_SOURCE -Wall -Werror -ftrivial-auto-var-init=pattern -DANYBOOK_GPU_PROBE_KMS \
  -I "$P" -I "$S" "$P/kms_card_test.cpp" "$P/kms.cpp" -Wl,--wrap=ioctl -o "$W/kms-card-test"
"$W/kms-card-test"
