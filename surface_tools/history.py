"""The window with everything that was dictated, the words and the settings: a web page, served to this machine only while it is open.

Any web site may send requests to 127.0.0.1, so the page's key is asked for with each: it is new
every time, reaches the browser in the first address, and stays in a cookie that no script and no
other site can use. The Host header is checked too, against names that turn into 127.0.0.1.
"""
import fcntl
import hmac
import http.server
import json
import os
import re
import secrets
import select
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

from . import listen, store, system, words

PAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "history.html")
WINDOW = "chrome-127.0.0.1__dictations-Default"
FIRST_S, LAST_S = 60, 5  # How long to wait for a page to come, and to come back.
LARGEST = 1 << 30
PAGE_SIZE = 20
COLOURS = {"background": "#1a1b26", "foreground": "#c0caf5", "accent": "#7aa2f7", "red": "#f7768e"}


def theme():
    """The colours of Omarchy's theme, as CSS."""
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    found = system.read(f"{state}/omarchy/current/theme/colors.toml") or ""
    lines = [f"--{name}: {re.search(rf'^{name} *= *.(#[0-9a-fA-F]{{6}}).', found, re.MULTILINE)[1]};" if re.search(
        rf"^{name} *= *.#[0-9a-fA-F]{{6}}.", found, re.MULTILINE) else f"--{name}: {default};" for name, default in COLOURS.items()]
    scheme = "light" if re.search(r'^mode *= *"light"', found, re.MULTILINE) else "dark"
    return f":root {{ color-scheme: {scheme}; {' '.join(lines)} }}"


def launch(*command):
    """Starts a program that outlives us and that nobody waits for."""
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


