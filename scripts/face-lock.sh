#!/bin/bash
# Lets the enrolled face open Omarchy's lock screen, or stops that. Asks for the password.
# Usage: face-lock.sh on|off
#
# Omarchy's lock screen itself is not changed. It offers what /etc/pam.d/omarchy-lock-fingerprint says
# when fprintd-list names an enrolled finger, and the password always works beside it.
set -euo pipefail
here=$(realpath "$(dirname "$0")/../face/lock")
pam=/etc/pam.d/omarchy-lock-fingerprint
list=/usr/local/bin/fprintd-list
units=/etc/systemd/system

for file in "$pam" "$list"; do
  if [[ -e $file ]] && ! grep -q surface-tools "$file"; then
    echo "$file is there for something else, such as a fingerprint reader; it is left alone" >&2
    exit 1
  fi
done

case ${1:-} in
  on)
    pkexec /bin/sh -c 'set -e
      install -m 644 "$1/surface-tools-face.socket" "$1/surface-tools-face@.service" "$2/"
      systemctl daemon-reload
      systemctl enable --quiet --now surface-tools-face.socket
      install -D -m 755 "$1/fprintd-list" "$3"
      install -m 644 "$1/omarchy-lock-fingerprint" "$4"' sh "$here" "$units" "$list" "$pam"
    ;;
  off)
    pkexec /bin/sh -c '
      rm -f "$3" "$2"
      systemctl disable --quiet --now surface-tools-face.socket
      systemctl stop "surface-tools-face@*.service"
      rm -f "$1/surface-tools-face.socket" "$1/surface-tools-face@.service"
      systemctl daemon-reload' sh "$units" "$list" "$pam"
    ;;
  *) echo "Usage: face-lock.sh on|off" >&2; exit 2 ;;
esac
