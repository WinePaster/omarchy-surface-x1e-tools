"""What was dictated: one SQLite file for the text, one folder for the sound.

The dictation service writes here, and the history window reads and changes it, each over
connections of their own.
"""
import calendar
import contextlib
import json
import os
import sqlite3
import subprocess
import time

from . import system

STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "surface-tools")
RATE = 16000
# How long to keep dictations; 0 is for ever.
SETTINGS = {"keep_sound": 1, "keep_count": 5000, "keep_days": 0}

SCHEMA = """
CREATE TABLE IF NOT EXISTS dictation (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  time INTEGER NOT NULL,
  seconds REAL NOT NULL,
  text TEXT NOT NULL,
  original TEXT,                -- as it was written down, once the text has been corrected
  source TEXT NOT NULL,         -- dictation, file or superwhisper
  sound TEXT                    -- file name in sound/
);
CREATE INDEX IF NOT EXISTS dictation_time ON dictation (time, id);
CREATE TABLE IF NOT EXISTS setting (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""


@contextlib.contextmanager
def database():
    """A connection whose changes are kept together, or not at all."""
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    path = f"{STATE}/dictations.db"
    if not os.path.exists(path):
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    connection = sqlite3.connect(path, timeout=10)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA secure_delete = ON")  # What is deleted is overwritten.
        if not connection.execute("PRAGMA user_version").fetchone()[0]:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                if not connection.execute("PRAGMA user_version").fetchone()[0]:
                    adopt_lines(connection)
                    connection.execute("PRAGMA user_version = 1")
            with contextlib.suppress(FileNotFoundError):
                os.unlink(f"{STATE}/dictations.jsonl")  # Else a text would outlive its deletion there.
        with connection:
            yield connection
    finally:
        connection.close()


def adopt_lines(connection):
    """The first version kept lines of JSON."""
    for line in (system.read(f"{STATE}/dictations.jsonl") or "").splitlines():
        try:
            entry = json.loads(line)
            sound = time.strftime("%Y%m%d-%H%M%S.flac", time.localtime(entry["time"]))
            connection.execute("INSERT INTO dictation (time, seconds, text, source, sound) VALUES (?, ?, ?, 'dictation', ?)",
                               (entry["time"], entry["seconds"], entry["text"], sound if os.path.exists(f"{STATE}/sound/{sound}") else None))
        except (ValueError, KeyError, TypeError):
            pass


# Create


def add(text, seconds, source="dictation", when=None):
    """Keeps a text and returns its id."""
    with database() as connection:
        number = connection.execute("INSERT INTO dictation (time, seconds, text, source) VALUES (?, ?, ?, ?)",
                                    (int(time.time() if when is None else when), round(seconds, 1), text, source)).lastrowid
    prune()
    return number


def add_sound(number, sound):
    """Keeps the sound of an entry: samples, or the path of a file."""
    if not settings()["keep_sound"]:
        return
    name = f"{number}.flac"
    os.makedirs(f"{STATE}/sound", mode=0o700, exist_ok=True)
    path = f"{STATE}/sound/{name}"
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    raw = not isinstance(sound, str)
    origin = ["-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-"] if raw else ["-nostdin", "-i", f"file:{sound}"]
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", *origin, "-vn", "-map_metadata", "-1", "-ar", str(RATE), "-ac", "1",
                        "-sample_fmt", "s16", path], input=sound.tobytes() if raw else None, check=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        os.unlink(path)
        raise
    with database() as connection:
        kept = connection.execute("UPDATE dictation SET sound = ? WHERE id = ?", (name, number)).rowcount
    if not kept:  # Deleted meanwhile.
        os.unlink(path)


def add_superwhisper(convert, folder=None):
    """Copies Superwhisper's records, which hold no sound. Returns how many were new."""
    folder = folder or os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "superwhisper/recordings")
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        try:
            meta = json.loads(system.read(f"{folder}/{name}/meta.json", ""))
            when = calendar.timegm(time.strptime(meta["datetime"], "%Y-%m-%dT%H:%M:%SZ"))
            if meta["result"].strip():
                found.append((when, round(meta["duration"] / 1000, 1), convert(meta["result"].strip())))
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    with database() as connection:
        return sum(connection.execute(
            "INSERT INTO dictation (time, seconds, text, source) SELECT ?1, ?2, ?3, 'superwhisper' WHERE NOT EXISTS "
            "(SELECT 1 FROM dictation WHERE source = 'superwhisper' AND time = ?1 AND seconds = ?2)", entry).rowcount for entry in found)


# Read


def matching(query):
    words = query.split()
    escaped = ["%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for word in words]
    return " AND ".join(["1", *["text LIKE ? ESCAPE '\\'"] * len(words)]), escaped


def find(query="", limit=20, skip=0):
    """Entries with all these words, the newest first."""
    where, values = matching(query)
    with database() as connection:
        return [dict(row) for row in connection.execute(
            f"SELECT * FROM dictation WHERE {where} ORDER BY time DESC, id DESC LIMIT ? OFFSET ?", [*values, limit, skip])]


def count(query=""):
    where, values = matching(query)
    with database() as connection:
        return connection.execute(f"SELECT count(*) FROM dictation WHERE {where}", values).fetchone()[0]


def get(number):
    with database() as connection:
        row = connection.execute("SELECT * FROM dictation WHERE id = ?", (number,)).fetchone()
        return dict(row) if row else None


def sound_file(entry):
    return f"{STATE}/sound/{entry['sound']}" if entry and entry["sound"] else None


# Update


def correct(number, text):
    """Changes a text and keeps what it was at first. Returns the entry, or None if it is gone."""
    with database() as connection:
        connection.execute("UPDATE dictation SET original = nullif(coalesce(original, text), ?1), text = ?1 WHERE id = ?2", (text, number))
    return get(number)


def settings():
    with database() as connection:
        return {**SETTINGS, **{name: value for name, value in connection.execute("SELECT name, value FROM setting") if name in SETTINGS}}


def change_settings(changes):
    if not all(name in SETTINGS and type(value) in (int, bool) and 0 <= value <= 1_000_000 for name, value in changes.items()):
        raise ValueError("no such setting")
    with database() as connection:
        connection.executemany("INSERT INTO setting VALUES (?, ?) ON CONFLICT DO UPDATE SET value = excluded.value",
                               [(name, int(value)) for name, value in changes.items()])
    prune()


# Delete


def remove(numbers):
    """Deletes entries with their sound, and returns how many there were."""
    with database() as connection:
        gone = [row for number in numbers for row in connection.execute("DELETE FROM dictation WHERE id = ? RETURNING sound", (number,))]
    for row in gone:
        if sound_file(row) and os.path.exists(sound_file(row)):
            os.unlink(sound_file(row))
    return len(gone)


def outdated(rules):
    """The ids that these settings would not keep."""
    with database() as connection:
        rows = connection.execute("SELECT id, time FROM dictation ORDER BY time DESC, id DESC").fetchall()
    oldest = time.time() - rules["keep_days"] * 86400 if rules["keep_days"] else 0
    return [row["id"] for place, row in enumerate(rows)
            if row["time"] < oldest or rules["keep_count"] and place >= rules["keep_count"]]


def prune():
    remove(outdated(settings()))


def clear():
    with database() as connection:
        numbers = [row["id"] for row in connection.execute("SELECT id FROM dictation")]
    return remove(numbers)
