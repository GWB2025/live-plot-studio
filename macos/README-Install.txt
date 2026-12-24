LIVE PLOT STUDIO 0.1.1 — macOS installer (source-based)

This ZIP contains an application bundle and an interactive install script
for Apple silicon and Intel Macs. It uses the Mac's existing Python 3.10+
installation; it does not contain a Python runtime or require pip packages
for simulation. This package is unsigned and not Apple-notarised.

1. Extract the entire ZIP in Finder.
2. Close any previous Live Plot Studio session and export your work.
3. Double-click Install-Live-Plot-Studio.command, then confirm the destination.
   It installs to /Applications if writable, otherwise ~/Applications.
   Alternatively, drag Live Plot Studio.app to Applications manually.
4. Open Live Plot Studio from Applications. Terminal displays a question
   about enabling iPad pairing via your trusted private Wi-Fi.
5. Answer y for iPad pairing, or press Return for Mac-only simulation.
   The Mac browser opens automatically. The iPad pairing link appears in
   Terminal. Keep the window open; Control-C stops the server.
6. Draw using Apple Pencil, stylus or mouse. Export SVG before stopping.

If macOS refuses to run an unsigned app, review its origin and the software
with care. Do not disable Gatekeeper or other security protections. If you
prefer to inspect the source and run it directly, see the GitHub user guide.

EXPERIMENTAL T-A4: normal app startup is simulator-only and never opens USB.
The separately documented, pen-removed source-mode commissioning procedure
requires pyserial and the two local confirmations. Hardware has not been
physically validated. No unsupervised motion.

https://github.com/GWB2025/live-plot-studio
