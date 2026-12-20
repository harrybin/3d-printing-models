# AGENTS

## Engine/catalog ownership

This repository is `harrybin/3d-printing-models`: model generators, reference
assets, outputs, model docs and model-specific tests belong here. The reusable
engine is `harrybin/3d-printing` and is pinned in `requirements.txt`.

Before model work, install `requirements.txt` into `.venv` and run
`.\.venv\Scripts\python.exe -m printforge bootstrap .`. This creates ignored
engine scripts, skills, Canvas extension, MCP template and setup docs at the
legacy paths used below. Never commit or edit these generated engine files.
Change them in the engine repository, publish a version, then update the pin and
bootstrap again. Bootstrap refuses to overwrite locally modified engine files.
The rules below apply to catalog-owned files. Keep `catalog.json`'s model/output
inventory current; run `python -m printforge verify-catalog .` after catalog
changes. Use `--migration` only when checking the original migration baseline.

This repository contains parametric STL generation workflows for FDM printing on the Anycubic Kobra S1 Combo + ACE Pro.

## First Steps

1. Read [README.md](README.md) for project context and the image-to-STL workflow.
2. Use Python in the local virtual environment under `.venv`.
3. Treat scripts in `scripts/` as source of truth; regenerate STL files in `models/` instead of hand-editing mesh files.
4. Before building any new nontrivial object from scratch, run the reusable-asset
   and license search from `research-reusable-3d-assets`, including searches for
   similar functional or stylistic templates when no exact model is expected.
5. Route technical/fit geometry to Python, organic/visual geometry to the controlled
   Blender workflow, and every final print job through OrcaSlicer when available.
6. When an organic/visual region has no usable licensed asset, ask once (per
   `local-3d-genai-meshgen`) whether local image-to-3D models should generate a
   seed mesh; install them only after approval with the hardware tier proposed by
   `scripts\genai_hw_probe.py`. If declined or unsuitable, continue with Gemini
   subagents (`gemini-4-argon`, `gemini-3.8-flash`) for image analysis and
   Blender/build123d code drafts.

## Build And Validation Commands

### Bounded tool output

