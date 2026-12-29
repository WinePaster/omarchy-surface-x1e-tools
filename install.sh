#!/bin/bash
# Links this folder into your home: the command, the bar plugin and the
# rotation service. Needs no root and changes nothing in /etc.
# It may be a checkout anywhere, or the copy that "omarchy plugin add" made.
# Usage: ./install.sh [--remove]
set -euo pipefail
here=$(realpath "$(dirname "$0")")
id=omarchy-surface-x1e-tools
command=$HOME/.local/bin/surface-tools
plugin=$HOME/.config/omarchy/plugins/$id
unit=$HOME/.config/systemd/user/surface-tools.service
dictation=$HOME/.config/systemd/user/surface-tools-dictation.service
adapter=$HOME/.local/bin/omarchy-dictation-surface-tools
shortcuts=$HOME/.config/surface-tools/shortcuts.lua
links=("$command" "$unit" "$dictation" "$adapter" "$shortcuts")

# Omarchy's own copy is already where the plugin belongs.
if [[ ! -L $plugin && $plugin -ef $here ]]; then added=1; else added=; links+=("$plugin"); fi

# Only links are replaced or removed, never a real file or folder.
for path in "${links[@]}"; do
  if [[ -e $path && ! -L $path ]]; then
    echo "$path exists and is not a link; move it away first" >&2
    [[ $path != "$plugin" ]] || echo "If Omarchy added it: $path/install.sh --remove, then omarchy plugin remove $id" >&2
    exit 1
  fi
done

if [[ ${1:-} == "--remove" ]]; then
  "$here/bin/surface-tools" dictation off 2>/dev/null || true
  systemctl --user disable --now surface-tools.service surface-tools-dictation.service 2>/dev/null || true
  omarchy plugin disable "$id" || true
  rm -f "${links[@]}"
  systemctl --user daemon-reload
  # Omarchy lets go of the dictation keys when it reads its settings again.
  hyprctl reload >/dev/null 2>&1 || true
  echo "Your words, history and the speech model stay in ~/.config, ~/.local/state and ~/.local/share/surface-tools."
  echo "Removed. Undo the fixes in /etc with: $here/bin/surface-tools fix revert"
  [[ -z $added ]] || echo "Last, the plugin itself: omarchy plugin remove $id"
  exit 0
fi

"$here/bin/surface-tools" status --json tablet >/dev/null
mkdir -p "${command%/*}" "${plugin%/*}" "${unit%/*}" "${shortcuts%/*}"
ln -sfn "$here/bin/surface-tools" "$command"
[[ -n $added ]] || ln -sfn "$here" "$plugin"
ln -sfn "$here/systemd/surface-tools.service" "$unit"
ln -sfn "$here/systemd/surface-tools-dictation.service" "$dictation"
ln -sfn "$here/bin/omarchy-dictation-surface-tools" "$adapter"
ln -sfn "$here/hypr/shortcuts.lua" "$shortcuts"
systemctl --user daemon-reload
systemctl --user enable --now surface-tools.service
# After an update they would go on with the old program.
systemctl --user try-restart surface-tools.service surface-tools-dictation.service
omarchy-shell shell reloadPlugins >/dev/null 2>&1 || true
# The shell looks for new plugins on its own time, and can't enable one that it hasn't found.
for _ in {1..50}; do
  omarchy plugin list 2>/dev/null | grep "^$id " >/dev/null && break
  sleep 0.1
done
omarchy plugin enable "$id"
# A running shell keeps its list of a plugin's files, and misses new ones.
omarchy restart shell >/dev/null 2>&1 || true
echo "Installed. Next: surface-tools doctor"
echo "For dictation: surface-tools dictation install (1.5 GB), also on the Dictation page of the card"
