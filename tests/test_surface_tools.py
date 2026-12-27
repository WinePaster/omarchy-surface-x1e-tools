import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from surface_tools import cli, daemon, device, fixes, rotation, status, system  # noqa: E402

PROFILE = device.detect(["microsoft,denali-oled", "qcom,x1e80100"])
MONITOR = {"name": "eDP-1", "width": 2880, "height": 1920, "refreshRate": 120.0, "scale": 2, "x": 0, "y": 0}


class Device(unittest.TestCase):
    def test_other_machines_are_refused(self):
        with self.assertRaises(device.UnsupportedDevice):
            device.detect(["microsoft,denali-lcd", "microsoft,denali"])

    def test_posture(self):
        for state, tablet in (("laptop", False), ("closed", False), ("tablet", True), ("disconnected", True)):
            with mock.patch.object(system, "read", return_value=state):
                self.assertEqual(device.posture(PROFILE), (state, tablet))

    def test_unreadable_posture_is_a_laptop(self):
        with mock.patch.object(system, "read", return_value=None):
            self.assertEqual(device.posture(PROFILE), (None, False))


class Rotation(unittest.TestCase):
    def test_touch_and_pen_turn_with_the_panel(self):
        lua = rotation.build_lua(MONITOR, PROFILE["touch"] + PROFILE["pen"], 1, True)
        self.assertEqual(lua.count("transform = 1"), 5)
        self.assertIn('position = "auto"', lua)

    def test_panel_keeps_its_place_beside_others(self):
        self.assertIn('position = "1920x0"', rotation.build_lua({**MONITOR, "x": 1920}, [], 3, False))

    def test_hostile_names_never_reach_lua(self):
        for name in ('x" }) os.execute("id") --', "a\nb", ""):
            with self.assertRaises(rotation.RotationError):
                rotation.build_lua(MONITOR, [name], 0, True)
            with self.assertRaises(rotation.RotationError):
                rotation.build_lua({**MONITOR, "name": name}, [], 0, True)

    def test_external_monitor_is_not_the_panel(self):
        self.assertIsNone(rotation.panel(PROFILE, [{"name": "DP-1"}]))


class Desired(unittest.TestCase):
    def test_table(self):
        for args, want in (
            ((False, None, None, False), None),      # laptop, never turned: hands off
            ((False, None, "left-up", True), 0),     # back to a laptop: upright
            ((True, None, "left-up", False), 1),
            ((True, None, "undefined", False), None),
            ((True, None, None, True), None),        # sensor gone: stay
            ((True, 2, "left-up", False), 2),        # locked beats the sensor
            ((False, 1, None, False), 1),
        ):
            self.assertEqual(daemon.desired(*args), want, args)


