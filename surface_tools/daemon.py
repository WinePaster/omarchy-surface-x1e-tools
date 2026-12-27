"""Follows the hardware: turns the screen while the machine is a tablet, and sees to its brightness and
refresh rate. Pastes dictations, too.

The accelerometer is claimed only while it is needed, because reading it wakes
the sensor DSP several times a second.
"""
import os
import signal
import socket
import sys

from . import brightness, device, dictation, refresh, rotation, system

SETTLE_MS = 350       # how long an orientation must hold before the screen follows
POSTURE_POLL_S = 5    # backstop for the word Hyprland sends when the tablet switch changes
POKE = "systemctl --user kill --kill-whom=main -s USR1 surface-tools.service"


def log(message):
    """To the journal: journalctl --user -u surface-tools"""
    print(message, flush=True)


def desired(tablet, locked, orientation, turned):
    """The transform to apply, or None to leave the screen alone."""
    if locked is not None:
        return locked
    if tablet:
        return rotation.ORIENTATIONS.get(orientation)
    return 0 if turned else None


class Daemon:
    def __init__(self, profile, settings, bus, glib, gio):
        self.profile, self.settings = profile, settings
        self.GLib, self.Gio = glib, gio
        self.proxy = None
        self.claimed = self.light = False
        self.pending = self.waiting = 0
        self.tablet = None
        runtime = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        # Remembers across a restart that the turned screen is this daemon's doing.
        self.turned_file = os.path.join(runtime, "surface-tools-turned")
        self.brightness = brightness.Brightness(profile["backlight"], bus, glib, gio, log)
        self.refresh = refresh.Refresh(profile, settings, bus, glib, gio, log)
        gio.bus_watch_name_on_connection(bus, "net.hadess.SensorProxy", gio.BusNameWatcherFlags.NONE,
                                         self.sensor_appeared, self.sensor_vanished)
        glib.unix_signal_add(glib.PRIORITY_DEFAULT, signal.SIGUSR1, self.on_poke)
        glib.timeout_add_seconds(POSTURE_POLL_S, self.on_poll)
        self.watch_hyprland()
        self.watch_switch()
        self.dictation = dictation.Watcher(gio, log)
        self.update()

    # Sources of change

    def watch_hyprland(self):
        path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "hypr",
                            os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket2.sock")
        self.events = socket.socket(socket.AF_UNIX)
        self.events.connect(path)
        self.events.setblocking(False)
        self.GLib.io_add_watch(self.events.fileno(), self.GLib.PRIORITY_DEFAULT,
                               self.GLib.IOCondition.IN | self.GLib.IOCondition.HUP, self.on_hyprland)

    def watch_switch(self):
        try:
            rotation.announce(self.profile["posture"]["switch"], POKE)
        except rotation.RotationError as error:
            print(f"tablet switch: {error}", file=sys.stderr)

    def on_hyprland(self, *_):
        try:
            data = self.events.recv(65536)
        except BlockingIOError:
            return True
        if not data:
            sys.exit(0)  # Hyprland is gone, and the session with it.
        # A reload straightens the panel again; so does plugging in a monitor.
        if b"configreloaded>>" in data or b"monitoradded" in data:
            self.schedule(force=True)
            self.refresh.schedule()
        if b"configreloaded>>" in data:
            self.watch_switch()
        return True

    def sensor_appeared(self, connection, _name, _owner):
        self.proxy = self.Gio.DBusProxy.new_sync(
            connection, self.Gio.DBusProxyFlags.NONE, None, "net.hadess.SensorProxy",
            "/net/hadess/SensorProxy", "net.hadess.SensorProxy", None)
        self.proxy.connect("g-properties-changed", self.on_sensor)
        self.claimed = self.light = False
        self.update()

    def sensor_vanished(self, *_):
        self.proxy, self.claimed, self.light = None, False, False
        self.brightness.stop()

    def on_sensor(self, _proxy, changed, _invalidated):
        if self.light and "LightLevel" in changed.keys():
            self.brightness.saw(changed["LightLevel"])
        if "HasAccelerometer" in changed.keys():
            self.update()
        elif "AccelerometerOrientation" in changed.keys():
            log(f"orientation {self.property('AccelerometerOrientation')}")
            self.schedule()

    def on_poke(self):
        self.update()
        self.refresh.schedule()
        return True

    def on_poll(self):
        if self.tablet != device.is_tablet(self.profile, self.settings.load()):
            log("the posture changed without word from Hyprland")
            self.update()
        elif self.wants_sensor() != self.claimed:
            self.claim()
            self.schedule()
        self.claim_light()
        return True

    # Reacting

    def property(self, name):
        value = self.proxy.get_cached_property(name) if self.proxy else None
        return value.unpack() if value is not None else None

    def wants_sensor(self):
        """Whether to hold the accelerometer: only in a tablet that may turn, and only once it is there."""
        if not (self.tablet and self.proxy and self.settings.load()["locked"] is None):
            return False
        return self.claimed or self.has("HasAccelerometer")

    def has(self, name):
        # Asked anew each time: iio-sensor-proxy takes its name before it has found the
        # accelerometer, and tells only programs that hold a claim that it has. A claim
        # made before that never reports.
        try:
            return self.proxy.call_sync(
                "org.freedesktop.DBus.Properties.Get",
                self.GLib.Variant("(ss)", ("net.hadess.SensorProxy", name)),
                self.Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
        except self.GLib.Error:
            return False

    def update(self):
        saved = self.settings.load()
        was_tablet, self.tablet = self.tablet, device.is_tablet(self.profile, saved)
        if was_tablet and not self.tablet and saved["locked"] is not None:
            saved = self.settings.save(locked=None)  # Back to a laptop: upright, and unlocked.
        if was_tablet != self.tablet:
            log(f"posture {device.posture(self.profile)[0]}, tablet mode {saved['tablet']}: "
                f"{'tablet' if self.tablet else 'laptop'}")
            system.run("omarchy-shell", "-q", "surface-tools", "tablet", "on" if self.tablet else "off")
        self.claim()
        self.claim_light()
        # A side that was picked has nothing to settle, unless the posture is changing as well.
        self.schedule(wait=saved["locked"] is None or was_tablet != self.tablet)

    def claim(self):
        wanted = self.wants_sensor()
        if wanted != self.claimed and self.take("Accelerometer", wanted):
            self.claimed = wanted

    def claim_light(self):
        """Holds the light sensor only while the screen is lit."""
        enabled = self.settings.load()["auto_brightness"]
        wanted = bool(self.proxy and self.brightness.wanted(enabled)
                      and (self.light or self.has("HasAmbientLight")))
        if enabled and not self.brightness.lit() and not self.waiting:
            self.waiting = self.GLib.timeout_add_seconds(1, self.on_dark)
        if wanted == self.light:
            return
        if wanted:  # First, or the sensor's first word would be missed.
            self.brightness.start()
        if self.take("Light", wanted):
            self.light = wanted
        if not self.light:
            self.brightness.stop()

    def on_dark(self):
        """Nobody tells when the screen comes back, perhaps in another room."""
        if not self.brightness.lit() and self.settings.load()["auto_brightness"]:
            return True
        self.waiting = 0
        self.claim_light()
        return False

    def take(self, sensor, wanted):
        method = f"{'Claim' if wanted else 'Release'}{sensor}"
        try:
            if self.proxy:
                self.proxy.call_sync(method, None, self.Gio.DBusCallFlags.NONE, 5000, None)
            log(f"{sensor.lower()} {'in use' if wanted else 'released'}")
            return True
        except self.GLib.Error as error:
            print(f"{method}: {error.message}", file=sys.stderr)
            return False

    def schedule(self, force=False, wait=True):
        self.force = force or (self.pending != 0 and self.force)
        if self.pending:
            self.GLib.source_remove(self.pending)
        self.pending = self.GLib.timeout_add(SETTLE_MS if wait else 0, self.settle)

    def settle(self):
        self.pending = 0
        saved = self.settings.load()
        orientation = self.property("AccelerometerOrientation") if self.claimed else None
        turned = os.path.exists(self.turned_file)
        want = desired(self.tablet, saved["locked"], orientation, turned)
        try:
            if want is not None and (rotation.current(self.profile) != want or (self.force and turned)):
                applied = rotation.apply(self.profile, want)
                log(f"{orientation or 'no orientation'}, locked {saved['locked']}: turned to "
                    f"{rotation.NAMES[want]}{'' if applied else ', but the panel is off'}")
        except rotation.RotationError as error:
            print(f"rotation: {error}", file=sys.stderr)
            return False
        if want:
            open(self.turned_file, "w").close()
        elif want == 0 and turned:
            os.unlink(self.turned_file)
        return False


def main(profile):
    import gi
    from gi.repository import Gio, GLib
    Daemon(profile, system.Settings(), Gio.bus_get_sync(Gio.BusType.SYSTEM), GLib, Gio)
    GLib.MainLoop().run()
