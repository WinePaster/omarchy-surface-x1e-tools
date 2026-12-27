"""The surface-tools command."""
import argparse
import json
import os
import sys
import time

from . import __version__, daemon, device, dictation, face, fixes, history, keyboard, listen, rotation, status, store, system, text, words

I18N = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "plugin", "i18n")
MARKS = {"ok": "\033[32m✓\033[0m", "warn": "\033[33m!\033[0m", "fail": "\033[31m✗\033[0m"}

DICTATION = {
    "install": "get the speech model (1.5 GB), then like on",
    "on": "our own service for Omarchy's dictation keys",
    "superwhisper": "Superwhisper for those keys, its text in Traditional Chinese",
    "off": "Superwhisper alone",
    "start": "record", "stop": "stop, and paste the text", "toggle": "either of them",
    "cancel": "drop the recording", "finish": "like stop, but fails when nothing is recorded",
    "enter": "press Enter, after the text when there is a recording to end",
    "again": "paste the last text again", "status": "idle, recording or writing",
    "transcribe": "print the text of a sound or video file", "words": "edit the names and terms to know",
    "window": "history, words and settings", "history": "print it",
    "copy": "copy the text with this number", "import": "take over Superwhisper's records", "serve": "run by systemd",
}

FACE = {
    "install": "build the engine and get its models (64 MB)", "enroll": "show it your face; replaces the one before",
    "test": "see whether it knows you", "lock": "on or off: let it open the lock screen; off at first", "remove": "forget your face", "status": "is it installed, and are you enrolled",
    "uninstall": "remove the engine and every saved face",
}


def catalog():
    """The panel's own strings, in the language picked in Omarchy."""
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    language = system.read(f"{config}/omarchy/language") or "en"
    strings = {}
    for name in ("en", language):
        if name.replace("-", "").isalnum():
            strings.update(json.loads(system.read(f"{I18N}/{name}.json", "{}")))
    return strings


def poke():
    system.run(*daemon.POKE.split())


def cmd_status(profile, args):
    data = status.collect(profile, system.Settings().load(), args.section or status.SECTIONS)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
        return 0
    print(data.pop("device"))
    for name, section in data.items():
        print(f"\n[{name}]")
        rows = section.items() if isinstance(section, dict) else ((row["id"], row["level"]) for row in section)
        for key, value in rows:
            print(f"  {key:<18} {'-' if value is None else value}")
    return 0


def cmd_doctor(profile, args):
    strings = catalog()
    checks = status.doctor(profile)
    print(profile["name"])
    for check in checks:
        hint = f"  → surface-tools fix apply {check['fix']}" if check["fix"] else ""
        print(f" {MARKS[check['level']]} {strings.get('check.' + check['id'], check['id'])}{hint}")
    return 1 if any(check["level"] == "fail" for check in checks) else 0


def cmd_fix(profile, args):
    names = [args.name] if args.name else [fix["id"] for fix in profile["fixes"]]
    for name in names:
        if args.action == "list":
            result = fixes.state(fixes.find(profile, name))
        elif args.action == "show":
            fix = fixes.find(profile, name)
            result = f"{fix['path']}\n{fixes.content(fix)}"
        else:
            result = getattr(fixes, args.action)(profile, name)
        print(f"{name}: {result}")
    poke()
    return 0


def cmd_rotate(profile, args):
    settings = system.Settings()
    if args.direction == "auto":
        settings.save(locked=None)
        if status.daemon_running():
            poke()
        else:
            rotation.apply(profile, 0)
        return 0
    if args.direction == "lock":
        target = rotation.current(profile)
    elif args.direction in ("cw", "ccw"):
        # Hyprland's transforms count quarter turns of the panel, against the picture's.
        target = ((rotation.current(profile) or 0) + (3 if args.direction == "cw" else 1)) % 4
    else:
        target = rotation.DIRECTIONS[args.direction]
    if target is None:
        raise rotation.RotationError("the internal panel is off")
    # The daemon owns the turn; without it, turn the screen here.
    settings.save(locked=target)
    if status.daemon_running():
        poke()
    elif not rotation.apply(profile, target):
        raise rotation.RotationError("the internal panel is off")
    return 0


def cmd_tablet(profile, args):
    system.Settings().save(tablet=args.mode)
    poke()
    return 0


def hand_over(*command):
    """Interactive tools take over the terminal."""
    os.execvp(command[0], command)


def cmd_pair(profile, args):
    if args.what == "keyboard":
        hand_over("sudo", profile["keyboard_pair"])
    hand_over(profile["pen_forget" if args.what == "forget-pen" else "pen_pair"])


def cmd_keyboard(profile, args):
    if args.action == "bridge":
        keyboard.main()
        return 0
    code, out, err = system.run("omarchy-shell", "surface-tools", args.action)
    if code != 0:
        print(err or out, file=sys.stderr)
    return code


