#!/bin/bash
# Types into a real terminal, under a sway with no screen and a private fcitx5.
# Usage: tests/wayland_app.sh STEP...   prints what the terminal received
# test_keyboard.py runs it on a private bus, with HOME and XDG_RUNTIME_DIR in a scratch folder.
set -u
here=$(realpath "$(dirname "$0")/..")
echo 'xwayland disable' > "$HOME/sway"
WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 sway --config "$HOME/sway" > "$HOME/sway.log" 2>&1 &
trap 'kill $(jobs -p) 2>/dev/null; wait 2>/dev/null' EXIT
for _ in {1..50}; do
  socket=$(find "$XDG_RUNTIME_DIR" -maxdepth 1 -name 'wayland-[0-9]*' ! -name '*.lock' | head -1)
  [[ -n $socket ]] && break
  sleep 0.1
done
[[ -n $socket ]] || { cat "$HOME/sway.log" >&2; exit 1; }
export WAYLAND_DISPLAY=${socket##*/}
fcitx5 --disable=xcb,xim,notificationitem,clipboard > "$HOME/fcitx.log" 2>&1 &
sleep 1
foot --config=/dev/null sh -c "stty -icanon -echo min 1; exec cat > '$HOME/typed'" > "$HOME/foot.log" 2>&1 &
sleep 1
mkfifo "$HOME/commands"
(cd "$here" && exec python3 -c 'from surface_tools import keyboard; keyboard.main()') < "$HOME/commands" > "$HOME/events" 2> "$HOME/bridge.log" &
bridge=$!
exec 3> "$HOME/commands"
sleep 0.8
for step in "$@"; do
  printf '%s\n' "$step" >&3
  sleep 0.12
done
sleep 0.4
cat "$HOME/typed"
if [[ -n ${THEN_UI:-} ]]; then
  # As Quickshell ends it when the keyboard is attached again. Who draws the candidates now?
  kill -TERM "$bridge"
  sleep 0.6
  busctl --user call org.fcitx.Fcitx5 /controller org.fcitx.Fcitx.Controller1 CurrentUI
fi
[[ -z ${DEBUG:-} ]] || cat "$HOME"/{events,bridge.log,foot.log} >&2
