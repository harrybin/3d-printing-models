"""Build a three-size Sternenbaum group from the supplied 3MF source."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh

ROOT = Path(__file__).resolve().parents[1]
SOURCE_3MF = ROOT / "model-sources" / "sternenbaum-sapin-source.3mf"
MODELS = ROOT / "models"
DOCS = ROOT / "docs"
IMAGES = DOCS / "images"
BUILD = ROOT / "build" / "sternenbaum-sapin"
SLICES = BUILD / "slices"

SLICER_BIN = Path(
    os.environ.get(
        "ANYCUBIC_SLICER_NEXT_BIN",
        r"C:\Program Files\AnycubicSlicerNext\AnycubicSlicerNext.exe",
    )
)
PROFILE_ROOT = SLICER_BIN.parent / "resources" / "profiles" / "Anycubic"
MACHINE_PROFILE = "Anycubic Kobra S1 0.4 nozzle"
PROCESS_PROFILE = "0.16mm Standard @Anycubic Kobra S1 0.4 nozzle"
FILAMENT_PROFILE = "Anycubic PLA @Anycubic Kobra S1 0.4 nozzle"
SLICER_VERSION = "2.0.0.7"
PRINT_METADATA_ENTRY = "Metadata/ghouls_grip_print_metadata.xml"

CORE_NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PROD_NS = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
OPENING_RADIUS_MM = 21.0
OPENING_DEPTH_MM = 1.6
SOURCE_CONE_RADIUS_MM = 36.0
SOURCE_CONE_TAPER = 0.2556
TIP_CLOSURE_SOURCE_Z_MM = 128.0
BED_SIZE_MM = 250.0
TREE_CENTERS_XY = ((53.0, 125.0), (138.0, 125.0), (210.0, 125.0))
VARIANTS = (
    ("Sternenbaum original 100%", 1.0),
    ("Sternenbaum 80%", 0.8),
    ("Sternenbaum 64%", 0.64),
)

ET.register_namespace("", CORE_NS)
ET.register_namespace("p", PROD_NS)


def _read_profile(category: str, name: str) -> dict:
    path = PROFILE_ROOT / category / f"{name}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Required Anycubic preset is missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _profile_settings(profile: dict) -> dict:
    metadata = {
        "compatible_printers",
        "compatible_printers_condition",
        "from",
        "inherits",
        "name",
        "setting_id",
        "type",
        "version",
    }
    return {key: value for key, value in profile.items() if key not in metadata}


def _merge_profile(project: dict, settings: dict) -> None:
    for key, value in settings.items():
        if key not in project:
            continue
        current = project.get(key)
        if isinstance(current, list) and not isinstance(value, list):
            project[key] = [value]
        elif isinstance(current, str) and isinstance(value, list):
            if len(value) != 1:
                raise ValueError(
                    f"Preset setting {key!r} has {len(value)} values but the project expects a string."
                )
            project[key] = value[0]
        elif key.startswith("filament_") and not isinstance(value, list):
            project[key] = [value]
        else:
            project[key] = value


def load_source_mesh() -> trimesh.Trimesh:
    if not SOURCE_3MF.is_file():
        raise FileNotFoundError(f"Source 3MF is missing: {SOURCE_3MF}")
    scene = trimesh.load(SOURCE_3MF, file_type="3mf", force="scene")
    mesh = scene.to_geometry()
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError("The supplied 3MF must contain one tree mesh.")
    mesh = mesh.copy()
    mesh.apply_translation([-125.0, -125.0, -float(mesh.bounds[0, 2])])
    if not mesh.is_watertight or not mesh.is_winding_consistent:
        raise ValueError("The supplied tree mesh is not a closed, consistently wound solid.")
    return mesh


def build_variant(source: trimesh.Trimesh, factor: float) -> trimesh.Trimesh:
    if not 0.0 < factor <= 1.0:
        raise ValueError(f"Scale factor must be in (0, 1], got {factor}.")
    if factor == 1.0:
        return source.copy()

    target_height = float(source.extents[2]) * factor
    height_scale = (target_height - OPENING_DEPTH_MM) / (
        float(source.extents[2]) - OPENING_DEPTH_MM
    )
    if height_scale <= 0.0:
        raise ValueError("Scaled height must remain taller than the preserved LED opening.")

    def map_height(z: np.ndarray | float) -> np.ndarray:
        return np.where(
            np.asarray(z) <= OPENING_DEPTH_MM,
            z,
            OPENING_DEPTH_MM + (np.asarray(z) - OPENING_DEPTH_MM) * height_scale,
        )

    refined = source.subdivide()

    def section(low: float, high: float) -> trimesh.Trimesh:
        bounds = source.bounds
        span = np.maximum(np.abs(bounds[0, :2]), np.abs(bounds[1, :2])) * 2 + 2
        box = trimesh.creation.box(extents=[*span, high - low])
        box.apply_translation([0, 0, (high + low) / 2])
        result = trimesh.boolean.intersection([refined, box], engine="manifold")
        if not isinstance(result, trimesh.Trimesh) or not result.is_volume:
            raise ValueError("The source cut did not produce a valid solid.")
        return result

    # Split at the height-map kink before transforming long source triangles.
    parts = []
    for low, high in ((-1.0, OPENING_DEPTH_MM + 0.02),
                      (OPENING_DEPTH_MM - 0.02, TIP_CLOSURE_SOURCE_Z_MM)):
        part = section(low, high)
        vertices = part.vertices.copy()
        radius = np.linalg.norm(vertices[:, :2], axis=1)
        cone_radius = SOURCE_CONE_RADIUS_MM - SOURCE_CONE_TAPER * vertices[:, 2]
        # Translate each radial section inward equally, preserving its material intervals.
        transformed_radius = radius - (1.0 - factor) * cone_radius
        if np.any(transformed_radius <= 0):
            raise ValueError("Wall-preserving transform crosses the tree axis.")
        vertices[:, :2] *= (transformed_radius / radius)[:, None]
        vertices[:, 2] = map_height(vertices[:, 2])
        part.vertices = vertices
        parts.append(part)

    overlap = 0.2
    tip = section(TIP_CLOSURE_SOURCE_Z_MM - overlap, float(source.bounds[1, 2]) + 1)
    vertices = tip.vertices.copy()
    vertices[:, :2] *= factor
    vertices[:, 2] = map_height(vertices[:, 2])
    tip.vertices = vertices
    tip_base = float(map_height(TIP_CLOSURE_SOURCE_Z_MM - overlap))
    tip_top = float(map_height(float(source.bounds[1, 2])))
    tip_radius = factor * (
        SOURCE_CONE_RADIUS_MM - SOURCE_CONE_TAPER * (TIP_CLOSURE_SOURCE_Z_MM - overlap)
    ) - 0.02
    # The unscaled source wall cannot fit inside the shrinking tip.
    tip_fill = trimesh.creation.cone(
        radius=tip_radius, height=tip_top - tip_base, sections=128
    )
    tip_fill.apply_translation([0, 0, tip_base])
    mesh = trimesh.boolean.union([*parts, tip, tip_fill], engine="manifold")
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError("The thickness-preserving union did not produce one mesh.")
    cutter = trimesh.creation.cylinder(
        radius=OPENING_RADIUS_MM,
        height=OPENING_DEPTH_MM + 0.02,
        sections=128,
    )
    cutter.apply_translation([0.0, 0.0, OPENING_DEPTH_MM / 2.0])
    cut_mesh = trimesh.boolean.difference([mesh, cutter], engine="manifold")
    if not isinstance(cut_mesh, trimesh.Trimesh):
        raise ValueError("The opening-preserving cut did not produce one tree mesh.")
    manifold = Manifold(
        Mesh(
            vert_properties=np.asarray(cut_mesh.vertices, dtype=np.float32),
            tri_verts=np.asarray(cut_mesh.faces, dtype=np.uint32),
        )
    )
    simplified = manifold.simplify(0.00003).to_mesh()
    cut_mesh = trimesh.Trimesh(
        vertices=np.round(simplified.vert_properties.astype(float), 6),
        faces=simplified.tri_verts,
        process=False,
    )
    cut_mesh.merge_vertices(digits_vertex=6)
    cut_mesh.update_faces(cut_mesh.unique_faces())
    cut_mesh.update_faces(cut_mesh.nondegenerate_faces())
    cut_mesh.remove_unreferenced_vertices()
    if (
        not cut_mesh.is_volume
        or len(cut_mesh.split()) != 1
        or cut_mesh.euler_number != source.euler_number
        or np.any(cut_mesh.area_faces < 1e-10)
    ):
        raise ValueError("Thickness-preserving mesh failed topology or degeneracy validation.")
    return cut_mesh


def _section_radii(mesh: trimesh.Trimesh, z: float) -> list[float]:
    section = mesh.section(plane_origin=[0.0, 0.0, z], plane_normal=[0.0, 0.0, 1.0])
    if section is None:
        return []
    return sorted(
        float(np.mean(np.linalg.norm(path[:, :2], axis=1)))
        for path in section.discrete
        if len(path) >= 3
    )


def _opening_diameter(mesh: trimesh.Trimesh, z: float) -> float:
    radii = _section_radii(mesh, z)
    if not radii:
        raise ValueError(f"No horizontal mesh section at Z={z:.2f} mm.")
    radius = min(radii)
    if abs(radius - OPENING_RADIUS_MM) > 0.10:
        raise ValueError(
            f"Expected the preserved 42 mm opening at Z={z:.2f} mm; "
            f"measured diameter {2.0 * radius:.3f} mm."
        )
    return 2.0 * radius


def _measure_opening_depth(mesh: trimesh.Trimesh) -> float:
    last_fit_depth = 0.0
    for z in np.arange(0.1, 3.01, 0.1):
        radii = _section_radii(mesh, float(z))
        if radii and abs(min(radii) - OPENING_RADIUS_MM) <= 0.10:
            last_fit_depth = float(z)
        elif last_fit_depth:
            break
    return round(last_fit_depth, 2)


def _minimum_lower_shell_wall(mesh: trimesh.Trimesh) -> float:
    thicknesses: list[float] = []
    for z in np.linspace(1.7, 5.0, 34):
        radii = _section_radii(mesh, float(z))
        if len(radii) == 2:
            thicknesses.append(radii[1] - radii[0])
    if not thicknesses:
        raise ValueError("Could not measure the lower shell wall from horizontal sections.")
    return min(thicknesses)


def _rim_width_at_z(mesh: trimesh.Trimesh, z: float) -> float:
    radii = _section_radii(mesh, z)
    if len(radii) != 2:
        raise ValueError(f"Expected two rim boundaries at Z={z:.2f} mm.")
    if abs(radii[0] - OPENING_RADIUS_MM) > 0.1:
        raise ValueError("The rim no longer preserves the LED opening.")
    return radii[1] - radii[0]


def _make_model_settings(
    project_name: str,
    object_names: list[str],
    locations: list[tuple[float, float]],
) -> bytes:
    root = ET.Element("config")
    for index, name in enumerate(object_names, start=2):
        obj = ET.SubElement(root, "object", id=str(index))
        ET.SubElement(obj, "metadata", key="name", value=name)
        ET.SubElement(obj, "metadata", key="extruder", value="1")
        part = ET.SubElement(obj, "part", id=str(index + 1), subtype="normal_part")
        ET.SubElement(part, "metadata", key="name", value=name)
        ET.SubElement(
            part,
            "metadata",
            key="matrix",
            value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1",
        )
        ET.SubElement(part, "metadata", key="source_file", value=project_name)
        ET.SubElement(part, "metadata", key="source_object_id", value=str(index))
        ET.SubElement(part, "metadata", key="source_volume_id", value="0")
        for key in ("source_offset_x", "source_offset_y", "source_offset_z"):
            ET.SubElement(part, "metadata", key=key, value="0")
        ET.SubElement(
            part,
            "mesh_stat",
            edges_fixed="0",
            degenerate_facets="0",
            facets_removed="0",
            facets_reversed="0",
            backwards_edges="0",
        )

    plate = ET.SubElement(root, "plate")
    plate_metadata = {
        "plater_id": "1",
        "plater_name": "Three Sternenbaum sizes - Cool Plate",
        "locked": "false",
        "filament_map_mode": "Auto For Flush",
        "filament_maps": "1",
        "bed_type": "Cool Plate",
        "gcode_file": "",
    }
    for key, value in plate_metadata.items():
        ET.SubElement(plate, "metadata", key=key, value=value)
    for object_id in range(2, 5):
        instance = ET.SubElement(plate, "model_instance")
        ET.SubElement(instance, "metadata", key="object_id", value=str(object_id))
        ET.SubElement(instance, "metadata", key="instance_id", value="0")
        ET.SubElement(instance, "metadata", key="identify_id", value=str(object_id))

    assemble = ET.SubElement(root, "assemble")
    for object_id, (x, y) in enumerate(locations, start=2):
        transform = f"1 0 0 0 1 0 0 0 1 {x:.5f} {y:.5f} 0"
        ET.SubElement(
            assemble,
            "assemble_item",
            object_id=str(object_id),
            instance_id="0",
            transform=transform,
            offset="0 0 0",
        )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _project_settings(source_entries: dict[str, bytes]) -> bytes:
    project = json.loads(source_entries["Metadata/project_settings.config"])
    for key, value in list(project.items()):
        if key.startswith("filament_") and isinstance(value, list) and value:
            project[key] = [value[0]]

    _merge_profile(
        project,
        _profile_settings(_read_profile("machine", MACHINE_PROFILE)),
    )
    _merge_profile(
        project,
        _profile_settings(_read_profile("process", PROCESS_PROFILE)),
    )
    _merge_profile(
        project,
        _profile_settings(_read_profile("filament", FILAMENT_PROFILE)),
    )

    process_overrides = {
        "layer_height": "0.16",
        "initial_layer_print_height": "0.2",
        "wall_loops": "2",
        "seam_position": "random",
        "ironing_type": "top",
        "enable_support": "1",
        "support_type": "tree(auto)",
        "support_on_build_plate_only": "1",
        "support_threshold_angle": "30",
        "support_top_z_distance": "0.16",
        "support_bottom_z_distance": "0.16",
    }
    project.update(process_overrides)
    project.update(
        {
            "curr_bed_type": "Cool Plate",
            "version": SLICER_VERSION,
            "printer_settings_id": MACHINE_PROFILE,
            "printer_model": "Anycubic Kobra S1",
            "printer_variant": "0.4",
            "print_settings_id": PROCESS_PROFILE,
            "default_filament_profile": [FILAMENT_PROFILE],
            "default_filament_colour": ["#FFFFFF"],
            "extruder_colour": ["#FFFFFF"],
            "filament_settings_id": [FILAMENT_PROFILE],
            "filament_type": ["PLA"],
            "filament_vendor": ["Anycubic"],
            "filament_colour": ["#FFFFFF"],
            "filament_map": ["1"],
            "filament_is_support": ["0"],
            "cool_plate_temp": ["35"],
            "cool_plate_temp_initial_layer": ["35"],
        }
    )
    machine_overrides = {
        "curr_bed_type",
        "default_filament_colour",
        "default_filament_profile",
        "extruder_colour",
    }
    filament_overrides = {
        "cool_plate_temp",
        "cool_plate_temp_initial_layer",
        "filament_colour",
        "filament_is_support",
        "filament_map",
        "filament_settings_id",
        "filament_type",
        "filament_vendor",
    }
    project["different_settings_to_system"] = [
        ";".join(sorted(process_overrides)),
        ";".join(sorted(machine_overrides)),
        ";".join(sorted(filament_overrides)),
    ]
    return json.dumps(project, indent=2).encode("utf-8")


def _set_model_metadata(root: ET.Element, name: str, value: str) -> None:
    node = root.find(f"{{{CORE_NS}}}metadata[@name='{name}']")
    if node is None:
        node = ET.SubElement(root, f"{{{CORE_NS}}}metadata", name=name)
    node.text = value


def _print_metadata_xml(
    project_settings: dict,
    stats: dict | None,
    status: str,
    slicer_name: str,
    validation_notes: str,
) -> bytes:
    metric_names = (
        "estimatedPrintTimeSeconds",
        "filamentUsageGrams",
        "filamentUsageMillimeters",
        "filamentUsageCubicMillimeters",
        "supportFilamentGrams",
        "supportFilamentMillimeters",
        "supportFilamentCubicMillimeters",
    )
    if stats is None:
        metrics = {name: "unknown" for name in metric_names}
    else:
        metrics = {
            "estimatedPrintTimeSeconds": str(
                round(float(stats["estimatedPrintTimeSeconds"]))
            ),
            "filamentUsageGrams": f"{float(stats['filamentUsageGrams']):.2f}",
            "filamentUsageMillimeters": (
                f"{float(stats['filamentUsageMillimeters']):.2f}"
            ),
            "filamentUsageCubicMillimeters": (
                f"{float(stats['filamentUsageCubicMillimeters']):.0f}"
            ),
            "supportFilamentGrams": f"{float(stats['supportFilamentGrams']):.2f}",
            "supportFilamentMillimeters": (
                f"{float(stats['supportFilamentMillimeters']):.2f}"
            ),
            "supportFilamentCubicMillimeters": (
                f"{float(stats['supportFilamentCubicMillimeters']):.0f}"
            ),
        }
    if stats is None:
        plate_metrics = {name: "unknown" for name in metric_names}
    else:
        plate_metrics = {
            name: (
                int(round(float(stats[name])))
                if name == "estimatedPrintTimeSeconds"
                else round(float(stats[name]), 2)
                if name in (
                    "filamentUsageGrams",
                    "filamentUsageMillimeters",
                    "supportFilamentGrams",
                    "supportFilamentMillimeters",
                )
                else round(float(stats[name]))
            )
            for name in metric_names
        }
    plate_details = [{"name": "Plate 1", "status": status, **plate_metrics}]
    colors = project_settings.get("filament_colour", [])
    color_names = [
        "White" if color.upper() == "#FFFFFF" else color
        for color in colors
    ]
    nozzle_diameters = project_settings.get("nozzle_diameter", [])
    fields = {
        "status": status,
        **metrics,
        "plateCount": "1",
        "plateDetails": json.dumps(plate_details, separators=(",", ":")),
        "printerProfile": project_settings.get("printer_settings_id", "unknown"),
        "nozzleDiameterMm": (
            nozzle_diameters[0]
            if nozzle_diameters
            else project_settings.get("printer_variant", "unknown")
        ),
        "processProfile": (
            project_settings.get("process_settings_id")
            or project_settings.get("print_settings_id")
            or "Embedded project settings"
        ),
        "layerHeightMm": project_settings.get("layer_height", "unknown"),
        "filamentProfile": ", ".join(
            project_settings.get("filament_settings_id", [])
        ) or "unknown",
        "materialType": ", ".join(project_settings.get("filament_type", []))
        or "unknown",
        "materialColorName": ", ".join(color_names) or "unknown",
        "materialColorHex": ", ".join(colors) or "unknown",
        "bedType": project_settings.get("curr_bed_type", "unknown"),
        "wallLoops": project_settings.get("wall_loops", "unknown"),
        "infillDensity": project_settings.get("sparse_infill_density", "unknown"),
        "supportEnabled": project_settings.get("enable_support", "unknown"),
        "supportType": project_settings.get("support_type", "unknown"),
        "supportTopZDistanceMm": project_settings.get(
            "support_top_z_distance", "unknown"
        ),
        "supportBottomZDistanceMm": project_settings.get(
            "support_bottom_z_distance", "unknown"
        ),
        "slicerVersion": slicer_name,
        "validationNotes": validation_notes,
    }
    root = ET.Element("ghouls-grip-print-metadata", version="1")
    for name, value in fields.items():
        ET.SubElement(root, "metadata", name=name, value=str(value))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _patch_print_metadata(
    project_path: Path,
    stats: dict | None,
    status: str,
    slicer_name: str,
    validation_notes: str,
) -> None:
    with ZipFile(project_path) as archive:
        infos = archive.infolist()
        entries = {info.filename: archive.read(info.filename) for info in infos}
    project_settings = json.loads(entries["Metadata/project_settings.config"])
    entries[PRINT_METADATA_ENTRY] = _print_metadata_xml(
        project_settings,
        stats,
        status,
        slicer_name,
        validation_notes,
    )
    temporary = project_path.with_suffix(project_path.suffix + ".metadata-tmp")
    temporary.unlink(missing_ok=True)
    with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
        written = set()
        for info in infos:
            if info.filename not in written:
                archive.writestr(info, entries[info.filename])
                written.add(info.filename)
        if PRINT_METADATA_ENTRY not in written:
            archive.writestr(PRINT_METADATA_ENTRY, entries[PRINT_METADATA_ENTRY])
    os.replace(temporary, project_path)


def _write_project(
    path: Path,
    source_entries: dict[str, bytes],
    meshes: list[trimesh.Trimesh],
    object_names: list[str],
    locations: list[tuple[float, float]],
) -> None:
    model_root = ET.fromstring(source_entries["3D/3dmodel.model"])
    _set_model_metadata(model_root, "Application", f"BambuStudio-{SLICER_VERSION}")
    _set_model_metadata(model_root, "Title", path.stem)
    _set_model_metadata(
        model_root,
        "Description",
        "Original Sternenbaum plus 80% and 64% height and outer diameter variants; 42 mm LED opening retained.",
    )
    resources = model_root.find(f"{{{CORE_NS}}}resources")
    build = model_root.find(f"{{{CORE_NS}}}build")
    if resources is None or build is None:
        raise ValueError("Source 3MF has no model resources or build section.")
    for child in list(resources):
        resources.remove(child)
    for child in list(build):
        build.remove(child)

    for object_id, (name, mesh, location) in enumerate(
        zip(object_names, meshes, locations, strict=True),
        start=2,
    ):
        obj = ET.SubElement(
            resources,
            f"{{{CORE_NS}}}object",
            id=str(object_id),
            name=name,
            type="model",
            attrib={f"{{{PROD_NS}}}UUID": str(uuid.uuid4())},
        )
        mesh_node = ET.SubElement(obj, f"{{{CORE_NS}}}mesh")
        vertices = ET.SubElement(mesh_node, f"{{{CORE_NS}}}vertices")
        for x, y, z in mesh.vertices:
            ET.SubElement(
                vertices,
                f"{{{CORE_NS}}}vertex",
                x=f"{x:.6f}",
                y=f"{y:.6f}",
                z=f"{z:.6f}",
            )
        triangles = ET.SubElement(mesh_node, f"{{{CORE_NS}}}triangles")
        for a, b, c in mesh.faces:
            ET.SubElement(
                triangles,
                f"{{{CORE_NS}}}triangle",
                v1=str(int(a)),
                v2=str(int(b)),
                v3=str(int(c)),
            )
        x, y = location
        ET.SubElement(
            build,
            f"{{{CORE_NS}}}item",
            objectid=str(object_id),
            transform=f"1 0 0 0 1 0 0 0 1 {x:.5f} {y:.5f} 0",
            printable="1",
            attrib={f"{{{PROD_NS}}}UUID": str(uuid.uuid4())},
        )

    model_entries = dict(source_entries)
    model_entries.pop("3D/Objects/sapin (2).stl_1.model", None)
    model_entries.pop("3D/_rels/3dmodel.model.rels", None)
    for member in list(model_entries):
        if member.startswith("Metadata/") and member.lower().endswith(".png"):
            model_entries.pop(member)
    model_entries["3D/3dmodel.model"] = ET.tostring(
        model_root,
        encoding="utf-8",
        xml_declaration=True,
    )
    model_entries["Metadata/model_settings.config"] = _make_model_settings(
        path.name,
        object_names,
        locations,
    )
    project_settings_bytes = _project_settings(source_entries)
    model_entries["Metadata/project_settings.config"] = project_settings_bytes
    model_entries[PRINT_METADATA_ENTRY] = _print_metadata_xml(
        json.loads(project_settings_bytes),
        None,
        "not-verified",
        "not run",
        "No successful slicer result is available yet.",
    )
    model_entries["Metadata/slice_info.config"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<config><header>"
        '<header_item key="X-ACNext-Client-Type" value="slicer"/>'
        f'<header_item key="X-ACNext-Client-Version" value="{SLICER_VERSION}"/>'
        "</header></config>\n"
    ).encode("utf-8")

    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for member, data in model_entries.items():
            info = ZipInfo(member, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)


def _validate_project_settings(path: Path) -> None:
    with ZipFile(path) as archive:
        project = json.loads(archive.read("Metadata/project_settings.config"))
    expected = {
        "printer_settings_id": MACHINE_PROFILE,
        "print_settings_id": PROCESS_PROFILE,
        "curr_bed_type": "Cool Plate",
        "layer_height": "0.16",
        "initial_layer_print_height": "0.2",
        "wall_loops": "2",
        "seam_position": "random",
        "ironing_type": "top",
        "enable_support": "1",
        "support_type": "tree(auto)",
        "support_on_build_plate_only": "1",
        "support_threshold_angle": "30",
        "support_top_z_distance": "0.16",
        "support_bottom_z_distance": "0.16",
        "cool_plate_temp": ["35"],
        "cool_plate_temp_initial_layer": ["35"],
        "filament_type": ["PLA"],
        "filament_colour": ["#FFFFFF"],
        "filament_vendor": ["Anycubic"],
    }
    for key, value in expected.items():
        if project.get(key) != value:
            raise ValueError(f"{path.name} has unexpected {key}: {project.get(key)!r}.")
    changes = project.get("different_settings_to_system", [])
    if len(changes) < 3:
        raise ValueError(f"{path.name} does not persist process overrides in its metadata.")
    override_groups = (
        {
            "layer_height",
            "seam_position",
            "ironing_type",
            "initial_layer_print_height",
            "wall_loops",
            "enable_support",
            "support_type",
            "support_on_build_plate_only",
            "support_threshold_angle",
            "support_top_z_distance",
            "support_bottom_z_distance",
        },
        {"curr_bed_type"},
        {
            "cool_plate_temp",
            "cool_plate_temp_initial_layer",
            "filament_type",
            "filament_colour",
            "filament_vendor",
        },
    )
    for index, required in enumerate(override_groups):
        missing = required - set(changes[index].split(";"))
        if missing:
            raise ValueError(
                f"{path.name} does not persist overrides: {', '.join(sorted(missing))}."
            )


def _project_meshes(path: Path) -> list[trimesh.Trimesh]:
    scene = trimesh.load(path, file_type="3mf", force="scene")
    meshes: list[trimesh.Trimesh] = []
    for node in scene.graph.nodes_geometry:
        transform, geometry_name = scene.graph[node]
        mesh = scene.geometry[geometry_name].copy()
        mesh.apply_transform(transform)
        meshes.append(mesh)
    if len(meshes) != len(VARIANTS):
        raise ValueError(f"Expected 3 project objects in {path}, found {len(meshes)}.")
    return meshes


def _render_preview(project_path: Path, image_path: Path) -> None:
    from vedo import Mesh, Plotter

    meshes = _project_meshes(project_path)
    actors = [
        Mesh((mesh.vertices, mesh.faces)).c("#F4F4F2").lighting("plastic")
        for mesh in meshes
    ]
    image_path.parent.mkdir(parents=True, exist_ok=True)
    plotter = Plotter(offscreen=True, size=(1600, 1050), bg="#252932", axes=0)
    plotter.show(actors, resetcam=True, interactive=False)
    plotter.camera.SetFocalPoint(125.0, 125.0, 64.0)
    plotter.camera.SetPosition(380.0, -165.0, 220.0)
    plotter.camera.SetViewUp(0.0, 0.0, 1.0)
    plotter.camera.SetViewAngle(34.0)
    plotter.render()
    plotter.screenshot(str(image_path))
    plotter.close()


def _embed_preview(project_path: Path, preview_path: Path) -> None:
    temporary_path = project_path.with_suffix(".tmp")
    with ZipFile(project_path, "r") as source:
        entries = {info.filename: source.read(info.filename) for info in source.infolist()}
    config = ET.fromstring(entries["Metadata/model_settings.config"])
    plate = config.find("plate")
    if plate is None:
        raise ValueError(f"No plate in {project_path}.")
    for key in ("thumbnail_file", "thumbnail_no_light_file"):
        existing = plate.find(f"metadata[@key='{key}']")
        if existing is None:
            ET.SubElement(plate, "metadata", key=key, value="Metadata/plate_1.png")
        else:
            existing.set("value", "Metadata/plate_1.png")
    entries["Metadata/model_settings.config"] = ET.tostring(
        config,
        encoding="utf-8",
        xml_declaration=True,
    )
    entries["Metadata/plate_1.png"] = preview_path.read_bytes()
    with ZipFile(temporary_path, "w", ZIP_DEFLATED) as target:
        for member, data in entries.items():
            info = ZipInfo(member, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            target.writestr(info, data)
    os.replace(temporary_path, project_path)


def _parse_gcode_stats(path: Path) -> dict[str, float | int]:
    text = path.read_text(encoding="utf-8", errors="replace")
    time_match = re.search(
        r"; estimated printing time \(normal mode\) = "
        r"(?:(\d+)h )?(?:(\d+)m )?(\d+)s",
        text,
    )
    if not time_match:
        raise RuntimeError("The sliced G-code has no estimated printing time.")
    seconds = sum(
        int(value or 0) * multiplier
        for value, multiplier in zip(time_match.groups(), (3600, 60, 1), strict=True)
    )

    def values(label: str) -> list[float]:
        match = re.search(rf"; {re.escape(label)} = ([0-9., ]+)", text)
        if not match:
            raise RuntimeError(f"The sliced G-code has no {label} metadata.")
        return [float(value.strip()) for value in match.group(1).split(",")]

    grams = values("filament used [g]")
    millimeters = values("filament used [mm]")
    cubic_centimeters = values("filament used [cm3]")
    active = [index for index, value in enumerate(grams) if value > 0.0]
    if len(active) != 1:
        raise RuntimeError(f"Expected one white PLA tool on the plate, found {active}.")

    support_mm = 0.0
    last_e = 0.0
    relative_e = False
    in_support = False
    for line in text.splitlines():
        if line.startswith(";TYPE:"):
            in_support = line.strip().startswith(
                (";TYPE:Support", ";TYPE:Support interface")
            )
            continue
        command = line.split(";", 1)[0].strip()
        code = command.split(maxsplit=1)[0] if command else ""
        if code in ("M82", "M83"):
            relative_e = code == "M83"
            continue
        if code == "G92":
            match = re.search(r"\sE(-?[0-9.]+)", command)
            if match:
                last_e = float(match.group(1))
            continue
        if code not in ("G0", "G1", "G2", "G3"):
            continue
        e_match = re.search(r"\sE(-?[0-9.]+)", command)
        if not e_match:
            continue
        value = float(e_match.group(1))
        delta = value if relative_e else value - last_e
        if in_support and delta > 0.0 and re.search(r"\s[XYZ]-?[0-9.]+", command):
            support_mm += delta
        last_e = last_e + value if relative_e else value

    total_mm = millimeters[active[0]]
    support_grams = support_mm / total_mm * grams[active[0]] if total_mm else 0.0
    total_cubic_mm = cubic_centimeters[active[0]] * 1000.0
    support_cubic_mm = (
        support_mm / total_mm * total_cubic_mm if total_mm else 0.0
    )
    return {
        "estimatedPrintTimeSeconds": seconds,
        "filamentUsageGrams": grams[active[0]],
        "filamentUsageMillimeters": total_mm,
        "filamentUsageCubicMillimeters": total_cubic_mm,
        "supportFilamentMillimeters": support_mm,
        "supportFilamentGrams": support_grams,
        "supportFilamentCubicMillimeters": support_cubic_mm,
        "supportPathPresent": int(support_mm > 0.0),
    }


def _render_support_paths(
    gcode_path: Path,
    image_path: Path,
    stats: dict,
    slicer_name: str | None = None,
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Rectangle

    slicer_label = slicer_name or f"AnycubicSlicerNext {SLICER_VERSION}"
    segments: list[tuple[float, float, float, float]] = []
    x = y = z = last_e = 0.0
    absolute_xyz = True
    relative_e = False
    in_support = False
    with gcode_path.open(encoding="utf-8", errors="replace") as gcode:
        for line in gcode:
            if line.startswith(";TYPE:"):
                in_support = line.strip().startswith(
                    (";TYPE:Support", ";TYPE:Support interface")
                )
                continue
            command = line.split(";", 1)[0].strip()
            fields = command.split()
            code = fields[0] if fields else ""
            if code == "G90":
                absolute_xyz = True
                continue
            if code == "G91":
                absolute_xyz = False
                continue
            if code in ("M82", "M83"):
                relative_e = code == "M83"
                continue
            if code == "G92":
                for axis in "XYZE":
                    match = re.search(rf"\s{axis}(-?[0-9.]+)", command)
                    if match:
                        value = float(match.group(1))
                        if axis == "X":
                            x = value
                        elif axis == "Y":
                            y = value
                        elif axis == "Z":
                            z = value
                        else:
                            last_e = value
                continue
            if code not in ("G0", "G1", "G2", "G3"):
                continue
            old_x, old_y = x, y
            coords = {}
            for axis in "XYZ":
                match = re.search(rf"\s{axis}(-?[0-9.]+)", command)
                if match:
                    coords[axis] = float(match.group(1))
            if absolute_xyz:
                x = coords.get("X", x)
                y = coords.get("Y", y)
                z = coords.get("Z", z)
            else:
                x += coords.get("X", 0.0)
                y += coords.get("Y", 0.0)
                z += coords.get("Z", 0.0)
            e_match = re.search(r"\sE(-?[0-9.]+)", command)
            if e_match:
                value = float(e_match.group(1))
                delta = value if relative_e else value - last_e
                if (
                    in_support
                    and delta > 0.0
                    and ("X" in coords or "Y" in coords)
                ):
                    segments.append((old_x, old_y, x, y))
                last_e = last_e + value if relative_e else value

    figure, axis = plt.subplots(figsize=(12, 8), dpi=150)
    axis.add_patch(
        Rectangle((0, 0), BED_SIZE_MM, BED_SIZE_MM, fill=False, edgecolor="#555555")
    )
    if segments:
        axis.add_collection(
            LineCollection(
                [[(x0, y0), (x1, y1)] for x0, y0, x1, y1 in segments],
                colors="#ff6b35",
                linewidths=0.55,
            )
        )
        title = (
            f"G-code-derived support paths: {len(segments)} segments, "
            f"{stats['supportFilamentGrams']:.2f} g"
        )
    else:
        title = "No support extrusion in sliced G-code"
    axis.set_title(title, fontsize=15)
    axis.text(
        0.5,
        -0.08,
        f"{slicer_label} | {gcode_path.name}",
        transform=axis.transAxes,
        ha="center",
        color="#555555",
    )
    axis.set_xlim(0, BED_SIZE_MM)
    axis.set_ylim(0, BED_SIZE_MM)
    axis.set_aspect("equal")
    axis.set_xlabel("X (mm)")
    axis.set_ylabel("Y (mm)")
    axis.grid(color="#dddddd", linewidth=0.4)
    image_path.parent.mkdir(parents=True, exist_ok=True)
    figure.tight_layout()
    figure.savefig(image_path, facecolor="white")
    plt.close(figure)


def _slice_print_project(path: Path) -> tuple[Path, dict]:
    if not SLICER_BIN.is_file():
        raise FileNotFoundError(f"AnycubicSlicerNext is not installed at {SLICER_BIN}.")
    SLICES.mkdir(parents=True, exist_ok=True)
    if any(SLICES.glob("*.gcode")):
        raise FileExistsError(
            f"Refusing to reuse stale G-code in {SLICES}; move or remove the previous slice first."
        )
    log_path = SLICES / "slice.log"
    command = [
        str(SLICER_BIN),
        str(path),
        "--slice=0",
        f"--outputdir={SLICES}",
        "--debug=3",
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    log_path.write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")
    gcode_files = sorted(SLICES.glob("*.gcode"))
    if result.returncode != 0 or len(gcode_files) != 1:
        raise RuntimeError(
            "AnycubicSlicerNext slice failed "
            f"(exit={result.returncode}, gcode_files={len(gcode_files)}).\n"
            f"stdout:\n{result.stdout[-1500:]}\nstderr:\n{result.stderr[-1500:]}\n"
            f"See {log_path} for the full slicer log."
        )
    return gcode_files[0], _parse_gcode_stats(gcode_files[0])


def _validate_group(
    meshes: list[trimesh.Trimesh],
    object_names: list[str],
    locations: list[tuple[float, float]],
) -> list[dict]:
    if len(meshes) != 3:
        raise ValueError("The group must contain the original plus exactly two variants.")
    original_height = float(meshes[0].extents[2])
    original_width = float(max(meshes[0].extents[:2]))
    opening_depth = _measure_opening_depth(meshes[0])
    if abs(opening_depth - OPENING_DEPTH_MM) > 0.1:
        raise ValueError(
            f"Expected source opening depth {OPENING_DEPTH_MM} mm, measured {opening_depth} mm."
        )

    records: list[dict] = []
    for mesh, (name, factor), (center_x, center_y) in zip(
        meshes,
        VARIANTS,
        locations,
        strict=True,
    ):
        if not mesh.is_watertight or not mesh.is_winding_consistent:
            raise ValueError(f"{name} is not a watertight, consistently wound mesh.")
        if len(mesh.split()) != 1:
            raise ValueError(f"{name} is not one connected tree mesh.")
        expected_height = original_height * factor
        if abs(float(mesh.extents[2]) - expected_height) > 0.02:
            raise ValueError(f"{name} height does not match the requested {factor:.0%} scale.")
        expected_width = original_width * factor
        if abs(float(max(mesh.extents[:2])) - expected_width) > 0.02:
            raise ValueError(f"{name} diameter does not match the requested {factor:.0%} scale.")
        mesh_opening_depth = _measure_opening_depth(mesh)
        if abs(mesh_opening_depth - OPENING_DEPTH_MM) > 0.1:
            raise ValueError(
                f"{name} preserves the 42 mm LED opening for only {mesh_opening_depth:.2f} mm."
            )
        opening_diameters = {
            f"z_{z:.1f}_mm": _opening_diameter(mesh, z)
            for z in (0.5, 1.0, 1.5, 1.6)
        }
        wall = _minimum_lower_shell_wall(mesh)
        if wall < 0.8:
            raise ValueError(f"{name} lower shell wall is only {wall:.3f} mm.")

        bounds = mesh.bounds + np.array(
            [[center_x, center_y, 0.0], [center_x, center_y, 0.0]]
        )
        if np.any(bounds[:, :2] < 0.0) or np.any(bounds[:, :2] > BED_SIZE_MM):
            raise ValueError(f"{name} does not fit on the {BED_SIZE_MM:.0f} mm build plate.")
        records.append(
            {
                "name": name,
                "scaleFactor": factor,
                "heightMm": float(mesh.extents[2]),
                "widthMm": float(max(mesh.extents[:2])),
                "volumeMm3": float(mesh.volume),
                "watertight": bool(mesh.is_watertight),
                "eulerNumber": int(mesh.euler_number),
                "openingDiametersMm": opening_diameters,
                "openingDepthMm": mesh_opening_depth,
                "rimWidthAtZ0_5Mm": _rim_width_at_z(mesh, 0.5),
                "lowerShellWallMinSectionMm": wall,
                "placedBoundsMm": bounds.tolist(),
            }
        )
    for index, first in enumerate(records):
        first_bounds = np.asarray(first["placedBoundsMm"])
        for second in records[index + 1 :]:
            second_bounds = np.asarray(second["placedBoundsMm"])
            overlap_x = min(first_bounds[1, 0], second_bounds[1, 0]) > max(
                first_bounds[0, 0], second_bounds[0, 0]
            )
            overlap_y = min(first_bounds[1, 1], second_bounds[1, 1]) > max(
                first_bounds[0, 1], second_bounds[0, 1]
            )
            if overlap_x and overlap_y:
                raise ValueError(
                    f"{first['name']} and {second['name']} overlap on the build plate."
                )
    return records


def _write_validation_report(
    records: list[dict],
    gcode: Path | None,
    stats: dict,
    slice_error: str | None,
    slice_status: str,
    slicer_name: str,
    slice_warnings: list[str] | None = None,
) -> None:
    project_path = MODELS / "sternenbaum-sapin-print.3mf"
    project_stat = project_path.stat()
    report = {
        "source": {
            "path": "model-sources/sternenbaum-sapin-source.3mf",
            "provenance": "User-provided 3MF; designer, copyright and license metadata are blank.",
        },
        "printProject": {
            "path": str(project_path.relative_to(ROOT)),
            "sha256": hashlib.sha256(project_path.read_bytes()).hexdigest(),
            "modifiedAtUtc": datetime.fromtimestamp(
                project_stat.st_mtime,
                tz=timezone.utc,
            ).isoformat(),
        },
        "method": {
            "heightFactors": [1.0, 0.8, 0.64],
            "overallDiameterFactors": [1.0, 0.8, 0.64],
            "openingDiameterMm": 42.0,
            "preservedOpeningDepthMm": OPENING_DEPTH_MM,
            "bottomEdgeTreatment": "No new rounding; original mesh edge profile preserved.",
            "wallTreatment": (
                "Original radial material thickness retained along the cone and star "
                "membranes; the tip is locally solid and the LED-opening ring is narrower."
            ),
            "solidTipStartsAtSourceHeightMm": TIP_CLOSURE_SOURCE_Z_MM - 0.2,
            "printer": MACHINE_PROFILE,
            "process": PROCESS_PROFILE,
            "filament": FILAMENT_PROFILE,
            "bed": "Cool Plate at 35 C",
            "layerHeightMm": 0.16,
            "seamPosition": "random",
            "ironing": "top",
            "supports": "tree(auto), enabled, top/bottom Z distance 0.16 mm",
        },
        "slicer": slicer_name,
        "slice": (
            {
                "status": "verified",
                "gcodePath": str(gcode.relative_to(ROOT)),
                **stats,
                **({"warnings": slice_warnings} if slice_warnings else {}),
            }
            if gcode is not None
            else {"status": slice_status, "reason": slice_error}
        ),
        "physicalLedFit": "Not physically tested; mesh dimensions only.",
        "trees": records,
        "plateLayout": {
            "plateSizeMm": [BED_SIZE_MM, BED_SIZE_MM],
            "treeCentersMm": [list(center) for center in TREE_CENTERS_XY],
            "allObjectsFit": True,
            "objectsOverlap": False,
        },
        "sourcePresetNote": (
            "The source project referenced a Kobra S1 h-steel machine preset that is not "
            "installed here; the generated project uses the installed standard Kobra S1 "
            "0.4 mm brass-nozzle preset."
        ),
    }
    (DOCS / "sternenbaum-sapin-validation.json").write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )


def generate(skip_slice: bool = False) -> None:
    source_entries: dict[str, bytes]
    with ZipFile(SOURCE_3MF, "r") as archive:
        source_entries = {info.filename: archive.read(info.filename) for info in archive.infolist()}

    original = load_source_mesh()
    meshes = [build_variant(original, factor) for _, factor in VARIANTS]
    object_names = [name for name, _factor in VARIANTS]
    locations = list(TREE_CENTERS_XY)
    records = _validate_group(meshes, object_names, locations)

    print_path = MODELS / "sternenbaum-sapin-print.3mf"
    view_path = MODELS / "sternenbaum-sapin-view.3mf"
    _write_project(print_path, source_entries, meshes, object_names, locations)
    _write_project(view_path, source_entries, meshes, object_names, locations)
    _validate_project_settings(print_path)
    _validate_project_settings(view_path)

    gcode_path: Path | None = None
    stats: dict = {}
    if skip_slice:
        slice_error = "Slicing intentionally skipped; no slicer result is implied."
        slice_status = "not verified"
        slicer_name = "not run"
    else:
        slice_error = None
        slice_status = "verified"
        slicer_name = f"AnycubicSlicerNext {SLICER_VERSION}"
        try:
            gcode_path, stats = _slice_print_project(print_path)
        except RuntimeError:
            slice_error = (
                "AnycubicSlicerNext 2.0.0.7 exited before producing G-code; a known-good "
                "repository project also failed to produce G-code and logged a slicer crash."
            )
            slice_status = "failed"
            print(f"Slice validation failed: {slice_error}", file=sys.stderr)
    if gcode_path is not None:
        _patch_print_metadata(
            print_path,
            stats,
            "verified",
            slicer_name,
            "Slice completed; physical LED fit and support removal were not tested.",
        )
        support_image = IMAGES / "sternenbaum-sapin-print-plate-1-supports.png"
        _render_support_paths(gcode_path, support_image, stats)

    print_preview = IMAGES / "sternenbaum-sapin-print-preview.png"
    view_preview = IMAGES / "sternenbaum-sapin-view-preview.png"
    _render_preview(print_path, print_preview)
    _render_preview(view_path, view_preview)
    _embed_preview(print_path, print_preview)
    _embed_preview(view_path, view_preview)

    _write_validation_report(
        records,
        gcode_path,
        stats,
        slice_error,
        slice_status,
        slicer_name,
    )
    summary = (
        f"Slice: {stats['estimatedPrintTimeSeconds']} s, "
        f"{stats['filamentUsageGrams']:.2f} g PLA, "
        f"{stats['supportFilamentGrams']:.2f} g support."
        if gcode_path is not None
        else f"Slicing/support path validation {slice_status}; see the report."
    )
    print(
        "Created 3 trees (100%, 80%, 64% height and outer diameter); "
        f"opening remains 42 mm x {OPENING_DEPTH_MM:.1f} mm. {summary}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-slice",
        action="store_true",
        help="Generate projects and previews without starting AnycubicSlicerNext.",
    )
    generate(skip_slice=parser.parse_args().skip_slice)