class Fixes(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.fix = {**fixes.find(PROFILE, "palm"), "path": f"{self.directory.name}/sub/palm.conf",
                    "builtin": {"glob": f"{self.directory.name}/none", "pattern": "x"}}
        self.profile = {"fixes": [self.fix]}
        real = subprocess.run

        def without_root(command, **options):
            self.assertIn(command[0], ("pkexec", "sudo"))
            return real(command[1:], **options)

        for patch in (mock.patch.object(subprocess, "run", without_root),
                      mock.patch.dict(fixes.RELOAD, touch="true")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_apply_and_revert(self):
        self.assertEqual(fixes.state(self.fix), "missing")
        self.assertEqual(fixes.apply(self.profile, "palm"), "applied")
        self.assertEqual(pathlib.Path(self.fix["path"]).read_text(), fixes.content(self.fix))
        self.assertEqual(fixes.revert(self.profile, "palm"), "missing")
        self.assertFalse(os.path.exists(self.fix["path"]))

    def test_a_file_written_by_hand_is_left_alone(self):
        path = pathlib.Path(self.fix["path"])
        path.parent.mkdir()
        path.write_text("[Touchscreen]\n")
        for action in (fixes.apply, fixes.revert):
            with self.assertRaises(fixes.FixError):
                action(self.profile, "palm")
        self.assertEqual(path.read_text(), "[Touchscreen]\n")

    def test_a_package_that_ships_the_fix_is_noticed(self):
        shipped = pathlib.Path(self.directory.name, "shipped.conf")
        shipped.write_text("[Device]\nProduct = 0x0C83\n[Touchscreen]\nDisableOnPalm = true\n")
        fix = {**self.fix, "builtin": {**PROFILE["fixes"][1]["builtin"], "glob": str(shipped)}}
        self.assertEqual(fixes.state(fix), "builtin")
        shipped.write_text("[Device]\nProduct = 0x0C80\n[Touchscreen]\nDisableOnPalm = true\n")
        self.assertEqual(fixes.state(fix), "missing")

    def test_a_failed_reload_is_reported(self):
        with mock.patch.dict(fixes.RELOAD, touch="echo no >&2; exit 4"):
            with self.assertRaisesRegex(fixes.FixError, "no"):
                fixes.apply(self.profile, "palm")


class Settings(unittest.TestCase):
    def test_bad_values_fall_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = f"{directory}/settings.json"
            for text in ("", "[]", "{", '{"locked": 9, "tablet": "x"}', '{"locked": true}'):
                pathlib.Path(path).write_text(text)
                self.assertEqual(system.Settings(path).load(), system.Settings.DEFAULTS)
            system.Settings(path).save(locked=1)
            system.Settings(path).save(tablet="on")
            self.assertEqual(system.Settings(path).load(), {**system.Settings.DEFAULTS, "locked": 1, "tablet": "on"})


class Strings(unittest.TestCase):
    def test_catalogs_match_and_cover_the_panel(self):
        catalogs = {path.stem: json.loads(path.read_text()) for path in (ROOT / "plugin/i18n").glob("*.json")}
        for name, strings in catalogs.items():
            self.assertEqual(strings.keys(), catalogs["en"].keys(), name)
        qml = "".join(path.read_text() for path in (ROOT / "plugin").glob("*.qml"))
        for key in re.findall(r'strings\.t\("([\w.-]+)"\)', qml):
            self.assertIn(key, catalogs["en"])

    def test_every_text_is_plain(self):
        for path in (ROOT / "plugin").glob("*.qml"):
            if path.name != "PlainText.qml":
                self.assertIsNone(re.search(r"^\s*Text \{", path.read_text(), re.M), path.name)


class Bluetooth(unittest.TestCase):
    def test_a_pen_listed_in_colour(self):
        def run(*command, **_):
            if command[1] == "info":
                return 0, "\tConnected: yes\n\tBattery Percentage: 0x4a (74)\n", ""
            return 0, "Device 00:00:00:00:00:01 Mouse\n\x1b[1;30mDevice 00:00:00:00:00:02 Surface Slim Pen 2\x1b[0m", ""
        with mock.patch.object(status.system, "run", run):
            self.assertEqual(status.bluetooth("Slim Pen"), [{"name": "Surface Slim Pen 2", "connected": True, "battery": 74}])


class Parser(unittest.TestCase):
    def test_commands(self):
        for line in ("status --json", "status power tablet", "rotate cw", "fix apply palm", "power limit once", "dictation finish"):
            cli.parser().parse_args(line.split())

    def help(self, *argv):
        with mock.patch("sys.stdout", io.StringIO()) as out, self.assertRaises(SystemExit) as end:
            cli.main(list(argv))
        self.assertEqual(end.exception.code, 0)
        return out.getvalue()

    def test_help_in_each_language(self):
        for language, word in (("en", "Usage: surface-tools"), ("zh-TW", "用法：surface-tools")):
            strings = json.loads((ROOT / f"plugin/i18n/{language}.json").read_text())
            with mock.patch.object(cli, "catalog", return_value=strings):
                self.assertIn(word, self.help())
                self.assertEqual(self.help(), self.help("help"))
                self.assertEqual(self.help("help", "pair").count(strings["help.usage"]), 1)
                self.assertEqual(self.help("help", "power", "limit"), self.help("power", "limit", "--help"))
                for name in cli.parser()._subparsers._group_actions[0].choices:
                    self.assertIn(strings[f"help.{name}"], self.help("help", name))
                lines = self.help("help", "dictation").splitlines()
                for action in cli.DICTATION:
                    self.assertTrue(any(line.split() == [action, *strings[f"help.dictation.{action}"].split()] for line in lines), action)


if __name__ == "__main__":
    unittest.main()
