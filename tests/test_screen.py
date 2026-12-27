"""The curve of light and brightness, and the choice of a refresh rate."""
import pathlib
import socket
import sys
import tempfile
import threading
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from surface_tools import brightness, refresh

MONITOR = {"width": 2880, "height": 1920, "refreshRate": 120.0,
           "availableModes": ["2880x1920@120.00Hz", "2880x1920@60.00Hz", "1920x1080@50.00Hz", "2880x1920@24.00Hz"]}


class Curve(unittest.TestCase):
    def test_more_light_is_never_darker_whatever_was_learned(self):
        points = brightness.CURVE
        for lux, chosen in ((200, 0.63), (5, 0.9), (3000, 0.2), (0, 0.0), (90000, 1.0), (40, 0.5)):
            points = brightness.learn(points, brightness.scale(lux), chosen)
            levels = [brightness.level(points, x / 20) for x in range(110)]
            self.assertEqual(levels, sorted(levels))
            self.assertAlmostEqual(brightness.level(points, brightness.scale(lux)), max(chosen, 0.01), delta=0.01)
            self.assertGreaterEqual(min(levels), brightness.LEAST)


class Follower(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.memory = brightness.Memory(f"{directory.name}/state/brightness.json")
        self.clock = 0

    def run_for(self, follower, seconds, lux, now_at):
        """Returns the brightness after so many seconds, and when it changed."""
        changed = []
        for _ in range(seconds):
            self.clock += 1
            want = follower.tick(lux, now_at, self.clock)
            if want is not None:
                now_at = follower.known = want
                changed.append(self.clock)
        return now_at, changed

    def test_turning_it_on_changes_nothing(self):
        self.assertEqual((0.63, []), self.run_for(brightness.Follower(self.memory), 30, 193, 0.63))

    def test_follows_the_light_but_not_a_hand(self):
        follower = brightness.Follower(self.memory)
        now_at, _ = self.run_for(follower, 5, 193, 0.63)
        self.assertEqual((now_at, []), self.run_for(follower, 2, 4, now_at))  # A hand over the sensor.
        self.assertEqual((now_at, []), self.run_for(follower, 8, 193, now_at))
        dark, changed = self.run_for(follower, 20, 4, now_at)
        self.assertLess(dark, 0.35)
        self.assertEqual(brightness.PATIENCE_S + 1, changed[0] - self.clock + 20)
        start = self.clock
        bright, changed = self.run_for(follower, 20, 8000, dark)
        self.assertGreater(bright, 0.85)
        self.assertEqual(1, len(changed))
        self.assertEqual(1, changed[0] - start, "a lamp is followed at once")

    def test_follows_light_that_never_settles(self):
        follower = brightness.Follower(self.memory)
        now_at, _ = self.run_for(follower, 5, 193, 0.63)
        for second in range(12):
            now_at, changed = self.run_for(follower, 1, 3 if second % 2 else 12, now_at)
        self.assertLess(now_at, 0.4)

    def test_learns_from_a_change_by_hand_and_keeps_it(self):
        follower = brightness.Follower(self.memory)
        self.run_for(follower, 5, 193, 0.63)
        self.assertEqual((0.4, []), self.run_for(follower, 20, 193, 0.4))
        again = brightness.Follower(self.memory)
        now_at, changed = self.run_for(again, 5, 193, 0.8)
        self.assertAlmostEqual(0.4, now_at, delta=0.02)
        self.assertEqual(self.clock - 4, changed[0])  # At the first look: the room may be another one.

    def test_a_broken_memory_is_none(self):
        self.memory.save([(0, 0.5), (1, 0.2)])
        self.assertIsNone(self.memory.load())
        self.memory.save("x")
        self.assertIsNone(self.memory.load())


class Lit(unittest.TestCase):
    def test_asks_hyprland_when_the_kernel_says_off(self):
        with tempfile.TemporaryDirectory() as folder:
            (pathlib.Path(folder) / "hypr/x").mkdir(parents=True)
            server = socket.socket(socket.AF_UNIX)
            self.addCleanup(server.close)
            server.bind(f"{folder}/hypr/x/.socket.sock")
            server.listen()

            def answer():
                for on in ("true", "false"):
                    client, _ = server.accept()
                    client.recv(100)
                    client.sendall(b'[{"name": "eDP-1", "dpmsStatus": %s}]' % on.encode())
                    client.close()
            threading.Thread(target=answer, daemon=True).start()
            with unittest.mock.patch.dict("os.environ", XDG_RUNTIME_DIR=folder, HYPRLAND_INSTANCE_SIGNATURE="x"):
                self.assertTrue(brightness.hyprland_lights("card1-eDP-1"))
                self.assertFalse(brightness.hyprland_lights("card1-eDP-1"))
            with unittest.mock.patch.dict("os.environ", XDG_RUNTIME_DIR=folder, HYPRLAND_INSTANCE_SIGNATURE="gone"):
                self.assertFalse(brightness.hyprland_lights("card1-eDP-1"))


class Rate(unittest.TestCase):
    def test_down_on_battery_and_back(self):
        slow = {**MONITOR, "refreshRate": 60.0}
        self.assertEqual((60.0, 120.0), refresh.decide(MONITOR, True, None))
        self.assertEqual((None, 120.0), refresh.decide(slow, True, 120.0))
        self.assertEqual((120.0, None), refresh.decide(slow, False, 120.0))

    def test_leaves_what_the_user_chose(self):
        slow = {**MONITOR, "refreshRate": 60.0}
        self.assertEqual((None, None), refresh.decide(slow, True, None))
        self.assertEqual((None, None), refresh.decide(slow, False, None))
        self.assertEqual((None, None), refresh.decide(MONITOR, False, 120.0))
        self.assertEqual((None, None), refresh.decide({**MONITOR, "availableModes": []}, True, None))


if __name__ == "__main__":
    unittest.main()
