"""Dictated text on its way to the window: Taiwan's Chinese, the clipboard, pasting."""
import re
import subprocess

from . import system

HAN = "\u3400-\u9fff\uf900-\ufaff\u3001-\u3011\uff08\uff09"
WIDE = str.maketrans(",?!;:.", "，？！；：。")
# Beside a Chinese character a mark is Chinese too; 3:30 and v1.2 have none beside them.
MARKS = re.compile(f"(?<=[{HAN}]) *([,?!;:]) *|([,?!;:]) *(?=[{HAN}])|(?<=[{HAN}])(\\.)(?![.A-Za-z0-9])")


class DictationError(Exception):
    pass


def traditional(text):
    """Taiwan's characters, words and punctuation. The text comes back as it was if OpenCC fails."""
    if not re.search(f"[{HAN}]", text):
        return text
    code, out, _ = system.run("opencc", "-c", "s2twp.json", stdin=text)
    if code != 0 or not out:
        return text
    return MARKS.sub(lambda mark: mark.group().strip().translate(WIDE), out)


def copy(text):
    # wl-copy stays behind to serve the clipboard, so nothing may wait for its output.
    subprocess.run(["wl-copy"], input=text, text=True, timeout=5, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def press_enter():
    code, out, err = system.run("hyprctl", "dispatch", "o.surface_tools_enter")
    if code != 0 or out != "ok":
        raise DictationError(f"Enter could not be pressed: {err or out}")


def paste(text):
    copy(text)
    code, out, err = system.run("hyprctl", "dispatch", "o.universal_paste")
    if code != 0 or out != "ok":
        raise DictationError(f"the text is in the clipboard, but pasting failed: {err or out}")
