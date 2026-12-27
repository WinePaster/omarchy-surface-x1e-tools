#!/bin/bash
# Fetches Qualcomm's sources and three public programs, and builds the tester beside them. Loads nothing.
# Usage: docs/qtee/build.sh DIR
set -euo pipefail
here=$(realpath "$(dirname "$0")")
mkdir -p "$1"; cd "$1"
fetch() { [[ -d $2 ]] || git clone -q "$1" "$2"; git -C "$2" checkout -q "$3"; }
fetch https://github.com/qualcomm/quic-teec quic-teec 736419e
fetch https://github.com/qualcomm/minkipc minkipc c10101a
fetch https://github.com/laurencelundblade/QCBOR QCBOR d38b271
lib=quic-teec/libqcomtee
gcc -O1 -Wall -DUSE_QCBOR -IQCBOR/inc -I$lib/include -I$lib/src -I$lib/src/linux -Iquic-teec/tests -o try \
  "$here/try.c" quic-teec/tests/{common,diagnostics}.c $lib/src/qcomtee_object.c $lib/src/objects/*.c QCBOR/src/*.c -lm -lpthread
cp quic-teec/tests/ta/smcinvoke_skeleton_ta/*.mbn minkipc/ta/x1e80100/*.mbn .
echo "Now, as root: $PWD/try $PWD/*.mbn"
