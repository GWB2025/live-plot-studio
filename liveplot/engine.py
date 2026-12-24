"""Transport-independent, bounded stroke protocol and plot queue."""

from collections import deque
from dataclasses import dataclass
import json
import math
import threading
import time


class ValidationError(ValueError):
    """A request cannot be accepted without violating session invariants."""


class BusyError(ValidationError):
    """The queue is full; the identical batch may be retried."""


@dataclass(frozen=True)
class Canvas:
    width: float = 148
    height: float = 105
    margin: float = 5

    def __post_init__(self):
        if not all(type(v) in (int, float) and math.isfinite(v)
                   for v in (self.width, self.height, self.margin)):
            raise ValueError("Page dimensions must be finite numbers.")
        if not (0 < self.width <= 210 and 0 < self.height <= 297
                and 0 <= self.margin < min(self.width, self.height) / 2):
            raise ValueError("Page and margin must fit the 210 × 297 mm bed.")

    def map(self, x, y):
        if not all(type(v) in (int, float) and math.isfinite(v)
                   and 0 <= v <= 1 for v in (x, y)):
            raise ValidationError("Coordinates must be finite numbers in [0, 1].")
        return (round(self.margin + x * (self.width - 2 * self.margin), 4),
                round(self.margin + y * (self.height - 2 * self.margin), 4))


@dataclass(frozen=True)
class Command:
    kind: str
    xy: tuple[float, float] | None = None


