#!/bin/bash
# Links this checkout into your home: the command, the bar plugin and the
# rotation service. Needs no root and changes nothing in /etc.
# Usage: ./install.sh [--remove]
set -euo pipefail
here=$(realpath "$(dirname "$0")")
command=$HOME/.local/bin/surface-tools
plugin=$HOME/.config/omarchy/plugins/m4ore.surface-tools
unit=$HOME/.config/systemd/user/surface-tools.service

# Only links are replaced or removed, never a real file or folder.
for path in "$command" "$plugin" "$unit"; do
  if [[ -e $path && ! -L $path ]]; then
    echo "$path exists and is not a link; move it away first" >&2
    exit 1
  fi
done

if [[ ${1:-} == "--remove" ]]; then
  systemctl --user disable --now surface-tools.service 2>/dev/null || true
  omarchy plugin disable m4ore.surface-tools || true
  rm -f "$command" "$plugin" "$unit"
  systemctl --user daemon-reload
  echo "Removed. Undo the fixes in /etc with: $here/bin/surface-tools fix revert"
  exit 0
fi

"$here/bin/surface-tools" status --json tablet >/dev/null
mkdir -p "${command%/*}" "${plugin%/*}" "${unit%/*}"
ln -sfn "$here/bin/surface-tools" "$command"
ln -sfn "$here/plugin" "$plugin"
ln -sfn "$here/systemd/surface-tools.service" "$unit"
systemctl --user daemon-reload
systemctl --user enable --now surface-tools.service
omarchy-shell shell reloadPlugins >/dev/null 2>&1 || true
omarchy plugin enable m4ore.surface-tools
# A running shell keeps its list of a plugin's files, and misses new ones.
omarchy restart shell >/dev/null 2>&1 || true
echo "Installed. Next: surface-tools doctor"
