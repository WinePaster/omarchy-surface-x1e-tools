"""What happens to dictated text, and which program Omarchy's dictation keys reach.

Recognition is apart, in listen.py. Superwhisper can still take its place: it then records and
transcribes with its own pasting turned off, and the daemon takes each finished text, converts it
and pastes it. The functions named superwhisper_* are all that knows about Superwhisper.
"""
import json
import os
import shutil
import subprocess
import time

from . import listen, system
from .text import DictationError, paste, traditional

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
UNIT = os.path.join(ROOT, "systemd", "surface-tools-dictation.service")
INSTALLER = os.path.join(ROOT, "scripts", "install-dictation.sh")


def superwhisper_installed():
    return shutil.which("superwhisper") is not None


def superwhisper_file():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "superwhisper", "last.json")


def superwhisper_result():
    """(id, text, language) of the newest dictation if it is left to us to paste, else None."""
    try:
        last = json.loads(system.read(superwhisper_file(), ""))
        if last["delivery"] != "clipboard" or not last["text"].strip():
            return None
        return (last["createdAt"], last["session_id"]), last["text"].strip(), last.get("language") or ""
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def superwhisper_recording():
    try:
        return json.loads(system.run("superwhisper", "status")[1])["phase"] == "recording"
    except (ValueError, KeyError, TypeError):
        return False


def superwhisper_pastes(enabled):
    code, out, err = system.run("superwhisper", "general", "set", "autoPasteEnabled", json.dumps(enabled))
    try:
        if code == 0 and json.loads(out)["config"]["autoPasteEnabled"] is enabled:
            return
    except (ValueError, KeyError, TypeError):
        pass
    raise DictationError(f"Superwhisper did not take the setting: {err or out[:200]}")


def backend():
    """The program that Omarchy's dictation keys reach."""
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return system.read(f"{config}/omarchy/defaults/dictation") or None


def hand_to(name):
    code, out, err = system.run("omarchy-dictation-use", name)
    if code != 0:
        raise DictationError(err or out)
    system.run("hyprctl", "reload")  # Omarchy binds the keys for the backend it finds.


def service(verb, name):
    code, out, err = system.run("systemctl", "--user", verb, "--now", name, timeout=30)
    if code != 0:
        raise DictationError(err or out)


def install():
    """Gets the speech model, with its progress in the terminal, and puts it to use."""
    if subprocess.call([INSTALLER]) != 0:
        raise DictationError("the speech model is not installed; what was downloaded is kept for the next try")
    use_own()


def use_own():
    """Our own service in the place of Superwhisper's, once it is ready to listen."""
    if not listen.installed():
        raise DictationError("the speech model is missing; surface-tools dictation install gets it")
    service("enable", UNIT)  # By its path: disabling a linked unit removes the link too.
    for _ in range(60):
        if listen.ask("status"):
            break
        time.sleep(0.5)
    else:
        raise DictationError("the service does not answer: journalctl --user -u surface-tools-dictation")
    hand_to("surface-tools")
    if system.run("systemctl", "--user", "is-enabled", "superwhisper.service")[0] == 0:
        service("disable", "superwhisper.service")


def use_superwhisper(convert):
    """Superwhisper again, its text converted by us or left alone."""
    if not superwhisper_installed():
        raise DictationError("Superwhisper is not installed")
    service("enable", "superwhisper.service")
    superwhisper_pastes(not convert)
    if backend() != "superwhisper":
        hand_to("superwhisper")
    if system.run("systemctl", "--user", "is-enabled", os.path.basename(UNIT))[0] == 0:
        service("disable", os.path.basename(UNIT))


def finish():
    """Stops a recording; False when there is none."""
    answer = listen.ask("finish")
    if answer and answer["ok"]:
        return True
    # Asking Superwhisper would start it.
    if backend() != "superwhisper" or not superwhisper_recording():
        return False
    code, out, err = system.run("omarchy-dictation", "stop")
    if code != 0:
        raise DictationError(err or out)
    return True


class Watcher:
    """Pastes each dictation once, as it appears."""

    def __init__(self, gio, log):
        self.log, self.done = log, None
        found = superwhisper_result()
        if found:
            self.done = found[0]  # From before we started.
        self.monitor = gio.File.new_for_path(superwhisper_file()).monitor_file(gio.FileMonitorFlags.WATCH_MOVES, None)
        self.monitor.connect("changed", self.on_change)

    def on_change(self, *_):
        found = superwhisper_result()
        if not found or found[0] == self.done:
            return
        self.done, text, language = found
        try:
            paste(traditional(text) if language.startswith("zh") else text)
            self.log(f"dictation pasted, {len(text)} characters")  # Never the text itself.
        except (DictationError, OSError, subprocess.SubprocessError) as error:
            self.log(f"dictation: {error}")
