"""Cross-platform tests for the Mac bundle and portable installer archive."""
from pathlib import Path
import os
import plistlib
import json
import re
import select
import signal
import sys
import time
import urllib.request
import subprocess
import tempfile
import unittest
import zipfile

from macos.build_installer import build_bundle, build_zip, APP_NAME, VERSION

ROOT = Path(__file__).resolve().parents[1]


class MacPackageTests(unittest.TestCase):
    def test_bundle_metadata_and_safe_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = build_bundle(Path(tmp))
            info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
            self.assertEqual(info["CFBundleIdentifier"], "com.gwb2025.liveplotstudio")
            self.assertEqual(info["CFBundleShortVersionString"], VERSION)
            executable = app / "Contents/MacOS" / info["CFBundleExecutable"]
            self.assertTrue(os.access(executable, os.X_OK))
            launcher = app / "Contents/Resources/Launch-Live-Plot-Studio.command"
            self.assertTrue(os.access(launcher, os.X_OK))
            text = launcher.read_text()
            self.assertIn("--open-browser", text)
            self.assertNotIn("--experimental-ta4", text)
            self.assertIn('Simulator', text)
            for rel in ("liveplot/server.py", "liveplot/engine.py",
                        "web/index.html", "web/app.js", "web/style.css"):
                self.assertEqual((app / "Contents/Resources" / rel).read_bytes(),
                                 (ROOT / rel).read_bytes())
            for script in (executable, launcher):
                subprocess.run(["bash", "-n", str(script)], check=True)

    def test_zip_contains_install_script_and_executable_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = build_zip(Path(tmp))
            with zipfile.ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertIn("Install-Live-Plot-Studio.command", names)
                prefix = APP_NAME + ".app/Contents/"
                self.assertIn(prefix + "Info.plist", names)
                launcher = archive.getinfo(prefix + "MacOS/LivePlotStudio")
                self.assertTrue((launcher.external_attr >> 16) & 0o111)
                self.assertTrue((archive.getinfo("Install-Live-Plot-Studio.command").external_attr >> 16) & 0o111)
                self.assertFalse(any("project_sources" in n or "__pycache__" in n or n.startswith("/") for n in names))
                self.assertIn("README-Install.txt", names)

    def test_copied_app_payload_runs_local_simulator(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = build_bundle(Path(tmp))
            resources = app / "Contents/Resources"
            process = subprocess.Popen(
                [sys.executable, "-u", "-m", "liveplot.server", "--port", "0"],
                cwd=resources, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + 8
                data = b""
                match = None
                while time.monotonic() < deadline:
                    readable, _, _ = select.select([process.stdout], [], [], .25)
                    if readable:
                        chunk = os.read(process.stdout.fileno(), 4096)
                        if not chunk:
                            break
                        data += chunk
                        match = re.search(rb"http://127\.0\.0\.1:(\d+)/#key=([A-Za-z0-9_-]+)", data)
                        if match:
                            break
                self.assertIsNotNone(match, "Bundled local server did not advertise a pairing link.")
                port, key = [v.decode() for v in match.groups()]
                base = "http://127.0.0.1:" + port
                with urllib.request.urlopen(base + "/", timeout=2) as response:
                    self.assertIn(b"Live Plot Studio", response.read())
                request = urllib.request.Request(base + "/api/status",
                    headers={"Authorization": "Bearer " + key})
                with urllib.request.urlopen(request, timeout=2) as response:
                    state = json.load(response)
                self.assertEqual(state["mode"], "Simulator")
                self.assertEqual(state["completed"], 0)
                self.assertFalse(state["pen_down"])
            finally:
                process.send_signal(signal.SIGINT)
                try:
                    process.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()


if __name__ == "__main__":
    unittest.main()
