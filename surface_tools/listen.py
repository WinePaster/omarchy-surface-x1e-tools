"""Our own dictation: records, writes down what was said and pastes it. Run by
surface-tools-dictation.service, which keeps the speech model at hand.

The microphone is open only during a dictation. Silero VAD listens along, for two reasons:
Qwen3-ASR makes words up when nobody speaks, so silence never reaches it, and in a long
dictation each part is written down at a pause while the next is being spoken, so that only
the last part is left to wait for. Nothing leaves the machine.

Commands on the socket, one a connection, answered with one line of JSON:
  start | stop | toggle | cancel | finish | again | status | transcribe PATH
"""
import array
import json
import os
import queue
import re
import select
import socket
import subprocess
import sys
import threading
import time

from . import system, text

RATE = 16000
FRAME = 512                 # samples that Silero judges at once: 32 ms
SPEECH = 0.5                # from this probability on, a frame is speech
MIN_SPOKEN = 5              # frames; less is a cough or a key
PAUSE = 20                  # frames of silence between two parts: 0.64 s
PART = 250                  # frames a part has at least, before a pause ends it: 8 s
PADDING = 8                 # frames kept on both sides of the speech
TAIL_S = 0.15               # still on its way from the microphone when the key is let go
LONGEST_S = 600
HISTORY = 500

SHARE = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "surface-tools")
CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "surface-tools")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "surface-tools")
RUNTIME = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "surface-tools")
MODELS = (f"{SHARE}/models/Qwen3-ASR-1.7B-Q5_K_M.gguf", f"{SHARE}/models/silero-vad-v6.2-F32.gguf")
LIBRARY = f"{SHARE}/engine/libtranscribe.so"
WORDS = f"{CONFIG}/words.txt"
SOCKET = f"{RUNTIME}/dictation.sock"
RECORDING = f"{RUNTIME}/recording"  # There while recording, for the Escape key in hypr/shortcuts.lua.

FIRST_WORDS = """# Names and terms that dictation should know, one a line.
# "heard => meant" replaces what it keeps getting wrong. Read anew for every dictation.
Surface
Surface Tools
Omarchy
Hyprland
Superwhisper
Claude Code
GitHub
commit
daemon
"""


def installed():
    return all(os.path.exists(path) for path in (*MODELS, LIBRARY))


# The words


def first_words():
    os.makedirs(CONFIG, exist_ok=True)
    with open(WORDS, "w", encoding="utf-8") as handle:
        handle.write(FIRST_WORDS)


def words(path=None):
    """(terms for the model, replacements for its text)"""
    terms, replacements = [], []
    for line in (system.read(path or WORDS, "") or "").splitlines():
        line = line.strip()
        heard, arrow, meant = line.partition("=>")
        if not line or line.startswith("#"):
            continue
        if arrow:
            if heard.strip():
                replacements.append((heard.strip(), meant.strip()))
        else:
            terms.append(line)
    return terms[:100], replacements


def echoed(text, terms):
    """Whether the text is only the list of terms, which the model repeats when it hears nothing."""
    rest, found = text, 0
    for term in sorted(terms, key=len, reverse=True):
        rest, count = re.subn(re.escape(term), " ", rest, flags=re.IGNORECASE)
        found += count
    return found >= 3 and not re.search(r"\w", rest)


def join(parts):
    """Parts of one dictation as one text, with a space only where both sides are Latin."""
    text = ""
    for part in filter(None, (part.strip() for part in parts)):
        spaced = text and text[-1].isascii() and part[0].isascii()
        text += (" " if spaced else "") + part
    return text


def polish(written, replacements=()):
    # Kana means Japanese, whose characters are not Chinese ones to convert.
    if not re.search("[\u3041-\u30ff]", written):
        written = text.traditional(written)
    for heard, meant in replacements:
        written = written.replace(heard, meant)
    return written


# The recording


class Parts:
    """Cuts sound into parts at its pauses, and leaves out what is not speech."""

    def __init__(self, judge):
        self.judge = judge
        self.audio = array.array("f")
        self.offset = 0  # Frames dropped from the front of the audio.
        self.frames = 0
        self.reset()

    def reset(self):
        self.first = self.last = None
        self.spoken = 0

    def feed(self, samples):
        """Returns a part when these samples complete one."""
        self.audio.extend(samples)
        for probability in self.judge(samples):
            if probability >= SPEECH:
                self.first = self.frames if self.first is None else self.first
                self.last = self.frames
                self.spoken += 1
            self.frames += 1
        if self.first is not None and self.last - self.first >= PART and self.frames - self.last > PAUSE:
            return self.cut()
        return None

    def cut(self):
        """What was said since the last cut, or None."""
        if self.first is None:
            return None
        start, end = max(self.first - PADDING, self.offset), self.last + 1 + PADDING
        part = self.audio[(start - self.offset) * FRAME:(end - self.offset) * FRAME]
        enough = self.spoken >= MIN_SPOKEN
        end = min(end, self.frames)
        del self.audio[:(end - self.offset) * FRAME]
        self.offset = end
        self.reset()
        return part if enough else None


