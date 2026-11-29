#!/usr/bin/env bash
# Build a host-only scene preview and tests (not flashed to ESP32).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="${1:-"$ROOT/build/p1"}"
mkdir -p "$BUILD"
SRC="$ROOT/firmware/components/kid_app/src/scene_model.cc"
INC="$ROOT/firmware/components/kid_app/include"
CXX="${CXX:-g++}"
COMMON=(-std=c++17 -O2 -Wall -Wextra -Werror -I"$INC")
"$CXX" "${COMMON[@]}" "$SRC" "$ROOT/tests/cpp/test_pet_scene.cc" -o "$BUILD/test_pet_scene"
"$BUILD/test_pet_scene"
"$CXX" "${COMMON[@]}" "$ROOT/tests/cpp/test_epd_window.cc" -o "$BUILD/test_epd_window"
"$BUILD/test_epd_window"
"$CXX" "${COMMON[@]}" "$SRC" "$ROOT/tests/cpp/test_epd_bench_chart.cc" -o "$BUILD/test_epd_bench_chart"
"$BUILD/test_epd_bench_chart"
"$CXX" "${COMMON[@]}" "$SRC" "$ROOT/tests/cpp/test_epd_bench_matrix.cc" -o "$BUILD/test_epd_bench_matrix"
"$BUILD/test_epd_bench_matrix"
"$CXX" "${COMMON[@]}" "$SRC" "$ROOT/tools/pet_scene_preview.cc" -o "$BUILD/pet_scene_preview"
for pose in happy sleepy curious surprised listening thinking speaking reader sleep sunrise morning status charging yawn tip_hot tip_cold parent parent_edit game game_right game_count v8_home v8_feed v8_bath v8_diary v8_album; do
    "$BUILD/pet_scene_preview" "$pose" "$BUILD/$pose.pbm"
done
echo "Host-only previews available in $BUILD (P4 PBM 800x480)"
