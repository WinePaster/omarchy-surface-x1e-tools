"""The kept dictations, and the window's server over real HTTP."""
import array
import http.client
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from surface_tools import history, listen, store, words  # noqa: E402

BEEP = array.array("f", [0.5, -0.5] * 1600)


class Kept(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = pathlib.Path(directory.name)
        self.enterContext(mock.patch.object(store, "STATE", directory.name))

    def texts(self, *args, **more):
        return [entry["text"] for entry in store.find(*args, **more)]


class Store(Kept):
    def test_the_first_version_is_taken_over_once(self):
        lines = self.folder / "dictations.jsonl"
        name = time.strftime("%Y%m%d-%H%M%S.flac", time.localtime(2000))
        (self.folder / "sound").mkdir()
        (self.folder / "sound" / name).write_bytes(b"sound")
        lines.write_text('{"time": 1000, "seconds": 2.5, "text": "一"}\nbroken\n{"time": 2000, "seconds": 1, "text": "二"}\n')
        entries = store.find()
        self.assertEqual([(entry["text"], entry["time"], entry["sound"]) for entry in entries], [("二", 2000, name), ("一", 1000, None)])
        self.assertFalse(lines.exists())
        self.assertEqual(store.count(), 2)
        self.assertEqual((self.folder / "dictations.db").stat().st_mode & 0o777, 0o600)

    def test_a_failed_takeover_loses_nothing(self):
        lines = self.folder / "dictations.jsonl"
        lines.write_text('{"time": 1000, "seconds": 2.5, "text": "一"}\n')
        with mock.patch.object(store, "adopt_lines", side_effect=OSError), self.assertRaises(OSError):
            store.find()
        self.assertTrue(lines.exists())
        self.assertEqual(self.texts(), ["一"])

    def test_finding(self):
        for when, text in enumerate(("打開 Surface", "100% 確定", "surface 的設定", "a_b"), 1):
            store.add(text, 1, when=when)
        self.assertEqual(self.texts("SURFACE"), ["surface 的設定", "打開 Surface"])
        self.assertEqual(self.texts("設定 surface"), ["surface 的設定"])
        self.assertEqual((self.texts("%"), self.texts("_"), self.texts("\\")), (["100% 確定"], ["a_b"], []))
        self.assertEqual(store.count("surface"), 2)

    def test_pages_miss_nothing_when_times_are_equal(self):
        for number in range(7):
            store.add(str(number), 1, when=5)
        self.assertEqual([self.texts(limit=3, skip=skip) for skip in (0, 3, 6, 9)], [list("654"), list("321"), ["0"], []])

    def test_correcting_keeps_the_first_text(self):
        number = store.add("一", 1)
        self.assertEqual(store.correct(number, "二")["original"], "一")
        self.assertEqual(store.correct(number, "三")["original"], "一")
        self.assertEqual(store.correct(number, "一")["original"], None)
        self.assertIsNone(store.correct(99, "x"))

    def test_deleting_takes_the_sound_and_leaves_no_trace(self):
        number, other = store.add("very secret words", 1), store.add("二", 1)
        for each in (number, other):
            store.add_sound(each, BEEP)
        self.assertEqual(store.remove([number, 99]), 1)
        self.assertEqual(os.listdir(self.folder / "sound"), [f"{other}.flac"])
        for path in self.folder.glob("dictations.db*"):
            self.assertNotIn(b"secret", path.read_bytes())
        self.assertEqual(store.clear(), 1)
        self.assertEqual((os.listdir(self.folder / "sound"), store.count()), ([], 0))

    def test_sound_of_what_was_deleted_meanwhile(self):
        store.add_sound(5, BEEP)
        self.assertEqual(os.listdir(self.folder / "sound"), [])

    def test_a_number_is_never_used_again(self):
        first = store.add("一", 1)
        store.remove([first])
        self.assertGreater(store.add("二", 1), first)

    def test_settings(self):
        for age, text in ((40, "舊"), (3, "中"), (0, "新")):
            store.add(text, 1, when=time.time() - age * 86400)
        self.assertEqual(len(store.outdated({"keep_count": 0, "keep_days": 30})), 1)
        store.change_settings({"keep_count": 1, "keep_sound": False})
        self.assertEqual(self.texts(), ["新"])
        store.add_sound(store.add("更新", 1, when=time.time() + 1), BEEP)
        self.assertEqual((self.texts(), (self.folder / "sound").exists()), (["更新"], False))
        for wrong in ({"other": 1}, {"keep_days": -1}, {"keep_days": "3"}, {"keep_days": 1.5}):
            with self.assertRaises(ValueError):
                store.change_settings(wrong)

    def test_superwhisper(self):
        for name, meta in (("1", {"datetime": "2026-12-27T11:33:29Z", "duration": 3685, "result": " 软件 "}),
                           ("2", {"datetime": "2026-12-27T11:34:29Z", "duration": 100, "result": ""}), ("3", {"datetime": None})):
            (self.folder / "old" / name).mkdir(parents=True)
            (self.folder / "old" / name / "meta.json").write_text(json.dumps(meta))
        self.assertEqual(store.add_superwhisper(listen.polish, self.folder / "old"), 1)
        self.assertEqual(store.add_superwhisper(listen.polish, self.folder / "old"), 0)
        [entry] = store.find()
        self.assertEqual((entry["text"], entry["time"], entry["seconds"]), ("軟體", 1798371209, 3.7))


class Window(Kept):
    def setUp(self):
        super().setUp()
        self.server = history.Server({"history.title": "</script>紀錄", "tab.power": "x"})
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.thread = thread
        self.good = {"Cookie": f"{self.server.cookie}={self.server.key}", "Origin": f"http://{self.server.host}"}

    def ask(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(self.server.host, timeout=10)
        self.addCleanup(connection.close)
        body = json.dumps(body) if isinstance(body, dict) else body
        connection.request(method, path, body, self.good if headers is None else headers)
        answer = connection.getresponse()
        data = answer.read()
        return answer.status, json.loads(data) if answer.headers["Content-Type"] == "application/json" else data, answer.headers

    def test_nobody_else_gets_in(self):
        number = store.add("一", 1)
        cookie = self.good["Cookie"]
        for method, path, headers in (
            ("GET", "/api/dictations", {}),
            ("GET", "/dictations?key=wrong", {}),
            ("GET", "/api/dictations?key=" + self.server.key, {}),
            ("GET", "/api/dictations", {"Cookie": self.server.cookie + "=wrong"}),
            ("GET", "/api/dictations", {"Cookie": cookie, "Host": f"evil.example:{self.server.server_port}"}),
            ("DELETE", "/api/dictations", {"Cookie": cookie}),
            ("DELETE", "/api/dictations", {"Cookie": cookie, "Origin": "http://evil.example"}),
            ("GET", "/events", {}), ("GET", f"/api/dictations/{number}/sound", {}),
        ):
            status, answer, _ = self.ask(method, path, {"all": True} if method == "DELETE" else None, headers)
            self.assertEqual(status, 403, (method, path, headers))
            self.assertNotIn("一", str(answer))
        self.assertEqual(store.count(), 1)

    def test_the_key_moves_into_a_cookie(self):
        status, _, headers = self.ask("GET", self.server.url.split(self.server.host)[1], headers={})
        self.assertEqual((status, headers["Location"]), (303, "/dictations"))
        self.assertIn("HttpOnly; SameSite=Strict", headers["Set-Cookie"])
        cookie = headers["Set-Cookie"].partition(";")[0]
        status, page, headers = self.ask("GET", "/dictations", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertEqual(page.count(b"<script"), 1)
        self.assertNotIn(self.server.key.encode(), page)
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        script = self.ask("GET", "/script.js")[1].decode()
        self.assertTrue(script.startswith('const STRINGS = {"title": '))
        self.assertNotIn("tab.power", script)
        self.assertRegex(self.ask("GET", "/theme.css")[1].decode(), r"--accent: #\w{6};")

    def test_all_that_can_be_done(self):
        number = store.add("今天開慧", 2)
        store.add("明天", 1, when=5)
        found = self.ask("GET", "/api/dictations?q=%E4%BB%8A")[1]
        self.assertEqual((found["count"], found["entries"][0]["text"], found["entries"][0]["sound"]), (1, "今天開慧", False))
        self.assertEqual(self.ask("PATCH", f"/api/dictations/{number}", {"text": " 今天開會 "})[1]["original"], "今天開慧")
        self.assertEqual(self.ask("PATCH", f"/api/dictations/{number}", {"text": " "})[0], 400)
        self.assertEqual(self.ask("PATCH", "/api/dictations/99", {"text": "x"})[0], 404)
        self.assertEqual(self.ask("PATCH", "/api/settings", {"keep_count": 1})[1], {"deletes": 1})
        self.assertEqual(store.count(), 2, "it only asked")
        self.ask("PATCH", "/api/settings", {"keep_count": 1, "sure": True})
        self.assertEqual((store.count(), self.ask("GET", "/api/settings")[1]["keep_count"]), (1, 1))
        self.assertEqual(self.ask("DELETE", "/api/dictations", {"ids": [number]})[1], {"deleted": 1})
        for body in ("[", "[]", {}, {"ids": ["x"]}):
            self.assertEqual(self.ask("DELETE", "/api/dictations", body)[0], 400)
        self.assertEqual(self.ask("GET", "/nothing")[0], 404)

    def test_words(self):
        with mock.patch.object(words, "PATH", str(self.folder / "words.txt")):
            word, other = {"heard": "開慧", "meant": "開會"}, {"heard": "", "meant": "Omarchy 4"}
            (self.folder / "words.txt").write_text("Omarchy\n")
            self.assertEqual(self.ask("POST", "/api/words", word)[0], 200)
            self.assertEqual(self.ask("PATCH", "/api/words", {"old": {"heard": "", "meant": "Omarchy"}, "new": other})[0], 200)
            self.assertEqual(self.ask("GET", "/api/words")[1]["entries"], [other, word])
            self.assertEqual(self.ask("DELETE", "/api/words", word)[0], 200)
            for wrong in ({"heard": "", "meant": ""}, {"heard": 1, "meant": "x"}, {"meant": "x"}):
                self.assertEqual(self.ask("POST", "/api/words", wrong)[0], 400)
            self.assertEqual(words.entries(), [("", "Omarchy 4")])

    def test_pages(self):
        for number in range(41):
            store.add(f"第 {number}", 1, when=number)
        for wanted, page, first, length in (("", 1, "第 40", 20), ("&page=2", 2, "第 20", 20), ("&page=3", 3, "第 0", 1),
                                            ("&page=99", 3, "第 0", 1), ("&page=-1", 1, "第 40", 20)):
            found = self.ask("GET", "/api/dictations?q=" + wanted)[1]
            self.assertEqual((found["page"], found["pages"], found["entries"][0]["text"], len(found["entries"])), (page, 3, first, length))
        found = self.ask("GET", "/api/dictations?q=x&page=2")[1]
        self.assertEqual((found["page"], found["pages"], found["entries"]), (1, 1, []))
        self.assertEqual(self.ask("GET", "/api/dictations?page=x")[0], 400)

    def test_sound_and_its_parts(self):
        number = store.add("一", 1)
        self.assertEqual(self.ask("GET", f"/api/dictations/{number}/sound")[0], 404)
        store.add_sound(number, BEEP)
        whole = self.ask("GET", f"/api/dictations/{number}/sound")[1]
        self.assertEqual(whole[:4], b"fLaC")
        for wanted, status, part in (("bytes=0-", 206, whole), ("bytes=5-9", 206, whole[5:10]), ("bytes=9-99999999", 206, whole[9:]),
                                     ("bytes=99999999-", 416, b"")):
            answer = self.ask("GET", f"/api/dictations/{number}/sound", headers={**self.good, "Range": wanted})
            self.assertEqual(answer[:2], (status, part), wanted)

    def test_importing(self):
        store.add_sound(store.add("一", 1), BEEP)
        flac = pathlib.Path(store.sound_file(store.get(1))).read_bytes()
        with mock.patch.object(listen, "ask", return_value={"ok": True, "text": "匯入", "seconds": 0.2}):
            number = self.ask("POST", "/api/dictations", flac)[1]["id"]
        entry = store.get(number)
        self.assertEqual((entry["text"], entry["source"], os.path.exists(store.sound_file(entry))), ("匯入", "file", True))
        for answer, status in ((None, 503), ({"ok": False, "error": "no sound in it"}, 422), ({"ok": True, "text": "", "seconds": 0}, 200)):
            with mock.patch.object(listen, "ask", return_value=answer):
                self.assertEqual(self.ask("POST", "/api/dictations", b"x")[0], status)
        self.assertEqual(store.count(), 2)

    def test_it_tells_of_changes_and_ends_with_the_page(self):
        with mock.patch.object(history, "LAST_S", 0.1), mock.patch.object(history, "FIRST_S", 0):
            connection = http.client.HTTPConnection(self.server.host, timeout=10)
            connection.request("GET", "/events", headers=self.good)
            answer = connection.getresponse()
            self.assertEqual(answer.readline(), b"data: changed\n")
            self.server.deadline = 0  # Only the open page keeps it now, which was counted before it was told anything.
            answer.readline()
            store.add("一", 1)
            self.assertEqual(answer.readline(), b"data: changed\n")
            self.assertTrue(self.thread.is_alive())
            answer.close()
            connection.close()
            self.thread.join(10)
            self.assertFalse(self.thread.is_alive())
