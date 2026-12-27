"""Stands in for iio-sensor-proxy 3.9 on a private bus: python3 fake_sensor.py FOLDER

As the real one does, it takes its name before it has found the accelerometer,
and tells only programs that have claimed the accelerometer when anything changes.
A claim made too early never gets a reading.
"""
import pathlib
import sys

from gi.repository import Gio, GLib

NAME, PATH = "net.hadess.SensorProxy", "/net/hadess/SensorProxy"
XML = f"""<node><interface name="{NAME}">
<method name="ClaimAccelerometer"/><method name="ReleaseAccelerometer"/>
<property name="HasAccelerometer" type="b" access="read"/>
<property name="AccelerometerOrientation" type="s" access="read"/>
</interface></node>"""
folder = pathlib.Path(sys.argv[1])
clients, early = set(), set()
found, orientation = False, "undefined"


def values():
    return {"HasAccelerometer": GLib.Variant("b", found), "AccelerometerOrientation": GLib.Variant("s", orientation)}


def on_call(_bus, sender, _path, _interface, method, _arguments, invocation):
    if method == "ClaimAccelerometer":
        clients.add(sender)
        if not found:
            early.add(sender)
    else:
        clients.discard(sender)
    invocation.return_value(None)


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
Gio.bus_own_name_on_connection(bus, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
GLib.timeout_add(700, find)
GLib.timeout_add(50, turn)
GLib.MainLoop().run()
