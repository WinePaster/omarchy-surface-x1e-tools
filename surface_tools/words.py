"""The names and terms that dictation should know: a text file, one a line, that people edit too.

A line is a term, "heard => meant" to replace what is still written wrong, or a comment after #.
What is changed here leaves all other lines as they are.
"""
import os

from . import system

PATH = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "surface-tools", "words.txt")
TERMS = 100  # As many as the model is given.
FIRST = """# Names and terms that dictation should know, one a line.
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


def create():
    if not os.path.exists(PATH):
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        write(FIRST.splitlines())


def write(lines):
    # Not by a new file in its place, for this may be a link.
    with open(PATH, "w", encoding="utf-8") as handle:
        handle.writelines(line + "\n" for line in lines)


def parse(line):
    """(heard, meant), with nothing heard for a term, or None for a line that says neither."""
    line = line.strip()
    heard, arrow, meant = (part.strip() for part in line.partition("=>"))
    if not line or line.startswith("#") or arrow and not heard:
        return None
    return (heard, meant) if arrow else ("", line)


def lines():
    return (system.read(PATH, "") or "").splitlines()


def entries():
    return list(dict.fromkeys(filter(None, map(parse, lines()))))


def load():
    """(terms for the model, replacements for its text)"""
    found = entries()
    return [meant for heard, meant in found if not heard][:TERMS], [entry for entry in found if entry[0]]


def line_for(entry):
    heard, meant = (part.strip() for part in entry)
    line = f"{heard} => {meant}" if heard else meant
    if heard == meant or "\n" in line or "\r" in line or parse(line) != (heard, meant):
        raise ValueError("that can not be written as one line")
    return line


def add(heard, meant):
    line = line_for((heard, meant))
    create()
    if parse(line) not in entries():
        write([*lines(), line])


def change(old, new):
    line, present = line_for(new), lines()
    if old not in map(parse, present):
        raise ValueError("it is no longer there")
    write([line if parse(each) == old else each for each in present])


def remove(gone):
    write([line for line in lines() if parse(line) != gone])
