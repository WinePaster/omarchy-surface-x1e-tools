"""Run by test_keyboard.py on a private bus: a real fcitx5, the real bridge, and an application."""
import json
import os
import pathlib
import subprocess
import sys
import threading
import time

from gi.repository import Gio, GLib

ROOT = pathlib.Path(__file__).resolve().parent.parent
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
FCITX = "org.fcitx.Fcitx5"
events, committed = [], []


def call(path, interface, method, args=None):
    return bus.call_sync(FCITX, path, interface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None)


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        time.sleep(0.01)


fcitx = subprocess.Popen(["fcitx5", "--disable=wayland,waylandim,xcb,xim,classicui,kimpanel,notificationitem,"
                          "ibusfrontend,fcitx4frontend,clipboard"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
for _ in range(100):
    try:
        call("/controller", "org.fcitx.Fcitx.Controller1", "CurrentInputMethod")
        break
    except GLib.Error:
        time.sleep(0.05)

bridge = subprocess.Popen([sys.executable, "-c", "from surface_tools import keyboard; keyboard.main()"], cwd=ROOT,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
threading.Thread(target=lambda: [events.append(json.loads(line)) for line in bridge.stdout], daemon=True).start()
pump(0.5)
context = call("/org/freedesktop/portal/inputmethod", "org.fcitx.Fcitx.InputMethod1", "CreateInputContext",
               GLib.Variant("(a(ss))", ([("program", "test")],))).unpack()[0]
IC = "org.fcitx.Fcitx.InputContext1"


def on_signal(_bus, _sender, _path, _interface, signal, params):
    args = params.unpack()
    if signal == "CommitString":
        committed.append(args[0])
    elif signal == "ForwardKey" and not args[2]:
        committed.append(f"<{args[0]:x}>")


bus.signal_subscribe(FCITX, IC, None, context, None, Gio.DBusSignalFlags.NONE, on_signal)
call(context, IC, "SetCapability", GLib.Variant("(t)", (2,)))
call(context, IC, "FocusIn")
pump(0.4)
report = call("/controller", "org.fcitx.Fcitx.Controller1", "DebugInfo").unpack()[0]
for step in sys.argv[1:]:
    bridge.stdin.write(step + "\n")
    bridge.stdin.flush()
    pump(0.12)
pump(0.3)
bridge.stdin.close()
code = bridge.wait(timeout=5)
alive = fcitx.poll() is None
fcitx.terminate()
status = fcitx.wait(timeout=5)
print(json.dumps({"events": events, "committed": committed, "exit": code, "fcitx": 0 if alive else status, "report": report}, ensure_ascii=False))