Use `scripts\compact_output.py` for verbose commands and log inspection. Keep
complete logs under `build\`; return only bounded summaries to the agent:

- Run tests/builds: `.\.venv\Scripts\python.exe scripts\compact_output.py run --log build\tests.log -- .\.venv\Scripts\python.exe -m unittest discover -s tests`
- Inspect logs: `.\.venv\Scripts\python.exe scripts\compact_output.py log build\tests.log`
- Inspect Orca projects: `.\.venv\Scripts\python.exe scripts\compact_output.py project models\ghouls-grip-print.3mf`

The runner preserves the command exit code. Summaries are heuristic, not proof
of success; read targeted full-log ranges for failures, unknown warnings or
omitted diagnostic kinds. Never replace error evidence with a success-shaped
summary. Do not pipe output to an arbitrary first-N-lines cutoff.
For source/docs, use targeted searches and line ranges instead of full reads or
overlapping rereads. Use `git diff --stat` first, then only relevant hunks.
Do not print whole 3MF XML, G-code, environment dumps or archive member lists.
These helpers need no additional packages and do not change model geometry.

### Batch model changes before the final quality phase

When several requested tasks change model geometry or assembly objects, complete
all related source changes first. Then optimize the combined result and run the
final mesh/mechanism validation, slicing, metadata updates and presentation
renders as one consolidated quality phase, rather than repeating this expensive
pipeline after each task. During construction, use only targeted, inexpensive
checks needed to catch defects or choose the next geometry change. Re-run final
checks only when subsequent changes invalidate their evidence; never deliver
stale slices or previews.

- **Cache base meshes across motion sweeps (`build_scene_at`) and parallelize C++ booleans (`ThreadPoolExecutor`):** Never rebuild CAD/boolean/voxel source meshes for every pose angle (`18°..78°`). Build or load each unique part mesh once per process (`@lru_cache`), then apply only `4x4` rigid-body transforms per pose and pre-filter candidate pairs by axis-aligned bounding-box (`bounds`) overlap before invoking `trimesh.boolean.intersection(..., engine="manifold")`. Because `manifold3d` and voxel operations release the Python GIL, use `concurrent.futures.ThreadPoolExecutor` across the 5 fingers in `skeleton_hand.assemble()`, across the 61 motion poses (`18°..78°`), and across the 61 insertion steps in `verify_ghouls_grip_candy.py` / `audit_ghouls_grip_assembly.py` to parallelize across CPU cores while sharing `@lru_cache` meshes without pickling overhead.
- **Use `--quick` mode during iterative tuning:** During parameter sweeps and geometry adjustments, run `verify_ghouls_grip_candy.py --quick` (7 key poses and 5 insertion steps) or direct numpy/vertex clearance probes. Run the full `61`-pose × `61`-step verification (`verify_ghouls_grip_candy.py`, `audit_ghouls_grip_assembly.py`, `verify_ghouls_grip_mechanics.py`) once after the geometry is finalized.
- **Run final verification suites and post-slice renders in parallel:** Once `models/ghouls-grip-print.3mf` and `models/ghouls-grip-view.3mf` are generated, run the four independent verification suites (`unittest discover -s tests`, `verify_ghouls_grip_candy.py`, `audit_ghouls_grip_assembly.py`, `verify_ghouls_grip_mechanics.py`) concurrently. Likewise, defer `slice_ghouls_grip.ps1` to the end and then run `update_ghouls_grip_slice_metadata.py`, `render_ghouls_grip.py`, `render_ghouls_grip_print_projects.py`, and `render_ghouls_grip_supports.py` in parallel.
- **Fast-path discovery, support-free slot orientation, and single-slice discipline:**
  - Read only the target generator, changed instructions, and directly relevant `docs/` measurement files; never scan unrelated `scripts/*.py` models or run whole-repository inventories, and always re-check edited measurement/instruction docs instead of blindly trusting memory. Stop immediately and report if a runtime permission block prevents writing or executing a required file instead of retrying denied commands.
  - When consecutive user messages refine fit parameters or add/adjust model variants, collect and implement all pending geometry and variant changes together in one script update before entering the validation phase. Use fast analytic/mesh checks (`watertight`, `euler_number`, volume probes, `mesh_tool.py overhang`) while iterating, rerun only checks invalidated by a scoped geometry edit, and reserve full-plate 3MF packaging, OrcaSlicer CLI slicing, catalog verification, and presentation rendering for one consolidated final pass.
  - In OrcaSlicer `tree(auto)` (`enable_support=1`), `TreeSupport` cantilever detection flags internal closing bridges inside bottom-open tunnels wider than `~2.7 mm` (`tree_support_branch_diameter + 2 * support_object_xy_distance`) even when internal gothic roof angles exceed `70°`. For channels, clips, or housings with a longitudinal slot/recess on one flat face and a closed opposite face, orient the closed face on `Z = 0` (with `>= 45°` outer bevels) and the slotted/recessed face upward (`+Z`, flattened via `ironing_type=top`) so cavities have no closing ceiling during printing (`0.00 g` support on first slice). When an internal roof cannot be avoided, validate support behavior once on a short (`~30 mm`) section and run `mesh_tool.py overhang` before invoking a full-plate OrcaSlicer CLI slice + render pass.

- Create environment:
  - `python -m venv .venv`
  - `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`
- Regenerate clip model:
  - `.\.venv\Scripts\python.exe scripts\lineal_clip_kappe.py`
- Build a reference image index:
  - `.\.venv\Scripts\python.exe scripts\make_contact_sheet.py model-sources`
- Inspect, validate or edit an existing STL:
  - `.\.venv\Scripts\python.exe scripts\mesh_tool.py validate models\<part>.stl`
  - `.\.venv\Scripts\python.exe scripts\mesh_tool.py overhang models\<part>.stl`
- The generator already prints validation stats (facets, bounds, extents, watertight, winding consistency, Euler number, degenerate faces).

Model regression tests live under `tests/`. Run them after engine bootstrap;
the known pre-migration plate-layout failure is documented in
`docs/repository-migration.md` and must not be hidden by skipping the test.

## Pull Request Output

- For work that starts from `.github/ISSUE_TEMPLATE/model-request.yml`, fill out `.github/pull_request_template.md`.
- PRs for 3D-model work must list the exact script/model/doc paths changed, the validation commands/results, and any remaining fit-risk.
- Include the source/license decision, Blender roundtrip evidence when used, and the
  OrcaSlicer version, profiles, print time, material estimate, warnings, and status.
- When geometry or delivered outputs change, attach rendered preview images for the final STL/3MF (or slicer previews for multi-material 3MF output) and reference them in the PR description.

## Final model image in chat (mandatory)

- Whenever a model is created or its delivered geometry changes, render the exact final STL/3MF and show that image inline in the final chat response. Do not stop at opening the STL canvas, describing the model, or reporting a file path: a canvas preview is not a chat image.
- For multi-material or multi-color 3MF, show a rendered or slicer preview that makes the final color/material regions visible. For multiple delivered parts, include a view that shows their final arrangement.
- Keep the final presentation render separate from temporary analysis/reference renders. Do not delete it before it has been displayed in chat; temporary renders may be cleaned up afterward.
- Use the platform's image attachment/inline-image mechanism. If the current interface cannot embed the image, state that limitation explicitly and provide the rendered image path as a fallback rather than implying that the canvas preview was posted in chat.

## 3MF project and support screenshots

- For every delivered `models/<stem>.3mf`, render a complete-project preview at
  `docs/images/<stem>-preview.png`. The preview must show the full project and
  preserve visible material/color regions for multi-material projects.
- After a successful OrcaSlicer slice, render one support-path screenshot for
  every sliced plate at `docs/images/<stem>-plate-<n>-supports.png`. Derive
  these images from that plate's actual G-code; show an explicit no-support
  result when the slice contains no support extrusion. Never fabricate support
  paths or screenshots when the plate was not sliced.
- Keep the screenshot names beside the project stem so both the STL Canvas
  extension and Web viewer can resolve the same images. The viewers expose a
  project-preview button and per-plate support-preview buttons, including in
  the expandable per-plate print details. Missing images must hide the action
  or leave it disabled with an explanation.
- `web/scripts/sync-models.mjs` must copy the preview/support sidecars into the
  static web build. Keep the final screenshots in `docs/images/` as committed
  deliverables.

## Architecture Boundaries

- `scripts/`: parametric geometry definitions, boolean operations, reference-image tooling (`make_contact_sheet.py`) and the shared mesh CLI (`mesh_tool.py`).
- `models/`: generated 3MF deliverables (`models/<stem>-print.3mf` and `models/<stem>-view.3mf` by default; legacy ASCII STL files are retained only for untouched older models or when explicitly requested).
- `.github/skills/`: task-specialized behavior used by agents for STL/3MF creation, editing, and validation.
- `.blend` files may preserve organic modeling sources, but Python scripts and
  measurement docs remain authoritative for fit-critical geometry.

If behavior around print constraints, validation policy, or coordinate targeting changes, update both script logic and the relevant skill file so they stay aligned.

## Project Conventions

- Write all repository-owned descriptions and documentation in English, including
  model docs, catalog descriptions, explanatory comments/docstrings, and labels
  generated by catalog-owned scripts. Preserve technical identifiers, filenames,
  user/source quotations, third-party notices, and legal text verbatim.
- Units are millimeters.
- Printer bed target is 250 mm x 250 mm.
- Coordinate convention supports both:
  - center-origin target `(0, 0)`
  - corner-origin target `(125, 125)`
- When convention is not explicitly provided, prefer auto-detection (negative XY implies center-origin; otherwise corner-origin).
- For fit-critical features, keep clearances explicit and parameterized (example: `PRESS_CLEAR` in `scripts/lineal_clip_kappe.py`).
- For mesh booleans, use the manifold engine and keep output watertight.
- Never hand-write STL facets or manual vertex/triangle lists for complex objects.
  Generate technical geometry through the Python libraries in `requirements.txt`
  (build123d for engineering solids, trimesh + manifold3d for CSG/repair/export,
  vedo for render checks, opencv for reference comparison); route approved organic
  geometry through `blender-assisted-modeling`.
- Blender is allowed for organic, sculptural, relief, and visually complex regions.
  It must not freely alter measured datums, bores, fits, interfaces, or keyed joints.
  Validate every Blender export independently with the repo tools.
- Whenever a region should read as realistic, photorealistic, organic or sculptural
  (ornaments, creatures, skulls, foliage, drapery), do not keep stacking Python
  primitives. Switch to Blender for that region and first search online for a
  license-compatible motif, scan or asset that comes close to the target, then adapt
  it instead of approximating it from scratch. Record source, author and license per
  `research-reusable-3d-assets`.
- Ornaments do not have to be purely raised. Recessed/engraved relief is allowed
  wherever the remaining wall thickness and stability still satisfy the part's
  structural requirement. Whichever direction is used, the decorated part must be
  sliced against a matched undecorated control with automatic support enabled, and
  it must not increase support paths or support extrusion.
- Prefer the official Blender Lab MCP integration, bind it only to localhost, save a
  `.blend` checkpoint before agent-controlled changes, and treat arbitrary Blender
  Python execution as trusted local code execution.
- Use the versioned `.vscode/mcp.json` template and `docs/mcp-setup.md`; keep
  executable paths, downloaded servers, add-ons, secrets, and personal profiles out
  of Git.
- Before original modeling, always search for exact or similar adaptable 3D assets
  with a clear license. Record source, author, license,
  modification/redistribution rights, and attribution. Never use unclear or
  no-derivatives assets as an editable base.
- Never invent a fit-critical dimension. Every such number is user-measured, taken from a cited published spec, or explicitly flagged as an estimate needing a test print; record origin, source and confidence in the `docs/` measurement doc (see `research-part-specs`).
- Print-orientation rotations go into a new file or the slicer. Never overwrite a generator's `models/` output with a rotated copy - that desyncs the mesh from its parametric source.
- Every delivered print plate must be sliced in OrcaSlicer with the intended Kobra
  S1/nozzle/process/filament profiles when OrcaSlicer is available. Record print
  time and material only from a successful slice.
- Generated OrcaSlicer 3MF projects MUST always use layer height `<= 0.16 mm`
  (`layer_height=0.16` default), random seam placement (`seam_position=random` /
  UI **"Seam position: Random"**), ironing on all top surfaces (`ironing_type=top`,
  which is the exact internal OrcaSlicer / AnycubicSlicerNext enum for UI
  **"Ironing: All top surfaces"** — never use `"all"` or
  `"all solid"`, which are invalid and disable ironing), and enabled automatic
  tree supports (`enable_support=1`, `support_type=tree(auto)`) with a 1-layer Z
  contact distance (`support_top_z_distance=0.16`,
  `support_bottom_z_distance=0.16`, matching `layer_height`) for easy support
  removal after printing, unless a documented part-specific reason requires an
  exception. Support stays on so that a zero-support slice is proven geometry,
  never a disabled setting.
- **3MF `Metadata/project_settings.config` persistence rule (GUI & CLI parity):**
  In OrcaSlicer / AnycubicSlicerNext 3MF archives, `different_settings_to_system`
  is an array ordered `[process_overrides, machine_overrides, filament_1_overrides, ...]`.
  Every custom process setting (`seam_position`, `ironing_type`, `layer_height`,
  `wall_loops`, `enable_support`, `support_type`, etc.) **MUST** be listed in
  `different_settings_to_system[0]` (semicolon-separated) in addition to setting
  its key-value pair in `Metadata/project_settings.config`. Leaving
  `different_settings_to_system[0]` empty (or placing process keys in index `1`)
  causes GUI slicers to discard the project's process overrides and revert to
  system defaults (`seam_position=aligned`, `ironing_type=no ironing`). When
  exporting via `orca-slicer.exe --export-3mf`, also normalize
  `"version": "2.0.0.3"`, `"print_settings_id": "0.16mm Standard @Anycubic Kobra S1 0.4 nozzle"`,
  `Application = BambuStudio-2.0.0.3` in `3D/3dmodel.model`, and strip newer
  OrcaSlicer-only keys not recognized by AnycubicSlicerNext `2.0.0.3` so the 3MF
  loads without version warnings or dropped settings.
- **Minimal 3MF-only deliverable policy (`<stem>-view.3mf` + `<stem>-print.3mf` only):**
  Default model deliverables are **exclusively** the two 3MF files
  `models/<stem>-view.3mf` (assembled presentation / multi-state view) and
  `models/<stem>-print.3mf` (complete print BOM with Kobra S1 machine profile,
  filament mapping, and process overrides). Do **not** generate or retain
  standalone `models/*.stl` exports, per-variant STLs, STL fit coupons, or extra
  3MF projects unless explicitly requested by the user or briefly required as a
  temporary build intermediate (which must be cleaned up before finishing).
  Validate mesh manifoldness, overhangs, and clearances directly in memory (or on
  the 3MF meshes) during generation, keep `catalog.json` `outputs` restricted to
  `models/<stem>-print.3mf` and `models/<stem>-view.3mf`, and keep only the
  directly required preview/support screenshots under `docs/images/` without
  touching unrelated files. Group parts of each material/color together and use
  multiple plates as needed instead of splitting the project into per-material
  files.
- Prefer separately printed, keyed color bodies over purge-heavy in-place
  multicolor when assembly, strength, and appearance remain acceptable.
- Design connections between parts to be visually concealed wherever feasible,
  including fasteners and joining features; minimize unavoidable seams.
  Use a visible connection only when a concealed one is not feasible, explain
  why, and seek user approval before changing the intended appearance.
- Standard 3D-printing filament used as raw hinge/retainer wire is always
  `1.75 mm ± 0.02 mm` in diameter (`1.73–1.77 mm`). Because multi-wall (especially
  5-wall / 100%-infill) FDM parts shrink inner hole perimeters inward by `0.3–0.5 mm`
  in diameter, size any bore or cross-hole that must accept `1.75 mm` filament at
  `Ø 2.20–2.30 mm` (`r = 1.10–1.15 mm` in CAD), never `Ø 1.90 mm`. Furthermore,
  raw `1.75 mm` filament cannot be bent like a metal cotter pin and a
  short (`~5 mm`) straight filament piece in a small rotating shaft (`<= Ø 4 mm`)
  will work itself loose; use an integral split snap-clip, matching the
  reversible split-pin joints) instead of a short filament cross-pin on small
  journals and transfer gears.
- Material-separated parts must be physically assemblable after printing. Define
  and verify an insertion direction, assembly order, reachable retaining feature
  and collision-free insertion sweep for every cross-material joint. A static
  master render is not proof: reject any part that reaches its final pose only by
  passing through another solid, and split integral cross-material shafts/gears
  into keyed couplings where necessary.
- Detect Blender, Blender MCP, and OrcaSlicer before relying on them. If a tool is
  missing, ask whether the user wants it installed or enabled. If declined,
  continue with repo-native tools and label unavailable validation explicitly.
- Local image-to-3D models (TRELLIS.2/Pixal3D via ComfyUI) are optional. Install
  them only outside the git checkout via `scripts\genai_local_setup.py` after
  approval, use only the MIT catalog in `scripts\genai_catalog.py` (Hunyuan3D is
  excluded in the EU/UK/KR), and treat generated meshes as organic seeds: post-
  process with `scripts\genai_mesh_postprocess.py`, validate, record provenance,
  and never derive fit-critical geometry from them.
- OrcaSlicer has an official CLI but no project-approved first-party MCP entry. Keep
  the repository's OrcaSlicer MCP template disabled unless a specific third-party
  server has been audited and explicitly enabled.
- For engineering shapes (countersinks, bosses, ribs, hulled contours), prefer **build123d** for the solid and re-export through trimesh (round vertices to 0.001 mm, merge, dedupe faces) to guarantee a watertight ASCII STL.
- When recreating parts from photos/videos, run the render-and-compare loop (vedo offscreen renders vs. reference frames) before declaring the model done; see `.github/skills/stl-from-image-measurements/SKILL.md`.
- Before reading reference photos, build a numbered contact sheet with `python scripts/make_contact_sheet.py <image folder>` and open only the tiles that show the feature in question. Commit the sheet as `<image folder>/_index.png` and cite tile numbers in the measurement doc.
- When a model is finished, delete its raw reference photos and temporary analysis renderings after the final presentation render has been shown in chat. Keep the final presentation render as needed for the deliverable/PR, and keep only the contact sheet(s), renamed after the model, in `model-sources/archiv/` (e.g. `duschscharnier_ersatz-referenzfotos-index.png`); record the tile-to-file legend in `model-sources/archiv/README.md`.

## Realism And Mechanism Proof

- For anatomical, skeletal, creature, historical-artifact or other complex organic forms, search for a license-compatible scan or reference mesh before approximating the shape with primitives. Preserve attribution and license metadata in `docs/`; cache only the smallest reproducible derivative needed by the generator.
- Treat a reference mesh as shape evidence, not as a finished printable mechanism. Re-rig, segment, thicken, fuse and add sockets/flexures parametrically while preserving the recognizable source anatomy.
- Separate visual and mechanical reconstruction: organic parts may reuse researched meshes, while pivots, rails, latches, stops and clearances must come from explicit dimensions and equations.
- A moving assembly is not complete after static mesh validation. Sample the full motion range, solve every pivot analytically, and run manifold intersection-volume checks against fixed parts and adjacent moving parts. Record a PASS/FAIL report under `docs/`.
- For every multi-part mechanism, run the "Mechanism and assembly audit" from `reversible-fdm-joints`: BOM-vs-scene completeness, all-pairs collision sweep (not a whitelist), fit clearances including print inaccuracy, gear backlash, positive pin/snap retention, and insertion sweeps for the full assembly order.
- Verify both end states: the deployed state must clear the enclosure and lid; the retracted state must fit wholly inside the usable cavity with explicit minimum margins. Render both states.
- Replace any solid tray, bridge or decorative body that crosses the swept volume with an open yoke/frame or another structurally bounded rebuild; never hide a collision in the closed render.
- Put hinges on the physically correct edge and verify their rotation axis against the reference image before detailing the shell.
- Keep assembly and manufacturing separate: the `-view.3mf` is the assembled
  presentation model, never a print layout. For mechanisms, include a plate for
  each meaningful assembly state in the view project.
- The single complex-project `-print.3mf` must contain the complete BOM, the
  Anycubic Kobra S1 0.4 mm machine profile, explicit Cool Plate selection at
  35 °C (initial and other layers),
  each matching filament/spool profile and object-to-filament mapping, plus
  object-specific overrides for walls, infill, supports, speeds or brim where
  function differs. Neutral geometry-only 3MF files do not satisfy this
  requirement. Use standard white PLA unless explicitly requested otherwise.
- Do not split a complex project's print BOM into separate material/color
  projects. Group parts with the same material and color on shared plates when
  they fit safely; use additional internal plates for bed size, orientation,
  supports or print-risk isolation.
- For ornate reference designs, use real raised/recessed geometry (scrolls, tracery, leaves, ribs, cartouches), not a few generic arches or a texture. Validate minimum stroke and relief depth for the nozzle. Raised and engraved relief may be mixed; engraving requires enough remaining wall thickness to stay structurally sound.

## Common Pitfalls

- `manifold3d` must be installed, or boolean operations fail.
- `shapely` and `rtree` are **not** installed, so `mesh.contains()` and `section().to_planar()` raise. Verify feature placement with a boolean volume probe against a small box instead.
- OCCT exports (build123d) are often not watertight until the trimesh repair re-export runs; tangential knife-edge contours cause non-manifold edges and must be fixed by overlapping solids in the source geometry.
- `make_hull` of two circles produces straight tangent segments and is the wrong way to build teardrop/egg contours; use tangent flank arcs (see `create-ascii-stl`).
- Internal ledges must be sketched on the plane they sit on and extruded upwards; sketching them in a side plane hides them mid-cavity and looks like a missing feature.
- `pymeshfix` deletes geometry on thin-walled multi-chamber parts; do not use it.
- Slicer auto-repair is not a source fix. Return to Python or Blender, repair the
  source geometry, re-export, and revalidate.
- PATH absence alone does not prove Blender or OrcaSlicer is uninstalled; inspect
  common install locations or ask for the executable path.
- Editing `models/*.stl` directly can desync files from their parametric source script.
- Fit tweaks should be made in script parameters, then regenerated and revalidated.
- User-edited measurement docs under `docs/` are authoritative; re-read them before every geometry change.
- When the user reports a defect that the mesh probes contradict, check **which file they are actually looking at**. This repo is used through git worktrees, so `D:\harrybin\3d-printing\models\*.stl` (the main checkout) can hold a stale working copy while the session worktree is current. Compare `mtime`, facet count, bounds and `euler_number` of both paths before changing any geometry.
- `euler_number` is a cheap hole detector: a closed part with N through-bores has `2 - 2*N`. An unexpectedly lower value means an extra through-hole, for example a missing floor.

## Key References

- Project overview and workflow: [README.md](README.md)
- Clip generator implementation: [scripts/lineal_clip_kappe.py](scripts/lineal_clip_kappe.py)
- Shared mesh CLI: [scripts/mesh_tool.py](scripts/mesh_tool.py)
- Printer/profile constraints: [.github/skills/anycubic-kobra-s1-ace-pro-profile/skill.md](.github/skills/anycubic-kobra-s1-ace-pro-profile/skill.md)
- STL validation policy: [.github/skills/validate-stl-mesh/skill.md](.github/skills/validate-stl-mesh/skill.md)
- Print optimization policy: [.github/skills/optimize-stl-for-print/skill.md](.github/skills/optimize-stl-for-print/skill.md)
- Dimension sourcing policy: [.github/skills/research-part-specs/skill.md](.github/skills/research-part-specs/skill.md)
- Image-to-STL workflow: [.github/skills/stl-from-image-measurements/SKILL.md](.github/skills/stl-from-image-measurements/SKILL.md)
- Reusable asset/license research: [.github/skills/research-reusable-3d-assets/skill.md](.github/skills/research-reusable-3d-assets/skill.md)
- Blender-assisted modeling: [.github/skills/blender-assisted-modeling/skill.md](.github/skills/blender-assisted-modeling/skill.md)
- Local 3D GenAI seed meshes: [.github/skills/local-3d-genai-meshgen/SKILL.md](.github/skills/local-3d-genai-meshgen/SKILL.md), [docs/local-3d-genai-setup.md](docs/local-3d-genai-setup.md)
- OrcaSlicer support minimization: [.github/skills/orcaslicer-support-minimization/SKILL.md](.github/skills/orcaslicer-support-minimization/SKILL.md)
- OrcaSlicer validation: [.github/skills/orcaslicer-print-validation/skill.md](.github/skills/orcaslicer-print-validation/skill.md)
- Multimaterial packaging: [.github/skills/multimaterial-assembly-packaging/skill.md](.github/skills/multimaterial-assembly-packaging/skill.md)
- Local MCP setup: [docs/mcp-setup.md](docs/mcp-setup.md)

## Central consistency matrix

| Concern | Source of truth | Primary skill | Secondary skills | Non-negotiable rule |
| --- | --- | --- | --- | --- |
| Fit-critical dimensions | user measurements or cited specs in `docs/` | `research-part-specs` | `stl-from-image-measurements`, `photo-anchor-candidate-fit`, `create-ascii-stl` | Never invent a fit-critical dimension. |
| Image-based reconstruction gate | task intent | `stl-from-image-measurements` | `image-relief-vectorize`, `photo-anchor-candidate-fit`, `visual-hull-envelope-fit` | Photo-driven skills apply only when reconstructing a pictured object or motif. |
| Free-design / no-original parts | functional constraints and measurements | `create-ascii-stl` | `stl-create-edit-interview`, `research-part-specs` | Do not force photo-tracing workflows onto invented or function-first parts. |
| Relief-first contour extraction | accepted calibrated overlay | `image-relief-vectorize` | `stl-from-image-measurements` | Treat traced contours as candidate outlines, not authority for fit-critical geometry. |
| Refining an existing model toward photos | frozen datums plus branched candidates from one baseline | `photo-anchor-candidate-fit` | `stl-from-image-measurements`, `validate-stl-mesh` | Do not chain uncontrolled edits from the latest STL; branch candidates from the same baseline script. |
| Multi-view outer-envelope recovery | accepted silhouettes from several views | `visual-hull-envelope-fit` | `image-relief-vectorize`, `photo-anchor-candidate-fit` | Use visual hulls only for outer-envelope guidance, not hidden or mating geometry. |
| Rebuild-vs-mutate decision | stable local boundary plus frozen trusted geometry | `partial-rebuild-instead-of-mutate` | `photo-anchor-candidate-fit`, `visual-hull-envelope-fit`, `create-ascii-stl` | If a local region is structurally wrong, rebuild that region from the script instead of continuing STL mutation. |
| Source of geometry edits | parametric scripts in `scripts/` | `create-ascii-stl` | `edit-stl-transform`, `photo-anchor-candidate-fit` | Regenerate from script instead of hand-editing STL facets. |
| STL vs 3MF decision | confirmed material/color & project semantics | `stl-create-edit-interview` | `create-ascii-stl`, `stl-from-image-measurements`, `optimize-stl-for-print`, `anycubic-kobra-s1-ace-pro-profile` | Default deliverables are `models/<stem>-print.3mf` and `models/<stem>-view.3mf` only; do not generate or retain standalone STL files or extra 3MF projects unless explicitly requested. |
| Complex-project print handoff | complete BOM plus material/object process intent | `orcaslicer-project-workflow` | `multimaterial-assembly-packaging`, `anycubic-kobra-s1-ace-pro-profile` | Deliver an assembled `-view.3mf` and one Kobra-S1 settings-bearing `-print.3mf` with all filament mappings and `different_settings_to_system[0]` process overrides; group same-color parts on shared plates and use multiple plates as needed. |
| Coordinate convention | mesh coordinates and user intent | `validate-stl-mesh` | `edit-stl-transform`, `optimize-stl-for-print` | Auto-detect center-origin vs corner-origin unless the user specifies it. |
| Mesh proof and feature existence | `scripts/mesh_tool.py` / in-memory checks | `validate-stl-mesh` | `stl-from-image-measurements`, `photo-anchor-candidate-fit` | Prove ambiguous internal features with probes/slices, not screenshots alone. |
| Final model image in chat | exact final 3MF/STL output | `create-ascii-stl` | `edit-stl-transform`, `stl-from-image-measurements`, `optimize-stl-for-print` | Post an inline rendered image in the final chat response; a canvas preview or path alone is not enough. |
| STL canvas preview | written output path under `models/` | `create-ascii-stl` | `edit-stl-transform`, `stl-from-image-measurements`, `validate-stl-mesh`, `optimize-stl-for-print` | Preview `models/<stem>-view.3mf` (or `-print.3mf`) directly in the STL Canvas (`stlPath`); do not generate extra STL counterparts just for previewing. |
| Optional helper libraries | repo support status | `.github/skills/README.md` | all skills | Mark non-default helpers such as `scikit-image` or `shapely` explicitly as optional where applicable. |
| Reusable online assets | original source and explicit license | `research-reusable-3d-assets` | `research-part-specs`, `stl-from-image-measurements` | Search before original modeling; unclear or incompatible licenses are reference-only. |
| Python vs Blender routing | feature type and frozen datums | `blender-assisted-modeling` | `create-ascii-stl`, `stl-from-image-measurements`, `research-reusable-3d-assets` | Python owns fit geometry; Blender owns approved organic/visual regions, and realistic or sculptural requests move to Blender with a prior license-compatible asset search instead of more primitives. |
| Local generative seed meshes | `scripts/genai_catalog.py` tiers and MIT allowlist plus the user's answer | `local-3d-genai-meshgen` | `research-reusable-3d-assets`, `blender-assisted-modeling`, `stl-create-edit-interview`, `stl-from-image-measurements` | Ask once local vs Gemini; install only after approval, outside git; generated meshes are seeds with provenance, never fit-critical geometry. |
| Delivered-project support minimization | exact final STL/3MF plus fixed Kobra S1 profiles | `orcaslicer-support-minimization` | `orcaslicer-project-workflow`, `optimize-stl-for-print`, `orcaslicer-print-validation` | Compare bounded absolute datum rotations sequentially, preserve material/plate semantics, save orientation in 3MF, and leave geometry changes as suggestions until separately approved at the source model. |
| Final slice evidence | successful OrcaSlicer project slice | `orcaslicer-print-validation` | `optimize-stl-for-print`, `anycubic-kobra-s1-ace-pro-profile` | Never claim print time or final print readiness without a successful slice. |
| Complex 3MF packaging | assembled view plus complete print BOM | `multimaterial-assembly-packaging` | `stl-create-edit-interview`, `optimize-stl-for-print` | Deliver exactly one multi-state `-view.3mf` and one settings-bearing `-print.3mf`; group same-color parts on shared plates and add plates as needed. |
| Mechanism and assembly audit | scripted all-pairs sweep plus PASS/FAIL report in `docs/` | `reversible-fdm-joints` | `validate-stl-mesh`, `multimaterial-assembly-packaging` | No unintended collision at any pose, no missing/extra BOM part, every pin positively retained, every fit and gear backlash sized for print inaccuracy, every assembly step has a free insertion path. |

## Session-Learned Friction To Avoid

Recent sessions in this repo skew heavily toward mesh-quality issues. Default behavior should be:

1. Regenerate from script, do not patch triangles manually.
2. Confirm watertight/manifold status and degenerate-face count after each geometry change.
3. Re-check XY centering convention whenever moving or merging meshes.
4. Prove new internal features with a volume probe, not just mesh stats, and confirm which file the STL canvas actually rendered before believing "the feature is missing".
5. Determine feature sides by normalising several photos to one orientation; a single photo is not enough and has already caused a mirrored feature.
6. Pick contour parameters by projecting candidate outlines onto a landmark-calibrated photo, not by automatic silhouette extraction, which bleeds into shadows.
7. When refining a model toward photos, freeze measured datums and compare branched candidates from the same baseline instead of chaining edits on the last STL.
8. If local tweaking keeps fighting across views, constrain the outer shell from multiple silhouettes first and then rebuild against that envelope.
9. If one local region is structurally wrong, cut at a stable boundary and partially rebuild it instead of continuing mutation across the whole model.
