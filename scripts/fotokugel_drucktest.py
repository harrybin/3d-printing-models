"""Build a photo-free, provisional sphere-overhang test for a 0.2 mm nozzle."""

from __future__ import annotations

import argparse
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import trimesh

from scripts import beleuchtete_fotokugel as sphere


RADIUS = 45.0
WALL_BANDS = ((-3.0, -0.95, 0.8), (-1.05, 1.05, 1.2), (0.95, 3.0, 1.6))
Z_MIN = 2.0
Z_MAX = 11.0
STRIP_WIDTH = 6.0


def build_test_mesh() -> trimesh.Trimesh:
    outer = trimesh.creation.icosphere(subdivisions=6, radius=RADIUS)
    outer.apply_translation((0, 0, RADIUS))
    bands = []
    for x_min, x_max, wall in WALL_BANDS:
        inner = trimesh.creation.icosphere(subdivisions=6, radius=RADIUS - wall)
        inner.apply_translation((0, 0, RADIUS))
        shell = trimesh.boolean.difference((outer, inner), engine="manifold")
        clip = trimesh.creation.box(extents=(x_max - x_min, 50, Z_MAX - Z_MIN))
        clip.apply_translation(((x_min + x_max) / 2, 25, (Z_MIN + Z_MAX) / 2))
        bands.append(trimesh.boolean.intersection((shell, clip), engine="manifold"))
    strip = trimesh.boolean.union(bands, engine="manifold")
    strip.apply_translation((0, 0, -Z_MIN))

    outer_at_base = math.sqrt(RADIUS**2 - (RADIUS - Z_MIN) ** 2)
    pad_min_y, pad_max_y = 4.5, outer_at_base + 1.5
    pad = trimesh.creation.box(
        extents=(STRIP_WIDTH + 3, pad_max_y - pad_min_y, 0.8)
    )
    pad.apply_translation((0, (pad_min_y + pad_max_y) / 2, 0.4))
    mesh = trimesh.boolean.union((strip, pad), engine="manifold")
    mesh.apply_translation((-mesh.bounds[:, 0].mean(), -mesh.bounds[:, 1].mean(), 0))
    if (
        not mesh.is_watertight
        or not mesh.is_winding_consistent
        or mesh.volume <= 0
        or len(mesh.split()) != 1
        or not mesh.nondegenerate_faces().all()
    ):
        raise ValueError("Print-test mesh failed manifold validation.")
    return mesh


def build_project(
    output: Path, profile_root: Path, work: Path, baseline_project: Path
) -> None:
    machine_path, process_path, filament_path = sphere.prepare_slicer_profiles(
        profile_root, work / "profiles"
    )
    process = sphere._read_json(process_path)
    process.update(
        {
            "support_threshold_angle": "30",
            "outer_wall_speed": "30",
            "inner_wall_speed": "45",
            "internal_solid_infill_speed": "40",
            "brim_type": "outer_only",
            "brim_width": "2",
            "brim_object_gap": "0",
        }
    )
    filament = sphere._read_json(filament_path)
    filament.update(
        {
            "nozzle_temperature": ["220"],
            "nozzle_temperature_initial_layer": ["220"],
            "hot_plate_temp": ["55"],
            "hot_plate_temp_initial_layer": ["55"],
            "filament_max_volumetric_speed": ["2"],
            "filament_flow_ratio": ["0.98"],
        }
    )
    sphere._write_json(process_path, process)
    sphere._write_json(filament_path, filament)
    mesh = build_test_mesh()
    print(
        f"faces={len(mesh.faces)} bounds={mesh.bounds.tolist()} "
        f"volume={mesh.volume:.3f} watertight={mesh.is_watertight}"
    )
    positioned_mesh = mesh.copy()
    positioned_mesh.apply_translation((125, 125, 0))
    sphere.write_view_project(
        positioned_mesh,
        output,
        machine_profile=machine_path,
        process_profile=process_path,
        filament_profile=filament_path,
    )
    with zipfile.ZipFile(output) as archive:
        metadata = ET.fromstring(archive.read(sphere.PRINT_METADATA_ENTRY))
    with zipfile.ZipFile(baseline_project) as archive:
        settings = json.loads(archive.read("Metadata/project_settings.config"))
    if settings.get("nozzle_diameter", [None])[0] != "0.2":
        raise ValueError("The baseline project does not specify a 0.2 mm nozzle.")
    for key in list(settings):
        lower = key.lower()
        if (
            lower.startswith(("printhost_", "print_host"))
            or any(term in lower for term in ("password", "api_key", "access_token", "serial_number"))
        ):
            del settings[key]
    process_keys = [
        *sphere._process_override_keys(process),
        "outer_wall_speed",
        "inner_wall_speed",
        "internal_solid_infill_speed",
        "brim_type",
        "brim_width",
        "brim_object_gap",
    ]
    filament_keys = [
        *sphere.FILAMENT_OVERRIDE_KEYS,
        "nozzle_temperature",
        "nozzle_temperature_initial_layer",
        "filament_max_volumetric_speed",
        "filament_flow_ratio",
    ]
    for key in process_keys:
        if key in process:
            value = process[key]
            settings[key] = [value] if isinstance(settings.get(key), list) else value
    for key in filament_keys:
        if key in filament:
            value = filament[key]
            existing = settings.get(key)
            settings[key] = value * len(existing) if isinstance(existing, list) and len(value) == 1 else value
    settings["curr_bed_type"] = "Textured PEI Plate"
    startup = settings.get("before_layer_change_gcode", "")
    old_purge = "G1 E0.8 F2400\nG1 E0.6 F2400\nG1 F3000\n"
    new_purge = "G1 E0.8 F45\nG1 E0.6 F45\nG1 F800\n"
    if "PURGE LINE" not in startup or startup.count(old_purge) != 1:
        raise ValueError("The baseline purge sequence does not match the reviewed sequence.")
    settings["before_layer_change_gcode"] = startup.replace(old_purge, new_purge, 1)
    settings["different_settings_to_system"] = [
        ";".join(k for k in process_keys if k in settings),
        ";".join(
            k for k in (*sphere.MACHINE_OVERRIDE_KEYS, "before_layer_change_gcode")
            if k in settings
        ),
        *[";".join(k for k in filament_keys if k in settings)] * 4,
    ]
    settings["inherits_group"] = [""] * 6
    for entry in metadata.findall("metadata"):
        if entry.get("name") == "bedType":
            entry.set("value", "Global: Textured PEI Plate; plate override unspecified")
        elif entry.get("name") == "material":
            entry.set("value", "White PLA+; uncalibrated profile")
    temporary = output.with_name(output.stem + "-patched.3mf")
    sphere._replace_3mf_entries(
        output,
        temporary,
        {
            "Metadata/project_settings.config": json.dumps(settings).encode("utf-8"),
            sphere.PRINT_METADATA_ENTRY: ET.tostring(
                metadata, encoding="utf-8", xml_declaration=True
            ),
        },
    )
    temporary.replace(output)


