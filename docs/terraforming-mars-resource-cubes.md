# Terraforming Mars resource cubes

The user supplied the maximum outside dimensions and color assignments:
value 1 is 7.0 mm in gold; value 5 is 8.0 mm in silver. Both are unmarked
rounded cubes. The user requested more rounded edges and corners; the
0.4 mm radius is a design estimate, not a measured radius.
The radius is approximated by a finely tessellated spherical offset, with the
maximum dimensions unchanged. Actual printed dimensions and appearance require
a physical test; extrusion width, cooling and elephant's foot may affect them.

The single print plate contains one of each cube, flat on the bed. The project
assigns slots 1 and 2 gold and silver display colors, using the Anycubic PLA
profile for both. These are profile assumptions, not confirmation of the
user's actual filament, spool finish or availability.

## Surface finish

The modeled faces are already flat: the top and bottom flats measure 6.2 ×
6.2 mm and 7.2 × 7.2 mm respectively. The curved edges are finely tessellated;
increasing mesh resolution would not improve the sliced flat faces. Each cube
remains face-down: rotating these symmetric cubes would not produce a better
face and a tilted orientation would reduce bed contact.

The process uses five bottom solid layers, a 20 mm/s first layer and 30 mm/s
first-layer infill, plus 40 mm/s top surfaces and 20 mm/s ironing. Top and
bottom surface paths use monotonic patterns. The underside follows the textured
PEI plate and cannot be ironed; actual finish depends on filament, calibration,
bed condition and a physical print. The final G-code contains bottom surface,
top surface and ironing paths; measured surface extrusion speeds are 30 mm/s
on the first layer, 40 mm/s on top and 20 mm/s for ironing.

## Asset and license decision

Searches for rounded board-game resource cubes and Terraforming Mars tokens
found [Terraforming Mars - Resource Tokens](https://www.thingiverse.com/thing:3708193)
by sidoh10, published under CC BY; that license permits modification and
redistribution with attribution. It is an alternative set rather than a
confirmed match for the requested dimensions and rounded cube shapes. The mesh
and its specific design were not used: these simple cubes were generated
independently from the user's dimensions. Repository code and original
geometry are covered by the repository MIT license.

## Slice

OrcaSlicer 2.5.3 sliced the single plate with the embedded Anycubic Kobra S1
0.4 mm nozzle, 0.16 mm Standard process and Anycubic PLA profiles on Textured
PEI. Random seams, top-surface ironing and automatic tree support are enabled.
The slice reports 1 h 46 min 46 s, 2.37 g total filament and 44 color changes;
no support extrusion was found in the G-code. Color changes and purge dominate
this tiny two-color plate, so the real total including machine-side purge can
differ. No physical print has been tested.
The slicer warned that its precise-wall option is ignored for the selected wall
sequence; final physical dimensions are therefore especially worth measuring.

Regenerate both projects with `scripts/terraforming_mars_resource_cubes.py`.
After slicing the print project into `build/resource-cubes-slice/plate_1.gcode`,
run `scripts/finalize_terraforming_mars_resource_cubes.py` to add the slice
metadata and produce the no-support screenshot. Never reuse an earlier slice
after changing the geometry or print settings.
