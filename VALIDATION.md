# v0.1.0 validation — 24 December 2026

- Bottom-up development: engine tests written before the core; driver and HTTP
  tests also introduced first. Confirmed missing-module failures before implementation.
- 32 automated unit and integration tests passing: geometry, bounds, stroke
  state, sequence, duplicate retries, queue pressure, single writer, stop,
  watchdog, SVG, controller command generation, fake GRBL acknowledgement/Idle
  and position checking, worker execution before pen-up, pairing and local HTTP.
- JavaScript syntax check passing.
- Optional browser smoke authored. Attempted locally, but the installed Chromium
  launcher could not find its browser binary. Browser test has not yet run;
  GitHub Actions is configured to install Chromium and execute it.
- No iPad, Huion, Mac-specific or physical USB validation in this environment.
- The hardware mode is a pen-removed dry run only, not a tested physical
  streaming release. Do not use it for unsupervised drawing.
- Known limitations: HTTP on a trusted LAN, one writer, fixed page settings at
  startup, memory-only sessions, no mechanical acceleration model, no guaranteed
  physical pen lift on stops, no reconnect/resume. SVG represents accepted,
  not necessarily executed, stroke geometry. Network round-trip time is not
  end-to-end plotting latency.

# v0.1.1 installer validation — 24 December 2026

- Mac bundle and ZIP integrity checks added: metadata, executable modes,
  allowlisted payload, shell syntax, bundled Python bridge and web assets.
- Cross-platform package runtime check starts the copied bridge in simulator
  mode and verifies its local pairing URL and authenticated status.
- Source ZIP can be assembled on Linux; the app uses the Mac's existing
  Python 3.10+ installation and does not contain a Python runtime.
- macOS-native pkgbuild/expand verification is configured in a GitHub Actions
  workflow. This development host cannot run Apple Installer utilities.
- macOS Finder launch, physical installation, Gatekeeper, Safari/iPad pairing
  and T-A4 control still require on-device testing. Neither installer is
  Developer ID-signed or Apple-notarised.
