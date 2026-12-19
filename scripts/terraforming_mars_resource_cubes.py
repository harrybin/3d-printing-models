"""Generate two rounded Terraforming Mars resource cubes and 3MF projects."""

from __future__ import annotations

import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import trimesh


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "models" / "kabelkanal-3-5mm-print.3mf"
STEM = "terraforming-mars-resource-cubes"
RADIUS = 0.4
SIZES = (7.0, 8.0)
COLORS = ("#D4AF37", "#C0C0C0")
NAMES = ("Value 1 - gold", "Value 5 - silver")
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
ET.register_namespace("", CORE)
ET.register_namespace("p", "http://schemas.microsoft.com/3dmanufacturing/production/2015/06")


def cube(size: float) -> trimesh.Trimesh:
    core = trimesh.creation.box(extents=[size - 2 * RADIUS] * 3)
    sphere = trimesh.creation.icosphere(subdivisions=4, radius=RADIUS)
    points = (core.vertices[:, None, :] + sphere.vertices[None, :, :]).reshape(-1, 3)
    mesh = trimesh.convex.convex_hull(points)
    if not mesh.is_watertight or not mesh.is_winding_consistent:
        raise ValueError(f"{size} mm cube is not a consistently wound closed mesh")
    if not np.allclose(mesh.extents, size, atol=1e-5):
        raise ValueError(f"Incorrect cube dimensions: {mesh.extents}")
    return mesh


def mesh_xml(original: bytes, mesh: trimesh.Trimesh) -> bytes:
    root = ET.fromstring(original)
    mesh_node = root.find(f".//{{{CORE}}}mesh")
    mesh_node.clear()
    vertices = ET.SubElement(mesh_node, f"{{{CORE}}}vertices")
    for x, y, z in mesh.vertices:
        ET.SubElement(vertices, f"{{{CORE}}}vertex", x=f"{x:.8f}", y=f"{y:.8f}", z=f"{z:.8f}")
    triangles = ET.SubElement(mesh_node, f"{{{CORE}}}triangles")
    for a, b, c in mesh.faces:
        ET.SubElement(triangles, f"{{{CORE}}}triangle", v1=str(a), v2=str(b), v3=str(c))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def generate() -> None:
    meshes = [cube(size) for size in SIZES]
    with ZipFile(TEMPLATE) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}

    model = ET.fromstring(files["3D/3dmodel.model"])
    model.find(f"{{{CORE}}}metadata[@name='Title']").text = STEM
    resources = model.find(f"{{{CORE}}}resources")
    build = model.find(f"{{{CORE}}}build")
    objects = list(resources)
    items = list(build)
    for obj in objects[2:]:
        resources.remove(obj)
    for item in items[2:]:
        build.remove(item)
    object_ids = [obj.get("id") for obj in objects[:2]]
    for i, item in enumerate(items[:2]):
        item.set("transform", f"1 0 0 0 1 0 0 0 1 {115 + i * 20} 125 {SIZES[i] / 2}")
    object_paths = []
    for i, obj in enumerate(objects[:2]):
        component = obj.find(f".//{{{CORE}}}component")
        path = next(value for key, value in component.attrib.items() if key.endswith("}path")).lstrip("/")
        object_paths.append(path)
        files[path] = mesh_xml(files[path], meshes[i])
    for path in list(files):
        if path.startswith("3D/Objects/") and path not in object_paths:
            del files[path]
    rels = ET.fromstring(files["3D/_rels/3dmodel.model.rels"])
    for relation in list(rels):
        if relation.get("Target", "").lstrip("/") not in object_paths:
            rels.remove(relation)
    ET.register_namespace("", "http://schemas.openxmlformats.org/package/2006/relationships")
    files["3D/_rels/3dmodel.model.rels"] = ET.tostring(rels, encoding="utf-8", xml_declaration=True)
    ET.register_namespace("", CORE)
    files["3D/3dmodel.model"] = ET.tostring(model, encoding="utf-8", xml_declaration=True)

    settings = json.loads(files["Metadata/project_settings.config"])
    # Filament-specific vectors in this single-slot profile need a second entry.
    for key, value in settings.items():
        if isinstance(value, list) and len(value) == 1 and (
            key.startswith("filament_") or key in {
                "default_filament_colour", "default_filament_profile", "extruder_colour",
                "nozzle_temperature", "nozzle_temperature_initial_layer",
                "textured_plate_temp", "textured_plate_temp_initial_layer",
                "fan_max_speed", "fan_min_speed", "slow_down_layer_time",
            }
        ):
            settings[key] = value * 2
    settings["filament_colour"] = list(COLORS)
    settings["default_filament_colour"] = list(COLORS)
    settings["extruder_colour"] = list(COLORS)
    settings["filament_map"] = ["1", "2"]
    settings["flush_volumes_matrix"] = ["0", "140", "140", "0"]
    settings["flush_volumes_vector"] = ["70", "70", "70", "70"]
    settings["enable_prime_tower"] = "1"
    surface_settings = {
        "bottom_shell_layers": "5",
        "initial_layer_speed": "20",
        "initial_layer_infill_speed": "30",
        "top_surface_speed": "40",
        "ironing_speed": "20",
    }
    settings.update(surface_settings)
    overrides = settings["different_settings_to_system"]
    overrides[0] = ";".join(sorted(
        set(overrides[0].split(";")) | {"enable_prime_tower"} | surface_settings.keys()
    ))
    overrides.append(overrides[2])
    settings["inherits_group"].append(settings["inherits_group"][2])
    files["Metadata/project_settings.config"] = json.dumps(settings, indent=2).encode()

    config = ET.fromstring(files["Metadata/model_settings.config"])
    for obj in config.findall("object"):
        if obj.get("id") not in object_ids:
            config.remove(obj)
            continue
        i = object_ids.index(obj.get("id"))
        for node in obj.iter("metadata"):
            if node.get("key") == "name":
                node.set("value", NAMES[i])
            elif node.get("key") == "extruder":
                node.set("value", str(i + 1))
    plate = config.find("plate")
    for node in plate.findall("model_instance"):
        if node.find("metadata[@key='object_id']").get("value") not in object_ids:
            plate.remove(node)
    plate.find("metadata[@key='plater_name']").set("value", "Gold and silver resource cubes")
    files["Metadata/model_settings.config"] = ET.tostring(config, encoding="utf-8", xml_declaration=True)

    metadata = ET.Element("ghouls-grip-print-metadata", version="1")
    for name, value in {
        "status": "not-verified", "estimatedPrintTimeSeconds": "unknown",
        "filamentUsageGrams": "unknown", "supportFilamentGrams": "unknown",
        "printerProfile": "Anycubic Kobra S1 0.4 nozzle", "nozzleDiameterMm": "0.4",
        "layerHeightMm": "0.16", "materialType": "PLA", "bedType": "Textured PEI Plate",
        "plateCount": "1", "objectCount": "2",
    }.items():
        ET.SubElement(metadata, "metadata", name=name, value=value)
    files["Metadata/ghouls_grip_print_metadata.xml"] = ET.tostring(metadata, encoding="utf-8", xml_declaration=True)

    for suffix in ("print", "view"):
        output = ROOT / "models" / f"{STEM}-{suffix}.3mf"
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        print(output)


if __name__ == "__main__":
    generate()
