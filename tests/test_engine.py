import math
import unittest
from liveplot.engine import Canvas, Command, Session, ValidationError, BusyError


def event(kind, x=None, y=None):
    return {"type": kind, **({"x": x, "y": y} if x is not None else {})}


class GeometryTests(unittest.TestCase):
    def test_mapping_and_margin(self):
        canvas = Canvas(148, 105, 5)
        self.assertEqual(canvas.map(0, 0), (5, 5))
        self.assertEqual(canvas.map(1, 1), (143, 100))
        self.assertEqual(canvas.map(.5, .5), (74, 52.5))

    def test_invalid_geometry(self):
        for args in [(211, 105, 5), (148, 298, 5), (10, 10, 5), (0, 5, 0)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                Canvas(*args)
        for x in [-.01, 1.01, math.nan, math.inf, True, "0.1"]:
            with self.subTest(x=x), self.assertRaises(ValidationError):
                Canvas().map(x, 0)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(Canvas(), max_queue=5000)
        self.owner = "writer"

    def send(self, seq, *events):
        return self.session.submit(self.owner, seq, list(events))

    def test_streams_before_pen_up(self):
        self.send(0, event("begin", .1, .1), event("point", .2, .2))
        commands = self.session.pending()
        self.assertEqual([c.kind for c in commands[:2]], ["travel", "down"])
        self.assertTrue(all(c.kind == "draw" for c in commands[2:]))
        self.assertEqual(commands[-1].xy, (32.6, 24))
        self.send(2, event("end"))
        self.assertEqual(self.session.pending()[-1].kind, "up")

    def test_no_join_between_letters(self):
        self.send(0, event("begin", 0, 0), event("end"),
                  event("begin", 1, 1), event("end"))
        self.assertEqual([c.kind for c in self.session.pending()],
                         ["travel", "down", "up", "travel", "down", "up"])

    def test_atomic_bad_batch(self):
        with self.assertRaises(ValidationError):
            self.send(0, event("begin", .2, .2), event("point", 2, .3))
        self.assertEqual(self.session.pending(), [])
        self.assertEqual(self.session.status()["next_seq"], 0)
        self.assertFalse(self.session.status()["active"])

    def test_invalid_sequence_and_stroke_order(self):
        with self.assertRaises(ValidationError):
            self.send(1, event("begin", 0, 0))
        with self.assertRaises(ValidationError):
            self.send(0, event("point", .1, .1))
        self.send(0, event("begin", 0, 0))
        with self.assertRaises(ValidationError):
            self.send(1, event("begin", 0, 0))

    def test_idempotent_retry_and_changed_retry(self):
        batch = [event("begin", 0, 0)]
        self.session.submit(self.owner, 0, batch)
        self.session.submit(self.owner, 0, batch)
        self.assertEqual(len(self.session.pending()), 2)
        with self.assertRaises(ValidationError):
            self.send(0, event("begin", .2, .2))

    def test_single_writer(self):
        self.send(0, event("begin", 0, 0))
        with self.assertRaises(ValidationError):
            self.session.submit("other", 1, [event("end")])

    def test_queue_limit_is_atomic(self):
        sess = Session(Canvas(), max_queue=1)
        with self.assertRaises(BusyError):
            sess.submit("writer", 0, [event("begin", 0, 0)])
        self.assertEqual(sess.pending(), [])
        self.assertEqual(sess.status()["next_seq"], 0)

    def test_segment_bound_and_suppression(self):
        self.send(0, event("begin", 0, 0), event("point", .0001, .0001),
                  event("point", 1, 1), event("end"))
        draws = [c.xy for c in self.session.pending() if c.kind == "draw"]
        previous = (5, 5)
        for point in draws:
            self.assertLessEqual(math.dist(previous, point), 5.001)
            previous = point
        self.assertEqual(draws[-1], (143, 100))

    def test_stop_blocks_future_batches_and_retains_art(self):
        self.send(0, event("begin", 0, 0), event("point", 1, 1))
        self.session.stop()
        self.assertEqual(self.session.pending(), [])
        self.assertTrue(self.session.cancelled.is_set())
        with self.assertRaises(ValidationError):
            self.send(2, event("end"))
        self.assertIn('width="148mm"', self.session.svg())
        self.assertIn("143.000 100.000", self.session.svg())

    def test_svg_has_separate_pen_paths(self):
        self.send(0, event("begin", 0, 0), event("point", .1, .1),
                  event("end"), event("begin", 1, 1), event("end"))
        svg = self.session.svg()
        self.assertEqual(svg.count("<path "), 2)
        self.assertIn('viewBox="0 0 148 105"', svg)

    def test_reset_while_busy_rejected(self):
        self.send(0, event("begin", 0, 0))
        with self.assertRaises(ValidationError):
            self.session.reset(self.owner)

    def test_completion_is_reported_separately(self):
        self.send(0, event("begin", 0, 0), event("end"))
        c = self.session.take()
        self.assertEqual(self.session.status()["completed"], 0)
        self.session.finish(c)
        self.assertEqual(self.session.status()["completed"], 1)

    def test_expired_open_stroke_stops(self):
        self.send(0, event("begin", 0, 0))
        self.session.check_timeout(self.session.last_contact + 4)
        self.assertTrue(self.session.cancelled.is_set())
        self.assertFalse(self.session.status()["active"])


if __name__ == "__main__":
    unittest.main()
