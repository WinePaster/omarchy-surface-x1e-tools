"""Files under /etc that switch on hardware the packages leave off, and two repairs that need no file.

Each one carries a marker line. Only a file with the marker is ever replaced or
removed, so a file written by hand is left alone.
"""
import glob
import os

from . import system

MARKER = "# Managed by surface-tools. Undo with: surface-tools fix revert"

RELOAD = {
    "sensors": "udevadm control --reload && udevadm trigger --action=change --settle /dev/fastrpc-adsp "
               "&& systemctl restart iio-sensor-proxy.service",
    "touch": "systemctl restart 'iptsd@*.service'",
}
# $1 is the path; the content arrives on stdin, never in the script.
WRITE = 'set -e; umask 022; mkdir -p "$(dirname "$1")"; cat > "$1.new"; mv "$1.new" "$1"; '
REMOVE = 'set -e; rm -f "$1"; '


class FixError(Exception):
    pass


def unmute():
    if system.microphone_off():
        system.run("omarchy-audio-input-mute")  # Tends to the light in the key too. It toggles.
    if system.microphone_off():
        system.run("wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", "50%")
    if system.microphone_off():
        raise FixError("the microphone is still muted")
    return "on"


def find_cameras():
    code, out, err = system.run("systemctl", "--user", "restart", "wireplumber.service", timeout=30)
    if code != 0:
        raise FixError(err or out)
    return "wireplumber restarted"


REPAIRS = {"microphone": unmute, "cameras": find_cameras}


def find(profile, name):
    for fix in profile["fixes"]:
        if fix["id"] == name:
            return fix
    raise FixError(f"unknown fix: {name}")


def content(fix):
    return "\n".join([MARKER, *fix["content"]]) + "\n"


def builtin(fix):
    """Whether an installed package already ships the same setting."""
    return any(system.matches(fix["builtin"]["pattern"], system.read(path))
               for path in glob.glob(fix["builtin"]["glob"]))


def state(fix):
    existing = system.read(fix["path"])
    if existing is None:
        return "builtin" if builtin(fix) else "missing"
    if not existing.startswith(MARKER):
        return "foreign"
    if existing.strip() != content(fix).strip():
        return "outdated"
    return "redundant" if builtin(fix) else "applied"


def as_root(script, path, stdin=""):
    if os.geteuid() == 0:
        command = []
    elif os.environ.get("WAYLAND_DISPLAY"):
        command = ["pkexec"]
    else:
        command = ["sudo"]
    code, out, err = system.run(*command, "/bin/sh", "-c", script, "surface-tools", path,
                                stdin=stdin, timeout=180)
    if code != 0:
        raise FixError(err or out or f"exit code {code}")


def apply(profile, name):
    if name in REPAIRS:
        return REPAIRS[name]()
    fix = find(profile, name)
    now = state(fix)
    if now == "foreign":
        raise FixError(f"{fix['path']} was not written by surface-tools; move it away first")
    if now in ("applied", "builtin", "redundant"):
        return now
    as_root(WRITE + RELOAD[fix["reload"]], fix["path"], content(fix))
    return state(fix)


def revert(profile, name):
    fix = find(profile, name)
    now = state(fix)
    if now == "foreign":
        raise FixError(f"{fix['path']} was not written by surface-tools; not removing it")
    if now in ("missing", "builtin"):
        return now
    as_root(REMOVE + RELOAD[fix["reload"]], fix["path"])
    return state(fix)
