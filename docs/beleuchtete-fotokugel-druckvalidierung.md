# Illuminated photo sphere: print validation

## Status: not verified

The one-piece hollow sphere remains an **experimental candidate, not
print-ready**. Its 0.2 mm hardened-steel settings are uncalibrated; the
selected support threshold leaves nearly all of the sphere unsupported and
its overhangs have not been physically validated. AnycubicSlicerNext also
reports an unresolved exclude-triangle error. A successful CLI exit or a
support-free interior is not proof of a safe or successful print.

## Profile and project

- The delivered files are `models/beleuchtete-fotokugel-view.3mf` and
  `models/beleuchtete-fotokugel-print.3mf`; no standalone STL was created.
- The custom machine, process and filament profiles are derived from the
  official Kobra S1 0.25 mm profiles and explicitly named **uncalibrated**.
  They specify a 0.2 mm hardened-steel nozzle, 0.08 mm layers, 0.12 mm first
  layer, 0.22 mm default/outer widths and 0.24 mm inner/first-layer widths.
  The legacy subscribed `Optimized AK-S1 0.2 nozzle` machine preset has no
  matching process or filament presets and unconfirmed provenance; it was not
  treated as an official or validated profile.
- White PLA uses the underlying profile's temperatures; no hardened-steel
  temperature or flow compensation is claimed. Physical calibration is
  required. The assumed Cool Plate temperature is 35 C.
- Arachne walls avoid the previously reproduced
  `Flow::spacing() produced negative spacing` exception. Random seams, top
  ironing, automatic strong-tree supports, build-plate-only supports, 0.08 mm
  contact gaps and a **15-degree support threshold** are embedded. The support
  threshold and other process overrides are listed in
  `different_settings_to_system[0]`; machine overrides are in `[1]`.
- `host_type=moonraker` survives both slicers' export. No printer connection or
  ACE synchronization was tested.
- Final print-project SHA-256:
  `045f4cf04700340b658929c79e1b98de3e21c656efbe5f7dc119ef6916986bed`.

## Slicing and support investigation

AnycubicSlicerNext 2.0.0.7 and OrcaSlicer each independently opened, sliced
and re-exported the exact final project. Both returned G-code and preserved the
0.2 mm hardened-steel, Arachne, Moonraker and 15-degree settings without the
flow exception. The Anycubic process returned exit code zero but logged
`Unable to create exclude triangles`; Orca did not report this error. The same
Anycubic diagnostic also appeared when slicing a simple control box with the
same prepared profile, so it is not unique to the photo sphere; its cause and
effect remain unresolved.

The comparison used the same 0.2 mm profile and one-piece orientation, with
automatic supports enabled:

| Threshold | Anycubic support observation |
| --- | --- |
| 30 degrees | 43,101 sampled support-path midpoints inside a 42.8 mm radius of the sphere center; support reached Z 85.88 mm. |
| 20 degrees | The first candidate had no sampled interior support, but an independent reslice of that project had 215 interior midpoints and support up to Z 65.56 mm. |
| 15 degrees | Final exact-project reslices in Anycubic and Orca had no sampled support midpoints inside that radius; all identified support paths lay at Z 0.12 mm. |

The radius test is a conservative midpoint probe based on the 45 mm sphere
radius and 2.2 mm maximum target wall, not a proof of clearances for complete
extrusion segments or physical support removal. A 15-degree threshold
effectively suppresses nearly all support, including support that could be
needed for the sphere's underside and inward-closing upper shell.
Anycubic still marked 9,066 extruding segments as overhang walls. No physical
test establishes whether those overhangs will print; inspect the exact
generated paths and validate the print strategy before attempting the full
ornament. Do not silently split the sphere or suppress this risk.

The Anycubic generation slice reported a provisional 9 h 30 m 10 s, 46.34 g
total PLA, 15,535.53 mm filament and 1,229 layer-change markers. Support was
6.019 mm (about 0.018 g, 14.477 mm3), calculated from positive extrusion on
moving support paths and the slicer's mass-to-length ratio. These estimates
are not print approval. The support image derived from that G-code is
`docs/images/beleuchtete-fotokugel-print-plate-1-supports.png`; future slices
can differ and must be inspected separately.

## Mesh and optical checks

- The generated mesh is watertight and consistently wound, with 1,165,688
  faces, no degenerate faces and bounds of 90 x 90 x 98.4 mm.
- Photo-region wall thickness is 0.87-2.11 mm. The simulated backlit preview
  has 0.924 correlation with mapped source luminance; it is not a calibrated
  optical simulation or proof of brightness through physical filament.
- The 8 mm LED opening is an assumption, not a verified connector fit. Use
  only cool-running, low-voltage LEDs and measure their widest part first.
- No physical print, illumination test, actual support-removal test or
  printer/ACE test has been performed. Publication of the generated 3MFs and
  previews was authorized; the original photo and copies must remain local.
