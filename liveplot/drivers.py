"""Measured-speed simulator and experimental, explicitly armed T-A4 driver."""

import math
import time
import threading

from .engine import Command


class ControllerError(RuntimeError):
    pass


class Simulator:
    name = "Simulator"

    def __init__(self, speed_factor=1):
        if not math.isfinite(speed_factor) or speed_factor <= 0:
            raise ValueError("Simulation speed must be positive.")
        self.factor = speed_factor
        self.reset()

    def reset(self):
        self.position = (0, 0)
        self.pen_down = False

    def execute(self, command, cancelled):
        if command.xy is not None:
            speed = 15 if command.kind == "draw" else 40
            duration = math.dist(self.position, command.xy) / speed
        else:
            duration = .225  # 4.5 mm Z travel at 20 mm/s, excluding acceleration.
        if cancelled.wait(duration / self.factor):
            raise ControllerError("Simulation interrupted.")
        if command.xy is not None:
            self.position = command.xy
        elif command.kind in ("down", "up"):
            self.pen_down = command.kind == "down"

    def halt(self):
        self.pen_down = False

    def close(self):
        self.halt()


def parse_status(line):
    """Require finite millimetre machine positions; work offsets may be periodic."""
    if not line.startswith("<") or not line.endswith(">"):
        raise ControllerError("Malformed DrawCore status.")
    parts = line[1:-1].split("|")
    state = parts[0]
    if state not in ("Idle", "Run", "Home", "Jog"):
        raise ControllerError(f"Controller state {state!r} is not safe to continue.")
    fields = dict(p.split(":", 1) for p in parts[1:] if ":" in p)

    def coords(key):
        try:
            v = tuple(float(n) for n in fields[key].split(","))
        except (ValueError, KeyError) as error:
            raise ControllerError(f"Missing or invalid {key}.") from error
        if len(v) != 3 or not all(math.isfinite(n) for n in v):
            raise ControllerError(f"Invalid {key}.")
        return v

    return state, coords("MPos"), coords("WCO") if "WCO" in fields else None


