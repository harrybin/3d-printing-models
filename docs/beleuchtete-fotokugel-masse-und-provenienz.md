# Illuminated photo sphere: dimensions and provenance

## Geometry and image mapping

- The ornament is one continuous hollow sphere with a 90 mm outside diameter.
  The 90 mm size is a design assumption; no target diameter was supplied.
- The final extent is 90 x 90 x 98.4 mm, including the fused hanger loop.
- The inner wall carries a grayscale lithophane centered on both people. The
  mapped front sector spans 110 degrees of longitude and 76 degrees of
  latitude. The outside of the sphere remains smooth.
- Bright pixels map to thinner walls and darker pixels to thicker walls. The
  generator's target range is 0.8-2.2 mm, with a 1.6 mm base wall; the final
  sampled photo produced 0.87-2.11 mm.
- A centered 8.0 mm opening at the top admits a thin LED wire. The opening
  diameter is an explicit assumption because the LED-head and connector sizes
  were not provided. Measure the widest part before relying on the fit.
- The loop is fused to the shell as part of the same mesh; it is not a separate
  printed component.

## Assumptions and limitations

- The delivered project uses an explicitly uncalibrated 0.2 mm hardened-steel
  configuration derived from official 0.25 mm Kobra S1 profiles, not an
  official 0.2 mm preset. Extrusion widths, temperatures, flow and practical
  overhang capability have not been physically calibrated. The available
  subscribed 0.2 mm machine preset lacks matching process/filament presets
  and its provenance is unconfirmed. See the print-validation document.
- White PLA light transmission varies with brand, pigment, wall thickness,
  layer settings, and LED position. The backlit preview is a normalized
  single-wall attenuation simulation, not a physical or material-calibrated
  guarantee. A white-PLA test print is needed to judge actual brightness and
  image contrast.
- Use only cool-running, low-voltage LEDs. Do not use a hot or mains-powered
  light source inside the PLA sphere.
- The 8 mm opening is not confirmed against a particular LED head, cable
  connector, or insulation sleeve. Revise `LED_HOLE_DIAMETER_MM` in the
  generator if a measured component needs more clearance.

## Source and privacy

- The source photograph was supplied for this task and processed locally. The
  original photograph and copies must remain local and are not included in the
  repository. The user authorized publication of the generated 3MFs and
  previews, including recognizable people, in this repository.
- No third-party mesh geometry was downloaded or reused. The custom shell,
  opening, and hanger were generated parametrically.
- A generic asset search considered two references only; neither was used as
  geometry:
  - [Christmas lithophane ball by kubbecc](https://www.thingiverse.com/thing:6387114),
    listed as CC0 1.0.
  - [3D print Christmas lithophane ornament by ItsLitho](https://www.thingiverse.com/thing:4061794),
    listed as CC BY.
- Rights beyond the user's specific publication authorization have not been
  assessed. The authorization does not extend to the original photograph or
  copies of it.
