import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from surface_tools import keyboard  # noqa: E402

PROFILE = """[Groups/0]
Name=Default
Default Layout=us
DefaultIM=chewing
[Groups/0/Items/0]
Name=keyboard-us
Layout=
[Groups/0/Items/1]
Name=chewing
Layout=
[GroupOrder]
0=Default
"""


def run(command, home):
    config = pathlib.Path(home, ".config/fcitx5")
    config.mkdir(parents=True)
    (config / "profile").write_text(PROFILE)
    env = {"HOME": home, "XDG_RUNTIME_DIR": home, "PATH": os.environ["PATH"], "LANG": "C.UTF-8"}
    done = subprocess.run(["dbus-run-session", "--", *command], env=env, capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done


def session(*steps):
    """Types the steps into a private fcitx5 that never sees the user's own."""
    with tempfile.TemporaryDirectory() as home:
        return json.loads(run([sys.executable, str(ROOT / "tests/chewing_app.py"), *steps], home).stdout.splitlines()[-1])


class Keys(unittest.TestCase):
    def test_us_layout(self):
        for what, want in (("a", (97, 30, 0)), ("A", (65, 30, 1)), ("!", (33, 2, 1)), ("/", (47, 53, 0)), (" ", (32, 57, 0))):
            self.assertEqual(keyboard.parse_key("char", "-", what), want)
        self.assertEqual(keyboard.parse_key("char", "ctrl,super", "c"), (99, 46, 4 | 64))
        self.assertEqual(keyboard.parse_key("key", "-", "KP_1"), (0xffb1, 79, 16))

    def test_nothing_else_gets_through(self):
        for command in (("char", "-", "ab"), ("char", "-", "\u3105"), ("key", "-", "Super_L"), ("char", "hyper", "a")):
            with self.assertRaises(keyboard.BadCommand):
                keyboard.parse_key(*command)


class Chewing(unittest.TestCase):
    def test_zhuyin(self):
        # ㄋㄧˇ ㄏㄠˇ, then Enter.
        result = session("im", *[f"char - {c}" for c in "su3cl3"], "key - Return")
        self.assertEqual("".join(result["committed"]), "你好", result)
        self.assertIn({"event": "engine", "name": "chewing"}, result["events"])
        self.assertIn({"event": "field", "focused": True}, result["events"])
        self.assertEqual(result["exit"], 0)

    def test_choosing_a_candidate(self):
        # ㄕˋ, then Down for its characters, then the third.
        result = session("im", "char - g", "char - 4", "key - Down", "select 2", "key - Return")
        offered = [e["items"] for e in result["events"] if e["event"] == "candidates" and e["items"]]
        self.assertTrue(offered, result)
        self.assertIn("".join(result["committed"]), offered[0][2])

    def test_choosing_from_nothing_leaves_fcitx_alive(self):
        # fcitx5 5.1.24 crashes when asked for a candidate it does not offer.
        result = session("im", "select 2", "prev", "next", "char - g", "char - 4", "key - Down",
                         "select 0", "select 0", "select 99", "key - Return")
        self.assertEqual(result["fcitx"], 0, result)
        self.assertEqual(len("".join(result["committed"])), 1, result)

    def test_punctuation_labels(self):
        block = (ROOT / "plugin/Layout.js").read_text().split("var PUNCTUATION = ")[1].split("\n}")[0] + "\n}"
        table = json.loads(block)
        self.assertGreater(len(table), 18)
        steps = [step for key in table for step in (f"char - {key}", "key - Return")]
        self.assertEqual(session("im", *steps)["committed"], list(table.values()))

    def test_switching_to_english(self):
        result = session("im", "im", "char - h", "char - i")
        self.assertIn({"event": "engine", "name": "keyboard-us"}, result["events"])
        self.assertIn("".join(result["committed"]), ("hi", "<68><69>"), result)


@unittest.skipUnless(shutil.which("sway") and shutil.which("foot"), "needs sway and foot")
class Terminal(unittest.TestCase):
    """The whole way into a real Wayland window, on a machine with no keyboard attached."""

    def test_a_real_keyboard_gets_its_candidate_window_back(self):
        with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"], prefix="stt") as home:
            printed = run(["env", "THEN_UI=1", str(ROOT / "tests/wayland_app.sh"), "im", "char - s"], home).stdout
        self.assertIn('s "classicui"', printed)

    def typed(self, *steps):
        # A socket path must be short, so not in the usual temporary folder.
        with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"], prefix="stt") as home:
            return run([str(ROOT / "tests/wayland_app.sh"), *steps], home).stdout

    def test_english(self):
        self.assertEqual(self.typed(*[f"char - {c}" for c in 'Hi, "a/B"!'], "key - Return", "char ctrl a"),
                         'Hi, "a/B"!\n\x01')

    def test_zhuyin_with_digits_and_editing(self):
        steps = [f"char - {c}" for c in "su3"] + ["key - KP_1", "key - KP_Decimal"] + [f"char - {c}" for c in "cl3<"]
        self.assertEqual(self.typed("im", *steps, "key - Return", "key - Return", "key - BackSpace", "im", "char - K"),
                         "你1.好，\n\x7fK")


if __name__ == "__main__":
    unittest.main()
