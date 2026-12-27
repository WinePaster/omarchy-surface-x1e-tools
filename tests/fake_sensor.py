"""Stands in for iio-sensor-proxy 3.9 on a private bus: python3 fake_sensor.py FOLDER

As the real one does, it takes its name before it has found the accelerometer,
and tells only programs that have claimed the accelerometer when anything changes.
A claim made too early never gets a reading. The light works from the start. Also stands in for logind's
SetBrightness, which writes FOLDER/backlight/panel/brightness, and for UPower, which reads FOLDER/battery.
"""
import pathlib
import sys

from gi.repository import Gio, GLib

NAME, PATH = "net.hadess.SensorProxy", "/net/hadess/SensorProxy"
XML = f"""<node><interface name="{NAME}">
<method name="ClaimAccelerometer"/><method name="ReleaseAccelerometer"/>
<method name="ClaimLight"/><method name="ReleaseLight"/>
<property name="HasAmbientLight" type="b" access="read"/><property name="LightLevel" type="d" access="read"/>
<property name="HasAccelerometer" type="b" access="read"/>
<property name="AccelerometerOrientation" type="s" access="read"/>
</interface></node>"""
UPOWER, LOGIND = "/org/freedesktop/UPower", "/org/freedesktop/login1/session/auto"
OTHERS = {UPOWER: """<node><interface name="org.freedesktop.UPower">
<property name="OnBattery" type="b" access="read"/></interface></node>""",
          LOGIND: """<node><interface name="org.freedesktop.login1.Session"><method name="SetBrightness">
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="u" direction="in"/></method></interface></node>"""}
folder = pathlib.Path(sys.argv[1])
clients, early, watchers = set(), set(), set()
lux, battery = 0.0, False
found, orientation = False, "undefined"


def values():
    return {"HasAmbientLight": GLib.Variant("b", True), "LightLevel": GLib.Variant("d", lux),
            "HasAccelerometer": GLib.Variant("b", found), "AccelerometerOrientation": GLib.Variant("s", orientation)}


def on_call(_bus, sender, _path, _interface, method, _arguments, invocation):
    if method == "ClaimAccelerometer":
        clients.add(sender)
        if not found:
            early.add(sender)
    elif method == "ClaimLight":
        watchers.add(sender)
    elif method == "ReleaseLight":
        watchers.discard(sender)
    elif method == "SetBrightness":
        (folder / "backlight" / _arguments[1] / "brightness").write_text(str(_arguments[2]))
    else:
        clients.discard(sender)
    invocation.return_value(None)


def shine():
    """The test writes the light in the room."""
    global lux
    if (folder / "lux").exists() and watchers:
        lux = float((folder / "lux").read_text())
        for client in watchers:
            bus.emit_signal(client, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                            GLib.Variant("(sa{sv}as)", (NAME, {"LightLevel": GLib.Variant("d", lux)}, [])))
    return True


def plug():
    global battery
    now = (folder / "battery").exists()
    if now != battery:
        battery = now
        bus.emit_signal(None, UPOWER, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                        GLib.Variant("(sa{sv}as)", ("org.freedesktop.UPower", {"OnBattery": GLib.Variant("b", now)}, [])))
    return True


def turn():
    """The test writes the orientation the machine is held in."""
    global orientation
    held = (folder / "held").read_text()
    if held != orientation and clients - early:
        orientation = held
        for client in clients:
            bus.emit_signal(client, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                            GLib.Variant("(sa{sv}as)", (NAME, values(), [])))
    return True


def find():
    global found
    found = True
    return False


bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
bus.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], on_call,
                    lambda _bus, _sender, _path, _interface, name: values()[name], None)
for path, xml in OTHERS.items():
    bus.register_object(path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], on_call,
                        lambda *_: GLib.Variant("b", battery), None)
for name in ("org.freedesktop.UPower", "org.freedesktop.login1"):
    Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
GLib.timeout_add(100, shine)
GLib.timeout_add(100, plug)
Gio.bus_own_name_on_connection(bus, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
GLib.timeout_add(700, find)
GLib.timeout_add(50, turn)
GLib.MainLoop().run()
