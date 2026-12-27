"""Finds the profile for this machine. A new model is a new JSON file in profiles/."""
import glob
import json
import os

from . import system

PROFILES = os.path.join(os.path.dirname(__file__), "profiles")


class UnsupportedDevice(Exception):
    pass


def profiles():
    result = []
    for path in sorted(glob.glob(f"{PROFILES}/*.json")):
        with open(path, encoding="utf-8") as handle:
            result.append(json.load(handle))
    return result


def compatibles(path="/proc/device-tree/compatible"):
    return [part for part in (system.read(path, "") or "").split("\0") if part]


def detect(found=None):
    found = compatibles() if found is None else found
    # The device tree lists the most specific name first.
    for name in found:
        for profile in profiles():
            if name in profile["compatible"]:
                return profile
    raise UnsupportedDevice(", ".join(found) or "no device tree")


def posture(profile):
    """What the hardware reports: (state, is it a tablet). Unknown is (None, False)."""
    state = system.read(profile["posture"]["path"])
    if not state:
        return None, False
    return state, state not in profile["posture"]["laptop_states"]


def is_tablet(profile, settings):
    if settings["tablet"] != "auto":
        return settings["tablet"] == "on"
    return posture(profile)[1]
