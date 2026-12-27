"""Collects what the CLI prints and the panel shows. Reading never needs root."""
import glob
import json
import re
from concurrent.futures import ThreadPoolExecutor

from . import device, dictation, face, fixes, listen, refresh, rotation, store, system

BATTERY = "/sys/class/power_supply/qcom-battmgr-bat"
SENSOR_PROXY = ("net.hadess.SensorProxy", "/net/hadess/SensorProxy", "net.hadess.SensorProxy")


def sensor(name):
    code, out, _ = system.run("busctl", "get-property", *SENSOR_PROXY, name, timeout=5)
    return out.partition(" ")[2].strip('"') if code == 0 else None


def daemon_running():
    return system.run("systemctl", "--user", "is-active", "surface-tools.service")[1] == "active"


def tablet(profile, settings):
    state, hardware = device.posture(profile)
    try:
        transform = rotation.current(profile)
    except rotation.RotationError:
        transform = None
    return {
        "posture": state,
        "hardware_tablet": hardware,
        "active": device.is_tablet(profile, settings),
        "mode": settings["tablet"],
        "locked": settings["locked"] is not None,
        "rotation": rotation.NAMES.get(transform),
        "accelerometer": sensor("HasAccelerometer") == "true",
        "daemon": daemon_running(),
    }


def bluetooth(match):
    code, out, _ = system.run("bluetoothctl", "devices", "Paired", timeout=5)
    found = []
    # Some lines come in colour, even into a pipe.
    for line in re.sub(r"\x1b\[[0-9;]*m", "", out).splitlines() if code == 0 else []:
        parts = line.split(" ", 2)
        if len(parts) < 3 or parts[0] != "Device" or not re.search(match, parts[2]):
            continue
        info = system.run("bluetoothctl", "info", parts[1], timeout=5)[1]
        level = re.search(r"Battery Percentage: \S+ \((\d+)\)", info)
        found.append({"name": parts[2][:64], "connected": "Connected: yes" in info,
                      "battery": int(level.group(1)) if level else None})
    return found


def pairing(profile):
    return {"attached": bool(glob.glob(f"/sys/bus/hid/devices/*:{profile['keyboard']}.*")),
            "pens": bluetooth(r"Slim Pen"), "keyboards": bluetooth(r"Surface.*Keyboard"),
            "can_pair_pen": "pen_pair" in profile, "can_pair_keyboard": "keyboard_pair" in profile}


def temperatures():
    path = system.hwmon("surface_thermal")
    values = [system.read_int(name) for name in glob.glob(f"{path}/temp*_input")] if path else []
    return [value / 1000 for value in values if value is not None]


def power(profile):
    full = system.read_int(f"{BATTERY}/energy_full")
    design = system.read_int(f"{BATTERY}/energy_full_design")
    draw = system.read_int(f"{BATTERY}/power_now")
    battery_hwmon = system.hwmon("qcom_battmgr_bat")
    battery_temp = system.read_int(f"{battery_hwmon}/temp1_input") if battery_hwmon else None
    fan = system.hwmon("surface_fan")
    limit = dict(line.split("\t", 1) for line in
                 system.run("omarchy-battery-limit", "status", "--shell")[1].splitlines() if "\t" in line)
    return {
        "percent": system.read_int(f"{BATTERY}/capacity"),
        "state": system.read(f"{BATTERY}/status"),
        "watts": abs(draw) / 1e6 if draw is not None else None,
        "health": round(100 * full / design) if full and design else None,
        "cycles": system.read_int(profile["cycle_count_file"]),
        "battery_temp": battery_temp / 1000 if battery_temp is not None else None,
        "hottest": max(temperatures(), default=None),
        "fan": system.read_int(f"{fan}/fan1_input") if fan else None,
        "limit": limit.get("state", "unsupported"),
        "limit_end": int(limit["end"]) if limit.get("end", "").isdigit() else None,
        "profile": system.run("powerprofilesctl", "get")[1] or None,
        "profiles": system.run("omarchy-powerprofiles-list")[1].split(),
    }


