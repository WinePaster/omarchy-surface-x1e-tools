"""The on-screen keyboard's way to the applications, run by plugin/Service.qml.

While an input method such as Chewing is on, keys go to fcitx5 through its virtual
keyboard interface: it composes, sends back the candidates to draw on the
keyboard, and passes on to the application what it has no use for. Everything
else, English and shortcuts included, is pressed on a Wayland keyboard, because
fcitx5 loses Shift on the keys it passes on.

Holding the bus name is what makes fcitx5 ask for the keyboard, so this runs
only while the machine is a tablet or the keyboard is up.

Commands on stdin, one a line:
  char MODS C | key MODS NAME | select N | prev | next | im
  MODS is "-" or some of ctrl,alt,shift,super.
  raw char ... | raw key ... skips fcitx5: the lock screen's password field.
Events on stdout, one JSON object a line, each with an "event":
  show, field {focused}, engine {name}, preedit {text}, candidates {items, prev, next, cursor}
"""
import json
import os
import re
import signal
import sys
import time

from . import virtual_keyboard

NAME = "org.fcitx.Fcitx5.VirtualKeyboard"
PATH = "/org/fcitx/virtualkeyboard/impanel"
FCITX = "org.fcitx.Fcitx5"
CONTROLLER = ("/controller", "org.fcitx.Fcitx.Controller1")
BACKEND = ("/virtualkeyboard", "org.fcitx.Fcitx5.VirtualKeyboardBackend1")
ARM = ("/virtualkeyboard", "org.fcitx.Fcitx.VirtualKeyboard1")
REARM_MS = 1500  # quiet time after a key from another keyboard

# GDBus refuses a method that is missing here, so all of them are listed.
XML = """<node><interface name="org.fcitx.Fcitx5.VirtualKeyboard1">
  <method name="ShowVirtualKeyboard"/>
  <method name="HideVirtualKeyboard"/>
  <method name="UpdatePreeditCaret"><arg type="i"/></method>
  <method name="UpdatePreeditArea"><arg type="s"/></method>
  <method name="UpdateCandidateArea">
    <arg type="as"/><arg type="b"/><arg type="b"/><arg type="i"/><arg type="i"/></method>
  <method name="NotifyIMActivated"><arg type="s"/></method>
  <method name="NotifyIMDeactivated"><arg type="s"/></method>
  <method name="NotifyIMListChanged"/>
</interface></node>"""

MODIFIERS = {"shift": virtual_keyboard.SHIFT, "ctrl": virtual_keyboard.CTRL, "alt": virtual_keyboard.ALT,
             "super": virtual_keyboard.SUPER}
# The US layout by evdev keycode, unshifted and shifted.
ROWS = ((2, "1234567890-=", "!@#$%^&*()_+"), (16, "qwertyuiop[]", "QWERTYUIOP{}"),
        (30, "asdfghjkl;'`", 'ASDFGHJKL:"~'), (43, "\\zxcvbnm,./", "|ZXCVBNM<>?"), (57, " ", " "))
CHARS = {}
for first, plain, shifted in ROWS:
    for offset, (low, high) in enumerate(zip(plain, shifted)):
        CHARS[high] = (first + offset, 1)
        CHARS[low] = (first + offset, 0)
# keysym, evdev keycode
KEYS = {"Return": (0xff0d, 28), "BackSpace": (0xff08, 14), "Tab": (0xff09, 15), "Escape": (0xff1b, 1),
        "Left": (0xff51, 105), "Up": (0xff52, 103), "Right": (0xff53, 106), "Down": (0xff54, 108),
        "Delete": (0xffff, 111), "Home": (0xff50, 102), "End": (0xff57, 107)}
# The keypad, for digits that Zhuyin must not take for ㄅ and the rest.
KEYS |= {f"KP_{digit}": (0xffb0 + digit, code)
         for digit, code in enumerate((82, 79, 80, 81, 75, 76, 77, 71, 72, 73))}
KEYS |= {"KP_Multiply": (0xffaa, 55), "KP_Add": (0xffab, 78), "KP_Subtract": (0xffad, 74),
         "KP_Decimal": (0xffae, 83), "KP_Divide": (0xffaf, 98)}


class BadCommand(ValueError):
    pass


def parse_key(kind, mods, what):
    """(keysym, evdev keycode, modifier state) for a char or key command."""
    names = [] if mods == "-" else mods.split(",")
    if any(name not in MODIFIERS for name in names):
        raise BadCommand(mods)
    state = sum(MODIFIERS[name] for name in set(names))
    if kind == "char":
        if what not in CHARS:
            raise BadCommand(what)
        code, shift = CHARS[what]
        keysym, state = ord(what), state | shift
    else:
        if what not in KEYS:
            raise BadCommand(what)
        keysym, code = KEYS[what]
        if what.startswith("KP_"):
            state |= virtual_keyboard.NUMLOCK
    return keysym, code, state


