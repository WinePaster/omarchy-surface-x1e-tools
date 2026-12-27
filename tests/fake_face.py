"""Pretends to be the face engine. Usage: fake_face.py STATE ACTION

States: hold and quick for enrolling, a hint of the test, error:NAME, or the exit code of pkexec.
"""
import json
import os
import select
import sys

WIDTH, HEIGHT = 322, 302


def send(message, picture=b""):
    sys.stdout.buffer.write(json.dumps(message).encode() + b"\n" + picture)
    sys.stdout.buffer.flush()


def picture():
    """An egg with eyes, lit from one side: the left of the picture is brighter."""
    def pixel(x, y):
        if ((x - 161) / 75) ** 2 + ((y - 150) / 100) ** 2 > 1:
            return 20
        return 40 if (abs(x - 161) - 30) ** 2 + (y - 125) ** 2 < 80 else 210 - x // 3
    return bytes(pixel(x, y) for y in range(HEIGHT) for x in range(WIDTH))


def main(state, action):
    if state.startswith("error:"):
        send({"error": state[6:]})
        return 1
    if state.isdigit():
        return int(state)
    frame = picture()
    for count in range(600):
        if select.select([0], [], [], 0.02)[0] and not os.read(0, 9):
            return 1
        done = 0 if action == "test" else 9 if state == "hold" else min(20, count)
        send({"hint": state if action == "test" else "turn", "done": done, "total": 20, "step": 1, "size": 200, "light": 120, "turn": 0.0,
              "tilt": 0.5, "score": 0.71 if state == "match" else 0.2, "width": WIDTH, "height": HEIGHT, "bytes": len(frame)}, frame)
        if done == 20:
            send({"result": "saved", "room": True})
            return 0
    return 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