class Session:
    """An authoritative, single-writer drawing with ordered, atomic batches."""

    def __init__(self, canvas, max_queue=3000, max_events=20000,
                 heartbeat_timeout=3, allow_reset=True):
        self.canvas = canvas
        self.max_queue = max_queue
        self.max_events = max_events
        self.heartbeat_timeout = heartbeat_timeout
        self.allow_reset = allow_reset
        self.lock = threading.RLock()
        self.generation = 0
        self.cancelled = threading.Event()
        self._init_state()

    def _init_state(self):
        self.owner = None
        self.queue = deque()
        self.accepted = []
        self.finished = []
        self.inflight = None
        self.active = False
        self.last = None
        self.next_seq = 0
        self.last_batch = None
        self.last_contact = time.monotonic()
        self.reason = ""
        self.position = (0., 0.)
        self.pen_down = False
        self.cancelled.clear()

    def pending(self):
        with self.lock:
            return list(self.queue)

    def _check_owner(self, owner):
        if not isinstance(owner, str) or not 1 <= len(owner) <= 100:
            raise ValidationError("Invalid writer identifier.")
        if self.owner is not None and owner != self.owner:
            raise ValidationError("Another browser owns this drawing.")

    def submit(self, owner, seq, events):
        with self.lock:
            self._check_owner(owner)
            if self.cancelled.is_set():
                raise ValidationError("Session stopped; start a new drawing.")
            if type(seq) is not int or not isinstance(events, list) or not 1 <= len(events) <= 128:
                raise ValidationError("Invalid sequence number or batch length.")
            try:
                fingerprint = json.dumps(events, sort_keys=True, allow_nan=False)
            except (TypeError, ValueError) as error:
                raise ValidationError("Invalid event data.") from error
            if self.last_batch == (seq, fingerprint):
                self.last_contact = time.monotonic()
                return self.status()
            if seq != self.next_seq:
                raise ValidationError(f"Expected sequence {self.next_seq}.")
            if seq + len(events) > self.max_events:
                raise ValidationError("Drawing limit reached; export and start a new drawing.")
            # Plan into local temporary state; publish only after all events validate.
            active, last = self.active, self.last
            paths = [path.copy() for path in self.accepted]
            planned = []
            for item in events:
                if not isinstance(item, dict):
                    raise ValidationError("Event must be an object.")
                kind = item.get("type")
                if kind == "end":
                    if set(item) != {"type"} or not active:
                        raise ValidationError("Unmatched pen up.")
                    planned.append(Command("up"))
                    active, last = False, None
                    continue
                if kind not in ("begin", "point") or set(item) != {"type", "x", "y"}:
                    raise ValidationError("Unknown or malformed event.")
                point = self.canvas.map(item["x"], item["y"])
                if kind == "begin":
                    if active:
                        raise ValidationError("Finish the previous stroke first.")
                    paths.append([point])
                    planned.extend((Command("travel", point), Command("down")))
                    active, last = True, point
                else:
                    if not active:
                        raise ValidationError("Point outside a stroke.")
                    distance = math.dist(last, point)
                    if distance < .15:
                        continue
                    steps = math.ceil(distance / 5)
                    for step in range(1, steps + 1):
                        xy = tuple(round(a + (b - a) * step / steps, 4)
                                   for a, b in zip(last, point))
                        planned.append(Command("draw", xy))
                    paths[-1].append(point)
                    last = point
            if len(self.finished) + len(self.queue) + len(planned) + bool(self.inflight) > 50000:
                raise ValidationError("Movement limit reached; export and start a new drawing.")
            if len(self.queue) + len(planned) + bool(self.inflight) > self.max_queue:
                raise BusyError("Plot queue full; waiting for the plotter.")
            self.owner = owner
            self.active, self.last, self.accepted = active, last, paths
            self.queue.extend(planned)
            self.next_seq += len(events)
            self.last_batch = (seq, fingerprint)
            self.last_contact = time.monotonic()
            return self.status()

    def heartbeat(self, owner):
        with self.lock:
            self._check_owner(owner)
            if self.owner == owner:
                self.last_contact = time.monotonic()

    def check_timeout(self, now=None):
        with self.lock:
            now = time.monotonic() if now is None else now
            if (self.owner and (self.active or self.queue or self.inflight)
                    and now - self.last_contact > self.heartbeat_timeout):
                self.stop("Writer disconnected; pending motion discarded.")

    def take(self):
        with self.lock:
            if self.cancelled.is_set() or self.inflight or not self.queue:
                return None
            self.inflight = self.queue.popleft()
            return self.inflight

    def finish(self, command):
        with self.lock:
            if command != self.inflight:
                raise RuntimeError("Unexpected completion.")
            self.inflight = None
            if self.cancelled.is_set():
                return
            self.finished.append(command)
            if command.xy is not None:
                self.position = command.xy
            if command.kind in ("up", "down"):
                self.pen_down = command.kind == "down"

    def abandon(self, reason):
        with self.lock:
            self.inflight = None
            self.stop(reason)

    def stop(self, reason="Stopped by operator."):
        with self.lock:
            self.cancelled.set()
            self.queue.clear()
            self.active = False
            self.last = None
            self.pen_down = False  # Virtual state only; physical position is unknown.
            self.reason = reason

    def reset(self, owner):
        with self.lock:
            self._check_owner(owner)
            if not self.allow_reset:
                raise ValidationError("Hardware session requires local restart and re-homing.")
            if self.active or self.queue or self.inflight:
                raise ValidationError("Wait for the queue to finish, or stop first.")
            self.generation += 1
            self._init_state()
            return self.status()

    def status(self, after=0, generation=None):
        with self.lock:
            if generation != self.generation or type(after) is not int or not 0 <= after <= len(self.finished):
                after = 0
            return dict(generation=self.generation, width=self.canvas.width,
                        height=self.canvas.height, margin=self.canvas.margin,
                        owner=self.owner, next_seq=self.next_seq, active=self.active,
                        stopped=self.cancelled.is_set(), reason=self.reason,
                        queued=len(self.queue) + bool(self.inflight),
                        completed=len(self.finished), position=self.position,
                        pen_down=self.pen_down, reset_allowed=self.allow_reset,
                        from_index=after,
                        commands=[dict(kind=c.kind, xy=c.xy) for c in self.finished[after:]])

    def svg(self):
        with self.lock:
            w, h = self.canvas.width, self.canvas.height
            rows = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}mm" height="{h:g}mm" viewBox="0 0 {w:g} {h:g}">',
                    '<g fill="none" stroke="#000" stroke-width="0.36" stroke-linecap="round" stroke-linejoin="round">']
            for path in self.accepted:
                a = path[0]
                tail = path[1:] or [a]
                d = f"M {a[0]:.3f} {a[1]:.3f}" + "".join(
                    f" L {x:.3f} {y:.3f}" for x, y in tail)
                rows.append(f'<path d="{d}"/>')
            return "\n".join(rows + ["</g>", "</svg>"]) + "\n"
