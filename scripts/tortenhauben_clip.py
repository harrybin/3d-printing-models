"""Generate a provisional replacement clip for a cake cover."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree as ET

import numpy as np
import trimesh
from build123d import Align, Box, Cylinder, GeomType, Pos, Rot, Sphere, fillet


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "models" / "kabelkanal-3-5mm-print.3mf"
STEM = "tortenhauben-clip"
PROCESS_PROFILE = "0.20mm Standard @Anycubic Kobra S1 0.4 nozzle"
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
ET.register_namespace("", CORE)
ET.register_namespace("p", PRODUCTION)

# The body length is measured; other assignments and the noses are provisional.
LENGTH = 68.50
OUTER_WIDTH = 17.33
INNER_WIDTH = 11.64
BODY_HEIGHT = 22.96
SHORT_ARM_HEIGHT = 11.10
WEB_T = 2.4
WALL_T = (OUTER_WIDTH - INNER_WIDTH) / 2
EDGE_RADIUS = 0.35
TOP_CORNER_RADIUS = 5.0
GRIP_RADIUS = 0.4
GRIP_DEPTH = 0.35
GRIP_LENGTH = 54.0
RIB_POSITIONS = (-19.0, 19.0)
TAB_WIDTH = 3.2
TAB_THICKNESS = 2.0
TAB_GAP = 1.0
TAB_HEIGHT = 16.0
TAB_ROOT_WIDTH = 5.2
TAB_ROOT_THICKNESS = 3.0
TAB_ROOT_HEIGHT = 5.4
NOSE_RADIUS = 0.7
NOSE_PROJECTION = 1.0
NOSE_ROOT_RADIUS = 0.20


def build_clip() -> trimesh.Trimesh:
    align = (Align.CENTER, Align.CENTER, Align.MIN)
    body = Box(LENGTH, OUTER_WIDTH, WEB_T, align=align)
    body += Pos(0, -OUTER_WIDTH / 2 + WALL_T / 2, WEB_T - 0.1) * Box(
        LENGTH, WALL_T, SHORT_ARM_HEIGHT - WEB_T + 0.1, align=align
    )
    body += Pos(0, OUTER_WIDTH / 2 - WALL_T / 2, WEB_T - 0.1) * Box(
        LENGTH, WALL_T, BODY_HEIGHT - WEB_T + 0.1, align=align
    )
    for x in RIB_POSITIONS:
        body += Pos(x, INNER_WIDTH / 2 - 0.8, 4) * Box(
            1.6, 1.8, 17, align=(Align.CENTER, Align.MIN, Align.MIN)
        )
    nose_y = INNER_WIDTH / 2 - TAB_GAP - TAB_THICKNESS / 2
    for side in (-1, 1):
        body += Pos(
            side * (LENGTH / 2 - TAB_ROOT_WIDTH / 2),
            nose_y - (TAB_ROOT_THICKNESS - TAB_THICKNESS) / 2,
            WEB_T - 0.1,
        ) * Box(
            TAB_ROOT_WIDTH, TAB_ROOT_THICKNESS,
            TAB_ROOT_HEIGHT - WEB_T + 0.1, align=align
        )
        body += Pos(side * (LENGTH / 2 - TAB_WIDTH / 2), nose_y, WEB_T - 0.1) * Box(
            TAB_WIDTH, TAB_THICKNESS, TAB_HEIGHT - WEB_T + 0.1, align=align
        )
    top_corners = [
        edge for edge in body.edges()
        if abs(abs(edge.center().X) - LENGTH / 2) < 0.01
        and abs(edge.center().Z - BODY_HEIGHT) < 0.01
    ]
    if len(top_corners) != 2:
        raise ValueError(f"Expected two top corner edges, found {len(top_corners)}")
    body = fillet(top_corners, radius=TOP_CORNER_RADIUS)
    body = fillet(body.edges(), radius=EDGE_RADIUS)

    def groove(y: float, z: float):
        cutter = Pos(0, y, z) * Rot(0, 90, 0) * Cylinder(GRIP_RADIUS, GRIP_LENGTH)
        for x in (-GRIP_LENGTH / 2, GRIP_LENGTH / 2):
            cutter += Pos(x, y, z) * Sphere(GRIP_RADIUS)
        return cutter

    for z in (7.0, 11.0, 15.0):
        body -= groove(OUTER_WIDTH / 2 + GRIP_RADIUS - GRIP_DEPTH, z)
    for z in (4.5, 6.7, 8.9):
        body -= groove(-OUTER_WIDTH / 2 - GRIP_RADIUS + GRIP_DEPTH, z)

    for x in (-LENGTH / 2, LENGTH / 2):
        nose = Pos(x, nose_y, TAB_HEIGHT - 2.0) * Rot(0, 90, 0) * Cylinder(
            NOSE_RADIUS, 2 * NOSE_PROJECTION
        )
        body += fillet(nose.edges(), radius=0.4)
    roots = [
        edge for edge in body.edges()
        if edge.geom_type == GeomType.CIRCLE
        and abs(edge.radius - NOSE_RADIUS) < 1e-5
        and abs(abs(edge.center().X) - LENGTH / 2) < 0.01
        and edge.center().Z > TAB_HEIGHT - 2
    ]
    if len(roots) != 2:
        raise ValueError(f"Expected two nose roots, found {len(roots)}")
    body = fillet(roots, radius=NOSE_ROOT_RADIUS)
    if not body.is_valid or len(body.solids()) != 1:
        raise ValueError("Rounded clip must be one valid CAD solid")
    vertices, triangles = body.tessellate(0.03, 0.12)
    mesh = trimesh.Trimesh(
        vertices=np.array([tuple(vertex) for vertex in vertices]),
        faces=np.array(triangles),
        process=True,
    )
    mesh.process(validate=True)
    mesh.fix_normals()

    expected = np.array([LENGTH + 2 * NOSE_PROJECTION, OUTER_WIDTH, BODY_HEIGHT])
    if not mesh.is_watertight or not mesh.is_winding_consistent:
        raise ValueError("Clip mesh must be watertight with consistent winding")
    if np.count_nonzero(mesh.area_faces <= 1e-12):
        raise ValueError("Clip mesh contains degenerate faces")
    if not np.allclose(mesh.extents, expected, atol=0.02):
        raise ValueError(f"Unexpected clip bounds: {mesh.extents.tolist()}")
    return mesh


def mesh_xml(original: bytes, mesh: trimesh.Trimesh) -> bytes:
    root = ET.fromstring(original)
    mesh_node = root.find(f".//{{{CORE}}}mesh")
    if mesh_node is None:
        raise ValueError("Template component does not contain a mesh")
    mesh_node.clear()
    vertices = ET.SubElement(mesh_node, f"{{{CORE}}}vertices")
    for x, y, z in mesh.vertices:
        ET.SubElement(
            vertices,
            f"{{{CORE}}}vertex",
            x=f"{x:.8f}",
            y=f"{y:.8f}",
            z=f"{z:.8f}",
        )
    triangles = ET.SubElement(mesh_node, f"{{{CORE}}}triangles")
    for a, b, c in mesh.faces:
        ET.SubElement(
            triangles,
            f"{{{CORE}}}triangle",
            v1=str(a),
            v2=str(b),
            v3=str(c),
        )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def project_files(mesh: trimesh.Trimesh) -> dict[str, bytes]:
    with ZipFile(TEMPLATE) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}

    model = ET.fromstring(files["3D/3dmodel.model"])
    resources = model.find(f"{{{CORE}}}resources")
    build = model.find(f"{{{CORE}}}build")
    if resources is None or build is None or not list(build):
        raise ValueError("Template is missing model resources or build items")

    build_item = list(build)[0]
    object_id = build_item.get("objectid")
    objects = resources.findall(f"{{{CORE}}}object")
    retained = next((obj for obj in objects if obj.get("id") == object_id), None)
    if retained is None:
        raise ValueError(f"Template object {object_id!r} was not found")
    for obj in objects:
        if obj is not retained:
            resources.remove(obj)
    for item in list(build)[1:]:
        build.remove(item)
    build_item.set(
        "transform",
        f"1 0 0 0 1 0 0 0 1 125 125 {BODY_HEIGHT / 2:.8f}",
    )

    component = retained.find(f".//{{{CORE}}}component")
    if component is None:
        raise ValueError("Template project object has no component")
    component_path = next(
        (value.lstrip("/") for key, value in component.attrib.items() if key.endswith("}path")),
        None,
    )
    if component_path is None or component_path not in files:
        raise ValueError("Template component mesh file could not be resolved")
    centered_mesh = mesh.copy()
    centered_mesh.apply_translation([0, 0, -BODY_HEIGHT / 2])
    files[component_path] = mesh_xml(files[component_path], centered_mesh)

    model_title = model.find(f"{{{CORE}}}metadata[@name='Title']")
    if model_title is not None:
        model_title.text = STEM
    application = model.find(f"{{{CORE}}}metadata[@name='Application']")
    if application is not None:
        application.text = "BambuStudio-2.0.0.3"

    relationships = ET.fromstring(files["3D/_rels/3dmodel.model.rels"])
    for relation in list(relationships):
        if relation.get("Target", "").lstrip("/") != component_path:
            relationships.remove(relation)
    ET.register_namespace("", "http://schemas.openxmlformats.org/package/2006/relationships")
    files["3D/_rels/3dmodel.model.rels"] = ET.tostring(
        relationships,
        encoding="utf-8",
        xml_declaration=True,
    )
    ET.register_namespace("", CORE)
    files["3D/3dmodel.model"] = ET.tostring(
        model,
        encoding="utf-8",
        xml_declaration=True,
    )
    for path in list(files):
        if path.startswith("3D/Objects/") and path != component_path:
            del files[path]

    settings = json.loads(files["Metadata/project_settings.config"])
    settings.update(
        {
            "version": "2.0.0.3",
            "print_settings_id": PROCESS_PROFILE,
            "printer_settings_id": "Anycubic Kobra S1 0.4 nozzle",
            "filament_settings_id": ["Anycubic PLA @Anycubic Kobra S1 0.4 nozzle"],
            "filament_colour": ["#F4F5F7"],
            "default_filament_colour": ["#F4F5F7"],
            "extruder_colour": ["#F4F5F7"],
            "layer_height": "0.16",
            "seam_position": "random",
            "ironing_type": "top",
            "enable_support": "1",
            "support_type": "tree(auto)",
            "support_top_z_distance": "0.16",
            "support_bottom_z_distance": "0.16",
            "wall_loops": "5",
            "sparse_infill_density": "25%",
        }
    )
    overrides = settings["different_settings_to_system"]
    process_keys = {
        "layer_height",
        "seam_position",
        "ironing_type",
        "enable_support",
        "support_type",
        "support_top_z_distance",
        "support_bottom_z_distance",
        "wall_loops",
        "sparse_infill_density",
    }
    overrides[0] = ";".join(sorted(set(overrides[0].split(";")) | process_keys))
    files["Metadata/project_settings.config"] = json.dumps(settings, indent=2).encode()

    config = ET.fromstring(files["Metadata/model_settings.config"])
    for obj in list(config.findall("object")):
        if obj.get("id") != object_id:
            config.remove(obj)
            continue
        for parent in obj.iter():
            for node in list(parent):
                if node.tag != "metadata":
                    continue
                key = node.get("key")
                if key in {
                    "source_file",
                    "source_object_id",
                    "source_volume_id",
                    "source_offset_x",
                    "source_offset_y",
                    "source_offset_z",
                }:
                    parent.remove(node)
                elif key == "name":
                    node.set("value", "Tortenhauben-Clip prototype")
                elif key == "extruder":
                    node.set("value", "1")
                elif key == "wall_loops":
                    node.set("value", "5")
                elif key == "sparse_infill_density":
                    node.set("value", "25%")
                elif key == "enable_support":
                    node.set("value", "1")
    plate = config.find("plate")
    if plate is None:
        raise ValueError("Template model settings do not contain a plate")
    for instance in list(plate.findall("model_instance")):
        metadata = instance.find("metadata[@key='object_id']")
        if metadata is None or metadata.get("value") != object_id:
            plate.remove(instance)
    name = plate.find("metadata[@key='plater_name']")
    if name is not None:
        name.set("value", "Tortenhauben clip prototype")
    files["Metadata/model_settings.config"] = ET.tostring(
        config,
        encoding="utf-8",
        xml_declaration=True,
    )
    files.pop("Metadata/slice_info.config", None)
    stats = {
        "status": "not-verified",
        "estimatedPrintTimeSeconds": "unknown",
        "filamentUsageGrams": "unknown",
        "filamentUsageMillimeters": "unknown",
        "filamentUsageCubicMillimeters": "unknown",
        "supportFilamentGrams": "unknown",
        "supportFilamentMillimeters": "unknown",
        "supportFilamentCubicMillimeters": "unknown",
    }
    metadata = ET.Element("ghouls-grip-print-metadata", version="1")
    values = {
        **stats,
        "printerProfile": settings["printer_settings_id"],
        "nozzleDiameterMm": "0.4",
        "processProfile": settings["print_settings_id"],
        "layerHeightMm": settings["layer_height"],
        "filamentProfile": settings["filament_settings_id"][0],
        "materialType": "PLA",
        "bedType": settings.get("curr_bed_type", "unknown"),
        "plateCount": "1",
        "objectCount": "1",
        "wallLoops": "5",
        "infillDensity": "25%",
        "supportPolicy": "tree(auto), enabled, 0.16 mm Z distances",
        "seamPosition": "random",
        "ironingType": "top",
        "plateDetails": json.dumps([{"name": "Plate 1", **stats}]),
    }
    for key, value in values.items():
        ET.SubElement(metadata, "metadata", name=key, value=value)
    files["Metadata/ghouls_grip_print_metadata.xml"] = ET.tostring(
        metadata, encoding="utf-8", xml_declaration=True
    )
    return files


def rebuild_edited_project(mesh: trimesh.Trimesh, files: dict[str, bytes]) -> dict[str, bytes]:
    files = files.copy()
    model = ET.fromstring(files["3D/3dmodel.model"])
    items = model.findall(f"{{{CORE}}}build/{{{CORE}}}item")
    if len(items) != 1:
        raise ValueError("Expected exactly one build item in the edited clip project")
    item = items[0]
    obj = next(
        (node for node in model.findall(f"{{{CORE}}}resources/{{{CORE}}}object")
         if node.get("id") == item.get("objectid")),
        None,
    )
    components = [] if obj is None else obj.findall(f"{{{CORE}}}components/{{{CORE}}}component")
    if len(components) != 1:
        raise ValueError("Expected exactly one clip component in the edited project")
    component = components[0]
    component_transform = component.get("transform", "1 0 0 0 1 0 0 0 1 0 0 0")
    if not np.allclose(
        np.array([float(value) for value in component_transform.split()]),
        [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0],
    ):
        raise ValueError("A non-identity component transform requires manual review")
    component_path = next(
        (value.lstrip("/") for key, value in component.attrib.items() if key.endswith("}path")),
        None,
    )
    if component_path is None or component_path not in files:
        raise ValueError("Edited project component mesh could not be resolved")
    centered_mesh = mesh.copy()
    centered_mesh.apply_translation([0, 0, -BODY_HEIGHT / 2])
    files[component_path] = mesh_xml(files[component_path], centered_mesh)

    transform = np.array([float(value) for value in item.get(
        "transform", "1 0 0 0 1 0 0 0 1 0 0 0"
    ).split()])
    if transform.shape != (12,):
        raise ValueError("Invalid 3MF build transform")
    points = centered_mesh.vertices @ transform[:9].reshape((3, 3)) + transform[9:]
    transform[11] -= points[:, 2].min()
    item.set("transform", " ".join(f"{value:.10g}" for value in transform))
    ET.register_namespace("", CORE)
    files["3D/3dmodel.model"] = ET.tostring(model, encoding="utf-8", xml_declaration=True)

    settings = json.loads(files["Metadata/project_settings.config"])
    process_keys = {
        "layer_height", "seam_position", "ironing_type", "enable_support",
        "support_type", "support_top_z_distance", "support_bottom_z_distance",
        "wall_loops", "sparse_infill_density",
    }
    overrides = settings["different_settings_to_system"]
    overrides[0] = ";".join(sorted(set(overrides[0].split(";")) | process_keys))
    files["Metadata/project_settings.config"] = json.dumps(settings, indent=2).encode()

    model_settings = ET.fromstring(files["Metadata/model_settings.config"])
    config_object = next(
        (node for node in model_settings.findall("object") if node.get("id") == item.get("objectid")),
        None,
    )
    if config_object is None:
        raise ValueError("Edited project object settings could not be resolved")
    extruder = config_object.find("metadata[@key='extruder']")
    slot = int(extruder.get("value")) - 1 if extruder is not None else 0
    profiles = settings["filament_settings_id"]
    colors = settings["filament_colour"]
    if slot < 0 or slot >= len(profiles) or slot >= len(colors):
        raise ValueError(f"Invalid filament assignment: {slot + 1}")
    stats = {
        "status": "not-verified",
        "estimatedPrintTimeSeconds": "unknown",
        "filamentUsageGrams": "unknown",
        "filamentUsageMillimeters": "unknown",
        "filamentUsageCubicMillimeters": "unknown",
        "supportFilamentGrams": "unknown",
        "supportFilamentMillimeters": "unknown",
        "supportFilamentCubicMillimeters": "unknown",
    }
    values = {
        **stats,
        "printerProfile": settings["printer_settings_id"],
        "nozzleDiameterMm": settings.get("printer_variant", "unknown"),
        "processProfile": settings["print_settings_id"],
        "layerHeightMm": settings["layer_height"],
        "filamentProfile": profiles[slot],
        "materialType": settings["filament_type"][slot],
        "materialColorHex": colors[slot],
        "bedType": settings["curr_bed_type"],
        "plateCount": "1",
        "objectCount": "1",
        "wallLoops": settings["wall_loops"],
        "infillDensity": settings["sparse_infill_density"],
        "supportPolicy": f"{settings['support_type']}, enabled={settings['enable_support']}",
        "seamPosition": settings["seam_position"],
        "ironingType": settings["ironing_type"],
        "plateDetails": json.dumps([{"name": "Plate 1", **stats}]),
    }
    metadata = ET.Element("ghouls-grip-print-metadata", version="1")
    for key, value in values.items():
        ET.SubElement(metadata, "metadata", name=key, value=str(value))
    files["Metadata/ghouls_grip_print_metadata.xml"] = ET.tostring(
        metadata, encoding="utf-8", xml_declaration=True
    )
    stale = {
        name for name in files
        if name == "Metadata/slice_info.config"
        or (name.startswith("Metadata/") and name.endswith(".png"))
        or (name.startswith("Metadata/") and name.endswith(".gcode"))
        or name == "Metadata/plate_1.json"
    }
    for name in stale:
        del files[name]
    relations = ET.fromstring(files["_rels/.rels"])
    for relation in list(relations):
        if relation.get("Target", "").lstrip("/") in stale:
            relations.remove(relation)
    ET.register_namespace("", "http://schemas.openxmlformats.org/package/2006/relationships")
    files["_rels/.rels"] = ET.tostring(relations, encoding="utf-8", xml_declaration=True)
    ET.register_namespace("", CORE)
    return files


def generate() -> None:
    source = ROOT / "models" / f"{STEM}-view.3mf"
    source_bytes = source.read_bytes()
    with ZipFile(io.BytesIO(source_bytes)) as archive:
        original_files = {name: archive.read(name) for name in archive.namelist()}
    mesh = build_clip()
    files = rebuild_edited_project(mesh, original_files)
    if source.read_bytes() != source_bytes:
        raise RuntimeError("The edited view project changed during generation; refusing to overwrite it")
    for suffix in ("print", "view"):
        output = ROOT / "models" / f"{STEM}-{suffix}.3mf"
        temporary = output.with_suffix(".3mf.tmp")
        with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        os.replace(temporary, output)
        print(output)
    print("extents_mm:", [round(value, 3) for value in mesh.extents])
    print("watertight:", mesh.is_watertight)
    print("winding_consistent:", mesh.is_winding_consistent)
    print("volume_mm3:", round(mesh.volume, 3))


if __name__ == "__main__":
    generate()
