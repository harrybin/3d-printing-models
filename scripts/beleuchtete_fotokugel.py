"""Generate a private, photo-derived spherical lithophane ornament."""

from __future__ import annotations

import argparse
import json
import logging
import math
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
SLUG = "beleuchtete-fotokugel"
PRINT_METADATA_ENTRY = "Metadata/ghouls_grip_print_metadata.xml"
COMPATIBLE_PROJECT_VERSION = "2.0.0.3"
COMPATIBLE_PRINT_SETTINGS_ID = "0.08mm photo 0.2 (uncalibrated)"
COMPATIBLE_PRINTER_SETTINGS_ID = "Kobra S1 0.2 hardened steel (uncalibrated)"
COMPATIBLE_FILAMENT_SETTINGS_ID = "Anycubic PLA 0.2 (uncalibrated)"
PROFILE_BASIS = (
    "Uncalibrated 0.2 mm hardened-steel profile derived from official "
    "Kobra S1 0.25 mm profiles; Arachne wall generator. Physical tuning required."
)
RADIUS_MM = 45.0
BASE_WALL_MM = 1.6
MIN_WALL_MM = 0.8
MAX_WALL_MM = 2.2
LED_HOLE_DIAMETER_MM = 8.0
LITHO_LONGITUDE_DEGREES = 55.0
LITHO_LATITUDE_DEGREES = 38.0
LAYER_HEIGHT_MM = 0.08
NOZZLE_DIAMETER_MM = 0.2
FILAMENT_DIAMETER_MM = 1.75
MACHINE_SOURCE_PROFILE_FILENAME = Path("machine") / "Anycubic Kobra S1 0.25 nozzle.json"
PROCESS_SOURCE_PROFILE_FILENAME = Path("process") / "0.08mm Standard @Anycubic Kobra S1 0.25 nozzle.json"
FILAMENT_SOURCE_PROFILE_FILENAME = Path("filament") / "Anycubic PLA @Anycubic Kobra S1 0.25 nozzle.json"
MACHINE_PROFILE_FILENAME = "kobra-s1-020-machine.json"
PROCESS_PROFILE_FILENAME = "kobra-s1-008-process.json"
FILAMENT_PROFILE_FILENAME = "generic-pla-white-02.json"
MACHINE_OVERRIDE_KEYS = (
    "curr_bed_type",
    "nozzle_diameter",
    "nozzle_type",
    "printer_variant",
    "host_type",
    "max_layer_height",
    "min_layer_height",
    "layer_gcode",
    "retraction_distances_when_cut",
)
FILAMENT_OVERRIDE_KEYS = (
    "filament_colour",
    "hot_plate_temp",
    "hot_plate_temp_initial_layer",
)

LOGGER = logging.getLogger("beleuchtete_fotokugel")


def crop_and_prepare_photo(photo_path: Path) -> np.ndarray:
    """Crop the supplied image around both people and prepare a local grayscale map."""
    with Image.open(photo_path) as source:
        rgb = np.asarray(source.convert("RGB"))

    height, width = rgb.shape[:2]
    crop = rgb[
        round(height * 0.08) : round(height * 0.90),
        round(width * 0.12) : round(width * 0.90),
    ]
    if crop.size == 0:
        raise ValueError(f"Photo crop is empty for {photo_path}")

    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    equalized = cv2.createCLAHE(clipLimit=1.7, tileGridSize=(8, 8)).apply(gray)
    softened = cv2.GaussianBlur(equalized, (3, 3), 0.55)
    normalized = cv2.normalize(
        softened, None, alpha=14, beta=241, norm_type=cv2.NORM_MINMAX
    )
    return normalized.astype(np.uint8)


def luminance_to_wall_thickness(
    luminance: np.ndarray,
    *,
    minimum_mm: float = MIN_WALL_MM,
    maximum_mm: float = MAX_WALL_MM,
) -> np.ndarray:
    """Map dark pixels to thicker walls and bright pixels to thinner walls."""
    if not 0 < minimum_mm < maximum_mm:
        raise ValueError("Wall thickness limits must satisfy 0 < minimum < maximum.")
    brightness = np.asarray(luminance, dtype=np.float32) / 255.0
    return minimum_mm + np.power(1.0 - brightness, 1.05) * (
        maximum_mm - minimum_mm
    )


def simulate_transmitted_brightness(
    wall_thickness_mm: np.ndarray,
    *,
    attenuation_per_mm: float = 0.9,
) -> np.ndarray:
    """Simulate normalized single-wall light transmission from actual wall thickness."""
    if attenuation_per_mm <= 0:
        raise ValueError("Attenuation must be greater than zero.")
    thickness = np.asarray(wall_thickness_mm, dtype=np.float32)
    minimum = float(np.min(thickness))
    maximum = float(np.max(thickness))
    if maximum <= minimum:
        return np.ones_like(thickness)

    transmission = np.exp(-attenuation_per_mm * (thickness - minimum))
    darkest = math.exp(-attenuation_per_mm * (maximum - minimum))
    return np.clip((transmission - darkest) / (1.0 - darkest), 0.0, 1.0)


