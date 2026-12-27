"""Our own dictation: records, writes down what was said and pastes it. Run by
surface-tools-dictation.service, which keeps the speech model at hand.

The microphone is open only during a dictation. Silero VAD listens along, for two reasons:
Qwen3-ASR makes words up when nobody speaks, so silence never reaches it, and in a long
dictation each part is written down at a pause while the next is being spoken, so that only
the last part is left to wait for. Nothing leaves the machine.

Commands on the socket, one a connection, answered with one line of JSON:
  start | stop | toggle | cancel | finish | again | status | transcribe PATH
"watch" instead keeps its connection, and is sent {"state": ...} and, while recording, {"level": 0..1}.
"""
import array
import json
import math
import os
import queue
import re
import select
import shutil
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
QUIET_DB, LOUD_DB = -62, -42  # Between pauses and speech, at the volume this microphone is used at.
LEVEL_S = 0.05
HISTORY = 5000              # dictations kept, text and sound; about 0.15 MB each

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


def loudness(samples):
    power = sum(value * value for value in samples) / len(samples) if samples else 0
    decibels = 10 * math.log10(max(power, 1e-12))
    return round(min(1, max(0, (decibels - QUIET_DB) / (LOUD_DB - QUIET_DB))), 2)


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
        self.sound = array.array("f")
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
        rest, heard, deadline, told = b"", False, None, 0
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
            self.sound.extend(samples)
            if time.monotonic() - told >= LEVEL_S:
                told = time.monotonic()
                self.service.tell(level=loudness(samples))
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
        self.watchers = []
        self.parts = queue.Queue()
        threading.Thread(target=self.write, daemon=True).start()

    def show(self, what):
        # The end of one dictation must not hide that the next is being recorded.
        self.display("listening" if self.recording and what != "failed" else what)

    def tell(self, **event):
        line = json.dumps(event).encode() + b"\n"
        for watcher in list(self.watchers):
            try:
                watcher.sendall(line)
            except OSError:  # Gone, or too slow for something that only shows.
                self.watchers = [other for other in self.watchers if other is not watcher]

    def watch(self, client):
        """Until the other side hangs up."""
        client.settimeout(0.2)
        self.watchers = [*self.watchers, client]
        self.tell(state="listening" if self.recording else "writing" if self.writing else "closed")
        while client in self.watchers:
            try:
                if not client.recv(64):
                    break
            except TimeoutError:
                time.sleep(1)
            except OSError:
                break
        self.watchers = [other for other in self.watchers if other is not client]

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
        entry = remember(text, recording.seconds)
        try:
            self.paste(text)
            self.show("closed")
            waited = time.monotonic() - (recording.ended_at or time.monotonic())
        finally:
            keep_sound(recording.sound, entry["time"])  # Last, for nobody waits for it.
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


def sound_file(when):
    return f"{STATE}/sound/{time.strftime('%Y%m%d-%H%M%S', time.localtime(when))}.flac"


def keep_sound(sound, when):
    path = sound_file(when)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-sample_fmt", "s16", path],
                   input=sound.tobytes(), check=True, timeout=60)


def remember(text, seconds):
    """Keeps the text, and returns its entry; its time also names the sound."""
    entries = history()
    # Each needs a time of its own.
    when = max(int(time.time()), entries[-1]["time"] + 1 if entries else 0)
    entries.append({"time": when, "seconds": round(seconds, 1), "text": text})
    for old in entries[:-HISTORY]:
        if os.path.exists(sound_file(old["time"])):
            os.unlink(sound_file(old["time"]))
    entries = entries[-HISTORY:]
    os.makedirs(STATE, exist_ok=True)
    path = f"{STATE}/dictations.jsonl"
    with open(os.open(f"{path}.new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as handle:
        handle.writelines(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
    os.replace(f"{path}.new", path)
    return entries[-1]


def forget():
    if os.path.exists(f"{STATE}/dictations.jsonl"):
        os.unlink(f"{STATE}/dictations.jsonl")
    shutil.rmtree(f"{STATE}/sound", ignore_errors=True)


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
        if line == "watch":
            service.watch(client)
            return
        try:
            answer = service.answer(line)
        except Exception as error:
            answer = {"ok": False, "error": str(error)}
        try:
            client.sendall(json.dumps(answer, ensure_ascii=False).encode() + b"\n")
        except OSError:
            pass  # It did not wait.


class Screen:
    """Says what is going on: with the plugin's glow around the window, or where that is not
    running, and for what needs words, on Omarchy's on-screen display."""

    def __init__(self, strings, run=system.run):
        self.strings, self.run = strings, run
        self.service = None
        self.open = False  # A display that waits to be closed.
        self.commands = queue.Queue()
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        while True:  # In order, and with nobody waiting for it.
            self.run(*self.commands.get(), timeout=3)

    def __call__(self, what):
        self.service.tell(state=what)
        lasting = what in ("listening", "writing")
        if what == "closed":
            if self.open:
                self.commands.put(["omarchy-shell", "-q", "osd", "close"])
        elif self.open or not lasting or not self.service.watchers:
            self.commands.put(["omarchy-osd", "-i", "microphone", "-m", self.strings.get(f"dictation.{what}", what),
                               "-d", "0" if lasting else "1500"])
        else:
            return
        self.open = lasting


def main(strings):
    os.makedirs(RUNTIME, mode=0o700, exist_ok=True)
    for stale in (SOCKET, RECORDING):
        if os.path.exists(stale):
            os.unlink(stale)
    if not os.path.exists(WORDS):
        first_words()
    show = Screen(strings)
    service = show.service = Service(Engine(), show=show)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(SOCKET)
        os.chmod(SOCKET, 0o600)
        server.listen()
        print("ready", flush=True)
        show.commands.put(["omarchy-shell", "-q", "surface-tools-dictation", "connect"])
        while True:
            client, _ = server.accept()
            threading.Thread(target=serve_one, args=(service, client), daemon=True).start()
