"""Small wrappers around files and commands, so the rest can be tested with fakes."""
import glob
import json
import os
import re
import subprocess


def read(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().strip("\0\n ")
    except OSError:
        return default


def read_int(path):
    try:
        return int(read(path, ""))
    except ValueError:
        return None


def run(*command, timeout=10, stdin=None):
    """Returns (exit code, stdout, stderr); a missing command is exit code 127."""
    try:
        done = subprocess.run(command, input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace", timeout=timeout)
        return done.returncode, done.stdout.strip(), done.stderr.strip()
    except FileNotFoundError:
        return 127, "", f"{command[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{command[0]}: timed out"


def hwmon(name):
    """The directory of the hwmon device with this name, or None."""
    for path in glob.glob("/sys/class/hwmon/hwmon*"):
        if read(f"{path}/name") == name:
            return path
    return None


def microphone_off():
    """Whether the microphone in use is muted or turned down to nothing. One that can't be asked is not."""
    said = run("wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@", timeout=1)[1]
    return "MUTED" in said or said == "Volume: 0.00"


class Settings:
    """What the user chose, kept in one JSON file that the CLI writes and the daemon reads."""

    DEFAULTS = {"locked": None, "tablet": "auto", "auto_brightness": False, "battery_refresh": False}

    def __init__(self, path=None):
        state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
        self.path = path or os.path.join(state, "surface-tools", "settings.json")

    def load(self):
        try:
            saved = json.loads(read(self.path, "{}") or "{}")
        except ValueError:
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
        result = dict(self.DEFAULTS)
        if type(saved.get("locked")) is int and 0 <= saved["locked"] <= 3:
            result["locked"] = saved["locked"]
        if saved.get("tablet") in ("auto", "on", "off"):
            result["tablet"] = saved["tablet"]
        for name in ("auto_brightness", "battery_refresh"):
            if type(saved.get(name)) is bool:
                result[name] = saved[name]
        return result

    def save(self, **changes):
        merged = {**self.load(), **changes}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        temporary = f"{self.path}.{os.getpid()}"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(merged, handle)
        os.replace(temporary, self.path)
        return merged


def matches(pattern, text):
    return re.search(pattern, text or "") is not None
