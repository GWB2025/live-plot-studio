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