class Refused(Exception):
    def __init__(self, status, why=""):
        super().__init__(why)
        self.status = status


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *_):
        pass  # The addresses hold the key, and what was searched for.

    # What comes in

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def do_GET(self):
        self.answer("GET")

    def do_POST(self):
        self.answer("POST")

    def do_PATCH(self):
        self.answer("PATCH")

    def do_DELETE(self):
        self.answer("DELETE")

    def answer(self, method):
        address = urllib.parse.urlsplit(self.path)
        self.query = dict(urllib.parse.parse_qsl(address.query))
        self.unread = int(self.headers.get("Content-Length") or 0)
        self.begun = False
        try:
            self.check(method, address.path)
            for wanted, pattern, function in ROUTES:
                found = re.fullmatch(pattern, address.path)
                if wanted == method and found:
                    result = function(self, *found.groups())
                    if not self.begun:
                        self.send(json.dumps(result, ensure_ascii=False).encode(), "application/json")
                    return
            raise Refused(404, "no such page")
        except Refused as error:
            self.refuse(error.status, str(error))
        except (ConnectionError, TimeoutError):
            raise
        except (ValueError, KeyError, TypeError) as error:
            self.refuse(400, str(error))
        except Exception as error:
            print(f"{method}: {error!r}", file=sys.stderr, flush=True)
            self.refuse(500, str(error))

    def check(self, method, path):
        server = self.server
        if self.headers.get("Host") != server.host:
            raise Refused(403, "wrong host")
        if method != "GET" and self.headers.get("Origin") != f"http://{server.host}":
            raise Refused(403, "wrong origin")
        cookies = dict(part.strip().partition("=")[::2] for part in (self.headers.get("Cookie") or "").split(";"))
        if path == "/dictations" and "key" in self.query and hmac.compare_digest(self.query["key"].encode(), server.key.encode()):
            return
        if not hmac.compare_digest(cookies.get(server.cookie, "").encode(), server.key.encode()):
            raise Refused(403, "open this window from the Surface Tools card")

    def body(self):
        if self.unread > 1 << 20:
            raise Refused(413, "too large")
        length, self.unread = self.unread, 0
        found = json.loads(self.rfile.read(length))
        if not isinstance(found, dict):
            raise ValueError("not an object")
        return found

    # What goes out

    def head(self, status, kind, length=None, **more):
        self.begun = True
        self.send_response(status)
        self.send_header("Content-Type", kind)
        if length is not None:
            self.send_header("Content-Length", str(length))
        if self.unread:  # Left in the pipe, it would be taken for the next request.
            self.close_connection = True
            self.send_header("Connection", "close")
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                   "Cross-Origin-Resource-Policy": "same-origin",
                   "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                              "connect-src 'self'; media-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
        for name, value in {**headers, **{name.replace("_", "-"): value for name, value in more.items()}}.items():
            self.send_header(name, value)
        self.end_headers()

    def send(self, data, kind, status=200, **more):
        self.head(status, kind, len(data), **more)
        self.wfile.write(data)

    def refuse(self, status, why):
        if self.begun:
            self.close_connection = True
        else:
            self.send(json.dumps({"error": why}).encode(), "application/json", status)

    # The pages

    def page(self):
        if "key" in self.query:  # Out of the address, into the cookie.
            self.send(b"", "text/plain", 303, Location="/dictations",
                      Set_Cookie=f"{self.server.cookie}={self.server.key}; HttpOnly; SameSite=Strict; Path=/")
            return
        # The script comes by itself, so that the page may forbid any other.
        page = re.sub(r"<script>.*</script>", '<script src="/script.js"></script>', system.read(PAGE), flags=re.DOTALL)
        self.send(page.encode(), "text/html; charset=utf-8")

    def script(self):
        script = system.read(PAGE).split("<script>")[1].split("</script>")[0]
        strings = {name.removeprefix("history."): value for name, value in self.server.strings.items() if name.startswith("history.")}
        self.send(f"const STRINGS = {json.dumps(strings)}\n{script}".encode(), "text/javascript; charset=utf-8")

    def style(self):
        self.send(theme().encode(), "text/css; charset=utf-8")

    def events(self):
        """Says when anything changed, and by staying open that the window is still there."""
        self.head(200, "text/event-stream")
        self.close_connection = True
        store.settings()  # Makes the file.
        database = sqlite3.connect(f"{store.STATE}/dictations.db")
        try:
            with self.server.present():
                seen = None
                while True:
                    now = database.execute("PRAGMA data_version").fetchone()[0], system.read(words.PATH)
                    if now != seen:
                        self.wfile.write(b"data: changed\n\n")
                        self.wfile.flush()
                        seen = now
                    # The browser sends nothing more, so whatever comes is its end.
                    if select.select([self.connection], [], [], 0.3)[0]:
                        break
        finally:
            database.close()

    # Create, read, update, delete

    def find(self):
        query = self.query.get("q", "")[:200]
        count = store.count(query)
        pages = max(1, -(-count // PAGE_SIZE))
        # The last page can go while it is looked at.
        page = min(max(1, int(self.query.get("page", 1))), pages)
        entries = store.find(query, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        return {"entries": [{**entry, "sound": bool(entry["sound"])} for entry in entries], "count": count, "page": page, "pages": pages}

    def sound(self, number):
        path = store.sound_file(store.get(int(number)))
        if not path or not os.path.exists(path):
            raise Refused(404, "no sound")
        with open(path, "rb") as handle:
            data = handle.read()
        # The browser asks for parts, to jump in the sound.
        part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if not part:
            self.send(data, "audio/flac", Accept_Ranges="bytes")
            return
        start, end = int(part[1]), min(int(part[2] or len(data) - 1), len(data) - 1)
        if start > end:
            self.send(b"", "audio/flac", 416, Content_Range=f"bytes */{len(data)}")
            return
        self.send(data[start:end + 1], "audio/flac", 206, Accept_Ranges="bytes", Content_Range=f"bytes {start}-{end}/{len(data)}")

    def bring(self):
        """A recording from elsewhere, written down by the dictation service."""
        if not 0 < self.unread <= LARGEST:
            raise Refused(413, "too large")
        with tempfile.NamedTemporaryFile(prefix="surface-tools-") as handle:
            while self.unread:
                data = self.rfile.read(min(1 << 20, self.unread))
                if not data:
                    raise ConnectionResetError
                handle.write(data)
                self.unread -= len(data)
            handle.flush()
            answer = listen.ask(f"transcribe {handle.name}", timeout=None)
            if not answer:
                raise Refused(503, "surface-tools-dictation.service?")
            if not answer["ok"]:
                raise Refused(422, answer.get("error", ""))
            if not answer["text"]:
                return {"id": None}
            number = store.add(answer["text"], answer["seconds"], "file")
            store.add_sound(number, handle.name)
        return {"id": number}

    def correct(self, number):
        text = self.body()["text"].strip()
        if not text:
            raise ValueError("no text")
        entry = store.correct(int(number), text)
        if not entry:
            raise Refused(404, "it was deleted")
        return {**entry, "sound": bool(entry["sound"])}

    def delete(self):
        wanted = self.body()
        return {"deleted": store.clear() if wanted.get("all") is True else store.remove([int(number) for number in wanted["ids"]])}

    def settings(self):
        return store.settings()

    def change_settings(self):
        """With "sure" left out, only says how many entries it would delete."""
        wanted = self.body()
        sure = wanted.pop("sure", False) is True
        doomed = len(store.outdated({**store.settings(), **wanted}))
        if doomed and not sure:
            return {"deletes": doomed}
        store.change_settings(wanted)
        return {"deletes": 0}

    def model(self):
        return listen.model()

    def words(self):
        return {"entries": [{"heard": heard, "meant": meant} for heard, meant in words.entries()], "terms": words.TERMS}

    def add_word(self):
        words.add(*entry(self.body()))
        return {}

    def change_word(self):
        wanted = self.body()
        words.change(entry(wanted["old"]), entry(wanted["new"]))
        return {}

    def remove_word(self):
        words.remove(entry(self.body()))
        return {}


def entry(found):
    heard, meant = found["heard"], found["meant"]
    if not isinstance(heard, str) or not isinstance(meant, str):
        raise ValueError("not a text")
    return heard, meant


ROUTES = [
    ("GET", "/dictations", Handler.page), ("GET", "/script.js", Handler.script), ("GET", "/theme.css", Handler.style),
    ("GET", "/events", Handler.events),
    ("GET", "/api/dictations", Handler.find), ("POST", "/api/dictations", Handler.bring), ("DELETE", "/api/dictations", Handler.delete),
    ("GET", r"/api/dictations/(\d+)/sound", Handler.sound), ("PATCH", r"/api/dictations/(\d+)", Handler.correct),
    ("GET", "/api/settings", Handler.settings), ("PATCH", "/api/settings", Handler.change_settings),
    ("GET", "/api/model", Handler.model),
    ("GET", "/api/words", Handler.words), ("POST", "/api/words", Handler.add_word),
    ("PATCH", "/api/words", Handler.change_word), ("DELETE", "/api/words", Handler.remove_word),
]


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, strings):
        super().__init__(("127.0.0.1", 0), Handler)
        self.strings = strings
        self.host = f"127.0.0.1:{self.server_port}"
        self.key = secrets.token_urlsafe(32)
        self.cookie = f"surface-tools-{self.server_port}"
        self.url = f"http://{self.host}/dictations?key={self.key}"
        self.lock = threading.Lock()
        self.pages = 0
        self.deadline = time.monotonic() + FIRST_S

    def present(self):
        return Presence(self)

    def service_actions(self):
        with self.lock:
            over = not self.pages and time.monotonic() > self.deadline
        if over:
            threading.Thread(target=self.shutdown).start()


class Presence:
    def __init__(self, server):
        self.server = server

    def __enter__(self):
        with self.server.lock:
            self.server.pages += 1

    def __exit__(self, *_):
        with self.server.lock:
            self.server.pages -= 1
            self.server.deadline = time.monotonic() + LAST_S


def main(strings):
    """Serves until the window closes. Where it is open already, that one comes to the front."""
    os.makedirs(listen.RUNTIME, mode=0o700, exist_ok=True)
    with open(os.open(f"{listen.RUNTIME}/history", os.O_RDWR | os.O_CREAT, 0o600), "r+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            url = handle.read()
            if url:
                launch("omarchy-launch-or-focus-webapp", WINDOW, url)
            return
        with Server(strings) as server:
            handle.truncate(0)
            handle.write(server.url)
            handle.flush()
            launch("omarchy-launch-or-focus-webapp", WINDOW, server.url)
            server.serve_forever()
        handle.seek(0)
        handle.truncate()