def cmd_dictation(profile, args):
    action = args.action
    if action == "serve":
        listen.main(catalog())
    elif action == "install":
        dictation.install()
    elif action == "on":
        dictation.use_own()
    elif action == "superwhisper":
        if not status.daemon_running():
            raise text.DictationError("surface-tools.service is not running, so nothing would paste the text")
        dictation.use_superwhisper(convert=True)
    elif action == "off":
        dictation.use_superwhisper(convert=False)
    elif action == "finish":
        return 0 if dictation.finish() else 1
    elif action == "words":
        words.create()
        hand_over("omarchy-launch-editor", words.PATH)
    elif action == "history":
        for entry in reversed(store.find(limit=-1)):
            print(f"{entry['id']:>5}", time.strftime("%Y-%m-%d %H:%M", time.localtime(entry["time"])), entry["text"], sep="  ")
    elif action == "window":
        history.main(catalog())
    elif action == "import":
        print(store.add_superwhisper(listen.polish))
    elif action == "copy":
        entry = store.get(args.argument)
        if not entry:
            raise text.DictationError("no such dictation")
        text.copy(entry["text"])
    else:
        command = action
        if action == "transcribe":
            if not args.argument:
                raise text.DictationError("transcribe needs a file")
            command += " " + os.path.realpath(args.argument)
        answer = listen.ask(command, timeout=None if action == "transcribe" else 5)
        if answer is None:
            raise text.DictationError("the service does not answer; surface-tools dictation on starts it")
        if not answer["ok"]:
            raise text.DictationError(answer.get("error", "failed"))
        if "text" in answer or "status" in answer:
            print(answer.get("text", answer.get("status")))
    return 0


def cmd_face(profile, args):
    if args.action == "install":
        face.install()
    elif args.action == "uninstall":
        face.install("--remove")
    elif args.action == "status":
        print(face.status())
    elif not face.installed():
        raise face.FaceError("run surface-tools face install first")
    elif args.action == "remove":
        face.remove()
    elif args.action == "lock":
        if not args.value:
            raise face.FaceError("say on or off")
        if args.value == "on":
            print("Not tried yet: whether a photograph on paper, or somebody else, can open it. The password always works.")
        face.lock(args.value)
    else:
        return face.main(catalog(), args.action, args.numbers)
    return 0


def cmd_power(profile, args):
    command = ("omarchy-powerprofiles-set", "autodetect", args.value) if args.what == "profile" \
        else ("omarchy-battery-limit", args.value)
    code, out, err = system.run(*command, timeout=30)
    if code != 0:
        print(err or out, file=sys.stderr)
    return code


def parser():
    root = argparse.ArgumentParser(prog="surface-tools", description="Tablet, pen, power and diagnostics for the Surface Pro 11 on Omarchy.")
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    def add(name, function, summary):
        command = commands.add_parser(name, help=summary, description=summary)
        command.set_defaults(function=function)
        return command

    add("doctor", cmd_doctor, "Check the hardware and say what to do about each problem")
    command = add("status", cmd_status, "Show everything the panel shows")
    command.add_argument("--json", action="store_true")
    command.add_argument("section", nargs="*", choices=[*status.SECTIONS, []], help=", ".join(status.SECTIONS))
    command = add("fix", cmd_fix, "List, show, apply or revert the fixes in /etc")
    command.add_argument("action", choices=["list", "show", "apply", "revert"])
    command.add_argument("name", nargs="?", help="one fix; all of them when left out")
    command = add("rotate", cmd_rotate, "Turn and lock the screen, or follow the sensor again with auto")
    command.add_argument("direction", choices=[*rotation.DIRECTIONS, "cw", "ccw", "lock", "auto"])
    command = add("tablet", cmd_tablet, "Follow the keyboard (auto), or force tablet mode on or off")
    command.add_argument("mode", choices=["auto", "on", "off"])
    command = add("keyboard", cmd_keyboard, "Show or hide the on-screen keyboard")
    command.add_argument("action", choices=["show", "hide", "toggle", "bridge"], help="bridge is run by the plugin")
    command = add("dictation", cmd_dictation, "Write down and paste what you say, in Traditional Chinese")
    command.add_argument("action", metavar="action", choices=DICTATION, help="; ".join(f"{name}: {what}" for name, what in DICTATION.items()))
    command.add_argument("argument", nargs="?", help="for transcribe and copy")
    command = add("face", cmd_face, "Enrol your face with the infrared camera, and test it")
    command.add_argument("action", metavar="action", choices=FACE, help="; ".join(f"{name}: {what}" for name, what in FACE.items()))
    command.add_argument("value", nargs="?", choices=["on", "off"], help="for lock")
    command.add_argument("--numbers", action="store_true", help="for enroll and test: print what is measured in each picture")
    command = add("pair", cmd_pair, "Pair the pen or the keyboard")
    command.add_argument("what", choices=["pen", "keyboard", "forget-pen"])
    command = add("power", cmd_power, "Set the charge limit or the power profile")
    kinds = command.add_subparsers(dest="what", required=True)
    kinds.add_parser("limit").add_argument("value", choices=["on", "off", "once"])
    kinds.add_parser("profile").add_argument("value", choices=["power-saver", "balanced", "performance"])
    add("daemon", lambda profile, args: daemon.main(profile), "Follow the hardware (run by systemd)")
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.function(device.detect(), args)
    except device.UnsupportedDevice as error:
        print(f"surface-tools: no profile for this machine ({error})", file=sys.stderr)
        return 3
    except (text.DictationError, face.FaceError, fixes.FixError, rotation.RotationError) as error:
        print(f"surface-tools: {error}", file=sys.stderr)
        return 1
