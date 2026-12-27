"""Follows the light in the room with the panel's brightness, and learns from every change by hand.

The curve is a few points of light and brightness. A change by hand becomes a point of its own, and the
others give way so that more light never means a darker screen.
"""
import glob
import json
import math
import os
import socket

from . import system

# log10(lux + 1), and the part of the backlight that suits it.
CURVE = [(0, 0.10), (1, 0.22), (2, 0.45), (3, 0.75), (4, 1.0)]
FOLDER, DPMS = "/sys/class/backlight", "/sys/class/drm/card*-eDP-1/dpms"
NEAR = 0.4         # A point this close to a new one was about the same light.
LEAST = 0.01
PATIENCE_S = 2     # A lamp is followed at once, but a hand over the sensor is not the night.
LEARN_S = 3        # A change by hand counts once it is left alone.
STEP_MS, GLIDE = 30, 0.09  # Each step goes this part of the way that is left: most of it in a second.


def scale(lux):
    return math.log10(max(lux, 0) + 1)


def level(points, x):
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def learn(points, x, y):
    y = min(max(y, LEAST), 1.0)
    kept = [(px, min(py, y) if px < x else max(py, y)) for px, py in points if abs(px - x) > NEAR]
    return sorted([*kept, (round(x, 2), round(y, 3))])


class Memory:
    def __init__(self, path=None):
        self.path = path or os.path.join(os.path.dirname(system.Settings().path), "brightness.json")

    def load(self):
        """The learned curve, or None before anything was learned."""
        try:
            points = [(float(x), float(y)) for x, y in json.loads(system.read(self.path, ""))]
        except (ValueError, TypeError):
            return None
        rising = all(a[0] < b[0] and a[1] <= b[1] for a, b in zip(points, points[1:]))
        return points if points and rising and all(LEAST <= y <= 1 for _, y in points) else None

    def save(self, points):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        temporary = f"{self.path}.{os.getpid()}"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(points, handle)
        os.replace(temporary, self.path)

    def forget(self):
        if os.path.exists(self.path):
            os.unlink(self.path)


class Follower:
    """Decides once a second. Brightness here is a part of the most, from 0 to 1."""

    def __init__(self, memory, log=lambda message: None):
        self.memory, self.log = memory, log
        self.points = memory.load()
        self.wake()

    def wake(self):
        """After the screen was off: the room may be another one, so the first look needs no patience."""
        self.x = self.known = self.by_hand = self.away = None
        self.fresh = True

    def tick(self, lux, now_at, clock):
        """Where to take the brightness, or None to leave it."""
        x = scale(lux)
        # Evens out the sensor's noise, but not a change of light.
        self.x = x if self.x is None or abs(x - self.x) > 0.1 else self.x + (x - self.x) * 0.5
        if self.points is None:  # Starts from what the user has, so that turning it on changes nothing.
            self.points = learn(CURVE, self.x, now_at)
            self.memory.save(self.points)
        if self.known is None:
            self.known = now_at
        if abs(now_at - self.known) > 0.004:
            self.known, self.by_hand, self.away, self.fresh = now_at, clock, None, False
            return None
        if self.by_hand is not None:
            if clock - self.by_hand >= LEARN_S:
                self.by_hand = None
                self.points = learn(self.points, self.x, now_at)
                self.memory.save(self.points)
                self.log(f"learned {now_at:.0%} for {10 ** self.x - 1:.0f} lux")
            return None
        want = level(self.points, self.x)
        fresh, self.fresh = self.fresh, False
        if abs(want - now_at) < max(0.02, 0.1 * now_at):
            self.away = None
            return None
        if self.away is None:
            self.away = clock
        if not fresh and want < now_at * 1.25 and clock - self.away < PATIENCE_S:
            return None
        self.away = None
        self.log(f"{10 ** self.x - 1:.0f} lux: {now_at:.0%} to {want:.0%}")
        return want


def hyprland_lights(connector):
    """Whether Hyprland keeps the panel on, by its socket: this may be asked every second."""
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "hypr",
                        os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket.sock")
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(1)
            client.connect(path)
            client.sendall(b"j/monitors")
            answer = b"".join(iter(lambda: client.recv(65536), b""))
        return any(connector.endswith(monitor["name"]) and monitor["dpmsStatus"] for monitor in json.loads(answer))
    except (OSError, ValueError, KeyError, TypeError):
        return False


class Brightness:
    """The panel's side of it: the light sensor, the backlight, and the way between two levels."""

    def __init__(self, name, bus, glib, gio, log):
        self.name, self.bus, self.GLib, self.Gio, self.log = name, bus, glib, gio, log
        self.path = f"{FOLDER}/{name}"
        self.dpms = next(iter(glob.glob(DPMS)), "")
        self.most = system.read_int(f"{self.path}/max_brightness")
        self.memory = Memory()
        self.follower = None
        self.timer = self.ramp = 0
        self.lux = None

    def lit(self):
        # The kernel also says Off, for a moment or longer, while a lit panel refreshes itself. Hyprland
        # knows better, but costs more to ask.
        return system.read(self.dpms, "On") == "On" or hyprland_lights(os.path.basename(os.path.dirname(self.dpms)))

    def wanted(self, enabled):
        return bool(enabled and self.most and self.lit())

    def start(self):
        if not self.timer:
            self.lux = None
            self.follower = Follower(self.memory, self.log)
            self.timer = self.GLib.timeout_add_seconds(1, self.tick)

    def stop(self):
        for source in (self.timer, self.ramp):
            if source:
                self.GLib.source_remove(source)
        self.timer = self.ramp = 0
        self.lux = None

    def saw(self, lux):
        # What the sensor's service says before its first word is an old or empty reading.
        self.lux = lux
        self.look()

    def read(self):
        return system.read_int(f"{self.path}/brightness")

    def write(self, raw):
        self.bus.call("org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                      "org.freedesktop.login1.Session", "SetBrightness",
                      self.GLib.Variant("(ssu)", ("backlight", self.name, raw)), None,
                      self.Gio.DBusCallFlags.NONE, 2000, None, None)

    def tick(self):
        self.look()
        return True

    def look(self):
        raw = self.read()
        if self.lux is None or raw is None or not self.lit():
            return
        now = self.goal if self.ramp else raw
        want = self.follower.tick(self.lux, now / self.most, self.GLib.get_monotonic_time() / 1e6)
        if want is None:
            return
        self.goal = max(1, round(want * self.most))
        self.follower.known = self.goal / self.most
        if self.ramp:  # Already on its way: only the end moves.
            self.low, self.high = min(self.low, self.goal), max(self.high, self.goal)
        else:
            self.at = float(raw)
            self.low, self.high = sorted((raw, self.goal))
            self.ramp = self.GLib.timeout_add(STEP_MS, self.step)

    def step(self):
        raw = self.read()
        # A write shows a moment later, so only a value from outside the way is somebody's own.
        if raw is None or not self.low <= raw <= self.high:
            self.ramp = 0
            self.follower.known = self.at / self.most  # The next look sees the change by hand.
            return False
        # Even steps to the eye are even parts, not even amounts.
        self.at *= (self.goal / self.at) ** GLIDE
        if abs(self.at - self.goal) <= max(1, 0.005 * self.goal):
            self.at = float(self.goal)
        self.write(round(self.at))
        if self.at == self.goal:
            self.ramp = 0
            return False
        return True
