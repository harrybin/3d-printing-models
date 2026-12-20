# Compact flow-ratio comparison

The earlier five-coupon `flow-ratio-comparison.3mf` is **withdrawn; do not
print it**. Its 46:41 / 2.50 g estimate exceeded the user's limits.

The new local project is
`build/flow-ratio-test/flow-ratio-klein-drei-felder.3mf`, SHA-256
`8961878ee86ffc1341aa180e38d2f17b0377d9dd190cb4065579165443d9996e`.
The German instructions are
`build/flow-ratio-test/ANLEITUNG-KLEIN-DREI-FELDER.txt`. Status: headless slice
and reimport verified; physical adhesion, marking legibility and calibration
remain unverified. No printer was contacted and no GUI was used.

## Method and assessment

The official legacy OrcaSlicer flow calibration uses monotonic top lines and
`new ratio = old ratio * (100 + modifier) / 100`. This deliberately reduced
three-coupon selection uses -5%, 0% and +5%, rather than the full nine-block
first pass. These are coarse comparative values, not a complete calibration.
If an endpoint wins, extend the range; even a middle winner benefits from a
finer comparison. This is not a maximum-volumetric-speed test.

| Edge notches | Modifier | Effective ratio | G-code median top extrusion, mm/mm |
|---:|---:|---:|---:|
| 0 | -5% | 0.931 | 0.00629145 |
| 1 | 0% | 0.980 | 0.00662262 |
| 2 | +5% | 1.029 | 0.00695362 |

The 0.98 baseline is uncalibrated. For example, +5% means
`0.98 * 105 / 100 = 1.029`; this percentage formula must not be confused with
the different additive YOLO method. Each result was measured on 77-82
comparable 0.22 mm wide, 0.08 mm high top-path segments in G-code after
reimport; all three persisted object multipliers and extrusion rates differ.
The approximately 11.4 mm top-path spans include long monotonic lines,
providing a visible comparison area, but visual quality requires a real print.
Evaluate the smoothest closed top surface without gaps or ridges under
oblique light, not the PEI underside. Save a filament profile only after
physical assessment. Results apply only to the tested spool, nozzle, machine
and settings, not automatically to other materials or spools.

## Geometry, slice and privacy

The three 12 x 12 x 0.6 mm bodies were independently generated from boxes and
through-edge notch cuts; no external calibration mesh is included. Zero, one
or two 2 mm wide, 1.2 mm deep side notches distinguish the bodies after brim
removal. First-layer outer-wall G-code contains 5, 11 and 17 segments
respectively, showing the distinguishing notch paths survived slicing.
The bodies are watertight, consistently wound, single-component, contain no
degenerate faces and have no above-bed downward faces. Independent
self-intersection analysis was not performed. The notch count should also be
checked physically; the local instruction sheet includes bed coordinates.

OrcaSlicer 2.5.3 re-sliced the exact sanitized project: 7 layers,
7 min 42 s and 124.48 mm / 0.37 g filament, with no support paths.
Automatic tree support remains enabled. These are slicer estimates; firmware
startup, heating and purge may add real time or material.

The historical baseline used the user's Kobra S1 with a 0.2 mm hardened-steel
nozzle, white Anycubic PLA+, 0.08 mm layers, 0.12 mm first layer, 220 C
nozzle and 55 C textured PEI. The user has since installed a 0.4 mm
hardened-steel nozzle; do not transfer these results to that nozzle. Its
global bed is `High Temp Plate`, but plate 1 overrides
it to `Textured PEI Plate`; both persist after reimport. The 2 mm outer brim
and random seam remain. Each body has three walls, five top and one bottom
layer. Ironing is disabled for this calibration-specific comparison and does
not assess the baseline's ironed finish.

The local source `build/fotokugel-drucktest/ohne-text.3mf` contains private
connection data and must not be overwritten or shared. The user reports that
a local comparison matched 24,272 motion/tool commands and 7,886 support
segments against the actual printed G-code, although the files were not
byte-identical. The new project contains no source mesh or images. Source
connection values, the local home path and private IPv4 ranges were checked
against its contents. Baseline machine code was checked against the installed
Kobra S1 preset, preserving only identical motions with an equal or safer feed;
the bed-temperature placeholder was translated for OrcaSlicer. The startup
command resolves to 55 C bed and 220 C nozzle. Intermediate run directories,
the original project and historical preview files are not audited deliverables.

## Sources

- [Official OrcaSlicer flow-ratio calibration](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/calibration/flow_ratio_calib.md)
- [Official OrcaSlicer calibration guide](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/guides/calibration_guide.md)
