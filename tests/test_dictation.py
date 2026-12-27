"""Dictation without a speech model: made-up sound, in which a frame is speech when it is loud."""
import array
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from surface_tools import dictation, listen, store, system, text, words  # noqa: E402


def sound(*parts):
    """Samples for (is it speech, frames) pairs."""
    return array.array("f", [value for loud, frames in parts for value in [float(loud)] * (frames * listen.FRAME)])


def judge():
    rest = array.array("f")

    def feed(samples):
        rest.extend(samples)
        found = []
        while len(rest) >= listen.FRAME:
            found.append(rest[0])
            del rest[:listen.FRAME]
        return found
    return feed


class Engine:
    """Writes how many frames of speech it got."""

    def __init__(self):
        self.terms = []
        self.written = []

    def listener(self):
        return judge()

    def write(self, samples, terms):
        self.terms = terms
        self.written.append(round(sum(samples) / listen.FRAME))
        return f"聽{self.written[-1]}"


class Cutting(unittest.TestCase):
    def cut(self, samples, step=700):
        parts, found = listen.Parts(judge()), []
        for start in range(0, len(samples), step):
            found.append(parts.feed(samples[start:start + step]))
        return [round(sum(part) / listen.FRAME) for part in [*found, parts.cut()] if part]

    def test_silence_and_clicks_are_nothing(self):
        self.assertEqual(self.cut(sound((0, 400))), [])
        self.assertEqual(self.cut(sound((0, 40), (1, 3), (0, 40))), [])

    def test_a_short_dictation_is_one_part_whatever_its_pauses(self):
        self.assertEqual(self.cut(sound((0, 20), (1, 60), (0, 40), (1, 60), (0, 5))), [120])

    def test_a_long_one_is_cut_at_its_pauses_and_loses_nothing(self):
        samples = sound((0, 50), (1, 300), (0, 30), (1, 280), (0, 10), (1, 40), (0, 25), (1, 90))
        self.assertEqual(self.cut(samples), [300, 320, 90])

    def test_talking_on_without_a_pause(self):
        self.assertEqual(self.cut(sound((1, 900)), step=5000), [900])

    def test_silence_is_left_out(self):
        parts = listen.Parts(judge())
        parts.feed(sound((0, 500), (1, 50), (0, 15)))
        self.assertEqual(len(parts.cut()) // listen.FRAME, 50 + 2 * listen.PADDING)


    def test_a_draft_is_what_the_cut_will_be(self):
        parts, drafts = listen.Parts(judge()), []
        samples = sound((0, 20), (1, 60), (0, 7), (1, 30), (0, 60))
        for start in range(0, len(samples), 700):
            self.assertIsNone(parts.feed(samples[start:start + 700]))
            if parts.resting():
                drafts.append(parts.pending())
        self.assertGreater(len(drafts), 10)
        part = parts.cut()
        self.assertTrue(all(draft == part for draft in drafts))
        self.assertFalse(parts.resting())


class Words(unittest.TestCase):
    def test_an_echo_of_the_list_is_no_dictation(self):
        terms = ["Surface", "Surface Tools", "Omarchy", "commit"]
        self.assertTrue(listen.echoed("Surface, Surface Tools, Omarchy, commit.", terms))
        self.assertFalse(listen.echoed("Surface Tools", terms))
        self.assertFalse(listen.echoed("Omarchy 的 Surface Tools 可以 commit 嗎？", terms))
        self.assertFalse(listen.echoed("", terms))

    def test_joining(self):
        self.assertEqual(listen.join(["你好。", "", " Surface", "is here.", "Yes", "好"]), "你好。Surface is here. Yes好")

    def test_polish(self):
        self.assertEqual(listen.polish("打开奥马奇", [("奧馬奇", "Omarchy")]), "開啟Omarchy")
        self.assertEqual(listen.polish("国会に行く"), "国会に行く")


class Known(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = pathlib.Path(directory.name, "surface-tools/words.txt")
        self.enterContext(mock.patch.object(words, "PATH", str(self.path)))

    def test_reading(self):
        self.assertEqual(words.load(), ([], []))
        words.create()
        self.assertIn("Omarchy", words.load()[0])
        self.path.write_text("# names\n\n Omarchy \n奧馬奇 => Omarchy\n嗯=>\n=> x\nOmarchy")
        self.assertEqual(words.load(), (["Omarchy"], [("奧馬奇", "Omarchy"), ("嗯", "")]))
        self.path.write_text("\n".join(map(str, range(150))))
        self.assertEqual((len(words.load()[0]), len(words.entries())), (100, 150))

    def test_changes_leave_the_rest_alone(self):
        self.path.parent.mkdir()
        self.path.write_text("# mine\nOmarchy\n\n奧馬奇=>Omarchy")  # Without an end of its last line.
        words.add("", " Hyprland ")
        words.add("開慧", "開會")
        words.add("奧馬奇", "Omarchy")
        words.change(("", "Omarchy"), ("", "Omarchy 4"))
        words.remove(("開慧", "開會"))
        words.remove(("", "not there"))
        self.assertEqual(self.path.read_text(), "# mine\nOmarchy 4\n\n奧馬奇=>Omarchy\nHyprland\n")
        with self.assertRaises(ValueError):
            words.change(("", "gone"), ("", "x"))

    def test_what_a_line_can_not_hold(self):
        words.create()
        before = self.path.read_text()
        for heard, meant in (("", ""), ("x", "x"), ("# x", "y"), ("", "# x"), ("a\nb", "c"), ("a", "b\nc"), ("", "a => b"), ("a => b", "c")):
            with self.assertRaises(ValueError, msg=(heard, meant)):
                words.add(heard, meant)
        self.assertEqual(self.path.read_text(), before)


class Dictating(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(mock.patch.object(listen, "RUNTIME", directory.name))
        self.enterContext(mock.patch.object(words, "PATH", f"{directory.name}/words.txt"))
        self.enterContext(mock.patch.object(store, "STATE", directory.name))
        for name, file in (("RECORDING", "recording"), ("SOCKET", "socket")):
            self.enterContext(mock.patch.object(listen, name, f"{directory.name}/{file}"))
        self.enterContext(mock.patch("builtins.print"))
        self.pasted, self.shown = [], []  # Enter is pasted as "⏎".
        self.service = listen.Service(Engine(), open_microphone=lambda: self.microphone, paste=self.pasted.append,
                                      press_enter=lambda: self.pasted.append("⏎"), show=self.shown.append, muted=lambda: self.muted)
        self.muted = False
        self.enterContext(mock.patch.object(listen, "PASTED_S", 0))
        self.hear((1, 40), (0, 10))

    def hear(self, *parts):
        """A microphone that has this to say, and then stays silent."""
        # From a file, not in the arguments; tail keeps the pipe open.
        path = tempfile.mkstemp(dir=listen.RUNTIME)[1]
        pathlib.Path(path).write_bytes(sound(*parts).tobytes())
        self.microphone = subprocess.Popen(["tail", "-c", "+1", "-f", path], stdout=subprocess.PIPE)
        self.addCleanup(self.close, self.microphone)
        return path

    @staticmethod
    def close(microphone):
        microphone.kill()
        microphone.wait()
        microphone.stdout.close()

    def until(self, condition):
        end = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), end, "nothing happened")
            time.sleep(0.01)

    def heard(self):
        self.until(lambda: "listening" in self.shown)
        time.sleep(0.1)

    def test_start_and_stop(self):
        self.assertEqual(self.service.answer("finish"), {"ok": False})
        self.service.answer("start")
        self.service.answer("start")
        self.assertTrue(os.path.exists(listen.RECORDING))
        self.assertEqual(self.service.status(), "recording")
        self.heard()
        self.assertEqual(self.service.answer("finish"), {"ok": True})
        self.assertFalse(os.path.exists(listen.RECORDING))
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.pasted, ["聽40"])
        self.assertEqual(self.shown, ["listening", "writing", "closed"])
        [entry] = store.find()
        self.assertEqual((entry["text"], entry["source"]), ("聽40", "dictation"))
        again = subprocess.run(["ffmpeg", "-v", "error", "-i", store.sound_file(entry), "-f", "f32le", "-"], capture_output=True, check=True).stdout
        self.assertGreaterEqual(len(again), len(sound((1, 40), (0, 10))) * 4)
        self.service.answer("again")
        self.assertEqual(self.pasted, ["聽40"] * 2)

    def test_cancel_pastes_and_keeps_nothing(self):
        self.service.answer("toggle")
        self.heard()
        self.service.answer("cancel")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual((self.pasted, store.find(), self.shown[-1]), ([], [], "closed"))
        self.assertFalse(os.path.exists(f"{store.STATE}/sound"))
        self.assertFalse(self.service.answer("again")["ok"])

    def test_enter(self):
        self.service.answer("enter")
        self.assertEqual(self.pasted, ["⏎"])
        self.service.answer("start")
        self.heard()
        self.service.answer("enter")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.pasted, ["⏎", "聽40", "⏎"])
        self.service.answer("enter")
        self.assertEqual(self.pasted[3:], ["⏎"])

    def test_enter_while_the_text_is_being_written(self):
        gate, write = threading.Event(), self.service.engine.write
        self.service.engine.write = lambda *args: gate.wait(10) and write(*args)
        self.service.answer("start")
        self.heard()
        self.service.answer("stop")
        self.service.answer("enter")
        self.assertEqual(self.pasted, [])
        gate.set()
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.pasted, ["聽40", "⏎"])

    def test_no_enter_without_a_text(self):
        self.hear((0, 100))
        self.service.answer("start")
        self.heard()
        self.service.answer("enter")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.pasted, [])

    def test_silence(self):
        self.hear((0, 100))
        self.service.answer("toggle")
        self.heard()
        self.service.answer("toggle")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual((self.pasted, self.shown[-1]), ([], "nothing"))

    def test_a_muted_microphone_is_told_and_not_recorded(self):
        self.muted = True
        self.service.open_microphone = mock.Mock()
        for command in ("start", "toggle"):  # Nothing is left on that a second press would have to end.
            self.shown.clear()
            self.service.answer(command)
            self.until(lambda: self.shown and self.service.status() == "idle")
            self.assertEqual(self.shown, ["muted"])
        self.service.open_microphone.assert_not_called()
        self.assertEqual((self.pasted, store.find(), os.path.exists(listen.RECORDING)), ([], [], False))

    def test_muted_on_the_way(self):
        self.hear((0, 100))
        self.service.answer("start")
        self.heard()
        self.muted = True
        self.service.answer("stop")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.shown[-1], "muted")

    def test_the_next_can_start_while_the_last_is_written(self):
        gate = threading.Event()
        write = self.service.engine.write
        self.service.engine.write = lambda *args: gate.wait(10) and write(*args)
        self.service.answer("start")
        self.heard()
        self.service.answer("stop")
        self.hear((1, 70))
        self.shown.clear()
        self.service.answer("start")
        self.assertEqual(self.service.status(), "recording")
        self.heard()
        gate.set()
        self.until(lambda: self.pasted)
        self.assertEqual(self.shown[-1], "listening")
        self.service.answer("stop")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.pasted, ["聽40", "聽70"])

    def test_what_was_drafted_at_the_last_pause_is_not_written_again(self):
        self.hear((1, 40), (0, 20))
        self.service.answer("start")
        self.until(lambda: self.service.recording.drafted)
        self.assertEqual(self.pasted, [])
        self.service.answer("stop")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual((self.pasted, self.service.engine.written), (["聽40"], [40]))

    def test_a_draft_is_dropped_when_speech_goes_on(self):
        self.hear((1, 40), (0, 20), (1, 30), (0, 20))
        self.service.answer("start")
        self.until(lambda: self.service.recording.seconds > 3 and self.service.recording.drafted)
        self.until(lambda: self.service.recording.drafted[1] == "聽70")
        self.service.answer("stop")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.pasted, ["聽70"])

    def test_a_watcher_sees_it_and_may_leave(self):
        here, there = socket.socketpair()
        self.addCleanup(here.close)
        watching = threading.Thread(target=listen.serve_one, args=(self.service, there))
        watching.start()
        here.sendall(b"watch\n")
        lines = here.makefile()
        self.addCleanup(lines.close)
        self.assertEqual(json.loads(lines.readline()), {"state": "closed"})
        self.service.display = listen.Screen({}, run=mock.Mock())
        self.service.display.service = self.service
        self.service.answer("start")
        self.assertEqual(json.loads(lines.readline()), {"state": "listening"})
        self.assertEqual(json.loads(lines.readline()), {"level": 1})
        time.sleep(0.1)
        self.service.answer("stop")
        self.until(lambda: self.service.status() == "idle")
        states = []
        while states[-1:] != ["closed"]:
            states += [event["state"] for event in [json.loads(lines.readline())] if "state" in event]
        self.assertEqual(states, ["writing", "closed"])
        self.service.display.run.assert_not_called()  # Nothing on the on-screen display.
        lines.close()
        here.close()
        watching.join(5)
        self.assertEqual((watching.is_alive(), self.service.watchers), (False, []))

    def test_words_without_a_watcher(self):
        run = mock.Mock()
        show = listen.Screen({"dictation.listening": "Listening…"}, run=run)
        show.service = self.service
        for what in ("listening", "writing", "closed", "nothing", "closed"):
            show(what)
        self.until(lambda: run.call_count == 4)
        self.assertEqual([call.args[1:4] for call in run.call_args_list],
                         [("-i", "microphone", "-m"), ("-i", "microphone", "-m"), ("-q", "osd", "close"), ("-i", "microphone", "-m")])

    def test_loudness(self):
        for value, want in ((0, 0), (0.0005, 0), (0.0025, 0.5), (0.02, 1)):
            self.assertAlmostEqual(listen.loudness([value, -value]), want, delta=0.05)
        self.assertEqual(listen.loudness([]), 0)

    def test_a_microphone_that_goes_away(self):
        self.microphone.kill()
        self.service.answer("start")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual((self.pasted, self.shown[-1]), ([], "failed"))
        self.assertFalse(os.path.exists(listen.RECORDING))

    def test_failing_to_paste_is_shown_and_not_the_end(self):
        self.service.paste = mock.Mock(side_effect=text.DictationError("no window"))
        self.service.answer("start")
        self.heard()
        self.service.answer("stop")
        self.until(lambda: self.service.status() == "idle")
        self.assertEqual(self.shown[-1], "failed")
        [entry] = store.find()
        self.assertTrue(os.path.exists(store.sound_file(entry)))

    def test_a_file(self):
        with tempfile.NamedTemporaryFile(suffix=".wav") as handle:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "aevalsrc=1:d=2:s=16000", handle.name], check=True)
            answer = self.service.answer(f"transcribe {handle.name}")
        self.assertRegex(answer["text"], r"^聽\d+$")
        self.assertEqual(answer["seconds"], 2)
        with self.assertRaises(text.DictationError):
            self.service.answer("transcribe /nonexistent.wav")


