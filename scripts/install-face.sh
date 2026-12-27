#!/bin/bash
# Builds the face engine and puts it with its models where only root can change them:
# /usr/local/lib/surface-tools/face. YuNet (MIT) finds faces, SFace (Apache-2.0) tells them apart;
# both are turned into ncnn's format here (25 MB of tools and 39 MB of models to download).
# Models that are already there and right are kept. Asks for the password at the end.
# Usage: install-face.sh [--remove]
set -euo pipefail
here=$(realpath "$(dirname "$0")/..")
target=/usr/local/lib/surface-tools/face
store=/var/lib/surface-tools/face
zoo=https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models
pnnx=https://files.pythonhosted.org/packages/0a/85/ba5d0b9b632822b63354fa03d6f84e1948528068897bb2cef64398c99ba9/pnnx-20261020-py3-none-manylinux2014_aarch64.manylinux_2_17_aarch64.whl

if [[ ${1:-} == --remove ]]; then
  if [[ -e /etc/systemd/system/surface-tools-face.socket ]]; then "$here/scripts/face-lock.sh" off; fi
  pkexec /bin/sh -c 'rm -rf "$1" "$2"; rmdir --ignore-fail-on-non-empty "${1%/*}" "${2%/*}"' sh "$target" "$store"
  echo "Removed the face engine and every saved face"
  exit 0
fi

sums="51f2ce5e65c8759acd9d21a4b50f21fbf74f4e50246fac8238ba509473ca18da  sface.param
a42fc81ed2aca7e828f2f6832399021aa8227a39f2271dc41bb260d9a1c18643  sface.bin
b5b3d417feee8493f735eb95b82cca07a6ddf2652c7c6e9171b69506d57b1700  yunet.param
8faa696d61ad6bf5c13ed5d6c8ae35e376c660968db53d723a329020856ca5c9  yunet.bin"

missing=()
for need in g++:gcc make:make curl:curl bsdtar:libarchive /usr/include/ncnn/net.h:ncnn; do
  command -v "${need%:*}" >/dev/null || [[ -e ${need%:*} ]] || missing+=("${need#*:}")
done
if (( ${#missing[@]} )); then
  echo "Installing ${missing[*]}"
  omarchy-pkg-add "${missing[@]}"
fi

work=$(mktemp -d "${XDG_CACHE_HOME:-$HOME/.cache}/surface-tools.XXXXXX")
trap 'rm -rf "$work"' EXIT

fetch() { # URL FILE SHA256
  echo "Downloading $2"
  curl -fsSL --retry 3 -o "$work/$2" "$1"
  echo "$3  $work/$2" | sha256sum --check --quiet
}

mkdir "$work/new"
if ! (cd "$target" 2>/dev/null && sha256sum --check --quiet <<< "$sums" 2>/dev/null); then
  fetch "$zoo/face_detection_yunet/face_detection_yunet_2023mar.onnx" yunet.onnx \
    8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4
  fetch "$zoo/face_recognition_sface/face_recognition_sface_2021dec.onnx" sface.onnx \
    0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79
  fetch "$pnnx" pnnx.whl 13727adb291bf8061a4cc95c8b911ff2459b406144ad3c86e755b6e3f8953427
  mkdir "$work/tool"
  bsdtar -xf "$work/pnnx.whl" -C "$work/tool" pnnx/pnnx
  chmod +x "$work/tool/pnnx/pnnx"
  for model in "yunet 1,3,640,640" "sface 1,3,112,112"; do
    read -r name shape <<< "$model"
    echo "Converting $name"
    (cd "$work" && tool/pnnx/pnnx "$name.onnx" "inputshape=[$shape]" fp16=0 > log 2>&1) || { tail -20 "$work/log" >&2; exit 1; }
    mv "$work/$name.ncnn.param" "$work/new/$name.param"
    mv "$work/$name.ncnn.bin" "$work/new/$name.bin"
  done
  (cd "$work/new" && sha256sum --check --quiet <<< "$sums")
fi

echo "Building the engine"
make -s -C "$here/face" OUT="$work/new"
pkexec /bin/sh -c 'set -e
  install -d -m 755 "$2"
  for file in "$1"/*; do
    case $file in */surface-tools-face) mode=755 ;; *) mode=644 ;; esac
    install -m "$mode" "$file" "$2/"
  done' sh "$work/new" "$target"
echo "Ready in $target. Next: surface-tools face enroll"
