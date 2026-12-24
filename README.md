# Live Plot Studio · v0.1.1

An original experimental handwriting-to-plotter system for iPad + Apple Pencil,
Huion or a mouse. Write in a browser while a local Mac bridge receives the strokes
and sends movements to a simulated plotter. The USB adapter for the Writing
Robot T-A4 is available **only in an explicitly confirmed, pen-removed
commissioning dry run**. No hardware trial has yet taken place.

## macOS installer

Version 0.1.1 includes a Finder application bundle, a ZIP installer and a
native macOS package build workflow. The installer is source-based: it needs
Python 3.10 or newer already installed on the Mac (no pip dependencies for
simulation). It is unsigned and not Apple-notarised.

Extract the installer ZIP and double-click **Install-Live-Plot-Studio.command**,
or drag **Live Plot Studio.app** into Applications. The install script uses
`/Applications` if writable, otherwise `~/Applications`; it preserves an existing
recognised app in a backup directory. Opening the app starts an interactive
Terminal session; confirm private LAN access if you wish to pair the iPad.
The Mac browser opens automatically. Close with Control-C in Terminal after
exporting the drawing. The installed launcher never initiates USB motion.

To build the source-based ZIP (on any OS):

```sh
python3 macos/build_installer.py
```

To build and validate an unsigned native `.pkg` on macOS:

```sh
bash macos/build_pkg.sh
```

