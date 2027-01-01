# Cake-cover clip prototype

This is a provisional replacement reconstructed from user photographs. No
third-party model was used as a base; the asset search found no verified exact
match.

## Dimensions and provenance

| Feature | Value | Origin and confidence |
| --- | --- | --- |
| Body length, excluding noses | 68.50 mm | User caliper reading, tile 09; high confidence |
| Outside width of U profile | 17.33 mm | Tile 06; caliper assignment appears consistent with the end view |
| Inside width of U profile | 11.64 mm | Tile 04; provisional interpretation of the internal jaw contacts |
| Long arm height | 22.96 mm | Tile 01; provisional assignment because the contact surfaces are not fully clear |
| Short arm height | 11.10 mm | Tile 08; provisional assignment |
| Tab thickness | 2.0 mm | User-requested design value |
| Nose projection at each end | approximately 1.0 mm | User specification and confirmation that the noses point outward at the ends |
| Other tab, root, nose and rib dimensions | See `scripts/tortenhauben_clip.py` | Photo-derived estimates; low confidence, physical fitting required |

Tile 02 shows 24.86 mm, but its precise contact surfaces and relationship to
the other readings are uncertain; it is not used as a confirmed dimension.
The estimated nose diameter, tab length, gap and position are not measured.
The body length excludes the estimated outward noses, so the resulting overall
model length is 70.50 mm. The user identified the marked feature in tile 00 as
a tab with a small nose at its tip, rather than a continuous nose rail.

## Geometry and print orientation

The clip has an asymmetric U profile, two local end tabs and two transverse
ribs on the long side. Each 2 mm tab has a wider solid root and a small,
outward-facing end nose. The body edges use a 0.35 mm radius; the two upper
end corners of the long wall use a 5 mm radius. The nose tips use a 0.4 mm
radius and their roots a 0.2 mm radius. Three longitudinal 54 mm grooves on
each outer wall are 0.35 mm deep with rounded ends; they leave nominally
2.495 mm of wall. The tab clearances and engagement are not known to fit the
mating cover.

The print and view projects preserve the user's upright 3MF rotation, XY
position, material selection and slicer settings. Their model height on the
plate is approximately 70.50 mm. The small Z translation adjustment places
the updated geometry on the bed. The narrow footprint can reduce stability;
neither this orientation nor the reinforced roots prove strength or adhesion.
A physical fit and load test is necessary.

## Slicer evidence

OrcaSlicer 2.5.3 generated G-code for the revised upright project, but logged
53 `Not precalculated Placeable areas requested` errors during tree-support
generation despite exit code zero. The same error occurs when slicing the
user's original upright project. The G-code and its consumption estimates
are therefore **not verified** and must not be used as evidence of correct
support or print readiness. The previous horizontal slice and its support
image do not apply to this revision.

The preserved project specifies the Anycubic Kobra S1 0.4 mm nozzle, the
second saved filament (Anycubic PLA, turquoise), Textured PEI Plate, 0.16 mm
layers, five walls, 25% infill, random seam, top-surface ironing and automatic
tree supports with 0.16 mm Z distances. The user's saved process identifier is
`0.16mm Standard @Anycubic Kobra S1 0.4 nozzle`; its existence as an installed
system preset could not be confirmed. Inspect and re-slice the upright project
in the intended slicer before printing.

## Test-fit limits

This is a prototype, not a verified replacement. The mating rim and nose
engagement remain unknown. Test the fit by hand and inspect both tab roots
after repeated operation. Do not rely on the clip to secure a loaded cake
cover for transport until fit and strength have been physically tested.
