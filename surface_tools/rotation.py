"""Turns the internal panel together with its own touchscreen and pen.

Rotation is applied live and never saved in Omarchy's monitor settings, so the
machine always starts upright. Touch and pen are set per device rather than
globally: a global transform would also turn an external drawing tablet.
"""
import json
import re

from . import system

DIRECTIONS = {"normal": 0, "left": 1, "inverted": 2, "right": 3}
NAMES = {value: name for name, value in DIRECTIONS.items()}
# iio-sensor-proxy's name for the edge that points up -> Hyprland's transform.
ORIENTATIONS = {"normal": 0, "left-up": 1, "bottom-up": 2, "right-up": 3}
SAFE_NAME = re.compile(r"^[A-Za-z0-9 ._:-]+$")


class RotationError(Exception):
    pass


def hyprctl_json(what):
    code, out, err = system.run("hyprctl", what, "-j")
    if code != 0:
        raise RotationError(err or out or "hyprctl failed")
    try:
        found = json.loads(out)
    except ValueError as error:
        raise RotationError(f"hyprctl {what}: {error}") from error
    if found is None:
        raise RotationError(f"hyprctl {what}: nothing")
    return found


def panel(profile, monitors=None):
    monitors = hyprctl_json("monitors") if monitors is None else monitors
    for monitor in monitors:
        if system.matches(profile["panel"], monitor["name"]):
            return monitor
    return None


def input_names(profile, devices):
    present = {item["name"] for kind in ("touch", "tablets") for item in devices.get(kind, [])}
    return [name for name in profile["touch"] + profile["pen"] if name in present]


def build_lua(monitor, inputs, transform, alone):
    if transform not in NAMES:
        raise RotationError(f"unknown transform: {transform}")
    for name in [monitor["name"], *inputs]:
        if not SAFE_NAME.match(name):
            raise RotationError(f"unsafe device name: {name!r}")
    output = monitor["name"]
    mode = f"{int(monitor['width'])}x{int(monitor['height'])}@{float(monitor['refreshRate'])}"
    # Beside other monitors the panel keeps its corner; alone, Hyprland places it.
    position = "auto" if alone else f"{int(monitor['x'])}x{int(monitor['y'])}"
    lines = [f'hl.monitor({{ output = "{output}", mode = "{mode}", position = "{position}", '
             f'scale = {float(monitor["scale"])}, transform = {transform} }})']
    lines += [f'hl.device({{ name = "{name}", output = "{output}", transform = {transform} }})'
              for name in inputs]
    return "\n".join(lines)


def evaluate(lua):
    code, out, err = system.run("hyprctl", "eval", lua)
    if code != 0 or out != "ok":
        raise RotationError(out or err or "hyprctl eval failed")


# Lets Omarchy's lock screen be typed on: 2 draws the layer above it and lets it be touched.
KEYBOARD_ABOVE_LOCK = ('hl.layer_rule({ name = "surface-tools-keyboard", '
                       'match = { namespace = "^surface-tools-keyboard$" }, above_lock = 2 })')


def announce(switch, command):
    """What Hyprland should know until its next reload: to run the command whenever the
    tablet switch changes, and that the on-screen keyboard belongs above the lock screen.

    The kernel's driver tells only the switch's input device, which root, the input
    group and Hyprland may read. A reload starts a new Lua state and drops the
    bindings, so the global keeps a restarted daemon from binding twice. The rule has a name,
    and naming it again only changes it.
    """
    if not SAFE_NAME.match(switch):
        raise RotationError(f"unsafe device name: {switch!r}")
    binds = " ".join(f'hl.bind("switch:{way}:{switch}", hl.dsp.exec_cmd("{command}"), {{ locked = true }})'
                     for way in ("on", "off"))
    lua = f"{KEYBOARD_ABOVE_LOCK} if not surface_tools_switch then {binds} surface_tools_switch = true end"
    evaluate(lua)


def current(profile):
    monitor = panel(profile)
    return None if monitor is None else monitor.get("transform", 0)


def apply(profile, transform):
    """Returns False when the panel is off, such as with the lid closed."""
    monitors = hyprctl_json("monitors")
    monitor = panel(profile, monitors)
    if monitor is None:
        return False
    # Every name in the profile, present or not: iptsd's devices come and go with
    # it, and Hyprland applies the setting when they return.
    evaluate(build_lua(monitor, profile["touch"] + profile["pen"], transform, len(monitors) == 1))
    return True


def set_monitor(monitor, alone):
    """Applies what is in a monitor's description, such as another refresh rate."""
    evaluate(build_lua(monitor, [], monitor.get("transform", 0), alone))
