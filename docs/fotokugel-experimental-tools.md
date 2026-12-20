# Experimental photo-sphere tools

These source-only tools do not replace the existing model projects. The
experimental joint has not passed physical fit, retention, support-removal
or print tests and must not be treated as print-ready.

- `scripts/beleuchtete_fotokugel_verbindung.py` adds an internal alignment
  tongue and groove to the experimental 1.2 mm base-wall sphere. Clearances
  are design estimates, not measured fits.
- `scripts/audit_beleuchtete_fotokugel_verbindung.py` samples a straight
  insertion path. It deliberately reports the assembly audit as failed
  because friction retention is unverified; sampled intersections do not
  prove a continuous collision-free sweep.
- `scripts/fotokugel_drucktest.py` and `scripts/flow_ratio_comparison.py`
  are historical, local-only 0.2 mm-nozzle test workflows. The current nozzle
  is 0.4 mm hardened steel; do not use their settings or calibration results
  as verified values for that nozzle. The flow comparison is described in
  `docs/flow-ratio-comparison-notes.md`.

The tests use synthetic geometry and data. Private photographs, derived
models, previews and printer connection data are not included in this change.
