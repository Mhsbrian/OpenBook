#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run OpenBook's fast host tests: no hardware, no images, no containers, a few seconds in all. CI runs this on every
# pull request (.github/workflows/ci.yml, "Unit tests"); run it before you push.
#
# usage: tests/run.sh       one line per test, then "N/N passed"; non-zero if any failed
set -uo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
TESTS=(
  "python3 $R/tests/ci/check-hygiene-test.py"
  "bash $R/tests/aosp-patches-import-test.sh"
  "bash $R/tests/dgpu-power-check-test.sh bash"
  "bash $R/tests/quire/unmount-build-loops-test.sh"
  "python3 $R/tests/quire/linux-env-sources-test.py"
  "python3 $R/tests/gpu-diag-summary-test.py"
  "bash $R/tests/gpu-diag/choice-test.sh"
  "bash $R/tests/gpu-diag/sampler-test.sh"
  "python3 $R/tests/gpu-diag/pending-cleanup-test.py"
  "python3 $R/tests/perf/app-perf-test.py"
  "python3 $R/tests/perf/arm-corpus-test.py"
  "python3 $R/tests/apps/native-builds-test.py"
  "python3 $R/tests/apps/chromium-desktop-test.py"
  "python3 $R/tests/g14-lock-test.py"
  # anybook_gpu_probe's read of a card's display outputs, against a stand-in for the kernel: needs a C++ compiler
  # and the kernel's DRM headers.
  "bash $R/tests/graphics/kms-read-test.sh"
  # The record of an attempt to start the desktop on NVIDIA's driver, on a directory of its own: needs a C++ compiler.
  "bash $R/tests/graphics/nvidia-display-record-test.sh"
  # The instruction scanner, on instructions assembled here: needs GNU as and objdump (binutils).
  "python3 $R/tests/isa-scan-test.py"
  # The firmware staging is compared with the list before an image is built from it (scripts/g14-stage-kernel.sh).
  "python3 $R/tests/kernel-firmware-check-test.py"
  # The hardware-ID loader's table on real modaliases (docs/kernel.md, "Loading by hardware ID"): needs a C++ compiler.
  "bash $R/tests/hwid/alias-table-test.sh"
  # The Themes design's contrast pairs, on every palette its prototype holds (docs/themes-design.md §8).
  "python3 $R/scripts/ui/themes-contrast.py"
  # OpenBook Themes's model, serializer and apply plan (ANAL-488): needs kotlinc (the runner's, or the AOSP tree's).
  "bash $R/tests/themes/unit-test.sh"
  # The Themes VM check's reader of the crash buffer (ANAL-534).
  "python3 $R/tests/themes/vm-check-crashes-test.py"
  # What the kernel's unlz4 finds after the live stick's ramdisk (scripts/installer/mkproto.py copy_padded).
  "python3 $R/tests/installer/copy-padded-test.py"
  "python3 $R/tests/release/identity-scan-test.py"
  "python3 $R/tests/release/source-closure-test.py"
  "python3 $R/tests/release/sources-links-test.py"
  # Ships in userdebug images as /vendor/bin/openbook-pc-setup-test (device/anybook/common/pc links it), so it stays
  # next to the scripts the device tree links.
  "bash $R/scripts/openbook-pc-setup-test.sh bash"
)
pass=0
for t in "${TESTS[@]}"; do
  name=${t#* }; name=${name#"$R"/}; name=${name%% *}
  if out=$($t 2>&1); then
    pass=$((pass + 1)); echo "PASS $name"
  else
    echo "FAIL $name"; printf '%s\n' "$out" | tail -n 20 | sed 's/^/    /'
  fi
done
echo "$pass/${#TESTS[@]} passed"
[ "$pass" = "${#TESTS[@]}" ]
