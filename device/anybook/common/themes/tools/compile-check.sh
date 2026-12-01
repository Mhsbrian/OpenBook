#!/usr/bin/env bash
# Copyright (C) 2026 The OpenBook Authors
# SPDX-License-Identifier: Apache-2.0
#
# Compile-checks OpenBook Themes outside Soong (no lunch, no m, no lane lock): the installer's checker with this app's
# Android.bp, manifest, res/ and src/, plus the platform's monet and libmonet jars from the tree's last build.
# Usage: tools/compile-check.sh [--keep]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AOSP="${AOSP:-$HOME/anybook/aosp/src}"
I="$AOSP/out/soong/.intermediates"
MONET="$I/frameworks/libs/systemui/monet/monet/android_common/javac/monet.jar"
LIBMONET=$(ls "$I"/external/libmonet/libmonet/android_common/javac/*.jar 2>/dev/null | head -1 || true)
for j in "$MONET" "$LIBMONET"; do
  [[ -f "$j" ]] || { echo "compile-check: missing $j (build monet once)" >&2; exit 2; }
done
APP="$HERE" OUT="${OUT:-/tmp/ob488-themes}" EXTRA_LIBS="monet" EXTRA_CP="$MONET:$LIBMONET" \
  exec "$HERE/../installer/app/tools/compile-check.sh" "$@"
