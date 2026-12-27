"""Clicks keys of the on-screen keyboard at the bottom of a WIDTH x HEIGHT screen: pointer.py WIDTH HEIGHT KEY..."""
import pathlib
import struct
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from surface_tools.virtual_keyboard import VirtualKeyboard, text_argument  # noqa: E402

GAP, KEY, STRIP = 5, 52, 46
LETTERS = [
    [(c, 1) for c in "1234567890-="] + [("BackSpace", 1.5)],
    [("Tab", 1.5)] + [(c, 1) for c in "qwertyuiop[]"],
    [("im", 1)] + [(c, 1) for c in "asdfghjkl;'"] + [("Return", 1.5)],
    [("shift", 2)] + [(c, 1) for c in "zxcvbnm,./"] + [("shift", 1.5)],
    [("page", 1.5), ("ctrl", 1), ("super", 1), ("alt", 1), (" ", 3), ("terminal", 1), ("Left", 1), ("Down", 1), ("Up", 1), ("Right", 1), ("hide", 1)],
]
SYMBOLS = [
    [(c, 1) for c in "!@#$%^&*()_+"] + [("BackSpace", 1.5)],
    [],
    [("im", 1)] + [(c, 1) for c in "1234567890="] + [("Return", 1.5)],
    [],
    LETTERS[4],
]


def place(name, rows, width, height):
    top = height - (STRIP + len(rows) * (KEY + GAP) + GAP * 2) + GAP + STRIP + GAP
    for number, row in enumerate(rows):
        unit = (width - 2 * GAP - GAP * (len(row) - 1)) / 13.5
        x = GAP
        for key, units in row:
            if key == name:
                return round(x + unit * units / 2), round(top + number * (KEY + GAP) + KEY / 2)
            x += unit * units + GAP
    raise SystemExit(f"no key {name}")


def now():
    return int(time.monotonic() * 1000) & 0xffffffff


class Pointer(VirtualKeyboard):
    """Borrows the connection, and asks for a virtual pointer beside the keyboard."""
    POINTERS, POINTER = 7, 8

    def __init__(self):
        super().__init__()
        name = "zwlr_virtual_pointer_manager_v1"
        self.request(self.REGISTRY, 0, struct.pack("=I", self.globals[name]) + text_argument(name)
                     + struct.pack("=II", 1, self.POINTERS))
        self.request(self.POINTERS, 0, struct.pack("=II", self.SEAT, self.POINTER))

    def move(self, x, y, width, height):
        self.request(self.POINTER, 1, struct.pack("=IIIII", now(), x, y, width, height))
        self.request(self.POINTER, 4, b"")

    def click(self, x, y, width, height):
        self.move(x, y, width, height)
        time.sleep(0.03)
        for down in (1, 0):
            self.request(self.POINTER, 2, struct.pack("=III", now(), 0x110, down))
            self.request(self.POINTER, 4, b"")
            time.sleep(0.04)


if __name__ == "__main__":
    width, height = int(sys.argv[1]), int(sys.argv[2])
    pointer, rows = Pointer(), LETTERS
    time.sleep(0.2)
    pointer.move(width // 2, 5, width, height)
    for key in sys.argv[3:]:
        wanted = key.lower() if len(key) == 1 else key
        pointer.click(*place(wanted, rows, width, height), width, height)
        if key == "page":
            rows = SYMBOLS if rows is LETTERS else LETTERS
        time.sleep(0.05)
    time.sleep(0.2)