The [Build macOS installer workflow](https://github.com/GWB2025/live-plot-studio/actions)
runs Apple's `pkgbuild` on a Mac runner and uploads the package and ZIP as
workflow artifacts. A native installation itself has not yet been tested on
physical macOS hardware.

## Quick start on Gordon's Mac mini

Download the repository with **Code → Download ZIP**, or clone it into a backed-up
projects directory:

```sh
mkdir -p ~/Documents/Projects/2D-Pen-Plotter
cd ~/Documents/Projects/2D-Pen-Plotter
git clone https://github.com/GWB2025/live-plot-studio.git
cd live-plot-studio
python3 -m liveplot.server --lan
```

Simulation requires Python 3.10+ and a modern browser; no packages to install.
Keep Terminal open. A fresh random pairing link for the Mac and iPad is printed.
Open the Mac link in Safari or Chrome. On your iPad, connected to the same trusted
private Wi-Fi, enter the iPad link in Safari (including the pairing fragment).
If the printed IP is the wrong interface, obtain the Mac's Wi-Fi IP address
in System Settings → Network and replace only the address. Allow inbound access
on your local firewall only if required and only for the trusted LAN. Do not
port-forward or use public Wi-Fi: the local connection is plain HTTP, not TLS.
The random token is a bearer credential; don't share the link with other people.

One browser writes; other paired browsers can monitor, export and stop.
The left surface renders your strokes locally; the right monitor shows only
completed movements, with the current confirmed XY marker. Finger drawing is
optional. Use Stop to drop pending commands and New drawing to clear a simulator
session; export first if you wish to keep it. Drawings are held in memory and
lost on server restart. Use Export SVG to preserve the accepted geometry.

The application uses batched HTTP POSTs every 25 ms, not WebSockets.
It sends a stroke's start and points before its finish. Network RTT, pending
movements, and completed movements are displayed. The simulator approximates
15 mm/s drawing, 40 mm/s travelling and 0.225 s Z lift/lower time; it does not
model acceleration, mechanics, network delays or firmware planning exactly.
Physical latency is unmeasured and likely greater, particularly at direction changes.

## Page setting examples

The default sheet is A6 landscape, with a 5 mm margin, positioned at the
top-left of the 210 × 297 mm plotter bed. Coordinates are exact millimetres.

```sh
python3 -m liveplot.server --lan --width 210 --height 297 --margin 10
python3 -m liveplot.server --lan --width 148 --height 210
python3 -m liveplot.server --speed 4
```

Omit `--lan` for Mac-only testing. Use `--port 8781` if 8780 is busy.
A generated SVG can be opened in your existing SVG Plotter and plotted
at actual size, independently of the experimental hardware backend.
Tap-only strokes export as zero-length round-capped paths; SVG Plotter may
omit them. Check the preview before plotting.

## Experimental USB commissioning — not yet validated

Do **not** start this mode until the simulator has been tested. Keep the existing
SVG Plotter closed and its USB session released. Remove the pen, clear the bed,
and remain next to the machine with the physical power switch within reach.
The software stop is GRBL feed hold, not an emergency stop or guaranteed pen lift.
If communication is lost or the machine fails to stop, use the physical switch.
Never leave motion unattended. Do not resume after a stop: restart and re-home.

Install the optional driver (a virtual environment is recommended):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-hardware.txt
.venv/bin/python -m serial.tools.list_ports -v
.venv/bin/python -m liveplot.server --lan --experimental-ta4 /dev/cu.YOUR_DEVICE
```

Replace the example device with the actual USB port. The local console requires
two deliberate confirmations, before USB connection/homing and before accepting
drawing movements. Opening the serial port may reset the controller.
The mode checks the known USB VID/PID and a DrawCore greeting; if it cannot
verify the controller, it refuses to start. It homes, verifies the reported
machine position and zero work offset, lifts to Z0.5, and then asks for local
dry-run confirmation. No browser-controlled arming or raw G-code endpoint exists.
Keep the pen removed until the dry-run results have been reviewed.

The motion profile is derived from the existing
[SVG Plotter T-A4 profile](https://github.com/GWB2025/svg-plotter-ta4/blob/main/plotter_profiles.py):
115200 baud, X positive, Y negative, pen up Z0.5, pen down Z5, drawing F900,
travel F2400, lift F1200 (mm/min). These were recovered from the source; values
and physical behaviour still need confirmation on your particular machine.
The adapter waits for acknowledgement **and** Idle at the expected machine
position for each command rather than assuming accepted equals executed.
This intentionally conservative strategy limits buffering but reduces speed.
No automatic reconnection, re-homing, resume or pen-change functionality.

## Architecture and tests

- `liveplot/engine.py`: finite bounds-checked normalised input, millimetre
  transform, 0.15 mm sample spacing, 5 mm maximum planned drawing segments,
  transactional batches, one writer, sequence/retry checks and bounded queue.
- `liveplot/drivers.py`: simulator and guarded T-A4 protocol adapter.
- `liveplot/server.py`: local HTTP bridge, random pairing token and watchdog.
- `web/`: responsive, dependency-free Pointer Events interface.
- `tests/`: unit, fake-controller, HTTP integration and optional Chromium smoke.

```sh
python3 -m unittest discover -s tests -v
node --check web/app.js
```

Optional browser smoke test:
```sh
python3 -m pip install playwright
python3 -m playwright install chromium
python3 tests/browser_smoke.py
```

GitHub Actions runs automated checks, including the browser smoke test.
The test script demonstrates movement before pen-up, SVG export, an iPhone-sized
viewport and stop/reset. See [VALIDATION.md](VALIDATION.md) for current evidence.

The bridge is not designed for public internet deployment. No handwriting,
pairing key, logs or personal data are committed; nothing is sent to a cloud
service by the application. If the writer disconnects during active motion,
the watchdog stops the stream after 3 seconds of missing heartbeat. On real
hardware feed hold may not immediately stop mechanical motion; remove the pen
and use the physical power switch if required.

## Acknowledgements

Inspired by the general idea of live pen plotting demonstrated by Dan Catt,
not a copy of his software or interface. Gordon Brindle directs the design
and implementation, with assistance from OpenAI's ChatGPT. The T-A4 profile
was cross-checked against Gordon's existing SVG Plotter repository.

## Roadmap

1. Verify iPad Safari and Huion pointer events, paper mapping and simulator latency.
2. Perform pen-removed T-A4 dry-run, including stopping and disconnect trials.
3. Validate real pen lifts, trace a short word on scrap paper and measure lag.
4. Add position calibration and an actual end-to-end latency measurement.
5. Consider buffered GRBL streaming only after conservative motion is validated.
