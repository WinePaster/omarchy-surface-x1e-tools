"""The surface-tools command."""
import argparse
import json
import os
import sys
import time

from . import __version__, brightness, daemon, device, dictation, face, fixes, history, keyboard, listen, rotation, status, store, system, text, words

I18N = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "plugin", "i18n")
MARKS = {"ok": "\033[32m✓\033[0m", "warn": "\033[33m!\033[0m", "fail": "\033[31m✗\033[0m"}

DICTATION = ("start", "stop", "toggle", "enter", "cancel", "again", "status",
             "window", "words", "history", "copy", "transcribe",
             "install", "on", "superwhisper", "off", "import", "finish", "serve")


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
    checks = status.doctor(profile, thorough=True)
    print(profile["name"])
    for check in checks:
        hint = f"  → surface-tools fix apply {check['fix']}" if check["fix"] else ""
        why = f": {strings.get(check['why'], check['why'])}" if check["why"] else ""
        print(f" {MARKS[check['level']]} {strings.get('check.' + check['id'], check['id'])}{why}{hint}")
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
            print(catalog()["face.lock.untried"])
        face.lock(args.value)
    else:
        return face.main(catalog(), args.action, args.numbers)
    return 0


def cmd_brightness(profile, args):
    if args.action == "forget":
        brightness.Memory().forget()
        # A running service has the curve in its head.
        system.run("systemctl", "--user", "try-restart", "surface-tools.service")
    else:
        system.Settings().save(auto_brightness=args.action == "auto")
        poke()
    return 0


def cmd_power(profile, args):
    if args.what == "refresh":
        system.Settings().save(battery_refresh=args.value == "on")
        poke()
        return 0
    command = ("omarchy-powerprofiles-set", "autodetect", args.value) if args.what == "profile" \
        else ("omarchy-battery-limit", args.value)
    code, out, err = system.run(*command, timeout=30)
    if code != 0:
        print(err or out, file=sys.stderr)
    return code


class Formatter(argparse.RawDescriptionHelpFormatter):
    usage = ""

    def add_usage(self, usage, actions, groups, prefix=None):
        # A subcommand's own name is made with an empty prefix.
        super().add_usage(usage, actions, groups, self.usage if prefix is None else prefix)

    def _format_action(self, action):
        if isinstance(action, argparse._SubParsersAction):  # Only the commands, without a line for them all.
            return "".join(map(self._format_action, action._get_subactions()))
        return super()._format_action(action)


def parser():
    """All help is in the catalogs: help.COMMAND, and help.COMMAND.CHOICE for what follows it."""
    strings = catalog()

    def t(key):
        return strings[f"help.{key}"]

    class Translated(Formatter):
        usage = t("usage")

    class Parser(argparse.ArgumentParser):
        def __init__(self, **options):
            super().__init__(add_help=False, formatter_class=Translated, **options)
            self._positionals.title, self._optionals.title = t("arguments"), t("options")
            self.add_argument("-h", "--help", action="help", help=t("help"))

    root = Parser(prog="surface-tools", description=t("about"), epilog=t("more"))
    root.add_argument("--version", action="version", version=__version__, help=t("version"))
    commands = root.add_subparsers(dest="command", required=True, metavar=t("command"), title=t("commands"))

    def add(name, function, *choices, to=commands, key=None, dest="action"):
        """A command, with a line of help for each of the words that may follow."""
        key = key or name
        command = to.add_parser(name, help=t(key), description=t(key))
        if function:
            command.set_defaults(function=function)
        if choices:
            width = max(map(len, choices)) + 2
            command.epilog = t("choices") + "\n" + "\n".join(f"  {choice:<{width}}{t(f'{key}.{choice}')}" for choice in choices)
            command.add_argument(dest, metavar=t("choice"), choices=choices, help=t("choice.below"))
        return command

    add("doctor", cmd_doctor)
    command = add("status", cmd_status)
    command.add_argument("--json", action="store_true", help=t("status.json"))
    command.add_argument("section", nargs="*", metavar=t("section"), choices=[*status.SECTIONS, []], help=", ".join(status.SECTIONS))
    add("rotate", cmd_rotate, "auto", "lock", *rotation.DIRECTIONS, "cw", "ccw", dest="direction")
    add("tablet", cmd_tablet, "auto", "on", "off", dest="mode")
    add("keyboard", cmd_keyboard, "show", "hide", "toggle", "bridge")
    command = add("dictation", cmd_dictation, *DICTATION)
    command.add_argument("argument", nargs="?", metavar=t("argument"), help=t("dictation.argument"))
    command = add("face", cmd_face, "enroll", "test", "lock", "remove", "status", "install", "uninstall")
    command.add_argument("value", nargs="?", metavar="on|off", choices=["on", "off"], help=t("face.value"))
    command.add_argument("--numbers", action="store_true", help=t("face.numbers"))
    add("pair", cmd_pair, "pen", "keyboard", "forget-pen", dest="what")
    add("brightness", cmd_brightness, "auto", "manual", "forget")
    kinds = add("power", cmd_power).add_subparsers(dest="what", required=True, metavar=t("choice"), title=t("commands"))
    add("limit", None, "on", "off", "once", to=kinds, key="power.limit", dest="value")
    add("profile", None, "power-saver", "balanced", "performance", to=kinds, key="power.profile", dest="value")
    add("refresh", None, "on", "off", to=kinds, key="power.refresh", dest="value")
    command = add("fix", cmd_fix, "list", "show", "apply", "revert")
    command.add_argument("name", nargs="?", metavar=t("name"), help=t("fix.name"))
    add("daemon", lambda profile, args: daemon.main(profile))
    return root


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] == "help":
        argv = [*argv[1:], "--help"]
    args = parser().parse_args(argv)
    try:
        return args.function(device.detect(), args)
    except device.UnsupportedDevice as error:
        print(f"surface-tools: no profile for this machine ({error})", file=sys.stderr)
        return 3
    except (text.DictationError, face.FaceError, fixes.FixError, rotation.RotationError) as error:
        print(f"surface-tools: {error}", file=sys.stderr)
        return 1
