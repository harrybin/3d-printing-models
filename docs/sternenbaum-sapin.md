# Sternenbaum-Sapin group

The group contains the supplied original tree and two shorter variants:

| Variant | Height | Outer diameter | LED opening | Minimum lower shell wall |
|---|---:|---:|---:|---:|
| Original (100%) | 134.83 mm | 72.00 mm | 42.00 mm × 1.60 mm insertion depth | 1.443 mm |
| Short (80%) | 107.86 mm | 57.60 mm | 42.00 mm × 1.60 mm insertion depth | 1.443 mm |
| Shortest (64%) | 86.29 mm | 46.08 mm | 42.00 mm × 1.60 mm insertion depth | 1.443 mm |

The height and overall outer diameter follow the requested 100%, 80% and 64%
scales. The original sharp lower edge is retained without adding a fillet.
The Ø42 mm opening remains unchanged through 1.60 mm. Scaling preserves the
original radial wall and star-membrane thickness rather than shrinking it.
The approved exceptions are the narrower bottom ring around the unchanged
opening and a locally solid tip starting at the equivalent of 127.8 mm in the
source. At 0.5 mm above the bed, the radial ring widths are approximately
14.87, 7.70 and 1.96 mm respectively.

Comparison of the exported meshes at one-degree intervals and 1 mm source-height
steps from 2 through 127 mm found no mismatched radial boundary counts.
Four-boundary detail sections showed a maximum radial interval deviation of
0.024 mm at 80% and 0.051 mm at 64%; this is not exact preservation at every
detail. At a corresponding star point the measured radial membrane thicknesses
are 0.4632, 0.4633 and 0.4633 mm. The three trees fit the 250 × 250 mm bed
without overlap; each exported mesh is watertight and one connected component.

The untouched input is
[`model-sources/sternenbaum-sapin-source.3mf`](../model-sources/sternenbaum-sapin-source.3mf).
Its designer, copyright and license metadata are blank, so no license or
redistribution permission is claimed for the source design.

The print and view projects store the Anycubic Kobra S1 0.4 mm nozzle, white
Anycubic PLA, Cool Plate at 35 °C, 0.16 mm layers, random seams, top-surface
ironing and enabled tree(auto) supports with 0.16 mm top/bottom Z distances.
OrcaSlicer 2.5.2 successfully sliced all three objects on one plate (842
layers): about 6 h 13 min, 107.49 g total filament, including 52.00 g support
(17,435 mm / 41,936 mm³) and 55.49 g model material. No construction change
was made to reduce supports. The
support-path image is
[here](images/sternenbaum-sapin-print-plate-1-supports.png).

The G-code has model extrusion over 10 of 10 sampled original star-membrane
points, 10 of 10 on the 80% tree and 9 of 9 on the 64% tree. A tenth 64%
point was excluded because its slice crossed four material boundaries. This
sampling is not proof that every membrane is printed. The slice used a 0.4 mm
nozzle, 0.42 mm outer line width, classic wall generator and thin-wall
detection disabled, with the embedded process values confirmed in G-code.
The isolated Orca data directory reported a missing vendor mapping for the
named process preset. The
source h-steel preset is not installed; the project uses the standard Kobra S1
0.4 mm preset. AnycubicSlicerNext 2.0.0.7 had previously crashed before
producing G-code. Physical LED fit and support removal have not been tested;
the model is not declared print-ready.

See [`sternenbaum-sapin-validation.json`](sternenbaum-sapin-validation.json)
for the print-project hash, mesh measurements, stored settings and slice details.

Previews: [view project](images/sternenbaum-sapin-view-preview.png) ·
[print project](images/sternenbaum-sapin-print-preview.png) ·
[plate 1 support paths](images/sternenbaum-sapin-print-plate-1-supports.png)
