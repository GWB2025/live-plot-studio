"""Dependency-free local HTTP bridge. No cross-origin requests or remote arming."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import hmac
import json
import secrets
import socket
import sys
import threading
import webbrowser
from urllib.parse import parse_qs, urlsplit

from .drivers import ControllerError, Runner, Simulator, TA4
from .engine import BusyError, Canvas, Session, ValidationError


WEB = Path(__file__).resolve().parent.parent / "web"
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "application/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}
MAX_BODY = 32768


class PlotServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, session, token, driver_name):
        super().__init__(address, PlotHandler)
        self.session = session
        self.mode = driver_name
        self.token = token


class PlotHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *_):
        # No token, handwriting or private LAN information in access logs.
        pass

    def reply(self, status, content, content_type="application/json"):
        if isinstance(content, dict):
            content = json.dumps(content, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self' blob:; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def auth(self):
        actual = self.headers.get("Authorization", "")
        expected = "Bearer " + self.server.token
        if not hmac.compare_digest(actual.encode(), expected.encode()):
            self.reply(401, {"error": "Use the pairing link printed on your Mac."})
            return False
        return True

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path in STATIC:
            name, mime = STATIC[parsed.path]
            self.reply(200, (WEB / name).read_bytes(), mime)
            return
        if parsed.path not in ("/api/status", "/api/svg"):
            self.reply(404, {"error": "Not found."})
            return
        if not self.auth():
            return
        session = self.server.session
        if parsed.path == "/api/svg":
            self.reply(200, session.svg().encode(), "image/svg+xml")
        else:
            fields = parse_qs(parsed.query)
            try:
                after = int(fields.get("after", ["0"])[0])
                generation = int(fields.get("generation", ["-1"])[0])
            except ValueError:
                self.reply(400, {"error": "Invalid status cursor."})
                return
            self.reply(200, session.status(after, generation) | {"mode": self.server.mode})

    def do_POST(self):
        if not self.auth():
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 <= length <= MAX_BODY:
                self.reply(413, {"error": "Request too large."})
                return
            if self.headers.get_content_type() != "application/json":
                self.reply(415, {"error": "JSON required."})
                return
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("JSON object required.")
        except (ValueError, TimeoutError) as error:
            self.reply(400, {"error": str(error)})
            return
        session = self.server.session
        try:
            with session.lock:
                if self.path == "/api/stop":
                    session.stop()
                    response = {"stopped": True}
                elif self.path in ("/api/events", "/api/heartbeat", "/api/reset"):
                    if (type(data.get("generation")) is not int
                            or data["generation"] != session.generation):
                        raise ValidationError("Drawing generation has changed.")
                    owner = data.get("owner")
                    if self.path == "/api/events":
                        session.submit(owner, data.get("seq"), data.get("events"))
                        response = {"next_seq": session.next_seq, "queued": len(session.queue)}
                    elif self.path == "/api/heartbeat":
                        session.heartbeat(owner)
                        response = {"ok": True}
                    else:
                        response = session.reset(owner)
                else:
                    self.reply(404, {"error": "Not found."})
                    return
            self.reply(200, response)
        except BusyError as error:
            self.reply(409, {"error": str(error), "code": "queue_full"})
        except ValidationError as error:
            self.reply(409, {"error": str(error)})


def lan_ip():
    """Discover the selected local interface without sending any datagram."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))
            return sock.getsockname()[0]
        except OSError:
            return "YOUR-MAC-LAN-IP"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Live Plot Studio v0.1.1")
    parser.add_argument("--lan", action="store_true", help="Pair on a trusted private LAN only.")
    parser.add_argument("--open-browser", action="store_true", help="Open the local Mac pairing link.")
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--width", type=float, default=148)
    parser.add_argument("--height", type=float, default=105)
    parser.add_argument("--margin", type=float, default=5)
    parser.add_argument("--speed", type=float, default=1, help="Simulator speed multiplier.")
    parser.add_argument("--experimental-ta4", metavar="USB_DEVICE",
                        help="Unverified physical bench mode; local confirmation required.")
    args = parser.parse_args(argv)
    canvas = Canvas(args.width, args.height, args.margin)
    hardware = bool(args.experimental_ta4)
    driver = None
    runner = None
    server = None
    try:
        if hardware:
            print("EXPERIMENTAL: close SVG Plotter; remove pen; clear the entire bed.")
            print("Keep the power switch within reach. Homing will move the machine.")
            if input("Type HOME PEN CLEAR to permit USB connection and homing: ") != "HOME PEN CLEAR":
                print("Cancelled. No USB connection attempted.")
                return 1
            driver = TA4.connect(args.experimental_ta4)
            driver.home_pen_clear(threading.Event())
            print("Homing confirmed. First trial: KEEP THE PEN REMOVED.")
            if input("Type ARM DRY RUN to accept local/LAN motion: ") != "ARM DRY RUN":
                print("Not armed.")
                return 1
        else:
            driver = Simulator(args.speed)
        token = secrets.token_urlsafe(24)
        session = Session(canvas, allow_reset=not hardware)
        bind = "0.0.0.0" if args.lan else "127.0.0.1"
        server = PlotServer((bind, args.port), session, token, driver.name)
        runner = Runner(session, driver)
        runner.start()
        port = server.server_port
        print(f"Live Plot Studio — {driver.name}", flush=True)
        local_url = f"http://127.0.0.1:{port}/#key={token}"
        print(f"Mac:  {local_url}", flush=True)
        if args.lan:
            print(f"iPad: http://{lan_ip()}:{port}/#key={token}", flush=True)
            print("Trusted private Wi-Fi only. Do not forward ports or share the pairing link.", flush=True)
        print("Press Control-C to stop the server. Export artwork before quitting.", flush=True)
        if args.open_browser:
            threading.Thread(target=webbrowser.open, args=(local_url,), daemon=True).start()
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    except (OSError, ControllerError, ValueError, EOFError) as error:
        print(f"Cannot start: {error}", file=sys.stderr)
        return 1
    finally:
        if server:
            server.server_close()
        if runner:
            runner.close()
        elif driver:
            driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
