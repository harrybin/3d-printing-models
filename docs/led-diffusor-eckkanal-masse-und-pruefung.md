# LED Corner Diffuser Channel

## Requirements and construction

- One-piece white PLA profile; the diffuser face and mounting body are the same
  part. No separate cover.
- Four 220 mm segments form an 880 mm usable run. The profile body remains
  within the 250 x 250 mm build plate with its connector.
- The strip is 11 x 3 mm including its rubber coating and is loaded from the
  wall-facing rear side, not fed along the channel length.
- The rear-wall and shelf adhesive lands meet at a right angle. The diffuser
  face points down and outward at 45 degrees.
- The 0.8 mm diffuser face remains flush across segment joints; connector
  features do not enter or overlap the optical face.
- Each joint uses a pair of 45-degree triangular keys recessed into the opaque
  perimeter, outside the 11.6 mm LED aperture. The keys have 12 mm axial
  engagement, 1.8 mm section depth, 2.55 mm base width and 0.18 mm nominal
  socket clearance. Each male key has about 2.29 mm^2 cross-sectional area.
  Their sockets open only at the axial segment end; the wall-side loading path
  and visible diffuser surface remain uninterrupted.
- This is a guided alignment/shear joint, not a snap latch. Axial separation
  during handling is not positively locked; once installed, the channel's
  specified adhesive mounting restrains the segments. No strength or retention
  claim is made without a physical test.

## Dimensions and fit

The initial 13 x 13 mm envelope was enlarged to 16.5 x 16.5 mm to fit the
rubber-coated strip, diffuser wall and FDM clearances. The CAD diffuser wall is
0.8 mm. The LED seat is nominally 11.64 x 3.20 mm, giving about 0.32 mm side
clearance per side and 0.20 mm depth clearance. The 11 x 3 mm strip envelope
is checked against the channel in CAD; real rubber and printer tolerances are
not represented.

The rear entry mouth is 10.5 mm high, with a 9.6 mm retaining throat, 1.6 mm
inlet depth and 1.2 mm throat depth. The integrated lips are intended to retain
the strip after rear insertion. Insertion force, actual fit and retention have
not been physically tested.

With a 0.4 mm nozzle, a 0.6 mm white-PLA wall might print as a widened single
line but is not established as two reliable 0.4 mm lines. The design keeps the
0.8 mm diffuser wall as a nominal two-line target. Light transmission,
diffusion uniformity, hotspots and LED temperature have not been tested.

## Reusable assets and licensing

Searches covered 45-degree LED corner channels, side-loaded snap-in channels
and licensed parametric LED-channel templates.

| Candidate | Source and license | Decision |
| --- | --- | --- |
| LED Channel System V3, Drew Moseley | [Repository](https://github.com/drewmoseley/led-channel-system), [MIT license](https://raw.githubusercontent.com/drewmoseley/led-channel-system/main/LICENSE); OpenSCAD straight profile with a separate slide-in diffuser | Reference only; its profile and separate diffuser do not match the requested geometry. |
| LED Mount and Diffuser, 45Deg, Dcchillin46 | [Thingiverse](https://www.thingiverse.com/thing:6935525), CC BY-NC-SA | Reference only; its non-commercial terms are incompatible with reuse here, and it uses a separate cover. |

Decision: rebuild as original parametric geometry in this MIT-licensed
repository. No third-party mesh or source geometry was incorporated.

## Validation and remaining risks

- The generator produces only `models/led-diffusor-eckkanal-print.3mf` and
  `models/led-diffusor-eckkanal-view.3mf`; segment meshes are objects in those
  projects, not standalone STL files.
- The four 220 mm pitch segments provide 880 mm nominal run. The connector
  increases the longest segment to 232 mm, below the 250 mm bed length.
- Every segment must validate as watertight, winding-consistent, one connected
  body with Euler number 2. Each of the three connector insertion paths is
  checked in 1 mm increments through the full 12 mm engagement; the final
  joint must have no measured interference.
- The print project uses Anycubic Kobra S1, 0.4 mm nozzle, standard white PLA,
  Cool Plate at 35 °C (initial and other layers), 0.16 mm layers, random seam,
  top-surface ironing, no brim, and enabled tree(auto) supports with 0.16 mm
  top/bottom Z distance. The installed Anycubic PLA profile supports this plate
  and temperature. The matching Cool Plate 35 °C no-brim slice completed in
  8,426 s using 59.77 g PLA and 0.00 g support. OrcaSlicer emitted a warning
  that the precise-wall option is ignored for the selected wall sequence; no
  bed-adhesion warning was found. Slicer success does not guarantee adhesion:
  the 232 mm segments are long and slender despite their broad first-layer
  contact areas. Plate cleanliness, first-layer calibration, drafts and
  warping remain practical risks.
- The LED seat clearance, connector fit, adhesive lands and diffuser seams are
  CAD checks only. Print a short fit sample before mounting. Axial retention
  under handling, key wear, adhesive behavior, optical performance and
  LED heat remain untested.
- The connector/load-path drawing is
  `docs/images/led-diffusor-eckkanal-connector-load-path-review.png`. Its
  stronger broad lap/shoulder is a concept only, not modeled or approved.
