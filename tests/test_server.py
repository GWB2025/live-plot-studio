import json
import threading
import unittest
import urllib.error
import urllib.request

from liveplot.engine import Canvas, Session
from liveplot.server import PlotServer


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(Canvas())
        self.server = PlotServer(("127.0.0.1", 0), self.session, "test-key", "Simulator")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path, payload=None, token="test-key"):
        headers = {"Authorization": "Bearer " + token}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode()
        request = urllib.request.Request(self.url + path, data=data, headers=headers)
        with urllib.request.urlopen(request, timeout=2) as reply:
            return reply.read()

    def test_pairing_token_required(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.request("/api/status", token="bad")
        self.assertEqual(cm.exception.code, 401)

    def test_input_and_status(self):
        batch = dict(owner="a", generation=0, seq=0,
                     events=[{"type": "begin", "x": .5, "y": .5}, {"type": "end"}])
        response = json.loads(self.request("/api/events", batch))
        self.assertEqual(response["next_seq"], 2)
        self.assertEqual(json.loads(self.request("/api/status"))["queued"], 3)
        self.assertIn(b"74.000 52.500", self.request("/api/svg"))

    def test_stale_generation_rejected(self):
        self.request("/api/reset", dict(owner="a", generation=0))
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.request("/api/events", dict(owner="a", generation=0, seq=0,
                         events=[{"type": "begin", "x": 0, "y": 0}]))
        self.assertEqual(cm.exception.code, 409)

    def test_stop_authenticated(self):
        self.request("/api/stop", {})
        self.assertTrue(json.loads(self.request("/api/status"))["stopped"])

    def test_static_and_no_directory_traversal(self):
        self.assertIn(b"Live Plot Studio", self.request("/"))
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.request("/../README.md")
        self.assertEqual(cm.exception.code, 404)