def _sample_photo_luminance(
    luminance: np.ndarray,
    longitude: np.ndarray,
    latitude: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    longitude_half = math.radians(LITHO_LONGITUDE_DEGREES)
    latitude_half = math.radians(LITHO_LATITUDE_DEGREES)
    u = longitude / longitude_half
    v = latitude / latitude_half
    mask = (np.abs(u) <= 1.0) & (np.abs(v) <= 1.0)

    source_y = ((1.0 - v) * 0.5 * (luminance.shape[0] - 1)).astype(np.float32)
    source_x = ((u + 1.0) * 0.5 * (luminance.shape[1] - 1)).astype(np.float32)
    sampled = cv2.remap(
        luminance,
        source_x,
        source_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )

    edge_distance = np.minimum(1.0 - np.abs(u), 1.0 - np.abs(v))
    fade = np.clip(edge_distance / 0.10, 0.0, 1.0)
    fade = fade * fade * (3.0 - 2.0 * fade)
    return sampled, mask, fade


def build_spherical_shell(
    luminance: np.ndarray,
    *,
    latitude_steps: int = 384,
    longitude_steps: int = 768,
) -> tuple[trimesh.Trimesh, np.ndarray]:
    """Build a watertight hollow sphere with a photo-driven variable inner wall."""
    if latitude_steps < 16 or longitude_steps < 32:
        raise ValueError("Sphere sampling resolution is too low to form a stable mesh.")

    hole_radius = LED_HOLE_DIAMETER_MM / 2.0
    hole_angle = math.asin(hole_radius / RADIUS_MM)
    top_latitude = math.pi / 2.0 - hole_angle
    latitudes = np.linspace(
        -math.pi / 2.0 + math.pi / latitude_steps,
        top_latitude,
        latitude_steps,
    )
    longitudes = np.linspace(-math.pi, math.pi, longitude_steps, endpoint=False)
    latitude, longitude = np.meshgrid(latitudes, longitudes, indexing="ij")

    sampled, photo_mask, fade = _sample_photo_luminance(
        luminance, longitude, latitude
    )
    photo_thickness = luminance_to_wall_thickness(sampled)
    wall_thickness = np.full(latitude.shape, BASE_WALL_MM, dtype=np.float32)
    wall_thickness[photo_mask] = (
        BASE_WALL_MM
        + (photo_thickness[photo_mask] - BASE_WALL_MM) * fade[photo_mask]
    )

    cos_latitude = np.cos(latitude)
    direction = np.stack(
        (
            cos_latitude * np.sin(longitude),
            -cos_latitude * np.cos(longitude),
            np.sin(latitude),
        ),
        axis=-1,
    )
    center = np.array((0.0, 0.0, RADIUS_MM), dtype=np.float64)
    outer = center + RADIUS_MM * direction
    inner_radii = RADIUS_MM - wall_thickness
    inner = center + inner_radii[..., None] * direction

    ring_vertex_count = latitude_steps * longitude_steps
    outer_vertices = outer.reshape(-1, 3)
    inner_vertices = inner.reshape(-1, 3)
    outer_pole = np.array(((0.0, 0.0, 0.0),), dtype=np.float64)
    inner_pole = np.array(((0.0, 0.0, BASE_WALL_MM),), dtype=np.float64)
    vertices = np.vstack((outer_vertices, inner_vertices, outer_pole, inner_pole))

    indices = np.arange(ring_vertex_count, dtype=np.int64).reshape(
        latitude_steps, longitude_steps
    )
    following = np.roll(indices, -1, axis=1)
    a = indices[:-1].reshape(-1)
    b = following[:-1].reshape(-1)
    c = following[1:].reshape(-1)
    d = indices[1:].reshape(-1)
    outer_faces = np.column_stack((a, b, c, a, c, d)).reshape(-1, 3)
    inner_offset = ring_vertex_count
    inner_faces = np.column_stack(
        (
            a + inner_offset,
            c + inner_offset,
            b + inner_offset,
            a + inner_offset,
            d + inner_offset,
            c + inner_offset,
        )
    ).reshape(-1, 3)

    columns = np.arange(longitude_steps, dtype=np.int64)
    next_columns = (columns + 1) % longitude_steps
    outer_first = indices[0]
    inner_first = indices[0] + inner_offset
    outer_last = indices[-1]
    inner_last = indices[-1] + inner_offset
    outer_pole_index = 2 * ring_vertex_count
    inner_pole_index = outer_pole_index + 1
    outer_fan = np.column_stack(
        (np.full(longitude_steps, outer_pole_index), outer_first[next_columns], outer_first)
    )
    inner_fan = np.column_stack(
        (np.full(longitude_steps, inner_pole_index), inner_first, inner_first[next_columns])
    )
    rim_faces = np.vstack(
        (
            np.column_stack(
                (outer_last, inner_last, np.roll(inner_last, -1))
            ),
            np.column_stack(
                (outer_last, np.roll(inner_last, -1), np.roll(outer_last, -1))
            ),
        )
    )
    faces = np.vstack((outer_faces, inner_faces, outer_fan, inner_fan, rim_faces))

    shell = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    shell.fix_normals()
    if not shell.is_watertight or not shell.is_winding_consistent:
        raise ValueError("Spherical shell failed watertightness or winding validation.")
    if shell.volume < 0:
        shell.invert()
    if shell.volume <= 0:
        raise ValueError("Spherical shell has non-positive volume.")
    return shell, wall_thickness


def add_hanger_loop(shell: trimesh.Trimesh) -> trimesh.Trimesh:
    """Fuse a small rear-offset hanger loop to the single-piece spherical shell."""
    loop = trimesh.creation.torus(
        major_radius=4.0,
        minor_radius=1.2,
        major_sections=64,
        minor_sections=16,
    )
    rotation = trimesh.transformations.rotation_matrix(math.pi / 2.0, (1.0, 0.0, 0.0))
    loop.apply_transform(rotation)
    loop.apply_translation((0.0, 8.0, 93.2))
    combined = trimesh.boolean.union((shell, loop), engine="manifold")
    if isinstance(combined, list):
        combined = trimesh.util.concatenate(combined)
    if not isinstance(combined, trimesh.Trimesh):
        raise TypeError("Manifold union did not return a triangle mesh.")
    combined.fix_normals()
    if not combined.is_watertight or not combined.is_winding_consistent:
        raise ValueError("Fused hanger loop failed watertightness or winding validation.")
    if combined.volume < 0:
        combined.invert()
    return combined


def _metadata_xml(values: dict[str, str]) -> bytes:
    root = ET.Element("ghouls-grip-print-metadata", {"version": "1"})
    for name, value in values.items():
        ET.SubElement(root, "metadata", {"name": name, "value": value})
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _add_metadata_content_type(content_types: bytes) -> bytes:
    root = ET.fromstring(content_types)
    namespace = "http://schemas.openxmlformats.org/package/2006/content-types"
    part_name = f"/{PRINT_METADATA_ENTRY}"
    if not any(node.get("PartName") == part_name for node in root):
        ET.SubElement(
            root,
            f"{{{namespace}}}Override",
            {"PartName": part_name, "ContentType": "application/xml"},
        )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _process_override_keys(process: dict[str, Any]) -> tuple[str, ...]:
    fixed_keys = (
        "layer_height",
        "initial_layer_print_height",
        "wall_generator",
        "seam_position",
        "ironing_type",
        "enable_support",
        "support_type",
        "support_style",
        "support_threshold_angle",
        "support_on_build_plate_only",
        "support_top_z_distance",
        "support_bottom_z_distance",
        "wall_loops",
        "sparse_infill_density",
    )
    line_width_keys = tuple(sorted(key for key in process if "line_width" in key))
    return tuple(dict.fromkeys((*fixed_keys, *line_width_keys)))


def _project_settings(
    machine: dict[str, Any],
    process: dict[str, Any],
    filament: dict[str, Any],
) -> dict[str, Any]:
    process_keys = _process_override_keys(process)
    machine_keys = tuple(
        key for key in MACHINE_OVERRIDE_KEYS if key != "curr_bed_type"
    )
    filament_keys = FILAMENT_OVERRIDE_KEYS
    settings: dict[str, Any] = {
        "version": COMPATIBLE_PROJECT_VERSION,
        "print_settings_id": process["print_settings_id"],
        "printer_settings_id": machine["printer_settings_id"],
        "filament_settings_id": filament["filament_settings_id"],
        "curr_bed_type": "Cool Plate",
    }
    settings.update(
        {key: process[key] for key in process_keys if key in process}
    )
    settings.update({key: machine[key] for key in machine_keys if key in machine})
    settings.update({key: filament[key] for key in filament_keys if key in filament})
    settings["different_settings_to_system"] = [
        ";".join(process_keys),
        ";".join(MACHINE_OVERRIDE_KEYS),
        ";".join(filament_keys),
    ]
    return settings


def _replace_3mf_entries(source: Path, destination: Path, replacements: dict[str, bytes]) -> None:
    """Copy a 3MF archive while replacing only its declared metadata entries."""
    with zipfile.ZipFile(source, "r") as original, zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as updated:
        present: set[str] = set()
        for item in original.infolist():
            if item.filename in replacements:
                updated.writestr(item.filename, replacements[item.filename])
                present.add(item.filename)
            else:
                updated.writestr(item, original.read(item.filename))
        for name, data in replacements.items():
            if name not in present:
                updated.writestr(name, data)


def write_view_project(
    mesh: trimesh.Trimesh,
    output_path: Path,
    *,
    machine_profile: Path,
    process_profile: Path,
    filament_profile: Path,
) -> None:
    """Write the presentation 3MF with its custom print defaults and metadata."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(output_path, file_type="3mf")
    settings = _project_settings(
        _read_json(machine_profile),
        _read_json(process_profile),
        _read_json(filament_profile),
    )
    replacements = {
        PRINT_METADATA_ENTRY: _metadata_xml(
            {
                "status": "not-verified",
                "plateCount": "1",
                "bedType": "Global: Cool Plate; Plate 1: Cool Plate",
                "printer": "Anycubic Kobra S1",
                "profileBasis": PROFILE_BASIS,
                "nozzleDiameterMm": str(NOZZLE_DIAMETER_MM),
                "layerHeightMm": str(LAYER_HEIGHT_MM),
                "material": "Generic white PLA",
                "supportPolicy": (
                    "enable_support=1; support_type=tree(auto); "
                    f"support_top_z_distance={LAYER_HEIGHT_MM}; "
                    f"support_bottom_z_distance={LAYER_HEIGHT_MM}"
                ),
                "seamPosition": "random",
                "ironingType": "top",
                "estimatedPrintTimeSeconds": "unknown",
                "filamentUsageGrams": "unknown",
                "filamentUsageMillimeters": "unknown",
                "filamentUsageCubicMillimeters": "unknown",
                "supportFilamentGrams": "unknown",
                "supportFilamentMillimeters": "unknown",
                "supportFilamentCubicMillimeters": "unknown",
            }
        )
    }
    replacements["Metadata/project_settings.config"] = json.dumps(
        settings, ensure_ascii=False, indent=2
    ).encode("utf-8")
    with zipfile.ZipFile(output_path, "r") as archive:
        content_types = archive.read("[Content_Types].xml")
    replacements["[Content_Types].xml"] = _add_metadata_content_type(content_types)
    _replace_3mf_entries(output_path, output_path.with_suffix(".tmp.3mf"), replacements)
    output_path.with_suffix(".tmp.3mf").replace(output_path)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def prepare_slicer_profiles(profile_root: Path, directory: Path) -> tuple[Path, Path, Path]:
    """Create isolated local profiles without modifying slicer installations."""
    machine = _read_json(profile_root / MACHINE_SOURCE_PROFILE_FILENAME)
    machine.update(
        {
            "name": COMPATIBLE_PRINTER_SETTINGS_ID,
            "printer_settings_id": COMPATIBLE_PRINTER_SETTINGS_ID,
            "printer_variant": str(NOZZLE_DIAMETER_MM),
            "nozzle_diameter": [str(NOZZLE_DIAMETER_MM)],
            "nozzle_type": "hardened_steel",
            "min_layer_height": ["0.04"],
            "max_layer_height": ["0.14"],
            "host_type": "moonraker",
            "default_print_profile": COMPATIBLE_PRINT_SETTINGS_ID,
            "default_filament_profile": [COMPATIBLE_FILAMENT_SETTINGS_ID],
            "layer_gcode": "G92 E0",
            "retraction_distances_when_cut": ["18"],
        }
    )

    process = _read_json(profile_root / PROCESS_SOURCE_PROFILE_FILENAME)
    process.update(
        {
            "name": COMPATIBLE_PRINT_SETTINGS_ID,
            "print_settings_id": COMPATIBLE_PRINT_SETTINGS_ID,
            "compatible_printers": [COMPATIBLE_PRINTER_SETTINGS_ID],
            "layer_height": str(LAYER_HEIGHT_MM),
            "initial_layer_print_height": "0.12",
            "wall_generator": "arachne",
            "seam_position": "random",
            "ironing_type": "top",
            "enable_support": "1",
            "support_type": "tree(auto)",
            "support_style": "tree_strong",
            "support_threshold_angle": "15",
            "support_on_build_plate_only": "1",
            "support_top_z_distance": str(LAYER_HEIGHT_MM),
            "support_bottom_z_distance": str(LAYER_HEIGHT_MM),
            "wall_loops": "4",
            "sparse_infill_density": "100%",
        }
    )
    for key in process:
        if "line_width" in key:
            process[key] = (
                "0.24"
                if key in {"initial_layer_line_width", "inner_wall_line_width", "sparse_infill_line_width"}
                else "0.22"
            )

    filament = _read_json(profile_root / FILAMENT_SOURCE_PROFILE_FILENAME)
    filament.update(
        {
            "name": COMPATIBLE_FILAMENT_SETTINGS_ID,
            "filament_settings_id": [COMPATIBLE_FILAMENT_SETTINGS_ID],
            "inherits": "",
            "filament_type": ["PLA"],
            "filament_vendor": ["Generic"],
            "filament_colour": ["#FFFFFF"],
            "compatible_printers": [COMPATIBLE_PRINTER_SETTINGS_ID],
            "hot_plate_temp": ["35"],
            "hot_plate_temp_initial_layer": ["35"],
        }
    )

    directory.mkdir(parents=True, exist_ok=True)
    machine_path = directory / MACHINE_PROFILE_FILENAME
    process_path = directory / PROCESS_PROFILE_FILENAME
    filament_path = directory / FILAMENT_PROFILE_FILENAME
    _write_json(machine_path, machine)
    _write_json(process_path, process)
    _write_json(filament_path, filament)
    return machine_path, process_path, filament_path


def _gcode_metrics(gcode: str) -> dict[str, Any]:
    time_match = re.search(
        r";\s*estimated printing time \(normal mode\)\s*=\s*(.+)", gcode, re.IGNORECASE
    )
    grams_match = re.search(r";\s*filament used \[g\]\s*=\s*([0-9.]+)", gcode)
    millimeters_match = re.search(
        r";\s*filament used \[mm\]\s*=\s*([0-9.]+)", gcode
    )
    layer_count = sum(line.startswith(";LAYER_CHANGE") for line in gcode.splitlines())
    support_length = 0.0
    current_type = ""
    relative_e = False
    relative_xy = False
    current_e = 0.0
    current_x: float | None = None
    current_y: float | None = None
    support_segments: list[tuple[float, float, float, float]] = []
    model_segments: list[tuple[float, float, float, float]] = []
    coordinates: list[tuple[float, float]] = []

    for line in gcode.splitlines():
        if line.startswith(";TYPE:"):
            current_type = line[6:].strip().lower()
            continue
        if line.startswith("M82"):
            relative_e = False
            continue
        if line.startswith("M83"):
            relative_e = True
            continue
        if line.startswith("G90"):
            relative_xy = False
            continue
        if line.startswith("G91"):
            relative_xy = True
            continue
        if line.startswith("G92"):
            reset = dict(re.findall(r"([XYE])(-?[0-9.]+)", line))
            if "E" in reset:
                current_e = float(reset["E"])
            if "X" in reset:
                current_x = float(reset["X"])
            if "Y" in reset:
                current_y = float(reset["Y"])
            continue
        if not line.startswith(("G0 ", "G1 ")):
            continue

        values = {axis: float(value) for axis, value in re.findall(
            r"([XYE])(-?[0-9.]+)", line
        )}
        x = current_x
        y = current_y
        if "X" in values:
            x = (x or 0.0) + values["X"] if relative_xy else values["X"]
        if "Y" in values:
            y = (y or 0.0) + values["Y"] if relative_xy else values["Y"]
        e_delta = 0.0
        if "E" in values:
            e_delta = values["E"] if relative_e else values["E"] - current_e
            current_e = values["E"] if not relative_e else current_e + values["E"]

        if x is not None and y is not None:
            if (
                current_x is not None
                and current_y is not None
                and e_delta > 0
                and (x != current_x or y != current_y)
            ):
                segment = (current_x, current_y, x, y)
                is_support = "support" in current_type
                (support_segments if is_support else model_segments).append(segment)
                if is_support:
                    support_length += e_delta
            current_x = x
            current_y = y
            coordinates.append((x, y))

    print_seconds = _duration_seconds(time_match.group(1)) if time_match else None
    filament_mm = float(millimeters_match.group(1)) if millimeters_match else None
    filament_grams = float(grams_match.group(1)) if grams_match else None
    support_volume = support_length * math.pi * (FILAMENT_DIAMETER_MM / 2.0) ** 2
    support_grams = (
        support_length * filament_grams / filament_mm
        if filament_grams is not None and filament_mm
        else None
    )
    return {
        "estimatedPrintTimeSeconds": str(print_seconds) if print_seconds is not None else "unknown",
        "filamentUsageGrams": _format_value(filament_grams),
        "filamentUsageMillimeters": _format_value(filament_mm),
        "filamentUsageCubicMillimeters": (
            _format_value(filament_mm * math.pi * (FILAMENT_DIAMETER_MM / 2.0) ** 2)
            if filament_mm is not None
            else "unknown"
        ),
        "supportFilamentGrams": _format_value(support_grams),
        "supportFilamentMillimeters": _format_value(support_length),
        "supportFilamentCubicMillimeters": _format_value(support_volume),
        "layerCount": str(layer_count) if layer_count else "unknown",
        "supportSegments": support_segments,
        "modelSegments": model_segments,
        "coordinates": coordinates,
    }


def _duration_seconds(value: str) -> int | None:
    matches = re.findall(r"(\d+)\s*([dhms])", value.lower())
    if not matches:
        return None
    scales = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return sum(int(number) * scales[unit] for number, unit in matches)


def _format_value(value: float | None) -> str:
    return "unknown" if value is None else f"{value:.3f}".rstrip("0").rstrip(".")


def _metadata_values(
    metrics: dict[str, Any],
    *,
    slicer_version: str,
    plate_count: int,
    slicing_warnings: bool = False,
) -> dict[str, str]:
    return {
        "status": "not-verified",
        "sliceDiagnostics": "errors detected" if slicing_warnings else "no error detected",
        "plateCount": str(plate_count),
        "bedType": "Global: Cool Plate; Plate 1: Cool Plate",
        "printer": "Anycubic Kobra S1",
        "profileBasis": PROFILE_BASIS,
        "nozzleDiameterMm": str(NOZZLE_DIAMETER_MM),
        "layerHeightMm": str(LAYER_HEIGHT_MM),
        "layerCount": metrics["layerCount"],
        "material": "Generic white PLA",
        "slicer": slicer_version,
        "supportPolicy": (
            "enable_support=1; support_type=tree(auto); "
            f"support_top_z_distance={LAYER_HEIGHT_MM}; "
            f"support_bottom_z_distance={LAYER_HEIGHT_MM}"
        ),
        "seamPosition": "random",
        "ironingType": "top",
        **{
            key: value
            for key, value in metrics.items()
            if key
            in {
                "estimatedPrintTimeSeconds",
                "filamentUsageGrams",
                "filamentUsageMillimeters",
                "filamentUsageCubicMillimeters",
                "supportFilamentGrams",
                "supportFilamentMillimeters",
                "supportFilamentCubicMillimeters",
            }
        },
    }


def _patch_print_project(
    sliced_project: Path,
    output_path: Path,
    *,
    metrics: dict[str, Any],
    profile_root: Path,
    slicer_version: str,
    plate_count: int,
    slicing_warnings: bool = False,
) -> None:
    with zipfile.ZipFile(sliced_project, "r") as archive:
        settings = json.loads(archive.read("Metadata/project_settings.config"))
        supported_keys: set[str] = {"curr_bed_type", "different_settings_to_system"}
        machine = _read_json(profile_root / MACHINE_PROFILE_FILENAME)
        process = _read_json(profile_root / PROCESS_PROFILE_FILENAME)
        filament = _read_json(profile_root / FILAMENT_PROFILE_FILENAME)
        supported_keys.update(machine)
        supported_keys.update(process)
        supported_keys.update(filament)
        settings = {
            key: value for key, value in settings.items() if key in supported_keys
        }
        settings["version"] = COMPATIBLE_PROJECT_VERSION
        settings["print_settings_id"] = COMPATIBLE_PRINT_SETTINGS_ID
        settings["printer_settings_id"] = COMPATIBLE_PRINTER_SETTINGS_ID
        settings["filament_settings_id"] = [COMPATIBLE_FILAMENT_SETTINGS_ID]
        settings["curr_bed_type"] = "Cool Plate"
        settings["hot_plate_temp"] = ["35"]
        settings["hot_plate_temp_initial_layer"] = ["35"]
        different = list(settings.get("different_settings_to_system", []))
        while len(different) < 3:
            different.append("")
        process_keys = _process_override_keys(process)
        machine_keys = MACHINE_OVERRIDE_KEYS
        filament_keys = FILAMENT_OVERRIDE_KEYS
        different[0] = ";".join(process_keys)
        different[1] = ";".join(machine_keys)
        different[2] = ";".join(filament_keys)
        settings["different_settings_to_system"] = different
        replacements = {
            "Metadata/project_settings.config": json.dumps(
                settings, ensure_ascii=False, indent=2
            ).encode("utf-8")
        }

        model_settings = ET.fromstring(archive.read("Metadata/model_settings.config"))
        for plate in model_settings.findall("plate"):
            bed_metadata = plate.find("metadata[@key='bed_type']")
            if bed_metadata is None:
                ET.SubElement(plate, "metadata", {"key": "bed_type", "value": "Cool Plate"})
            else:
                bed_metadata.set("value", "Cool Plate")
        replacements["Metadata/model_settings.config"] = ET.tostring(
            model_settings, encoding="utf-8", xml_declaration=True
        )
        replacements[PRINT_METADATA_ENTRY] = _metadata_xml(
            _metadata_values(
                metrics, slicer_version=slicer_version, plate_count=plate_count,
                slicing_warnings=slicing_warnings,
            )
        )
        replacements["[Content_Types].xml"] = _add_metadata_content_type(
            archive.read("[Content_Types].xml")
        )
        model_xml = archive.read("3D/3dmodel.model")
        model_xml, application_count = re.subn(
            rb'(<metadata\b[^>]*\bname=["\']Application["\'][^>]*>).*?(</metadata>)',
            rb"\g<1>BambuStudio-2.0.0.3\g<2>",
            model_xml,
            count=1,
            flags=re.DOTALL,
        )
        if application_count != 1:
            raise ValueError("Sliced 3MF is missing its Application metadata.")
        replacements["3D/3dmodel.model"] = model_xml

    _replace_3mf_entries(sliced_project, output_path, replacements)


def render_support_preview(
    metrics: dict[str, Any], output_path: Path, *, plate_number: int
) -> None:
    """Draw extrusion paths parsed from the actual plate G-code."""
    points = metrics["coordinates"]
    segments = metrics["modelSegments"] + metrics["supportSegments"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas = Image.new("RGB", (1100, 900), "#20252b")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    draw.text((40, 26), f"Plate {plate_number} - actual G-code paths", fill="white", font=font)

    if not points or not segments:
        draw.text((40, 75), "No extrusion paths found in the sliced plate.", fill="#ffcc66", font=font)
        canvas.save(output_path)
        return

    x_values, y_values = zip(*points)
    min_x, max_x = min(x_values), max(x_values)
    min_y, max_y = min(y_values), max(y_values)
    span = max(max_x - min_x, max_y - min_y, 1.0)
    scale = 760.0 / span
    left, top = 170, 95

    def point(x: float, y: float) -> tuple[float, float]:
        return (
            left + (x - min_x) * scale + (span - (max_x - min_x)) * scale / 2,
            top + (max_y - y) * scale + (span - (max_y - min_y)) * scale / 2,
        )

    model_color = "#9ba3ad"
    support_color = "#42c5ff"
    for x0, y0, x1, y1 in metrics["modelSegments"]:
        draw.line((*point(x0, y0), *point(x1, y1)), fill=model_color, width=1)
    for x0, y0, x1, y1 in metrics["supportSegments"]:
        draw.line((*point(x0, y0), *point(x1, y1)), fill=support_color, width=2)

    if metrics["supportSegments"]:
        draw.text(
            (40, 820),
            f"Blue = support extrusion ({metrics['supportFilamentMillimeters']} mm)",
            fill=support_color,
            font=font,
        )
    else:
        draw.text(
            (40, 820),
            "No support extrusion in this G-code plate.",
            fill="#8fe0a1",
            font=font,
        )
    draw.text((40, 850), "Gray = model extrusion; paths projected from all layers.", fill=model_color, font=font)
    canvas.save(output_path)


def _load_mesh_from_3mf(path: Path) -> trimesh.Trimesh:
    loaded = trimesh.load(path, force="scene")
    if isinstance(loaded, trimesh.Trimesh):
        mesh = loaded
    else:
        mesh = loaded.to_geometry()
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise ValueError(f"Could not load a printable mesh from {path}")
    return mesh


def render_model_preview(project_path: Path, output_path: Path) -> None:
    """Render the exact geometry loaded from a delivered 3MF project."""
    from vedo import Mesh, Plotter

    mesh = _load_mesh_from_3mf(project_path)
    center = mesh.bounds.mean(axis=0)
    scale = float(np.max(mesh.extents))
    view_direction = np.array((1.3, -1.8, 0.73), dtype=np.float64)
    view_direction /= np.linalg.norm(view_direction)
    scene_mesh = Mesh((mesh.vertices, mesh.faces)).c("#f6f7f4")
    plotter = Plotter(offscreen=True, size=(1200, 1100), bg="#20252b")
    plotter.show(scene_mesh, axes=0, resetcam=True)
    plotter.camera.SetPosition(*(center + view_direction * scale * 2.5))
    plotter.camera.SetFocalPoint(*center)
    plotter.camera.SetViewUp(0.0, 0.0, 1.0)
    plotter.camera.ParallelProjectionOn()
    plotter.camera.SetParallelScale(scale * 0.59)
    plotter.render()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plotter.screenshot(str(output_path))
    plotter.close()


def render_backlit_preview(
    wall_thickness: np.ndarray,
    luminance: np.ndarray,
    output_path: Path,
) -> float:
    """Render the mapped front lithophane using the generated shell thickness."""
    latitude_steps, longitude_steps = wall_thickness.shape
    hole_angle = math.asin(LED_HOLE_DIAMETER_MM / (2.0 * RADIUS_MM))
    top_latitude = math.pi / 2.0 - hole_angle
    latitudes = np.linspace(
        -math.pi / 2.0 + math.pi / latitude_steps,
        top_latitude,
        latitude_steps,
    )
    longitudes = np.linspace(-math.pi, math.pi, longitude_steps, endpoint=False)
    latitude_mask = np.abs(latitudes) <= math.radians(LITHO_LATITUDE_DEGREES)
    longitude_mask = np.abs(longitudes) <= math.radians(LITHO_LONGITUDE_DEGREES)
    front_thickness = wall_thickness[np.ix_(latitude_mask, longitude_mask)]
    front_latitude, front_longitude = np.meshgrid(
        latitudes[latitude_mask], longitudes[longitude_mask], indexing="ij"
    )
    front_luminance, photo_mask, _ = _sample_photo_luminance(
        luminance, front_longitude, front_latitude
    )
    transmitted = simulate_transmitted_brightness(front_thickness)
    correlation = float(
        np.corrcoef(front_luminance[photo_mask], transmitted[photo_mask])[0, 1]
    )
    backlit = np.flipud(np.uint8(np.clip(transmitted * 255.0, 0, 255)))
    backlit_rgb = np.repeat(backlit[:, :, None], 3, axis=2)

    canvas = Image.new("RGB", (1360, 900), "#20252b")
    image = Image.fromarray(backlit_rgb, mode="RGB")
    scale = min(1260 / image.width, 760 / image.height)
    image = image.resize(
        (round(image.width * scale), round(image.height * scale)),
        Image.Resampling.LANCZOS,
    )
    canvas.paste(image, ((1360 - image.width) // 2, 55))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    draw.text(
        (45, 838),
        "SIMULATED BACKLIGHT | normalized single-wall transmission; no physical guarantee",
        fill="#f3f5f7",
        font=font,
    )
    draw.text(
        (45, 865),
        f"Photo crop: both people centered | luminance-direction correlation: {correlation:.3f}",
        fill="#aeb8c4",
        font=font,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path)
    return correlation


def _slice_and_package(
    *,
    slicer: Path,
    profile_root: Path,
    model: trimesh.Trimesh,
    view_path: Path,
    print_path: Path,
    slicer_version: str,
) -> list[tuple[Path, dict[str, Any]]]:
    build_dir = ROOT / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    log_path = build_dir / f"{SLUG}-slice.log"
    plate_metrics: list[tuple[Path, dict[str, Any]]] = []

    with tempfile.TemporaryDirectory(prefix=f"{SLUG}-", dir=build_dir) as temporary:
        work = Path(temporary)
        profiles = work / "profiles"
        machine, process, filament = prepare_slicer_profiles(profile_root, profiles)
        candidate_view = work / "view.3mf"
        write_view_project(
            model,
            candidate_view,
            machine_profile=machine,
            process_profile=process,
            filament_profile=filament,
        )
        sliced_dir = work / "slice"
        sliced_dir.mkdir()
        sliced_project = sliced_dir / f"{SLUG}.3mf"
        command = [
            str(slicer),
            "--slice",
            "0",
            "--load-settings",
            f"{machine};{process}",
            "--load-filaments",
            str(filament),
            "--outputdir",
            str(sliced_dir),
            "--export-3mf",
            sliced_project.name,
            str(candidate_view),
        ]
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        diagnostics = result.stdout + result.stderr
        log_path.write_text(diagnostics, encoding="utf-8")
        if result.returncode != 0:
            raise RuntimeError(
                f"AnycubicSlicerNext failed with exit code {result.returncode}; "
                f"inspect {log_path}"
            )
        if not sliced_project.is_file():
            raise FileNotFoundError(
                f"AnycubicSlicerNext returned success without creating {sliced_project}; "
                f"inspect {log_path}"
            )

        gcode_files = sorted(sliced_dir.glob("plate_*.gcode"))
        if not gcode_files:
            raise ValueError("AnycubicSlicerNext created no plate G-code.")
        for gcode_file in gcode_files:
            match = re.fullmatch(r"plate_(\d+)\.gcode", gcode_file.name)
            if match is None:
                raise ValueError(f"Unexpected plate G-code name: {gcode_file.name}")
            gcode_text = gcode_file.read_text(encoding="utf-8", errors="replace")
            metrics = _gcode_metrics(gcode_text)
            plate_number = int(match.group(1))
            plate_metrics.append((gcode_file, metrics))
            render_support_preview(
                metrics,
                ROOT / "docs" / "images" / f"{SLUG}-print-plate-{plate_number}-supports.png",
                plate_number=plate_number,
            )
            if "M140 S35" not in gcode_text and "bedTemp=35" not in gcode_text:
                raise ValueError(
                    f"Plate {plate_number} G-code does not confirm the requested 35 C bed."
                )

        if len(plate_metrics) != 1:
            raise ValueError(
                f"Expected one plate for the single ornament, got {len(plate_metrics)}."
            )
        slicing_warnings = bool(re.search(r"\berror\b", diagnostics, re.IGNORECASE))
        if slicing_warnings:
            LOGGER.warning(
                "Slicer emitted error diagnostics despite exit code zero; "
                "the slice is not verified. Inspect %s", log_path
            )
        candidate_print = work / "print.3mf"
        _patch_print_project(
            sliced_project,
            candidate_print,
            metrics=plate_metrics[0][1],
            profile_root=profiles,
            slicer_version=slicer_version,
            plate_count=len(plate_metrics),
            slicing_warnings=slicing_warnings,
        )
        candidate_view.replace(view_path)
        candidate_print.replace(print_path)
    return plate_metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photo", type=Path, required=True, help="Local path to the private source photo.")
    parser.add_argument("--slicer", type=Path, required=True, help="Local AnycubicSlicerNext executable.")
    parser.add_argument(
        "--profile-root",
        type=Path,
        required=True,
        help=(
            "Local Anycubic profile root containing the machine, process, and "
            "filament subdirectories and official Kobra S1 0.25 mm profiles."
        ),
    )
    parser.add_argument("--slicer-version", required=True, help="Version string reported by the installed slicer package.")
    args = parser.parse_args()

    for required_path in (args.photo, args.slicer, args.profile_root):
        if not required_path.exists():
            raise FileNotFoundError(f"Required local input does not exist: {required_path}")

    luminance = crop_and_prepare_photo(args.photo)
    shell, wall_thickness = build_spherical_shell(luminance)
    model = add_hanger_loop(shell)
    if not model.is_watertight or not model.is_winding_consistent:
        raise ValueError("Final spherical ornament is not a watertight, consistently wound mesh.")

    models_dir = ROOT / "models"
    images_dir = ROOT / "docs" / "images"
    view_path = models_dir / f"{SLUG}-view.3mf"
    print_path = models_dir / f"{SLUG}-print.3mf"
    plate_metrics = _slice_and_package(
        slicer=args.slicer.resolve(),
        profile_root=args.profile_root.resolve(),
        model=model,
        view_path=view_path,
        print_path=print_path,
        slicer_version=args.slicer_version,
    )

    render_model_preview(view_path, images_dir / f"{SLUG}-view-preview.png")
    render_model_preview(print_path, images_dir / f"{SLUG}-print-preview.png")
    correlation = render_backlit_preview(
        wall_thickness, luminance, images_dir / f"{SLUG}-backlit-preview.png"
    )
    if correlation < 0.8:
        raise ValueError(
            f"Backlight simulation does not preserve the source luminance direction "
            f"(correlation {correlation:.3f})."
        )

    bounds = model.bounds
    extents = model.extents
    degenerate_faces = int(np.count_nonzero(model.area_faces <= 1e-12))
    LOGGER.info(
        "faces=%s bounds=%s extents_mm=%s watertight=%s winding=%s volume_mm3=%.2f degenerate=%s",
        len(model.faces),
        np.round(bounds, 3).tolist(),
        np.round(extents, 3).tolist(),
        model.is_watertight,
        model.is_winding_consistent,
        model.volume,
        degenerate_faces,
    )
    LOGGER.info(
        "wall_mm=min %.2f / max %.2f / base %.2f; opening_mm=%.1f; "
        "backlight_correlation=%.3f; plates=%s; support_paths=%s",
        float(np.min(wall_thickness)),
        float(np.max(wall_thickness)),
        BASE_WALL_MM,
        LED_HOLE_DIAMETER_MM,
        correlation,
        len(plate_metrics),
        len(plate_metrics[0][1]["supportSegments"]),
    )
    LOGGER.info("view=%s", view_path.relative_to(ROOT))
    LOGGER.info("print=%s", print_path.relative_to(ROOT))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
