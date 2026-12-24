import threading
import time
import unittest
from collections import deque

from liveplot.drivers import ControllerError, Runner, Simulator, TA4
from liveplot.engine import Canvas, Command, Session


class FakeWire:
    def __init__(self, answers=()):
        self.answers = deque(answers)
        self.writes = []

    def write(self, data):
        self.writes.append(data)

    def readline(self):
        return self.answers.popleft().encode() if self.answers else b""

    def close(self):
        pass


class ControllerTests(unittest.TestCase):
    def test_motion_requires_idle_position_not_just_ack(self):
        wire = FakeWire(["ok", "<Run|MPos:2,-2,0.5|WCO:0,0,0>",
                         "<Idle|MPos:12,-13,0.5>"])
        driver = TA4(wire)
        driver.armed = True
        driver.execute(Command("travel", (12,13)), threading.Event())
        self.assertEqual(driver.position, (12,13))
        self.assertEqual(wire.writes.count(b"?"),2)

    def test_alarm_and_hold(self):
        wire = FakeWire(["ALARM:1"])
        driver = TA4(wire)
        driver.armed = True
        with self.assertRaises(ControllerError):
            driver.execute(Command("travel", (12, 13)), threading.Event())
        driver.halt()
        driver.halt()
        self.assertEqual(wire.writes[-1], b"!")
        self.assertFalse(driver.armed)
        self.assertEqual(wire.writes.count(b"!"),1)

    def test_nonzero_work_offset_stops(self):
        wire = FakeWire(["ok", "<Idle|MPos:12,-13,0.5|WCO:1,0,0>"])
        driver = TA4(wire)
        driver.armed = True
        with self.assertRaises(ControllerError):
            driver.execute(Command("travel", (12, 13)), threading.Event())

    def test_settings_must_use_mm_and_homing(self):
        driver = TA4(FakeWire(["$13=0", "$22=1", "ok"]))
        driver.check_settings(threading.Event())
        for responses in [["$13=1", "$22=1", "ok"], ["$13=0", "$22=0", "ok"]]:
            with self.assertRaises(ControllerError):
                TA4(FakeWire(responses)).check_settings(threading.Event())

    def test_unarmed_driver_never_writes(self):
        wire = FakeWire()
        with self.assertRaises(ControllerError):
            TA4(wire).execute(Command("down"), threading.Event())
        self.assertEqual(wire.writes, [])


class WorkerTests(unittest.TestCase):
    def test_open_stroke_is_executed_before_end(self):
        session = Session(Canvas())
        runner = Runner(session, Simulator(speed_factor=100))
        runner.start()
        try:
            session.submit("writer", 0, [
                {"type":"begin","x":.01,"y":.01},
                {"type":"point","x":.04,"y":.04}])
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline and session.status()["queued"]:
                time.sleep(.01)
            self.assertEqual(session.status()["queued"], 0)
            self.assertTrue(session.status()["pen_down"])
            self.assertTrue(session.status()["active"])
            session.submit("writer", 2, [{"type":"end"}])
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline and session.status()["queued"]:
                time.sleep(.01)
            self.assertFalse(session.status()["pen_down"])
        finally:
            runner.close()
