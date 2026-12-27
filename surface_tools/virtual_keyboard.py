"""A keyboard the compositor takes for a real one, over zwp_virtual_keyboard_v1.

Speaks the few Wayland messages it needs directly, so there is nothing to build
or install. Its keymap is the plain US layout with real keycodes, so shortcuts
bound by keycode, such as Omarchy's workspace numbers, work too.
"""
import array
import ctypes
import os
import socket
import struct
import time

SHIFT, CTRL, ALT, NUMLOCK, SUPER = 1, 4, 8, 16, 64


class WaylandError(Exception):
    pass


def us_keymap():
    """The US layout as text, compiled by libxkbcommon."""
    class Names(ctypes.Structure):
        _fields_ = [(name, ctypes.c_char_p) for name in ("rules", "model", "layout", "variant", "options")]

    xkb = ctypes.CDLL("libxkbcommon.so.0")
    libc = ctypes.CDLL(None)
    for function in (xkb.xkb_context_new, xkb.xkb_keymap_new_from_names, xkb.xkb_keymap_get_as_string):
        function.restype = ctypes.c_void_p
    context = ctypes.c_void_p(xkb.xkb_context_new(0))
    names = Names(b"evdev", b"pc105", b"us", b"", b"")
    keymap = ctypes.c_void_p(xkb.xkb_keymap_new_from_names(context, ctypes.byref(names), 0))
    if not keymap:
        raise WaylandError("libxkbcommon could not compile the US layout")
    text = ctypes.c_void_p(xkb.xkb_keymap_get_as_string(keymap, 1))
    try:
        return ctypes.string_at(text) + b"\0"
    finally:
        libc.free(text)
        xkb.xkb_keymap_unref(keymap)
        xkb.xkb_context_unref(context)


def text_argument(value):
    data = value.encode() + b"\0"
    return struct.pack("=I", len(data)) + data + b"\0" * (-len(data) % 4)


class VirtualKeyboard:
    DISPLAY, REGISTRY, SYNC, SEAT, MANAGER, KEYBOARD = range(1, 7)

    def __init__(self):
        self.buffer = b""
        self.globals = {}
        self.synced = False
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
        self.request(self.DISPLAY, 1, struct.pack("=I", self.REGISTRY))
        self.request(self.DISPLAY, 0, struct.pack("=I", self.SYNC))
        while not self.synced:
            self.dispatch()
        for name, target in (("wl_seat", self.SEAT), ("zwp_virtual_keyboard_manager_v1", self.MANAGER)):
            if name not in self.globals:
                raise WaylandError(f"the compositor has no {name}")
            self.request(self.REGISTRY, 0, struct.pack("=I", self.globals[name]) + text_argument(name)
                         + struct.pack("=II", 1, target))
        self.request(self.MANAGER, 0, struct.pack("=II", self.SEAT, self.KEYBOARD))
        keymap = us_keymap()
        descriptor = os.memfd_create("surface-tools-keymap")
        try:
            os.write(descriptor, keymap)
            self.request(self.KEYBOARD, 0, struct.pack("=II", 1, len(keymap)), descriptor)
        finally:
            os.close(descriptor)
        # Makes this the seat's keyboard, which hands fcitx5 a keymap to pass keys on
        # with: a tablet without its keyboard has no other.
        self.modifiers(0)

    def fileno(self):
        return self.socket.fileno()

    def request(self, target, opcode, body, descriptor=None):
        message = struct.pack("=IHH", target, opcode, 8 + len(body)) + body
        if descriptor is None:
            self.socket.sendall(message)
        else:
            self.socket.sendmsg([message], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [descriptor]))])

    def dispatch(self):
        """Reads what the compositor sent. Nothing here answers it, but a full pipe would end the connection."""
        data = self.socket.recv(65536)
        if not data:
            raise WaylandError("the compositor is gone")
        self.buffer += data
        while len(self.buffer) >= 8:
            source, opcode, size = struct.unpack_from("=IHH", self.buffer)
            if len(self.buffer) < size:
                return
            body, self.buffer = self.buffer[8:size], self.buffer[size:]
            if source == self.DISPLAY and opcode == 0:
                raise WaylandError(body[12:].rstrip(b"\0").decode(errors="replace"))
            if source == self.REGISTRY and opcode == 0:
                name, length = struct.unpack_from("=II", body)
                self.globals[body[8:8 + length - 1].decode()] = name
            elif source == self.SYNC:
                self.synced = True

    def modifiers(self, state):
        self.request(self.KEYBOARD, 2, struct.pack("=IIII", state, 0, 0, 0))

    def tap(self, code, state):
        """Presses and lets go of an evdev keycode with these modifiers held."""
        now = int(time.monotonic() * 1000) & 0xffffffff
        if state:
            self.modifiers(state)
        self.request(self.KEYBOARD, 1, struct.pack("=III", now, code, 1))
        self.request(self.KEYBOARD, 1, struct.pack("=III", now, code, 0))
        if state:
            self.modifiers(0)
