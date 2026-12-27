"""The face window's side of the engine.."""
import json
import pathlib
import re
import sys
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from surface_tools import face  # noqa: E402

STRINGS = {path.stem: json.loads(path.read_text()) for path in (ROOT / "plugin/i18n").glob("*.json")}


class Face(unittest.TestCase):
    def run_engine(self, state, action, close_after=None):
        messages, over = [], threading.Event()

        def receive(message, picture):
            messages.append((message, picture))
            if picture is None:
                over.set()
            elif len(messages) == close_after:
                engine.close()
                over.set()
        command = (sys.executable, "-I", str(ROOT / "tests/fake_face.py"), state)
        engine = face.Engine(action, receive, command)
        self.addCleanup(engine.close)
        self.assertTrue(over.wait(10))
        self.assertIsNotNone(engine.process.wait(5))
        return messages

    def test_enrols(self):
        messages = self.run_engine("quick", "enroll")
        self.assertEqual({"result": "saved", "room": True}, messages[-1][0])
        self.assertEqual({322 * 302}, {len(picture) for _, picture in messages[:-1]})

    def test_says_why_it_failed(self):
        self.assertEqual([({"error": "camera.busy"}, None)], self.run_engine("error:camera.busy", "test"))
        for code, name in (("126", "password"), ("127", "password"), ("3", "failed")):
            self.assertEqual([({"error": name}, None)], self.run_engine(code, "test"))

    def test_closing_ends_the_engine_and_says_nothing(self):
        self.assertTrue(all(picture for _, picture in self.run_engine("hold", "enroll", close_after=3)))

    def test_agrees_with_the_engine(self):
        source = "".join((ROOT / "face" / name).read_text() for name in ("main.cpp", "camera_ir.cpp", "recognise.cpp"))
        steps = re.findall(r'\{"(\w+)", (\d+)\}', source)
        self.assertEqual(face.STEPS, len(steps))
        self.assertEqual(int(re.search(r"TOTAL = (\d+)", source)[1]), sum(int(samples) for _, samples in steps))
        self.assertEqual(face.LEAST, float(re.search(r"SAME = ([\d.]+)f", source)[1]))
        self.assertIn(f'"{face.FOLDER}", STORE = "{face.STORE}"', source)
        hints = {name for name, _ in steps} | set(re.findall(r'return "(\w+)";', source)) | {"match", "looking", "stranger"}
        errors = set(re.findall(r'Problem\((?:errno == EBUSY \? "[\w.]+" : )?"([\w.]+)"\)', source)) | {"camera.busy", "password", "failed"}
        for language, strings in STRINGS.items():
            for key in [f"face.hint.{hint}" for hint in hints] + [f"face.error.{error}" for error in errors]:
                self.assertIn(key, strings, language)

    def test_the_lock_screen_has_words_for_each_state(self):
        source = (ROOT / "face/main.cpp").read_text()
        said = set(re.findall(r'"(\w+)"', " ".join(re.findall(r'"/face-state", (.*)\);', source))))
        self.assertEqual({"limit", "wait", "looking", "stranger", "none", "failed"}, said)
        shown = (ROOT / "plugin/FaceLock.qml").read_text()
        for state in said - {"wait"}:
            self.assertIn(f'"{state}"', shown)

    def test_what_is_installed_fits_together(self):
        files = {path.name: path.read_text() for path in (ROOT / "face/lock").iterdir()}
        engine = f"{face.FOLDER}/surface-tools-face"
        self.assertIn(f"{engine} ask", files["omarchy-lock-fingerprint"])
        self.assertIn(f"ExecStart={engine} verify", files["surface-tools-face@.service"])
        socket = re.search(r"ListenStream=(.*)", files["surface-tools-face.socket"])[1]
        self.assertIn(f'SOCKET = "{socket}"', (ROOT / "face/main.cpp").read_text())
        self.assertIn(f"{face.STORE}/$uid", files["fprintd-list"])
        for name in ("omarchy-lock-fingerprint", "fprintd-list"):
            self.assertIn("surface-tools", files[name])  # How face-lock.sh knows its own files.


if __name__ == "__main__":
    unittest.main()