def microphone():
    return subprocess.Popen(["parec", "--raw", "--format=float32le", f"--rate={RATE}", "--channels=1",
                             "--latency-msec=30", "--client-name=Surface Tools", "--stream-name=dictation"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def samples_from(data):
    samples = array.array("f")
    samples.frombytes(data)
    return samples


class Recording(threading.Thread):
    """One dictation, from the open microphone to the last part in the queue."""

    def __init__(self, service):
        super().__init__(daemon=True)
        self.service = service
        self.ending = threading.Event()
        self.cancelled = False
        self.failed = False
        self.texts = []
        self.seconds = 0.0
        self.ended_at = None

    def run(self):
        source = self.service.open_microphone()
        try:
            self.listen(source)
        except Exception as error:  # A thread's own errors would go unseen.
            self.failed = True
            print(f"recording: {error!r}", file=sys.stderr, flush=True)
        finally:
            source.kill()
            source.stdout.close()
            source.wait()
            self.service.recorded(self)

    def listen(self, source):
        parts = Parts(self.service.engine.listener())
        rest, heard, deadline = b"", False, None
        while not self.cancelled:
            if self.ending.is_set() and deadline is None:
                self.ended_at = time.monotonic()
                deadline = self.ended_at + TAIL_S
            if deadline is not None and time.monotonic() >= deadline:
                break
            if not select.select([source.stdout], [], [], 0.05)[0]:
                continue
            data = os.read(source.stdout.fileno(), 65536)
            if not data:
                self.failed = True
                break
            if not heard:
                heard = True
                self.service.show("listening")
            rest += data
            whole = len(rest) - len(rest) % 4
            samples, rest = samples_from(rest[:whole]), rest[whole:]
            self.seconds += len(samples) / RATE
            part = parts.feed(samples)
            if part:
                self.service.parts.put((self, part))
            if self.seconds >= LONGEST_S:
                self.ending.set()
        part = parts.cut()
        if part and not self.cancelled:
            self.service.parts.put((self, part))


# The service


class Engine:
    def __init__(self):
        os.environ["TRANSCRIBE_LIBRARY"] = LIBRARY
        sys.path.insert(0, f"{SHARE}/engine")
        import transcribe_cpp
        self.library = transcribe_cpp
        self.models = [transcribe_cpp.Model(path, backend="cpu") for path in MODELS]
        self.speech = self.models[0].session()
        self.write(array.array("f", bytes(4 * RATE)), [])  # The first run is slow; have it now.

    def listener(self):
        session = self.models[1].vad_session(n_threads=1)
        return lambda samples: session.stream_feed(samples).probs

    def write(self, samples, terms):
        try:
            text = self.speech.run(samples, vocabulary=terms or None).text
        except self.library.OutputTruncated as error:
            text = error.partial_result.text
        return "" if echoed(text, terms) else text


class Service:
    def __init__(self, engine, open_microphone=microphone, paste=text.paste, show=None):
        self.engine, self.open_microphone, self.paste = engine, open_microphone, paste
        self.display = show or (lambda what: None)
        self.lock = threading.Lock()
        self.recording = None
        self.writing = 0
        self.parts = queue.Queue()
        threading.Thread(target=self.write, daemon=True).start()

    def show(self, what):
        # The end of one dictation must not hide that the next is being recorded.
        self.display("listening" if self.recording and what != "failed" else what)

    # Commands

    def start(self):
        with self.lock:
            if self.recording:
                return
            open(RECORDING, "w").close()
            self.recording = Recording(self)
            self.recording.start()

    def stop(self):
        with self.lock:
            if not self.recording:
                return False
            self.recording.ending.set()
            self.release(self.recording)
            return True

    def cancel(self):
        with self.lock:
            if self.recording:
                self.recording.cancelled = True
                self.release(self.recording)

    def release(self, recording):
        """Makes room for the next recording, while this one still hears its tail. Needs the lock."""
        if self.recording is recording:
            self.recording = None
            self.writing += 1
            if os.path.exists(RECORDING):
                os.unlink(RECORDING)

    def status(self):
        with self.lock:
            return "recording" if self.recording else "writing" if self.writing else "idle"

    def answer(self, line):
        command, _, argument = line.partition(" ")
        if command == "start":
            self.start()
        elif command in ("stop", "finish"):
            return {"ok": self.stop() or command == "stop"}
        elif command == "toggle":
            if not self.stop():
                self.start()
        elif command == "cancel":
            self.cancel()
        elif command == "again":
            entries = history()
            if not entries:
                return {"ok": False, "error": "nothing was dictated yet"}
            self.paste(entries[-1]["text"])
        elif command == "status":
            return {"ok": True, "status": self.status()}
        elif command == "transcribe":
            return {"ok": True, "text": self.transcribe(argument)}
        else:
            return {"ok": False, "error": f"unknown command: {command}"}
        return {"ok": True}

    def transcribe(self, path):
        """A sound or video file, part by part, so that a dictation can come in between."""
        source = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", f"file:{path}", "-f", "f32le", "-ac", "1",
                                   "-ar", str(RATE), "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        terms, replacements = words()
        parts, texts = Parts(self.engine.listener()), []
        with source:
            while data := source.stdout.read(4 * RATE):
                if part := parts.feed(samples_from(data)):
                    texts.append(self.engine.write(part, terms))
            error = source.stderr.read().decode(errors="replace").strip()
        if source.returncode:
            raise text.DictationError(error or "ffmpeg could not read the file")
        if part := parts.cut():
            texts.append(self.engine.write(part, terms))
        return polish(join(texts), replacements)

    # What the threads do

    def recorded(self, recording):
        with self.lock:
            self.release(recording)  # When it ended by itself.
        self.show("closed" if recording.cancelled else "writing")
        self.parts.put((recording, None))

    def write(self):
        while True:
            recording, part = self.parts.get()
            try:
                if part is None:
                    self.deliver(recording)
                elif not recording.cancelled:
                    recording.texts.append(self.engine.write(part, words()[0]))
            except Exception as error:
                recording.failed = True
                self.show("failed")
                print(f"dictation: {error!r}", file=sys.stderr, flush=True)
            finally:
                if part is None:
                    with self.lock:
                        self.writing -= 1

    def deliver(self, recording):
        if recording.cancelled:
            return
        text = polish(join(recording.texts), words()[1])
        if not text:
            self.show("failed" if recording.failed else "nothing")
            return
        remember(text, recording.seconds)
        self.paste(text)
        self.show("closed")
        waited = time.monotonic() - (recording.ended_at or time.monotonic())
        # Never the text itself: the journal is not the place for it.
        print(f"{recording.seconds:.1f} s spoken, {len(text)} characters, pasted {waited:.2f} s after the end", flush=True)


# What was dictated


def history(path=None):
    entries = []
    for line in (system.read(path or f"{STATE}/dictations.jsonl", "") or "").splitlines():
        try:
            entries.append(json.loads(line))
        except ValueError:
            pass
    return entries


def remember(text, seconds):
    entries = [*history(), {"time": int(time.time()), "seconds": round(seconds, 1), "text": text}][-HISTORY:]
    os.makedirs(STATE, exist_ok=True)
    path = f"{STATE}/dictations.jsonl"
    with open(os.open(f"{path}.new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
    os.replace(f"{path}.new", path)


def forget():
    if os.path.exists(f"{STATE}/dictations.jsonl"):
        os.unlink(f"{STATE}/dictations.jsonl")


# Both ends of the socket


def ask(command, timeout=5):
    """The service's answer, or None when it does not run."""
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(timeout)
            client.connect(SOCKET)
            client.sendall(command.encode() + b"\n")
            with client.makefile() as lines:
                return json.loads(lines.readline())
    except (OSError, ValueError):
        return None


def serve_one(service, client):
    with client, client.makefile() as lines:
        line = lines.readline().rstrip("\n")
        try:
            answer = service.answer(line)
        except Exception as error:
            answer = {"ok": False, "error": str(error)}
        try:
            client.sendall(json.dumps(answer, ensure_ascii=False).encode() + b"\n")
        except OSError:
            pass  # It did not wait.


def screen(strings):
    """Says what is going on, on Omarchy's on-screen display."""
    def show(what):
        if what == "closed":
            command = ["omarchy-shell", "-q", "osd", "close"]
        else:
            lasting = {"listening": "0", "writing": "0"}.get(what, "1500")
            command = ["omarchy-osd", "-i", "microphone", "-m", strings.get(f"dictation.{what}", what), "-d", lasting]
        # In order, but nobody waits for it.
        shown.put(command)

    def work():
        while True:
            system.run(*shown.get(), timeout=3)
    shown = queue.Queue()
    threading.Thread(target=work, daemon=True).start()
    return show


def main(strings):
    os.makedirs(RUNTIME, mode=0o700, exist_ok=True)
    for stale in (SOCKET, RECORDING):
        if os.path.exists(stale):
            os.unlink(stale)
    if not os.path.exists(WORDS):
        first_words()
    service = Service(Engine(), show=screen(strings))
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(SOCKET)
        os.chmod(SOCKET, 0o600)
        server.listen()
        print("ready", flush=True)
        while True:
            client, _ = server.accept()
            threading.Thread(target=serve_one, args=(service, client), daemon=True).start()
