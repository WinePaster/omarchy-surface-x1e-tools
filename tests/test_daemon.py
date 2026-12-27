"""Runs the real daemon against a fake Hyprland and a fake posture file."""
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

HYPRCTL = '''#!/usr/bin/python3
import json, re, sys
state = "%s/transform"
if sys.argv[1] == "eval" and "switch:" in sys.argv[2]:
    open(state + ".switch", "a").write(sys.argv[2] + "\\n")
    print("ok")
elif sys.argv[1] == "eval":
    rate = re.search(r"@([0-9.]+)", sys.argv[2]).group(1)
    open(state + ".rate", "w").write(rate)
    if "hl.device" not in sys.argv[2]:
        print("ok")
        sys.exit()
    turn = re.search(r"hl.monitor.*transform = (\\d)", sys.argv[2]).group(1)
    assert sys.argv[2].count("transform = " + turn) == 5
    open(state, "w").write(turn)
    open(state + ".log", "a").write(turn)
    print("ok")
else:
    print(json.dumps([{"name": "eDP-1", "width": 2880, "height": 1920, "refreshRate": float(open(state + ".rate").read()),
                       "availableModes": ["2880x1920@120.00Hz", "2880x1920@60.00Hz"],
                       "scale": 2, "x": 0, "y": 0, "transform": int(open(state).read())}]))
'''
RUN = '''
import sys; sys.path.insert(0, %r)
from surface_tools import brightness, daemon, device
profile = device.detect(["microsoft,denali-oled"])
profile["posture"]["path"] = sys.argv[1]
daemon.POSTURE_POLL_S = 1
profile["backlight"] = "panel"
brightness.FOLDER, brightness.DPMS = sys.argv[2] + "/backlight", sys.argv[2] + "/dpms"
daemon.main(profile)
''' % str(ROOT)


