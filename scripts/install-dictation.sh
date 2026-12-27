#!/bin/bash
# Gets what dictation needs into ~/.local/share/surface-tools: transcribe.cpp (MIT), built here for
# this processor, Qwen3-ASR 1.7B (Apache-2.0, 1.5 GB) and Silero VAD (MIT, 1 MB). Asks for the
# password only when a program for that is missing.
# Files that are already there and right are kept.
set -euo pipefail
commit=fcdf11ce393741db1bf7a84c9d3b6d74c6684866
share=${XDG_DATA_HOME:-$HOME/.local/share}/surface-tools
hub=https://huggingface.co/handy-computer

missing=()
for need in cmake:cmake c++:gcc make:make git:git curl:curl opencc:opencc; do
  command -v "${need%:*}" >/dev/null || missing+=("${need#*:}")
done
if (( ${#missing[@]} )); then
  echo "Installing ${missing[*]}"
  omarchy-pkg-add "${missing[@]}"
fi

fetch() { # URL FILE SHA256
  local file=$share/models/$2
  if [[ ! -f $file ]]; then
    echo "Downloading $2"
    curl -fL --retry 3 -C - -o "$file.part" "$1"
    echo "$3  $file.part" | sha256sum --check --quiet
    mv "$file.part" "$file"
  else
    echo "$3  $file" | sha256sum --check --quiet
  fi
}

mkdir -p "$share/models"
fetch "$hub/Qwen3-ASR-1.7B-gguf/resolve/main/Qwen3-ASR-1.7B-Q5_K_M.gguf" Qwen3-ASR-1.7B-Q5_K_M.gguf \
  034c557fe92ff8fcd9a9c041cbdaad347be0a86a58d3a348f63cf3f0180879d0
fetch "$hub/silero-vad-v6.2-gguf/resolve/main/silero-vad-v6.2-F32.gguf" silero-vad-v6.2-F32.gguf 0d871a800c420fdd5d1b17a3aea4296d1c39608f0ff4a9295eb76457eb1c88e6

have=$(cat "$share/engine/commit" 2>/dev/null || true)  # Its first seven digits, from before 0.4.0.
if [[ -z $have || $commit != "$have"* ]]; then
  work=$(mktemp -d "${XDG_CACHE_HOME:-$HOME/.cache}/surface-tools.XXXXXX")
  trap 'rm -rf "$work"' EXIT
  source=$work/source
  git -c advice.detachedHead=false clone --quiet --depth 1 --branch v0.6.0 https://github.com/handy-computer/transcribe.cpp "$source"
  echo "Building transcribe.cpp" | tee "$work/log"
  # One chain from the fixed commit to the end of the build, so that nothing else is ever built.
  git -C "$source" checkout --quiet --detach fcdf11ce393741db1bf7a84c9d3b6d74c6684866 &&
    cmake -S "$source" -B "$work/build" -DCMAKE_BUILD_TYPE=Release -DTRANSCRIBE_BUILD_SHARED=ON \
      -DTRANSCRIBE_BUILD_TESTS=OFF -DTRANSCRIBE_BUILD_EXAMPLES=OFF -DCMAKE_INSTALL_RPATH='$ORIGIN' \
      -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON > "$work/log" 2>&1 &&
    nice cmake --build "$work/build" -j "$(($(nproc) * 3 / 4))" > "$work/log" 2>&1 ||
    { tail -20 "$work/log" >&2; exit 1; }
  rm -rf "$share/engine.new"
  mkdir -p "$share/engine.new"
  find "$work/build" -name '*.so*' -exec cp -P {} "$share/engine.new/" \;
  cp -r "$source/bindings/python/src/transcribe_cpp" "$source/LICENSE" "$source/THIRD-PARTY-LICENSES.md" "$share/engine.new/"
  echo "$commit" > "$share/engine.new/commit"
  rm -rf "$share/engine"
  mv "$share/engine.new" "$share/engine"
fi
echo "Ready in $share"
