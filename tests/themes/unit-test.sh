#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# OpenBook Themes's host tests (ANAL-488): the model, the serializer and the apply plan, which have no Android types
# (device/anybook/common/themes/src/dev/openbook/themes/{model,engine}), compiled with tests/EngineTest.kt and run on
# the JVM. No device, no Soong. CI runs it through tests/run.sh.
#
# kotlinc: $KOTLINC (a kotlinc binary), else the AOSP tree's (external/kotlinc, $AOSP default ~/anybook/aosp/src),
# else kotlinc on PATH (GitHub's ubuntu-24.04 runner has one).
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
T="$R/device/anybook/common/themes"
AOSP="${AOSP:-$HOME/anybook/aosp/src}"
KC="${KOTLINC:-}"
if [[ -z "$KC" && -x "$AOSP/external/kotlinc/bin/kotlinc" ]]; then
  KC="$AOSP/external/kotlinc/bin/kotlinc"
  [[ -d "$AOSP/prebuilts/jdk/jdk21/linux-x86" ]] && export JAVA_HOME="$AOSP/prebuilts/jdk/jdk21/linux-x86"
fi
[[ -z "$KC" ]] && KC=$(command -v kotlinc || true)
if [[ -z "$KC" ]]; then
  echo "themes unit-test: no kotlinc (set KOTLINC, or AOSP to a tree with external/kotlinc)" >&2
  exit 2
fi
JAVA="${JAVA_HOME:+$JAVA_HOME/bin/}java"
W=$(mktemp -d "${TMPDIR:-/tmp}/themes-unit.XXXXXX")
trap 'rm -rf "$W"' EXIT
"$KC" -nowarn -d "$W/classes" \
  "$T"/src/dev/openbook/themes/model/*.kt "$T"/src/dev/openbook/themes/engine/*.kt "$T"/tests/*.kt 2>&1 \
  | grep -v "sun.misc.Unsafe\|terminally deprecated\|Please consider reporting\|will be removed in a future" || true
[[ -f "$W/classes/dev/openbook/themes/test/EngineTestKt.class" ]] || { echo "themes unit-test: compile failed" >&2; exit 1; }
STDLIB=$(dirname "$(dirname "$(readlink -f "$KC")")")/lib/kotlin-stdlib.jar
"$JAVA" -cp "$W/classes:$STDLIB" dev.openbook.themes.test.EngineTestKt