class Daemon(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = pathlib.Path(directory.name)
        (self.dir / "hyprctl").write_text(HYPRCTL % self.dir)
        (self.dir / "hyprctl").chmod(0o755)
        (self.dir / "omarchy-shell").write_text(f'#!/bin/sh\necho "$@" >> {self.dir}/shell.log\n')
        (self.dir / "omarchy-shell").chmod(0o755)
        (self.dir / "transform").write_text("0")
        (self.dir / "transform.rate").write_text("120.0")
        (self.dir / "backlight/panel").mkdir(parents=True)
        (self.dir / "backlight/panel/max_brightness").write_text("4095")
        self.light = self.dir / "backlight/panel/brightness"
        self.light.write_text("2580")
        (self.dir / "dpms").write_text("On")
        (self.dir / "posture").write_text("laptop\n")
        (self.dir / "hypr/test").mkdir(parents=True)
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(self.dir / "hypr/test/.socket2.sock"))
        self.server.listen()
        self.server.settimeout(10)
        self.addCleanup(self.server.close)
        # A bus of its own, so that no test claims the real sensor.
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(bus.stdout.close)
        self.addCleanup(bus.wait)
        self.addCleanup(bus.terminate)
        self.env = {**os.environ, "DBUS_SYSTEM_BUS_ADDRESS": bus.stdout.readline().strip(),
                    "PATH": f"{self.dir}:{os.environ['PATH']}", "XDG_RUNTIME_DIR": str(self.dir),
                    "XDG_STATE_HOME": str(self.dir), "HYPRLAND_INSTANCE_SIGNATURE": "test"}
        self.process = subprocess.Popen([sys.executable, "-c", RUN, str(self.dir / "posture"), str(self.dir)],
                                        env=self.env, stderr=subprocess.PIPE, text=True)
        self.events, _ = self.server.accept()
        self.addCleanup(self.events.close)
        self.addCleanup(self.process.stderr.close)
        self.addCleanup(self.process.wait)
        self.addCleanup(self.process.kill)
        time.sleep(0.8)

    def save(self, **settings):
        path = self.dir / "surface-tools/settings.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(settings))
        self.process.send_signal(signal.SIGUSR1)

    def expect(self, transform):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if (self.dir / "transform").read_text() == str(transform):
                return
            time.sleep(0.05)
        self.fail(f"transform is {(self.dir / 'transform').read_text()}, wanted {transform}")

    def test_lock_reload_and_return_to_laptop(self):
        self.assertFalse((self.dir / "transform.log").exists(), "an untouched laptop must stay untouched")
        (self.dir / "posture").write_text("tablet\n")
        time.sleep(0.2)
        self.process.send_signal(signal.SIGUSR1)  # What Hyprland's switch binding does.
        time.sleep(0.4)
        self.assertEqual((self.dir / "shell.log").read_text().split()[-1], "on")
        self.save(locked=1)
        self.expect(1)
        # A config reload straightens the panel; the daemon turns it back.
        (self.dir / "transform").write_text("0")
        self.events.send(b"configreloaded>>\n")
        self.expect(1)
        asked = (self.dir / "transform.switch").read_text().splitlines()
        self.assertEqual(len(asked), 2, "a reload drops the binding, so it must be made again")
        self.assertIn('switch:on:Microsoft Surface POS Tablet Mode Switch', asked[1])
        self.assertIn('above_lock = 2', asked[1])
        # The keyboard comes back: upright and unlocked.
        (self.dir / "posture").write_text("laptop\n")
        self.expect(0)
        saved = json.loads((self.dir / "surface-tools/settings.json").read_text())
        self.assertIsNone(saved["locked"])
        told = [line.split()[-1] for line in (self.dir / "shell.log").read_text().splitlines()]
        self.assertEqual(told, ["off", "on", "off"])
        self.assertIsNone(self.process.poll())

    def start_sensor(self, held):
        (self.dir / "held").write_text(held)
        sensor = subprocess.Popen([sys.executable, str(ROOT / "tests/fake_sensor.py"), str(self.dir)], env=self.env)
        self.addCleanup(sensor.wait)
        self.addCleanup(sensor.kill)
        return sensor

    def test_follows_a_sensor_that_restarts(self):
        sensor = self.start_sensor("left-up")
        time.sleep(1.5)
        (self.dir / "posture").write_text("disconnected\n")
        self.expect(1)
        # As "fix apply" does, while the machine is a tablet and while it is a laptop.
        sensor.kill()
        sensor.wait()
        sensor = self.start_sensor("right-up")
        self.expect(3)
        (self.dir / "posture").write_text("laptop\n")
        self.expect(0)
        sensor.kill()
        sensor.wait()
        self.start_sensor("left-up")
        time.sleep(1.5)
        (self.dir / "posture").write_text("disconnected\n")
        self.expect(1)

    def until(self, question, seconds=10):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if question():
                return
            time.sleep(0.05)
        self.fail("it did not happen")

    def percent(self):
        return round(100 * int(self.light.read_text() or 0) / 4095)

    def test_follows_the_light(self):
        (self.dir / "lux").write_text("193")
        self.start_sensor("normal")
        self.save(auto_brightness=True)
        time.sleep(3.5)
        self.assertEqual(self.light.read_text(), "2580", "turning it on must change nothing")
        (self.dir / "lux").write_text("9000")
        self.until(lambda: self.percent() > 85)
        # A dark screen needs no sensor; it comes back in a dark room.
        (self.dir / "dpms").write_text("Off")
        (self.dir / "lux").write_text("2")
        time.sleep(2)
        self.assertGreater(self.percent(), 85)
        (self.dir / "dpms").write_text("On")
        self.until(lambda: self.percent() < 35, 5)
        self.save(auto_brightness=False)
        time.sleep(0.5)
        (self.dir / "lux").write_text("9000")
        dark = self.light.read_text()
        time.sleep(3)
        self.assertEqual(self.light.read_text(), dark)

    def test_slows_down_on_battery(self):
        def rate():
            return float((self.dir / "transform.rate").read_text() or 0)
        self.start_sensor("normal")
        self.save(battery_refresh=True)
        time.sleep(1.5)
        self.assertEqual(rate(), 120)
        (self.dir / "battery").touch()
        self.until(lambda: rate() == 60, 4)
        (self.dir / "transform.rate").write_text("120.0")  # A reload brings Omarchy's own rate back.
        self.events.send(b"configreloaded>>\n")
        self.until(lambda: rate() == 60, 4)
        (self.dir / "battery").unlink()
        self.until(lambda: rate() == 120, 4)
        self.until(lambda: not (self.dir / "surface-tools-refresh").exists(), 2)

    def test_idle_costs_nothing(self):
        def ticks():
            fields = pathlib.Path(f"/proc/{self.process.pid}/stat").read_text().rsplit(")", 1)[1].split()
            return int(fields[11]) + int(fields[12])
        before = ticks()
        time.sleep(3)
        self.assertLessEqual(ticks() - before, 3)

    def test_ends_with_hyprland(self):
        self.events.close()
        self.assertEqual(self.process.wait(timeout=5), 0)


if __name__ == "__main__":
    unittest.main()