def dictated():
    answer = listen.ask("status", timeout=1)
    return {
        "installed": listen.installed(),
        "backend": dictation.backend(),
        "superwhisper": dictation.superwhisper_installed(),
        "state": answer["status"] if answer else "off",
        "recent": [{"id": entry["id"], "text": entry["text"][:200]} for entry in store.find(limit=3)],
    }


def screen(profile, settings):
    path = f"/sys/class/backlight/{profile['backlight']}"
    now, most = system.read_int(f"{path}/brightness"), system.read_int(f"{path}/max_brightness")
    try:
        monitor = rotation.panel(profile)
    except rotation.RotationError:
        monitor = None
    return {
        "auto_brightness": settings["auto_brightness"],
        "percent": round(100 * now / most) if most and now is not None else None,
        # The sensor measures only while the service holds it.
        "lux": float(sensor("LightLevel") or 0) if settings["auto_brightness"] else None,
        "battery_refresh": settings["battery_refresh"],
        "rate": round(monitor["refreshRate"]) if monitor else None,
        "slow_rate": round(refresh.slowest(monitor) or 0) or None if monitor else None,
    }


def service_active(pattern):
    out = system.run("systemctl", "list-units", "--state=active", "--plain", "--no-legend", pattern)[1]
    return bool(out)


def cameras():
    """Where the cameras are that programs can use, such as {"front", "back"}."""
    try:
        nodes = json.loads(system.run("pw-dump", timeout=5)[1])
        return {node["info"]["props"].get("api.libcamera.location") for node in nodes
                if ((node.get("info") or {}).get("props") or {}).get("media.class") == "Video/Source"}
    except (ValueError, KeyError, TypeError, AttributeError):
        return set()


def doctor(profile, thorough=False):
    """Checks in the order a person would look: hardware first, then what is built on it."""
    try:
        devices = rotation.hyprctl_json("devices")
    except rotation.RotationError:
        devices = {}
    present = rotation.input_names(profile, devices)
    checks = [
        ("touch", any(name in present for name in profile["touch"]), "fail"),
        ("pen", any(name in present for name in profile["pen"]), "fail"),
        ("touch_service", service_active(profile["services"][0]), "fail"),
        ("sensor_service", service_active(profile["services"][1]), "fail"),
        ("light", sensor("HasAmbientLight") == "true", "warn"),
        ("posture", device.posture(profile)[0] is not None, "fail"),
        ("accelerometer", sensor("HasAccelerometer") == "true", "warn"),
        ("daemon", daemon_running(), "warn"),
    ]
    fixable = {fix["id"]: fixes.state(fix) for fix in profile["fixes"]}
    if "palm" in fixable:
        checks.append(("palm", fixable["palm"] in ("applied", "builtin", "redundant"), "warn"))
    checks.append(("cameras", set(profile["cameras"]) <= cameras(), "warn"))
    if listen.installed():
        checks.append(("microphone", not system.microphone_off(), "warn"))
    trouble = face.trouble(thorough) if face.unlocks() else None
    if face.unlocks():
        checks.append(("face", trouble is None, "warn"))
    # The text that says more than the name of the check.
    why = {"cameras": "check.cameras.off", "microphone": "check.microphone.off", "face": f"face.error.{trouble}"}
    return [{"id": name, "level": "ok" if good else bad,
             "why": why.get(name) if not good else None,
             "fix": name if not good and (name in fixes.REPAIRS or fixable.get(name) in ("missing", "outdated")) else None}
            for name, good, bad in checks]


SECTIONS = ("tablet", "pairing", "power", "screen", "doctor", "fixes", "dictation", "face")


def collect(profile, settings, sections=SECTIONS):
    jobs = {
        "tablet": lambda: tablet(profile, settings),
        "pairing": lambda: pairing(profile),
        "power": lambda: power(profile),
        "screen": lambda: screen(profile, settings),
        "doctor": lambda: doctor(profile),
        "dictation": dictated,
        "face": lambda: {"installed": face.installed(), "enrolled": face.enrolled(), "unlocks": face.unlocks()},
        "fixes": lambda: {fix["id"]: fixes.state(fix) for fix in profile["fixes"]},
    }
    with ThreadPoolExecutor() as pool:
        running = {name: pool.submit(jobs[name]) for name in sections}
        return {"device": profile["name"], **{name: job.result() for name, job in running.items()}}