def has_focus(report):
    """Whether fcitx5's DebugInfo lists an input context with the focus."""
    return re.search(r"focus:1\b", report) is not None


def say(event, **fields):
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)


class Bridge:
    def __init__(self, glib, gio, loop, wayland):
        self.wayland = wayland
        self.GLib, self.Gio, self.loop = glib, gio, loop
        self.bus = gio.bus_get_sync(gio.BusType.SESSION)
        self.arming = False
        self.rearm = 0
        self.focused = False
        self.engine = None
        self.own_until = 0
        # How many candidates fcitx5 has on offer right now. Asked to choose from
        # none, fcitx5 5.1.24 crashes, so nothing may ask after a key or a choice
        # until it has said what is on offer next.
        self.offered = 0
        info = gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        self.bus.register_object(PATH, info, self.on_call, None, None)
        gio.bus_own_name_on_connection(self.bus, NAME, gio.BusNameOwnerFlags.NONE,
                                       lambda *_: self.arm(), self.on_name_lost)
        gio.bus_watch_name_on_connection(self.bus, FCITX, gio.BusNameWatcherFlags.NONE,
                                         lambda *_: self.rearm_in(300), None)
        if wayland:
            glib.io_add_watch(wayland.fileno(), glib.PRIORITY_DEFAULT, glib.IOCondition.IN | glib.IOCondition.HUP,
                              self.on_wayland)
        glib.io_add_watch(sys.stdin.fileno(), glib.PRIORITY_DEFAULT,
                          glib.IOCondition.IN | glib.IOCondition.HUP, self.on_command)

    def call(self, where, method, args=None, done=None, failed=None):
        def finish(connection, result):
            try:
                reply = connection.call_finish(result)
            except self.GLib.Error as error:
                if failed:
                    failed()
                else:
                    print(f"{method}: {error.message}", file=sys.stderr)
                return
            if done:
                done(reply.unpack())
        # Started by D-Bus, fcitx5 would run outside Omarchy's service for it.
        self.bus.call(FCITX, *where, method, args, None, self.Gio.DBusCallFlags.NO_AUTO_START, 2000, None, finish)

    # From fcitx5

    def on_name_lost(self, *_):
        print("another on-screen keyboard holds fcitx5's keyboard interface", file=sys.stderr)
        self.loop.quit()

    def on_call(self, _bus, _sender, _path, _interface, method, params, invocation):
        invocation.return_value(None)
        args = params.unpack()
        if method == "ShowVirtualKeyboard":
            # fcitx5 also answers arm() with this, and then no field was touched.
            if not self.arming:
                say("show")
            self.ask_focus()
        elif method == "HideVirtualKeyboard":
            self.ask_focus()
            # A key from any other keyboard, this one's Wayland keys included, ends the mode.
            self.rearm_in(50 if time.monotonic() < self.own_until else REARM_MS)
        elif method == "UpdatePreeditArea":
            say("preedit", text=args[0])
        elif method == "UpdateCandidateArea":
            items, before, after, _page, cursor = args
            self.offered = len(items)
            say("candidates", items=items, prev=before, next=after, cursor=cursor)
        elif method == "NotifyIMActivated":
            self.set_engine(args[0])
            self.ask_focus()
        elif method == "NotifyIMDeactivated":
            self.ask_focus()

    def rearm_in(self, milliseconds):
        if self.rearm:
            self.GLib.source_remove(self.rearm)
        self.rearm = self.GLib.timeout_add(milliseconds, self.arm)

    def arm(self):
        """Puts fcitx5 in on-screen keyboard mode, where it reports fields and candidates."""
        self.rearm = 0
        self.arming = True

        def done(_reply):
            self.arming = False
            self.ask_engine()
            self.ask_focus()

        def failed():
            self.arming = False
            self.rearm_in(2000)  # fcitx5 is still starting

        self.call(ARM, "ShowVirtualKeyboard", done=done, failed=failed)
        return False

    def leave(self):
        """Takes fcitx5 out of on-screen keyboard mode, where it draws no candidates itself.

        Only a key from a real keyboard ends that mode, and only while the bus name is held;
        without this, fcitx5 5.1.24 stays in it with nothing to draw them. The key is one that
        does nothing, let go of in an input context of our own that takes no window's focus."""
        void_symbol = 0xffffff

        def call(path, interface, method, args=None):
            return self.bus.call_sync(FCITX, path, interface, method, args, None,
                                      self.Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
        try:
            context = call("/org/freedesktop/portal/inputmethod", "org.fcitx.Fcitx.InputMethod1", "CreateInputContext",
                           self.GLib.Variant("(a(ss))", ([("program", "surface-tools")],))).unpack()[0]
            call(context, "org.fcitx.Fcitx.InputContext1", "ProcessKeyEvent",
                 self.GLib.Variant("(uuubu)", (void_symbol, 0, 0, True, 0)))
            call(context, "org.fcitx.Fcitx.InputContext1", "DestroyIC")
        except self.GLib.Error as error:
            print(f"leaving on-screen keyboard mode: {error.message}", file=sys.stderr)

    def ask_engine(self):
        self.call(CONTROLLER, "CurrentInputMethod", done=lambda reply: self.set_engine(reply[0]))

    def set_engine(self, name):
        if name != self.engine:
            self.engine = name
            say("engine", name=name)

    def ask_focus(self):
        def got(reply):
            focused = has_focus(reply[0])
            if focused != self.focused:
                self.focused = focused
                say("field", focused=focused)
        self.call(CONTROLLER, "DebugInfo", done=got)

    def on_wayland(self, *_):
        try:
            self.wayland.dispatch()
        except (OSError, virtual_keyboard.WaylandError) as error:
            print(f"wayland: {error}", file=sys.stderr)
            self.loop.quit()
            return False
        return True

    # From the keyboard

    def on_command(self, *_):
        line = sys.stdin.readline()
        if not line:
            self.loop.quit()
            return False
        try:
            self.command(line.rstrip("\n"))
        except (BadCommand, ValueError) as error:
            # This ends up in the journal, where nothing of a password may.
            print("bad command" if line.startswith("raw ") else f"bad command: {error!r}", file=sys.stderr)
        return True

    def command(self, line):
        kind, _, rest = line.partition(" ")
        raw = kind == "raw"
        if raw:
            kind, _, rest = rest.partition(" ")
        if kind in ("char", "key"):
            mods, _, what = rest.partition(" ")
            pressed = parse_key(kind, mods, what)
            if raw:
                self.to_english()
            self.offered = 0
            self.press(*pressed, raw=raw)
        elif kind == "select":
            if 0 <= int(rest) < self.offered:
                self.offered = 0
                self.call(BACKEND, "SelectCandidate", self.GLib.Variant("(i)", (int(rest),)))
        elif kind in ("prev", "next"):
            if self.offered:
                self.offered = 0
                self.call(BACKEND, "PrevPage" if kind == "prev" else "NextPage")
        elif kind == "im":
            self.call(CONTROLLER, "Toggle", done=lambda _reply: self.ask_engine())
        else:
            raise BadCommand(line)

    def to_english(self):
        """Omarchy's lock screen does not tell fcitx5 that its field takes a password, so an
        input method that is on would compose the password, and show it."""
        if not self.engine or self.engine.startswith("keyboard-"):
            return
        self.engine = None
        try:
            # Waited for, so that no key overtakes it.
            self.bus.call_sync(FCITX, *CONTROLLER, "Deactivate", None, None,
                               self.Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
        except self.GLib.Error as error:
            print(f"Deactivate: {error.message}", file=sys.stderr)
        self.ask_engine()

    def press(self, keysym, code, state, raw=False):
        def on_wayland():
            self.own_until = time.monotonic() + 0.5
            self.wayland.tap(code, state)

        composing = self.focused and self.engine and not self.engine.startswith("keyboard-")
        # Keypad keys need NumLock, and fcitx5 would lose that too.
        if self.wayland and (raw or not composing or state & ~virtual_keyboard.SHIFT):
            on_wayland()
            return
        now = int(time.monotonic() * 1000) & 0xffffffff
        for release in (False, True):
            # fcitx5 counts keycodes the way X does, 8 up from evdev.
            self.call(BACKEND, "ProcessKeyEvent",
                      self.GLib.Variant("(uuubu)", (keysym, code + 8, state, release, now)),
                      failed=on_wayland if self.wayland and not release else None)


def main():
    import gi
    from gi.repository import Gio, GLib
    loop = GLib.MainLoop()
    # The tests on a private bus have no compositor, and type only through fcitx5.
    wayland = virtual_keyboard.VirtualKeyboard() if "WAYLAND_DISPLAY" in os.environ else None
    bridge = Bridge(GLib, Gio, loop, wayland)
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, loop.quit)
    loop.run()
    bridge.leave()