class TA4:
    """Experimental driver using verified SVG Plotter T-A4 profile values.

    No automatic resume or unlock. One motion at a time, verified Idle and MPos.
    A stop sends feed hold; it does not guarantee pen lift or completed motion.
    """
    name = "EXPERIMENTAL T-A4"
    baudrate = 115200
    usb_ids = (6790, 32832)

    def __init__(self, wire):
        self.wire = wire
        self.wco = None
        self.position = (0., 0.)
        self.pen_down = False
        self.armed = False
        self.halted = False

    @staticmethod
    def gcode(command):
        if command.kind in ("travel", "draw"):
            if command.xy is None or len(command.xy) != 2:
                raise ControllerError("Missing coordinates.")
            x, y = command.xy
            if not (math.isfinite(x) and math.isfinite(y)
                    and 0 <= x <= 210 and 0 <= y <= 297):
                raise ControllerError("Movement exceeds T-A4 bed.")
            feed = 900 if command.kind == "draw" else 2400
            return f"G90 G1 X{x:.4f} Y{-y if y else 0:.4f} F{feed}"
        if command.kind == "down":
            return "G90 G1 Z5 F1200"
        if command.kind == "up":
            return "G90 G1 Z0.5 F1200"
        raise ControllerError("Unsupported motion.")

    @classmethod
    def connect(cls, device):
        """Opening the USB port may reset the controller; call only after consent."""
        try:
            import serial
            from serial.tools import list_ports
        except ImportError as error:
            raise ControllerError("Install pyserial for the experimental USB driver.") from error
        matching = [p for p in list_ports.comports()
                    if p.device == device and (p.vid, p.pid) == cls.usb_ids]
        if len(matching) != 1:
            raise ControllerError("Selected device does not match the T-A4 USB identifiers.")
        wire = serial.Serial(device, cls.baudrate, timeout=.10,
                             write_timeout=.5, exclusive=True)
        driver = cls(wire)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if "DrawCore" in driver._line():
                    return driver
            raise ControllerError("No DrawCore greeting; refusing movement.")
        except BaseException:
            wire.close()
            raise

    def _line(self):
        return self.wire.readline().decode("ascii", errors="replace").strip()

    @staticmethod
    def _check_cancel(cancelled):
        if cancelled.is_set():
            raise ControllerError("Motion interrupted; physical position not verified.")

    def _send(self, line, cancelled, timeout=30):
        self._check_cancel(cancelled)
        self.wire.write((line + "\n").encode("ascii"))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._check_cancel(cancelled)
            answer = self._line()
            if answer == "ok":
                return
            if answer.lower().startswith(("error", "alarm", "grbl", "drawcore")):
                raise ControllerError(f"Controller returned {answer!r}.")
        raise ControllerError("Controller acknowledgement timed out.")

    def _idle(self, cancelled, expected, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._check_cancel(cancelled)
            self.wire.write(b"?")
            until = min(deadline, time.monotonic() + .25)
            while time.monotonic() < until:
                self._check_cancel(cancelled)
                answer = self._line()
                if answer.lower().startswith(("error", "alarm", "grbl", "drawcore")):
                    raise ControllerError(f"Controller returned {answer!r}.")
                if not answer.startswith("<"):
                    continue
                state, position, wco = parse_status(answer)
                if wco is not None:
                    self.wco = wco
                if self.wco is not None and any(abs(v) > .0001 for v in self.wco):
                    raise ControllerError("Non-zero work offset; refusing motion.")
                if (state == "Idle" and self.wco is not None
                        and all(target is None or abs(actual - target) <= .05
                                for actual, target in zip(position, expected))):
                    return position
                break
            cancelled.wait(.05)
        raise ControllerError("Could not confirm Idle at expected machine position.")

    def check_settings(self, cancelled):
        self._check_cancel(cancelled)
        self.wire.write(b"$$\n")
        settings = {}
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self._check_cancel(cancelled)
            line = self._line()
            if line == "ok":
                if settings.get("$13") != "0" or settings.get("$22") != "1":
                    raise ControllerError("Require millimetre status reporting and enabled homing.")
                return
            if line.startswith("$") and "=" in line:
                key, value = line.split("=", 1)
                settings[key] = value.split(" ", 1)[0]
            elif line.lower().startswith(("error", "alarm", "grbl", "drawcore")):
                raise ControllerError(f"Controller returned {line!r}.")
        raise ControllerError("Settings verification timed out.")

    def home_pen_clear(self, cancelled):
        self.check_settings(cancelled)
        self._send("$H", cancelled, timeout=90)
        self._idle(cancelled, (0, 0, None), timeout=90)
        self._send("G21 G90", cancelled)
        self._send(self.gcode(Command("up")), cancelled)
        self._idle(cancelled, (0, 0, .5))
        self.armed = True

    def execute(self, command, cancelled):
        if not self.armed or self.halted:
            raise ControllerError("Hardware is not armed.")
        if command.kind == "travel" and self.pen_down:
            raise ControllerError("Refusing travel with pen down.")
        if command.kind == "draw" and not self.pen_down:
            raise ControllerError("Refusing draw with pen up.")
        if command.kind in ("down", "up"):
            expected = (*[self.position[0], -self.position[1]],
                        5 if command.kind == "down" else .5)
        else:
            expected = (command.xy[0], -command.xy[1], 5 if self.pen_down else .5)
        self._send(self.gcode(command), cancelled)
        self._idle(cancelled, expected)
        if command.xy is not None:
            self.position = command.xy
        else:
            self.pen_down = command.kind == "down"

    def halt(self):
        if not self.halted:
            self.halted = True
            self.armed = False
            try:
                self.wire.write(b"!")
            except Exception:
                pass  # Operator must stop/power off if communication is lost.

    def close(self):
        self.halt()
        self.wire.close()


class Runner:
    """Move only on the worker thread. A separate watchdog can interrupt it."""

    def __init__(self, session, driver):
        self.session = session
        self.driver = driver
        self.closing = threading.Event()
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.watchdog = threading.Thread(target=self._watch, daemon=True)

    def start(self):
        self.worker.start()
        self.watchdog.start()

    def _watch(self):
        while not self.closing.wait(.1):
            self.session.check_timeout()

    def _run(self):
        generation = self.session.generation
        handled_stop = False
        while not self.closing.is_set():
            if generation != self.session.generation:
                generation = self.session.generation
                self.driver.reset()
                handled_stop = False
            if self.session.cancelled.is_set():
                if not handled_stop:
                    self.driver.halt()
                    handled_stop = True
                self.closing.wait(.02)
                continue
            command = self.session.take()
            if command is None:
                self.closing.wait(.01)
                continue
            try:
                self.driver.execute(command, self.session.cancelled)
                self.session.finish(command)
            except Exception as error:
                self.driver.halt()
                handled_stop = True
                self.session.abandon(str(error))

    def close(self):
        self.session.stop("Server shutting down.")
        self.closing.set()
        self.worker.join(timeout=2)
        self.watchdog.join(timeout=2)
        self.driver.close()