class Installing(unittest.TestCase):
    def test_it_is_put_to_use_only_when_whole(self):
        for code in (0, 1):
            with mock.patch.object(dictation.subprocess, "call", return_value=code) as call, mock.patch.object(dictation, "use_own") as use:
                if code:
                    self.assertRaises(text.DictationError, dictation.install)
                else:
                    dictation.install()
                self.assertTrue(os.access(call.call_args.args[0][0], os.X_OK))
                self.assertEqual(use.called, code == 0)

    def test_what_the_settings_tell(self):
        with tempfile.TemporaryDirectory() as directory:
            files = [pathlib.Path(directory, name) for name in ("model", "vad", "library")]
            with mock.patch.object(listen, "MODELS", tuple(map(str, files[:2]))), mock.patch.object(listen, "LIBRARY", str(files[2])):
                self.assertEqual((listen.model()["installed"], listen.model()["bytes"]), (False, 0))
                for file in files:
                    file.write_bytes(b"12345")
                self.assertEqual((listen.model()["installed"], listen.model()["bytes"]), (True, 10))


class Text(unittest.TestCase):
    def test_text(self):
        for heard, want in (
            ("我讲完了,你看看结果。", "我講完了，你看看結果。"),
            ("这个软件的默认设置在哪里?", "這個軟體的預設設定在哪裡？"),
            ("打开 Surface, 然后下午 3:30 开会.", "開啟 Surface，然後下午 3:30 開會。"),
            ("版本是v1.2,对吗", "版本是v1.2，對嗎"),
            ("Hello, world: 3:30.", "Hello, world: 3:30."),
        ):
            self.assertEqual(text.traditional(heard), want)

    def test_without_opencc_the_words_survive(self):
        with mock.patch.object(system, "run", return_value=(127, "", "not found")):
            self.assertEqual(text.traditional("讲完了,好"), "讲完了,好")

    def test_each_dictation_is_pasted_once_and_only_if_left_to_us(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, XDG_RUNTIME_DIR=directory), \
                mock.patch.object(dictation, "paste") as paste:
            path = pathlib.Path(directory, "superwhisper/last.json")
            path.parent.mkdir()

            def finished(number, **changes):
                path.write_text(json.dumps({"createdAt": 5, "session_id": number, "delivery": "clipboard",
                                            "language": "zh", "text": "测试", **changes}))
            finished(1)
            lines = []
            watcher = dictation.Watcher(mock.MagicMock(), lines.append)
            watcher.on_change()  # One from before the daemon started.
            finished(2, delivery="paste_sent")
            watcher.on_change()
            finished(3, text=" ")
            watcher.on_change()
            path.write_text('{"error": "no microphone"}')
            watcher.on_change()
            path.write_text("[")
            watcher.on_change()
            paste.assert_not_called()
            finished(4)
            watcher.on_change()
            watcher.on_change()
            paste.assert_called_once_with("測試")
            self.assertNotIn("测试", "".join(lines))
            finished(5, language="ja", text="国会")
            watcher.on_change()
            paste.assert_called_with("国会")

    def test_switching_back_and_forth(self):
        calls = []

        def run(*command, **_):
            calls.append(" ".join(command))
            return 0, '{"config": {"autoPasteEnabled": false}}', ""
        with mock.patch.object(system, "run", run), mock.patch.object(listen, "installed", return_value=True), \
                mock.patch.object(listen, "ask", return_value={"ok": True}), \
                mock.patch.object(dictation, "superwhisper_installed", return_value=True), \
                mock.patch.object(dictation, "backend", return_value="surface-tools"):
            dictation.use_superwhisper(convert=True)
            dictation.use_own()
        # Disabling removes the link to the unit, so it is enabled by its path. The keys move last.
        self.assertTrue(os.path.exists(dictation.UNIT))
        self.assertLess(calls.index("systemctl --user disable --now surface-tools-dictation.service"),
                        calls.index(f"systemctl --user enable --now {dictation.UNIT}"))
        self.assertLess(calls.index(f"systemctl --user enable --now {dictation.UNIT}"),
                        calls.index("omarchy-dictation-use surface-tools"))
        self.assertLess(calls.index("omarchy-dictation-use surface-tools"),
                        calls.index("systemctl --user disable --now superwhisper.service"))

    def test_nothing_changes_for_what_is_not_installed(self):
        with mock.patch.object(listen, "installed", return_value=False), mock.patch.object(system, "run") as run, \
                mock.patch.object(dictation, "superwhisper_installed", return_value=False):
            with self.assertRaises(text.DictationError):
                dictation.use_own()
            with self.assertRaises(text.DictationError):
                dictation.use_superwhisper(convert=True)
            run.assert_not_called()

    def test_the_power_key_gets_its_menu_when_nothing_records(self):
        never = mock.patch.object(system, "run", side_effect=AssertionError("this would start Superwhisper"))
        with mock.patch.object(dictation, "backend", return_value="surface-tools"), never:
            for answer in ({"ok": False}, None):
                with mock.patch.object(listen, "ask", return_value=answer):
                    self.assertFalse(dictation.finish())
            with mock.patch.object(listen, "ask", return_value={"ok": True}):
                self.assertTrue(dictation.finish())

    @mock.patch.object(dictation, "backend", return_value="superwhisper")
    @mock.patch.object(listen, "ask", return_value=None)
    def test_the_power_key_with_superwhisper(self, *_):
        with mock.patch.object(system, "run", return_value=(0, '{"phase": "idle"}', "")):
            self.assertFalse(dictation.finish())
        with mock.patch.object(system, "run", return_value=(127, "", "not found")):
            self.assertFalse(dictation.finish())
