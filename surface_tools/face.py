"""Enrols and tests a face in a window with the infrared camera's picture.

The engine (face/) runs as root and does everything that matters: the camera, the comparison, and
the saved features. This window only shows its pictures and turns its words into sentences.
"""
import glob
import json
import os
import subprocess
import threading

from . import system

FOLDER = "/usr/local/lib/surface-tools/face"
ENGINE = f"{FOLDER}/surface-tools-face"
STORE = "/var/lib/surface-tools/face"
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "install-face.sh")
PAM = "/etc/pam.d/omarchy-lock-fingerprint"
SENSOR, LIGHT, MEDIA = "/sys/bus/i2c/drivers/vd55g0/*-*", "/sys/class/leds/ir:flash", "/dev/media[0-9]*"
LOCK_SCRIPT = os.path.join(os.path.dirname(SCRIPT), "face-lock.sh")
STEPS, LEAST = 5, 0.6  # As in face/main.cpp.


class FaceError(Exception):
    pass


def installed():
    return os.access(ENGINE, os.X_OK)


def enrolled():
    return os.path.exists(f"{STORE}/{os.getuid()}")


def install(*arguments):
    if subprocess.run([SCRIPT, *arguments]).returncode != 0:
        raise FaceError("not finished, see above")


def unlocks():
    return "surface-tools" in (system.read(PAM) or "")


def answer():
    """What the engine says when it tries the camera, as the end of a face.error text, or None when all is well."""
    if not any(os.access(path, os.R_OK | os.W_OK) for path in glob.glob(MEDIA)):
        return None  # Not at the machine itself, where only root may try.
    code, out, _ = system.run(ENGINE, "check", timeout=15)
    if code == 2:
        return "old"
    try:
        said = json.loads(out)
    except ValueError:
        return "failed"
    return None if said.get("result") == "ready" else said.get("error", "failed")


def trouble(thorough=False):
    """Why a face does not open the lock screen, in the same way. Only the thorough look opens the camera."""
    if not installed():
        return "models"
    if not enrolled():
        return "nobody"
    if not glob.glob(SENSOR):
        return "camera.missing"
    if not os.path.exists(LIGHT):
        return "camera.light"
    if system.run("systemctl", "is-active", "surface-tools-face.socket")[1] != "active":
        return "service"
    return answer() if thorough else None


def lock(value):
    """Lets the face open the lock screen, or stops that."""
    if value == "on" and not enrolled():
        raise FaceError("nobody is enrolled: surface-tools face enroll")
    if subprocess.run([LOCK_SCRIPT, value]).returncode != 0:
        raise FaceError("not changed, see above")


def remove():
    done = subprocess.run(["pkexec", ENGINE, "remove"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if done.returncode != 0:
        raise FaceError("the face was not removed")


class Engine:
    """Runs the engine and hands over each message, with its picture or None. The last has an "error" or a "result"."""

    def __init__(self, action, receive, command=("pkexec", ENGINE)):
        self.receive = receive
        self.closed = False
        self.process = subprocess.Popen([*command, action], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        last = {}
        with self.process.stdout as output:
            while line := output.readline():
                try:
                    last = json.loads(line)
                    picture = output.read(last["bytes"]) if "bytes" in last else None
                except (ValueError, KeyError, TypeError):
                    last = {}
                    break
                if picture is not None and not self.closed:
                    self.receive(last, picture)
        code = self.process.wait()
        if not self.closed:
            # pkexec's own codes: 126 when the password window was closed, 127 when the password was refused.
            self.receive(last if "result" in last or "error" in last else {"error": "password" if code in (126, 127) else "failed"}, None)

    def close(self):
        """The engine ends with its stdin; pkexec, while it still asks for the password, with a signal."""
        self.closed = True
        try:
            self.process.stdin.close()
            self.process.terminate()
        except OSError:
            pass  # It runs as root by now.


def error_text(strings, name):
    return strings.get(f"face.error.{name}", strings["face.error.failed"])


def main(strings, action, numbers=False, command=("pkexec", ENGINE)):
    """Shows the window until it is closed. With numbers, prints what the engine measures."""
    # GTK's own choice, Vulkan, froze this window for up to 3 seconds at a time on this processor's graphics.
    os.environ.setdefault("GSK_RENDERER", "gl")
    import gi
    for name, version in (("Gtk", "4.0"), ("Gdk", "4.0"), ("Gsk", "4.0"), ("Graphene", "1.0")):
        gi.require_version(name, version)
    from . import face_window
    return face_window.run(strings, action, numbers, command)


def status():
    if not installed():
        return "not installed: surface-tools face install"
    who = "enrolled" if enrolled() else "nobody enrolled: surface-tools face enroll"
    return f"{who}\nlock screen: {'face or password' if unlocks() else 'password only'}"
