"""Taps, or drags from one point to another, on a WIDTH x HEIGHT screen: drag.py WIDTH HEIGHT X Y [X2 Y2]"""
import struct
import sys
import time

from pointer import Pointer, now

width, height, x, y, *to = map(int, sys.argv[1:])
pointer = Pointer()
time.sleep(0.2)
if not to:
    pointer.click(x, y, width, height)
else:
    pointer.move(x, y, width, height)
    for down in (1, 0):
        pointer.request(pointer.POINTER, 2, struct.pack("=III", now(), 0x110, down))
        pointer.request(pointer.POINTER, 4, b"")
        for step in range(1, 11) if down else ():
            time.sleep(0.03)
            pointer.move(x + (to[0] - x) * step // 10, y + (to[1] - y) * step // 10, width, height)
time.sleep(0.2)
