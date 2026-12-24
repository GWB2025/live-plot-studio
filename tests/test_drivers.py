import threading
import unittest
from liveplot.engine import Command
from liveplot.drivers import Simulator, TA4, ControllerError, parse_status


class DriverTests(unittest.TestCase):
    def test_simulator_tracks_position_and_pen(self):
        sim = Simulator(speed_factor=1000)
        cancel = threading.Event()
        for command in (Command("travel", (10, 20)), Command("down"),
                        Command("draw", (20, 25)), Command("up")):
            sim.execute(command, cancel)
        self.assertEqual(sim.position, (20, 25))
        self.assertFalse(sim.pen_down)

    def test_simulator_honours_cancel(self):
        sim = Simulator()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(ControllerError):
            sim.execute(Command("travel", (100, 100)), cancel)
        self.assertEqual(sim.position, (0, 0))

    def test_verified_profile_translation(self):
        self.assertEqual(TA4.gcode(Command("travel", (12.5, 30))),
                         "G90 G1 X12.5000 Y-30.0000 F2400")
        self.assertEqual(TA4.gcode(Command("draw", (12.5, 30))),
                         "G90 G1 X12.5000 Y-30.0000 F900")
        self.assertEqual(TA4.gcode(Command("down")), "G90 G1 Z5 F1200")
        self.assertEqual(TA4.gcode(Command("up")), "G90 G1 Z0.5 F1200")

    def test_rejects_out_of_bounds_and_nonfinite(self):
        for point in [(-1, 0), (0, 298), (211, 1), (float("nan"), 0)]:
            with self.assertRaises(ControllerError):
                TA4.gcode(Command("draw", point))

    def test_status_requires_machine_coordinates(self):
        state, mpos, wco = parse_status("<Idle|MPos:12.500,-30.000,0.500|WCO:0,0,0>")
        self.assertEqual((state, mpos, wco), ("Idle", (12.5, -30., .5), (0., 0., 0.)))
        with self.assertRaises(ControllerError):
            parse_status("<Idle|WPos:1,2,3>")

    def test_alarm_rejected(self):
        with self.assertRaises(ControllerError):
            parse_status("<Alarm|MPos:0,0,0|WCO:0,0,0>")


if __name__ == "__main__":
    unittest.main()
