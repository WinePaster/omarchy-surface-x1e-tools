#!/bin/bash
# Fetches Qualcomm's sources and three public programs, and builds the tester beside them. Loads nothing.
# Usage: docs/qtee/build.sh DIR
set -euo pipefail
here=$(realpath "$(dirname "$0")")
mkdir -p "$1"; cd "$1"
[[ -d quic-teec ]] || git clone -q https://github.com/qualcomm/quic-teec quic-teec
git -C quic-teec checkout -q --detach 736419e25a2036aac3292a10a93e394a90750ca3
[[ -d minkipc ]] || git clone -q https://github.com/qualcomm/minkipc minkipc
git -C minkipc checkout -q --detach c10101a7a2a2361d607f9a9ee40ce79985f2f39c
[[ -d QCBOR ]] || git clone -q https://github.com/laurencelundblade/QCBOR QCBOR
git -C QCBOR checkout -q --detach d38b27141766c17f1a2e85747277d5c9af578452
lib=quic-teec/libqcomtee
gcc -O1 -Wall -DUSE_QCBOR -IQCBOR/inc -I$lib/include -I$lib/src -I$lib/src/linux -Iquic-teec/tests -o try \
  "$here/try.c" quic-teec/tests/{common,diagnostics}.c $lib/src/qcomtee_object.c $lib/src/objects/*.c QCBOR/src/*.c -lm -lpthread
cp quic-teec/tests/ta/smcinvoke_skeleton_ta/*.mbn minkipc/ta/x1e80100/*.mbn .
echo "Now, as root: $PWD/try $PWD/*.mbn"