def center_saved_project(source: Path, output: Path, template: Path) -> None:
    """Keep the saved project while fixing placement and the agreed filament limit."""
    with zipfile.ZipFile(source) as archive:
        model = archive.read("3D/3dmodel.model").decode("utf-8")
        model_settings = archive.read("Metadata/model_settings.config").decode("utf-8")
        settings = json.loads(archive.read("Metadata/project_settings.config"))
        filament = json.loads(archive.read("Metadata/filament_settings_1.config"))
        machine = json.loads(archive.read("Metadata/machine_settings_1.config"))
    with zipfile.ZipFile(template) as archive:
        approved = json.loads(archive.read("Metadata/project_settings.config"))

    def center_transform(text: str, element: str) -> str:
        pattern = rf'(<{element}\b[^>]*\btransform=")([^"]+)(")'
        def place(match: re.Match[str]) -> str:
            values = [float(value) for value in match.group(2).split()]
            if len(values) != 12 or values[9:11] != [0.0, 0.0]:
                raise ValueError(f"Unexpected {element} placement; refusing to overwrite it.")
            values[9:11] = [125.0, 125.0]
            return match.group(1) + " ".join(f"{value:g}" for value in values) + match.group(3)
        result, count = re.subn(pattern, place, text)
        if count != 1:
            raise ValueError(f"Expected exactly one {element} transform, got {count}.")
        return result

    model = center_transform(model, "item")
    model_settings = center_transform(model_settings, "assemble_item")
    if re.search(r'<metadata\s+key="bed_type"', model_settings):
        raise ValueError("Saved plate already has a bed override; review it before changing.")
    model_settings, plate_count = re.subn(
        r"(<plate>)", r'\1\n    <metadata key="bed_type" value="Textured PEI Plate"/>',
        model_settings,
    )
    if plate_count != 1:
        raise ValueError(f"Expected exactly one plate, got {plate_count}.")
    if settings.get("host_type") != "moonraker" or settings.get("curr_bed_type") != "Textured PEI Plate":
        raise ValueError("Saved project does not have the confirmed printer agent and bed.")
    if len(settings.get("filament_settings_id", [])) != 4:
        raise ValueError("Expected the saved four-filament project.")
    settings["filament_settings_id"][0] = settings["filament_settings_id"][1]
    settings["filament_max_volumetric_speed"] = ["2"] * len(settings["filament_max_volumetric_speed"])
    filament["filament_max_volumetric_speed"] = ["2"] * len(filament["filament_max_volumetric_speed"])
    for data in (settings, machine):
        for key in list(data):
            lower = key.lower()
            if (
                lower.startswith(("printhost_", "print_host"))
                or any(term in lower for term in ("password", "api_key", "access_token", "serial_number", "ip_address"))
            ):
                del data[key]
    different = settings["different_settings_to_system"]
    if len(different) != 6:
        raise ValueError("Unexpected override structure in saved project.")
    for index in range(6):
        existing = different[index].split(";") if different[index] else []
        wanted = approved["different_settings_to_system"][index].split(";")
        different[index] = ";".join(dict.fromkeys(key for key in (*existing, *wanted) if key))
    sphere._replace_3mf_entries(
        source,
        output,
        {
            "3D/3dmodel.model": model.encode("utf-8"),
            "Metadata/model_settings.config": model_settings.encode("utf-8"),
            "Metadata/project_settings.config": json.dumps(settings).encode("utf-8"),
            "Metadata/filament_settings_1.config": json.dumps(filament).encode("utf-8"),
            "Metadata/machine_settings_1.config": json.dumps(machine).encode("utf-8"),
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--baseline-project", type=Path, required=True)
    parser.add_argument("--user-project", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    if args.user_project:
        center_saved_project(args.user_project, args.output, args.baseline_project)
    else:
        build_project(args.output, args.profile_root, args.work, args.baseline_project)


if __name__ == "__main__":
    main()
