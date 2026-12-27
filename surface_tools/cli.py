"""The surface-tools command."""
import argparse
import json
import os
import sys

from . import __version__, daemon, device, fixes, keyboard, rotation, status, system

I18N = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "plugin", "i18n")
MARKS = {"ok": "\033[32m✓\033[0m", "warn": "\033[33m!\033[0m", "fail": "\033[31m✗\033[0m"}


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
    system.run("systemctl", "--user", "kill", "--kill-whom=main", "-s", "USR1", "surface-tools.service")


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
    text = catalog()
    checks = status.doctor(profile)
    print(profile["name"])
    for check in checks:
        hint = f"  → surface-tools fix apply {check['fix']}" if check["fix"] else ""
        print(f" {MARKS[check['level']]} {text.get('check.' + check['id'], check['id'])}{hint}")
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
    except (fixes.FixError, rotation.RotationError) as error:
        print(f"surface-tools: {error}", file=sys.stderr)
        return 1
