"""Slows the panel down on battery, and brings back the rate it had when power returns.

Applied live like the rotation and never saved, so Omarchy's own choice of rate stays what it is.
"""
import os

from . import rotation, system

SETTLE_MS = 1000  # A plug takes a moment to sit.
UPOWER = ("org.freedesktop.UPower", "/org/freedesktop/UPower")


def slowest(monitor, least=50):
    """The lowest rate the panel offers at its present size, or None."""
    size = f"{int(monitor['width'])}x{int(monitor['height'])}@"
    rates = [float(mode[len(size):-2]) for mode in monitor.get("availableModes", [])
             if mode.startswith(size) and mode.endswith("Hz")]
    return min((rate for rate in rates if rate >= least), default=None)


def decide(monitor, saving, before):
    """The rate to set or None, and the rate to remember or None."""
    now, slow = float(monitor["refreshRate"]), slowest(monitor)
    if slow is None:
        return None, None
    if saving:
        return (slow, now) if now > slow + 1 else (None, before)
    if before is not None and abs(now - slow) < 1:
        return before, None
    return None, None


class Refresh:
    def __init__(self, profile, settings, bus, glib, gio, log):
        self.profile, self.settings, self.GLib, self.log = profile, settings, glib, log
        self.file = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "surface-tools-refresh")
        self.pending = 0
        self.proxy = gio.DBusProxy.new_sync(bus, gio.DBusProxyFlags.NONE, None, *UPOWER, UPOWER[0], None)
        self.proxy.connect("g-properties-changed", lambda *_: self.schedule())
        self.schedule()

    def on_battery(self):
        value = self.proxy.get_cached_property("OnBattery")
        return value is not None and value.unpack()

    def schedule(self):
        if self.pending:
            self.GLib.source_remove(self.pending)
        self.pending = self.GLib.timeout_add(SETTLE_MS, self.settle)

    def settle(self):
        self.pending = 0
        try:
            before = float(system.read(self.file, ""))
        except ValueError:
            before = None
        saving = self.settings.load()["battery_refresh"] and self.on_battery()
        if not saving and before is None:
            return False
        try:
            monitors = rotation.hyprctl_json("monitors")
            monitor = rotation.panel(self.profile, monitors)
            if monitor is None:
                return False  # Off or closed: the next word from Hyprland or UPower tries again.
            rate, remember = decide(monitor, saving, before)
            if rate is not None:
                rotation.set_monitor({**monitor, "refreshRate": rate}, len(monitors) == 1)
                self.log(f"{'battery' if saving else 'power'}: {monitor['refreshRate']:.0f} to {rate:.0f} Hz")
        except rotation.RotationError as error:
            self.log(f"refresh rate: {error}")
            return False
        if remember is None:
            if os.path.exists(self.file):
                os.unlink(self.file)
        else:
            with open(self.file, "w", encoding="utf-8") as handle:
                handle.write(str(remember))
        return False
