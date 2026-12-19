## Summary
- Closes: N/A (no linked issue was identified)
- Requested via `.github/ISSUE_TEMPLATE/model-request.yml`: no
- What changed: Add the supplied original Sternenbaum plus 80% and 64% height/outer-diameter variants. Preserve the 42 mm x 1.6 mm LED opening, sharp lower edge, and radial wall/star-membrane thickness; the approved local exceptions are the narrower bottom ring and solid tip.

## Source of truth
- Measurements / spec sources used: User-provided 3MF geometry and explicit scale/opening/thickness instructions. The source 3MF has blank designer, copyright and license metadata; no license or redistribution permission is claimed.
- Related docs updated: `README.md`, `catalog.json`, `docs/sternenbaum-sapin.md`, and `docs/sternenbaum-sapin-validation.json`.

## Files changed
- Scripts: `scripts/create_sternenbaum_sapin.py`; regression coverage in `tests/test_sternenbaum_sapin.py`.
- Models: `model-sources/sternenbaum-sapin-source.3mf` (preserved input), `models/sternenbaum-sapin-view.3mf`, `models/sternenbaum-sapin-print.3mf`.
- Docs: `README.md`, `catalog.json`, `docs/sternenbaum-sapin.md`, `docs/sternenbaum-sapin-validation.json`, `.copilot-tracking/pr/pr.md`, and the three `docs/images/sternenbaum-sapin-*.png` preview/support images.

## Validation
- Commands run:
  - `.\.venv\Scripts\python.exe scripts\compact_output.py run --log build\pr-sternenbaum-focused-tests-final.log -- .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_sternenbaum_sapin.py`
  - `.\.venv\Scripts\python.exe scripts\compact_output.py run --log build\pr-sternenbaum-catalog-final.log -- .\.venv\Scripts\python.exe -m printforge verify-catalog .`
  - `git diff origin/main...HEAD --check`
- Results:
  - Focused tests: 5 passed. Catalog verification: 21 models, 39 outputs; passed. Committed diff check: passed.
  - Meshes: all three watertight and winding-consistent, Euler number -20 each, no degenerate faces; the generator rejects non-volume, disconnected, or degenerate results.
  - Bounds / fit notes: 134.83 × 72.00 mm, 107.86 × 57.60 mm, and 86.29 × 46.08 mm; the 42 mm opening remains 1.60 mm deep. All fit the 250 × 250 mm plate without overlap, with 20 mm intended gaps.
  - OrcaSlicer 2.5.2 slice: successful, one plate and 842 layers; about 6 h 13 min, 107.49 g total PLA (55.49 g model and 52.00 g support). The process stores 0.16 mm layers, random seams, top-surface ironing, and enabled tree(auto) supports with 0.16 mm Z distances.
  - G-code star sampling found model extrusion at 10/10 original, 10/10 80%, and 9/9 64% representative points; one 64% point was excluded because its slice crossed four material boundaries. This sampling does not prove every membrane prints.
  - The source h-steel preset is unavailable; the slice used the standard Kobra S1 0.4 mm preset. Orca reported a missing vendor mapping for the named process preset; embedded settings were checked in G-code. Physical LED fit and support removal remain untested.
  - Stringing review of the saved G-code found 33,312 retraction cycles and 33 first-layer support travels longer than 10 mm without a preceding retraction. The nozzle was at 215 °C and the part-cooling fan was off. These are possible contributors, not a confirmed physical cause; filament moisture was not assessed, and no profile or geometry change was made.
  - The 3MF projects do not store a printer-agent setting; Moonraker selection and ACE synchronization are not verified.

## Rendered previews
- [x] Attached at least one rendered preview image for every changed STL/3MF output
- Preview image paths or screenshots:
  - View: `docs/images/sternenbaum-sapin-view-preview.png`
  - Print: `docs/images/sternenbaum-sapin-print-preview.png`
  - [Plate 1 support paths](https://raw.githubusercontent.com/harrybin/3d-printing-models/harrybin-sternenbaum-gruppe/docs/images/sternenbaum-sapin-print-plate-1-supports.png)
  - ![Sternenbaum view project](https://raw.githubusercontent.com/harrybin/3d-printing-models/harrybin-sternenbaum-gruppe/docs/images/sternenbaum-sapin-view-preview.png)
  - ![Sternenbaum print project](https://raw.githubusercontent.com/harrybin/3d-printing-models/harrybin-sternenbaum-gruppe/docs/images/sternenbaum-sapin-print-preview.png)
- Viewer link for unmerged PR models (if applicable): N/A; deliverables are 3MF-only.

## Copilot 3D-model output requirements
- [x] Regenerated outputs from files in `scripts/` instead of hand-editing STL facets
- [x] Listed the exact output paths under `models/`
- [x] Documented any estimate as an estimate and kept fit-critical dimensions sourced
- [x] Included render/slicer evidence for the final geometry (3MF previews for multi-material outputs)
- [x] Summarized any remaining print-risk or test-print follow-up
