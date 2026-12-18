"""Generate an experimental one-piece truck-shaped two-cent opener."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import trimesh
from build123d import BuildPart, BuildSketch, Polygon, export_stl, extrude

from kabelkanal_3_5mm import filament_slot, write_3mf

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
ORCA = Path(os.environ.get("ORCA_SLICER_BIN", r"C:\Program Files\OrcaSlicer\orca-slicer.exe"))
PROFILES = Path(os.environ.get(
    "ANYCUBIC_PROFILE_ROOT", r"C:\Program Files\AnycubicSlicerNext\resources\profiles\Anycubic"
))
MACHINE = PROFILES / "machine" / "Anycubic Kobra S1 0.4 nozzle.json"
PROCESS = PROFILES / "process" / "0.20mm Standard @Anycubic Kobra S1 0.4 nozzle.json"
FILAMENT = PROFILES / "filament" / "Anycubic PLA @Anycubic Kobra S1 0.4 nozzle.json"
BLENDER = Path(os.environ.get(
    "BLENDER_BIN", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
))

BODY_THICKNESS = 9.92
OPENER_COIN_DIAMETER = 18.75
OPENER_COIN_THICKNESS = 1.67
OPENER_POCKET_DIAMETER = 19.15
OPENER_POCKET_FLOOR = 4.0
OPENER_POCKET_HEIGHT = 2.08
OPENER_WINDOW_CENTER = (152.0, 27.0)
OPENER_WINDOW_DIAMETER = 28.0
OPENER_COIN_CENTER = (130.625, 27.0)
OPENER_BOSS_CENTER = (150.0, 27.0)
OPENER_BOSS_DIAMETER = 46.0
GRIP_UNDERSIDE = 5.60
GREEN_PLA = filament_slot(slot=1, name="Green PLA", material="PLA", color_hex="#258445")
BLACK_PLA = filament_slot(slot=2, name="Black PLA", material="PLA", color_hex="#202020")


def box(size: tuple[float, float, float], center: tuple[float, float, float]) -> trimesh.Trimesh:
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(center)
    return mesh


def cylinder(radius: float, height: float, center: tuple[float, float, float]) -> trimesh.Trimesh:
    mesh = trimesh.creation.cylinder(radius=radius, height=height, sections=128)
    mesh.apply_translation(center)
    return mesh


def coin_grip_nubs() -> list[trimesh.Trimesh]:
    x, y = OPENER_COIN_CENTER
    top = OPENER_POCKET_FLOOR + OPENER_POCKET_HEIGHT + 0.05
    return [box((7, 1, top - GRIP_UNDERSIDE),
                (x, y + side * 8.25, (top + GRIP_UNDERSIDE) / 2))
            for side in (-1, 1)]


def build_body() -> trimesh.Trimesh:
    with BuildPart() as part:
        with BuildSketch():
            Polygon(
                (5, 16), (5, 47), (12, 49), (65, 49), (65, 75),
                (70, 80), (103, 80), (110, 74), (112, 58),
                (129, 54), (136, 48), (136, 16), align=None,
            )
        extrude(amount=BODY_THICKNESS)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "body.stl"
        export_stl(part.part, path)
        base = trimesh.load_mesh(path)
    wheels = [
        cylinder(17, BODY_THICKNESS, (x, 17, BODY_THICKNESS / 2))
        for x in (30, 105)
    ]
    bridge = box((27, 24, BODY_THICKNESS), (130, 28, BODY_THICKNESS / 2))
    boss = cylinder(OPENER_BOSS_DIAMETER / 2, BODY_THICKNESS, (*OPENER_BOSS_CENTER, BODY_THICKNESS / 2))
    body = trimesh.boolean.union([base, bridge, boss, *wheels], engine="manifold")
    x, y = OPENER_COIN_CENTER
    travel = OPENER_WINDOW_CENTER[0] - x
    slot_z = OPENER_POCKET_FLOOR + OPENER_POCKET_HEIGHT / 2
    coin_slot = cylinder(OPENER_POCKET_DIAMETER / 2, OPENER_POCKET_HEIGHT, (x, y, slot_z))
    channel = box((travel, OPENER_POCKET_DIAMETER, OPENER_POCKET_HEIGHT),
                  (x + travel / 2, y, slot_z))
    opening = cylinder(OPENER_WINDOW_DIAMETER / 2, BODY_THICKNESS + 0.2,
                       (*OPENER_WINDOW_CENTER, BODY_THICKNESS / 2))
    body = trimesh.boolean.difference([body, coin_slot, channel, opening],
                                      engine="manifold")
    return trimesh.boolean.union([body, *coin_grip_nubs()], engine="manifold")


def build_relief(body: trimesh.Trimesh, *, details: trimesh.Trimesh | None = None) -> trimesh.Trimesh:
    if details is None:
        build = ROOT / "build"
        build.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="unimog-blender-", dir=build) as temp:
            export = Path(temp) / "relief.stl"
            checkpoint = build / "unimog-relief.blend"
            cmd = [str(BLENDER), "--background", "--python", str(ROOT / "scripts" / "blender_unimog_relief.py"),
                   "--", "--mesh", str(export), "--checkpoint", str(checkpoint)]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if result.returncode or not export.is_file():
                raise RuntimeError(f"Blender relief export failed:\n{result.stdout}\n{result.stderr}")
            details = trimesh.load_mesh(export)
    components = details.split(only_watertight=False)
    if not components or any(not item.is_watertight for item in components):
        raise ValueError("Blender exported missing or open relief strokes")
    relief = trimesh.boolean.union([body, *components], engine="manifold")
    opening = cylinder(OPENER_WINDOW_DIAMETER / 2, 4,
                       (*OPENER_WINDOW_CENTER, BODY_THICKNESS))
    return trimesh.boolean.difference([relief, opening], engine="manifold")


def validate(mesh: trimesh.Trimesh) -> None:
    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume <= 0:
        raise ValueError("Invalid generated mesh")
    if len(mesh.split()) != 1 or not np.isfinite(mesh.vertices).all():
        raise ValueError("Mesh must be a single finite solid")
    if not mesh.nondegenerate_faces().all():
        raise ValueError("Mesh has degenerate triangles")


def place(mesh: trimesh.Trimesh, x: float, y: float) -> trimesh.Trimesh:
    result = mesh.copy()
    center = result.bounds[:, :2].mean(axis=0)
    result.apply_translation((x - center[0], y - center[1], -result.bounds[0, 2]))
    return result


def add_view_settings(view: Path, settings: bytes) -> None:
    with ZipFile(view, "a", ZIP_DEFLATED) as archive:
        key = "Metadata/project_settings.config"
        if key in archive.namelist():
            raise ValueError(f"{view} already contains project settings")
        archive.writestr(key, settings)


def export_projects(relief: trimesh.Trimesh, output_dir: Path = MODELS) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    view = output_dir / "unimog-coin-concept-view.3mf"
    output = output_dir / "unimog-coin-concept-print.3mf"
    lower_box = box((500, 500, BODY_THICKNESS), (125, 125, BODY_THICKNESS / 2))
    upper_box = box((500, 500, 5), (125, 125, BODY_THICKNESS + 2.5))
    lower = trimesh.boolean.intersection([relief, lower_box], engine="manifold")
    upper = trimesh.boolean.intersection([relief, upper_box], engine="manifold")
    offset = np.array((385, 125, 0)) - np.append(relief.bounds[:, :2].mean(axis=0), 0)
    view_lower, view_upper = lower.copy(), upper.copy()
    view_lower.apply_translation(offset)
    view_upper.apply_translation(offset)
    names = ["Green relief", "Green/black relief"]
    plates = ["Green", "Green with black upper layers"]
    single = place(relief, 125, 125)
    dual = place(relief, 385, 125)
    write_3mf(view, [(names[0], single, GREEN_PLA, None),
                     ("Green base", view_lower, GREEN_PLA, None),
                     ("Black raised layers", view_upper, BLACK_PLA, None)],
              plate_names=plates,
              object_plates={names[0]: 0, "Green base": 1, "Black raised layers": 1},
              material_slots={GREEN_PLA: 0, BLACK_PLA: 1}, material_list=[GREEN_PLA, BLACK_PLA])
    with tempfile.TemporaryDirectory(prefix="unimog-", dir=ROOT / "build") as temp:
        source = Path(temp) / "source.3mf"
        result = Path(temp) / "project.3mf"
        machine = Path(temp) / "machine.json"
        machine_settings = json.loads(MACHINE.read_text(encoding="utf-8"))
        # OrcaSlicer 2.5 requires a minimum cut retraction of 10 mm.
        machine_settings["retraction_distances_when_cut"] = ["10"]
        machine.write_text(json.dumps(machine_settings), encoding="utf-8")
        write_3mf(source, [(names[0], single, GREEN_PLA, None), (names[1], dual, GREEN_PLA, None)],
                  plate_names=plates, object_plates={names[0]: 0, names[1]: 1},
                  material_slots={GREEN_PLA: 0, BLACK_PLA: 1}, material_list=[GREEN_PLA, BLACK_PLA])
        lower_path, upper_path = [Path(temp) / f"{name}.stl" for name in ("base", "relief")]
        for mesh, path in ((lower, lower_path), (upper, upper_path)):
            mesh.export(path)
        dx, dy = np.array((125, 125)) - relief.bounds[:, :2].mean(axis=0)

        def part(path: Path, filament: int, group: int = 0) -> dict:
            return {"path": str(path.resolve()), "count": 1, "filaments": [filament],
                    "assemble_index": [group], "pos_x": [dx], "pos_y": [dy], "pos_z": [0]}

        recipe = {"plates": [
            {"plate_name": plates[0], "need_arrange": False,
             "objects": [part(lower_path, 1, 1), part(upper_path, 1, 1)]},
            {"plate_name": plates[1], "need_arrange": False,
             "objects": [part(lower_path, 1, 1), part(upper_path, 2, 1)]},
        ]}
        recipe_path = Path(temp) / "assemble.json"
        recipe_path.write_text(json.dumps(recipe), encoding="utf-8")
        cmd = [
            str(ORCA), "--load-settings", f"{machine};{PROCESS}",
            "--load-filaments", f"{FILAMENT};{FILAMENT}",
            "--load-assemble-list", str(recipe_path), "--export-3mf", str(result),
        ]
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        deadline = time.monotonic() + 15
        while not result.exists() and time.monotonic() < deadline:
            time.sleep(0.25)
        if completed.returncode or not result.exists():
            raise RuntimeError(f"Orca export failed: {completed.stdout}\n{completed.stderr}")
        with ZipFile(result) as archive:
            entries = {item.filename: archive.read(item) for item in archive.infolist()}
        key = "Metadata/project_settings.config"
        project = json.loads(entries[key])
        overrides = {
            "layer_height": "0.16", "initial_layer_print_height": "0.16",
            "wall_loops": "5", "sparse_infill_density": "40%",
            "seam_position": "random", "ironing_type": "top", "enable_support": "1",
            "support_type": "tree(auto)", "support_top_z_distance": "0.16",
            "support_bottom_z_distance": "0.16",
        }
        project.update(overrides)
        project["curr_bed_type"] = "Textured PEI Plate"
        project["filament_colour"] = [GREEN_PLA.color_hex, BLACK_PLA.color_hex]
        project["default_filament_colour"] = [GREEN_PLA.color_hex, BLACK_PLA.color_hex]
        project["extruder_colour"] = [GREEN_PLA.color_hex, BLACK_PLA.color_hex]
        project["version"] = "2.0.0.3"
        project["print_settings_id"] = "0.16mm Standard @Anycubic Kobra S1 0.4 nozzle"
        settings = project.get("different_settings_to_system", ["", "", ""])
        while len(settings) < 4:
            settings.append("")
        settings[0] = ";".join(sorted(set(settings[0].split(";")) | set(overrides) - {""}))
        project["different_settings_to_system"] = settings
        entries[key] = json.dumps(project, indent=2).encode()
        entries["3D/3dmodel.model"] = entries["3D/3dmodel.model"].replace(
            b"BambuStudio-02.06.00.51", b"BambuStudio-2.0.0.3"
        )
        config = ET.fromstring(entries["Metadata/model_settings.config"])
        if len(config.findall("plate")) != 2:
            raise ValueError("Orca export did not preserve both plates")
        with ZipFile(source) as source_archive:
            entries["Metadata/ghouls_grip_print_metadata.xml"] = source_archive.read(
                "Metadata/ghouls_grip_print_metadata.xml"
            )
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        add_view_settings(view, entries["Metadata/project_settings.config"])


def analyze_layers(text: str) -> tuple[dict[float, set[int]], dict[int, float]]:
    layers: dict[float, set[int]] = {}
    support: dict[int, float] = {}
    position = [0.0, 0.0]
    extruder, tool, z = 0.0, None, None
    relative = False
    support_path = False
    for line in text.splitlines():
        if line.startswith(";Z:"):
            z = float(line[3:])
        if line.startswith(";TYPE:"):
            support_path = line[6:].strip() in ("Support", "Support interface")
        command = line.partition(";")[0].strip()
        if not command:
            continue
        verb = command.split()[0]
        fields = {key: float(value) for key, value in re.findall(
            r"([XYE])(-?(?:\d+(?:\.\d*)?|\.\d+))", command)}
        if verb in ("M82", "M83"):
            relative = verb == "M83"
        elif re.fullmatch(r"T\d+", verb):
            tool = int(verb[1:])
        elif verb == "G92" and "E" in fields:
            extruder = fields["E"]
        elif verb in ("G0", "G1", "G2", "G3"):
            old = position.copy()
            position = [fields.get("X", old[0]), fields.get("Y", old[1])]
            if "E" in fields:
                delta = fields["E"] if relative else fields["E"] - extruder
                extruder = extruder + delta if relative else fields["E"]
                if delta > 0 and position != old and z is not None:
                    if tool is None:
                        raise ValueError("Extrusion before tool selection")
                    layers.setdefault(z, set()).add(tool)
                    if support_path:
                        support[tool] = support.get(tool, 0.0) + delta
    return layers, support


def record_slice(directory: Path) -> None:
    from update_ghouls_grip_slice_metadata import _number, _patch, _seconds

    details = []
    for index, name in enumerate(("Green", "Green and black"), start=1):
        text = (directory / f"plate_{index}.gcode").read_text(encoding="utf-8", errors="replace")
        layers, support = analyze_layers(text)
        if not layers or any(len(tools) != 1 for tools in layers.values()):
            raise ValueError(f"{name}: missing layers or mixed-filament layer")
        for z, tools in layers.items():
            expected = 0 if index == 1 or z <= BODY_THICKNESS + 0.001 else 1
            if tools != {expected}:
                raise ValueError(f"{name}: unexpected filament at Z={z}: {tools}")
        if index == 2 and set.union(*layers.values()) != {0, 1}:
            raise ValueError("Two-color plate did not use both filaments")
        totals = {label: sum(_number(text, label, slot) for slot in (0, 1))
                  for label in ("filament used [mm]", "filament used [cm3]", "filament used [g]")}
        support_mm = sum(support.values())
        support_g = sum(mm * _number(text, "filament used [g]", slot)
                        / _number(text, "filament used [mm]", slot) for slot, mm in support.items())
        support_cm3 = sum(mm * _number(text, "filament used [cm3]", slot)
                          / _number(text, "filament used [mm]", slot) for slot, mm in support.items())
        details.append({
            "name": name, "status": "not-verified", "estimatedPrintTimeSeconds": str(_seconds(text)),
            "filamentUsageGrams": f"{totals['filament used [g]']:.2f}",
            "filamentUsageMillimeters": f"{totals['filament used [mm]']:.2f}",
            "filamentUsageCubicMillimeters": f"{totals['filament used [cm3]'] * 1000:.0f}",
            "supportFilamentGrams": f"{support_g:.2f}",
            "supportFilamentMillimeters": f"{support_mm:.2f}",
            "supportFilamentCubicMillimeters": f"{support_cm3 * 1000:.0f}",
        })
    values = {"status": "not-verified", "plateCount": "2", "plateDetails": json.dumps(details)}
    for key in ("estimatedPrintTimeSeconds", "filamentUsageGrams", "filamentUsageMillimeters",
                "filamentUsageCubicMillimeters", "supportFilamentGrams", "supportFilamentMillimeters",
                "supportFilamentCubicMillimeters"):
        values[key] = str(sum(float(item[key]) for item in details))
    for path in (MODELS / "unimog-coin-concept-print.3mf", MODELS / "unimog-coin-concept-view.3mf"):
        _patch(path, values)
    print(json.dumps(values, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record-slice", type=Path, help="Record statistics from both exact project plates")
    args = parser.parse_args()
    if args.record_slice:
        record_slice(args.record_slice)
        return
    (ROOT / "build").mkdir(exist_ok=True)
    body = build_body()
    relief = build_relief(body)
    for name, mesh in (("body", body), ("relief", relief)):
        validate(mesh)
        print(f"{name}: bounds={mesh.extents}, volume={mesh.volume:.2f} mm3, watertight={mesh.is_watertight}")
    checkpoint = ROOT / "assets" / "unimog-relief.blend"
    checkpoint.parent.mkdir(exist_ok=True)
    shutil.copy2(ROOT / "build" / "unimog-relief.blend", checkpoint)
    export_projects(relief)


if __name__ == "__main__":
    main()
