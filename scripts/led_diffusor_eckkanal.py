"""Parametric white-PLA corner LED diffuser channel and its 3MF projects."""

from __future__ import annotations

import json
import math
import os
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import manifold3d as m3d
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "led-diffusor-eckkanal"
MODELS = ROOT / "models"
IMAGES = ROOT / "docs" / "images"
STEM = "led-diffusor-eckkanal"

ORCA = Path(os.environ.get(
    "ORCA_SLICER_BIN", r"C:\Program Files\OrcaSlicer\orca-slicer.exe"
))
PROFILE_ROOT = ORCA.parent / "resources" / "profiles" / "Anycubic"
MACHINE = PROFILE_ROOT / "machine" / "Anycubic Kobra S1 0.4 nozzle.json"
PROCESS = PROFILE_ROOT / "process" / "0.20mm Standard @Anycubic Kobra S1 0.4 nozzle.json"
FILAMENT = PROFILE_ROOT / "filament" / "Anycubic PLA @Anycubic Kobra S1 0.4 nozzle.json"

# The 11 x 3 mm strip dimensions include its rubber coating.
BODY_PITCH = 220.0
BODY_LENGTH = 220.0
CONNECTOR_DEPTH = 12.0
CONNECTOR_CLEARANCE = 0.18
CONNECTOR_RAIL_Q_MIN = 14.7
CONNECTOR_RAIL_Q_MAX = 16.5
CONNECTOR_RAIL_CENTER = 9.0
PROFILE = 16.5
DIFFUSER_WALL = 0.8
LED_WIDTH = 11.0
LED_THICKNESS = 3.0
LED_CLEARANCE = 0.2
MOUTH_HEIGHT = 10.5
THROAT_HEIGHT = 9.6
THROAT_DEPTH = 1.2
INLET_DEPTH = 1.6
ROOF_TAPER_ANGLE_DEG = 45.0
REAR_RELIEF_TANGENT_MAX = 3.5
REAR_RELIEF_OVERLAP = 0.6
WHITE = "#F4F5F7"


def section(points: list[tuple[float, float]]) -> m3d.CrossSection:
    area = sum(
        points[index][0] * points[(index + 1) % len(points)][1]
        - points[(index + 1) % len(points)][0] * points[index][1]
        for index in range(len(points))
    )
    if area < 0:
        points = list(reversed(points))
    return m3d.CrossSection([np.asarray(points, dtype=np.float64)])


def section_to_mesh(shape: m3d.Manifold) -> trimesh.Trimesh:
    data = shape.to_mesh()
    mesh = trimesh.Trimesh(
        vertices=np.round(np.asarray(data.vert_properties[:, :3]), 3),
        faces=np.asarray(data.tri_verts, dtype=np.int64),
        process=True,
    )
    mesh.merge_vertices()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.update_faces(mesh.unique_faces())
    mesh.remove_unreferenced_vertices()
    return mesh


def build_segment(*, male: bool, female: bool) -> trimesh.Trimesh:
    """Build the triangular shell, 45-degree diffuser and rear snap-in strip seat."""
    outer = section([(0, 0), (PROFILE, 0), (0, PROFILE)])

    q_outer = PROFILE - DIFFUSER_WALL * math.sqrt(2.0)
    half_width = (LED_WIDTH + 2.0 * LED_CLEARANCE) / 2.0
    half_width += 0.12

    def sq(tangent: float, q: float) -> tuple[float, float]:
        return ((q + math.sqrt(2.0) * tangent) / 2.0,
                (q - math.sqrt(2.0) * tangent) / 2.0)

    led_back_q = q_outer - (LED_THICKNESS + LED_CLEARANCE) * math.sqrt(2.0)
    roof_run = half_width / math.tan(math.radians(ROOF_TAPER_ANGLE_DEG))
    roof_tip_q = led_back_q - roof_run

    def cavity_half_width(q: float) -> float:
        if q >= led_back_q:
            return half_width
        return max(0.0, half_width * (q - roof_tip_q) / (led_back_q - roof_tip_q))

    def rail_section(center: float) -> m3d.CrossSection:
        rail_half_width = (
            CONNECTOR_RAIL_Q_MAX - CONNECTOR_RAIL_Q_MIN
        ) / math.sqrt(2.0)
        if abs(center) - rail_half_width <= half_width + CONNECTOR_CLEARANCE:
            raise RuntimeError("The connector rail would enter the LED channel")
        if abs(center) + rail_half_width >= CONNECTOR_RAIL_Q_MAX / math.sqrt(2.0):
            raise RuntimeError("The connector rail would cross the profile perimeter")
        return section([
            sq(center, CONNECTOR_RAIL_Q_MIN),
            sq(center + rail_half_width, CONNECTOR_RAIL_Q_MAX),
            sq(center - rail_half_width, CONNECTOR_RAIL_Q_MAX),
        ])

    cavity = section([
        sq(-half_width, q_outer),
        sq(half_width, q_outer),
        sq(half_width, led_back_q),
        sq(0.0, roof_tip_q),
        sq(-half_width, led_back_q),
    ])
    # Side-loaded from the wall-facing flank. The short taper narrows the opening
    # by 0.45 mm per side behind the entrance, forming integral retaining noses.
    mouth_lo = (PROFILE - MOUTH_HEIGHT) / 2.0
    mouth_hi = PROFILE - mouth_lo
    throat_lo = (PROFILE - THROAT_HEIGHT) / 2.0
    throat_hi = PROFILE - throat_lo
    inlet_deep_hi = min(
        throat_hi,
        PROFILE - INLET_DEPTH - (DIFFUSER_WALL + LED_CLEARANCE) * math.sqrt(2.0),
    )
    if inlet_deep_hi <= throat_lo:
        raise RuntimeError("The rear inlet would remove the shelf-side structural land")
    inlet = section([
        (-0.1, mouth_lo),
        (THROAT_DEPTH, throat_lo),
        (INLET_DEPTH, throat_lo),
        (INLET_DEPTH, inlet_deep_hi),
        (THROAT_DEPTH, throat_hi),
        (-0.1, mouth_hi),
    ])
    relief_q_start = mouth_lo
    relief_q_end = led_back_q + REAR_RELIEF_OVERLAP
    relief_left_start = -relief_q_start / math.sqrt(2.0)
    relief_left_end = -relief_q_end / math.sqrt(2.0)
    rear_relief = section([
        sq(relief_left_start, relief_q_start),
        sq(relief_left_start + 0.2, relief_q_start),
        sq(REAR_RELIEF_TANGENT_MAX, relief_q_end),
        sq(relief_left_end, relief_q_end),
    ])
    body_section = outer - cavity - inlet - rear_relief

    body = body_section.extrude(BODY_LENGTH)
    if female:
        for side in (-1, 1):
            groove = rail_section(side * CONNECTOR_RAIL_CENTER).offset(
                CONNECTOR_CLEARANCE
            )
            body = body - groove.extrude(CONNECTOR_DEPTH).translate(
                (0, 0, BODY_LENGTH - CONNECTOR_DEPTH)
            )
    if male:
        for side in (-1, 1):
            rail = rail_section(side * CONNECTOR_RAIL_CENTER)
            tongue = rail.extrude(CONNECTOR_DEPTH).translate(
                (0, 0, -CONNECTOR_DEPTH)
            )
            body = body + tongue

    mesh = section_to_mesh(body)
    if not mesh.is_watertight or not mesh.is_winding_consistent:
        raise RuntimeError(f"Non-manifold segment: watertight={mesh.is_watertight}")
    if float(mesh.area_faces.min()) <= 1e-10:
        raise RuntimeError("Segment contains degenerate faces")
    bounds = mesh.bounds
    if float(np.max(bounds[1] - bounds[0])) > 250.0:
        raise RuntimeError(f"Segment exceeds the 250 mm bed: {bounds.tolist()}")
    return mesh


def to_print_world(mesh: trimesh.Trimesh, axial_offset: float, row: float) -> trimesh.Trimesh:
    """Lay the diffuser face on the bed with the rear-side entry facing up."""
    result = mesh.copy()
    v = np.asarray(result.vertices)
    axial = v[:, 2]
    profile_u = v[:, 0]
    profile_v = v[:, 1]
    tangent = (profile_u - profile_v) / math.sqrt(2.0)
    normal = (PROFILE - profile_u - profile_v) / math.sqrt(2.0)
    result.vertices = np.column_stack(
        (
            axial + axial_offset,
            row + PROFILE / 2.0 - tangent,
            normal,
        )
    )
    return result


def to_installed_world(mesh: trimesh.Trimesh, axial_offset: float) -> trimesh.Trimesh:
    """Keep the adhesive lands square to the wall/shelf in the assembled view."""
    result = mesh.copy()
    v = np.asarray(result.vertices)
    result.vertices = np.column_stack((v[:, 2] + axial_offset, v[:, 0], v[:, 1]))
    return result


def write_source_3mf(path: Path, parts: list[tuple[str, trimesh.Trimesh]]) -> None:
    core = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
    ET.register_namespace("", core)
    model = ET.Element(f"{{{core}}}model", unit="millimeter")
    ET.SubElement(model, f"{{{core}}}metadata", name="Title").text = path.stem
    resources = ET.SubElement(model, f"{{{core}}}resources")
    materials = ET.SubElement(resources, f"{{{core}}}basematerials", id="1")
    ET.SubElement(materials, f"{{{core}}}base", name="Anycubic PLA White", displaycolor=WHITE)
    build = ET.SubElement(model, f"{{{core}}}build")
    for index, (name, mesh) in enumerate(parts, start=2):
        obj = ET.SubElement(
            resources, f"{{{core}}}object", id=str(index), name=name,
            type="model", pid="1", pindex="0",
        )
        xml_mesh = ET.SubElement(obj, f"{{{core}}}mesh")
        vertices = ET.SubElement(xml_mesh, f"{{{core}}}vertices")
        for x, y, z in mesh.vertices:
            ET.SubElement(vertices, f"{{{core}}}vertex",
                          x=f"{x:.4f}", y=f"{y:.4f}", z=f"{z:.4f}")
        triangles = ET.SubElement(xml_mesh, f"{{{core}}}triangles")
        for a, b, c in mesh.faces:
            ET.SubElement(triangles, f"{{{core}}}triangle",
                          v1=str(a), v2=str(b), v3=str(c))
        ET.SubElement(build, f"{{{core}}}item", objectid=str(index))

    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        '</Types>'
    )
    relationships = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        '</Relationships>'
    )
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("3D/3dmodel.model", ET.tostring(model, encoding="utf-8", xml_declaration=True))


def export_project(source: Path, target: Path, *, place_on_bed: bool) -> None:
    command = [
        str(ORCA), "--load-settings", f"{MACHINE};{PROCESS}",
        "--load-filaments", str(FILAMENT),
        "--arrange", "0",
    ]
    if place_on_bed:
        command.append("--ensure-on-bed")
    command.extend(["--export-3mf", str(target), str(source)])
    result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    deadline = time.time() + 15.0
    while not target.is_file() and time.time() < deadline:
        time.sleep(0.25)
    if result.returncode or not target.is_file():
        raise RuntimeError(
            f"OrcaSlicer export failed ({result.returncode}):\n"
            f"{result.stdout[-1200:]}\n{result.stderr[-1200:]}"
        )

    process_overrides = {
        "layer_height": "0.16",
        "initial_layer_print_height": "0.2",
        "wall_loops": "3",
        "sparse_infill_density": "15%",
        "seam_position": "random",
        "ironing_type": "top",
        "enable_support": "1",
        "support_type": "tree(auto)",
        "support_top_z_distance": "0.16",
        "support_bottom_z_distance": "0.16",
        "support_on_build_plate_only": "1",
        "brim_type": "no_brim",
        "brim_width": "0",
    }
    with ZipFile(target) as archive:
        infos = archive.infolist()
        entries = {item.filename: archive.read(item.filename) for item in infos}
    settings_name = "Metadata/project_settings.config"
    settings = json.loads(entries[settings_name].decode("utf-8"))
    settings.update(process_overrides)
    settings["curr_bed_type"] = "Cool Plate"
    settings["filament_colour"] = [WHITE]
    settings["version"] = "2.0.0.3"
    settings["print_settings_id"] = "0.16mm Standard @Anycubic Kobra S1 0.4 nozzle"
    keys = sorted(process_overrides)
    changed = list(settings.get("different_settings_to_system", []))
    changed += [""] * (4 - len(changed))
    changed[0] = ";".join(keys)
    changed[1] = ";".join(sorted(set(filter(None, changed[1].split(";"))) | {"curr_bed_type"}))
    changed[2] = ";".join(
        sorted(set(filter(None, changed[2].split(";"))) | {"filament_colour"})
    )
    settings["different_settings_to_system"] = changed
    model_settings_name = "Metadata/model_settings.config"
    model_settings = ET.fromstring(entries[model_settings_name])
    plate = model_settings.find("plate")
    if plate is None:
        raise RuntimeError("OrcaSlicer project has no plate entry")
    for instance in plate.findall("model_instance"):
        plate.remove(instance)
    for obj in model_settings.findall("object"):
        instance = ET.SubElement(plate, "model_instance")
        object_id = obj.get("id")
        ET.SubElement(instance, "metadata", key="object_id", value=str(object_id))
        ET.SubElement(instance, "metadata", key="instance_id", value="0")
        ET.SubElement(instance, "metadata", key="identify_id", value=str(object_id))
    for meta in plate.findall("metadata"):
        if meta.get("key") == "plater_name":
            meta.set("value", f"{STEM} - " + ("print" if "print" in target.stem else "view"))
    entries[model_settings_name] = ET.tostring(model_settings, encoding="utf-8", xml_declaration=True)
    entries[settings_name] = json.dumps(settings, indent=2).encode("utf-8")
    model_name = "3D/3dmodel.model"
    if model_name in entries:
        entries[model_name] = entries[model_name].replace(
            b"BambuStudio-02.06.00.51", b"BambuStudio-2.0.0.3"
        )
    temp = target.with_suffix(".tmp")
    with ZipFile(temp, "w", ZIP_DEFLATED) as archive:
        for info in infos:
            archive.writestr(info, entries[info.filename])
    os.replace(temp, target)


def slice_print_project(path: Path) -> tuple[Path, str, dict[str, str]]:
    output = BUILD / "slice"
    output.mkdir(parents=True, exist_ok=True)
    for stale in output.glob("plate_*.gcode"):
        stale.unlink()
    command = [
        str(ORCA), str(path), "--slice=0", f"--outputdir={output}",
        "--debug=3", f"--logfile={output / 'slice.log'}",
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=600)
    gcodes = sorted(output.glob("plate_*.gcode"))
    if result.returncode or len(gcodes) != 1:
        raise RuntimeError(
            f"OrcaSlicer slice failed ({result.returncode}, {len(gcodes)} plates):\n"
            f"{result.stdout[-1200:]}\n{result.stderr[-1200:]}"
        )
    from update_ghouls_grip_slice_metadata import _filament_index, _stats

    text = gcodes[0].read_text(encoding="utf-8", errors="replace")
    stats = _stats([(gcodes[0], _filament_index(text))])
    if float(stats["supportFilamentGrams"]) != 0.0:
        raise RuntimeError(
            "The 4-segment project generated support extrusion; adjust the profile before delivery."
        )
    return gcodes[0], text, stats


def write_support_evidence(gcode: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1100, 650), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arial.ttf", 28)
    draw.text((55, 60), "LED-Diffusor-Eckkanal - OrcaSlicer Plate 1", fill="#202830", font=font)
    draw.text((55, 130), "Tree(auto) supports enabled", fill="#202830", font=font)
    draw.text((55, 195), "Support extrusion: 0.00 g / none detected", fill="#17804a", font=font)
    draw.text((55, 260), "Evidence source: plate_1.gcode", fill="#202830", font=font)
    draw.text((55, 325), "Kobra S1 0.4 mm - White PLA - 0.16 mm layers", fill="#202830", font=font)
    draw.text((55, 390), "Cool Plate 35 C - no brim", fill="#202830", font=font)
    image.save(IMAGES / f"{STEM}-print-plate-1-supports.png")


def write_project_preview(
    parts: list[tuple[str, trimesh.Trimesh]], path: Path, title: str
) -> None:
    import vedo

    actors = [
        vedo.Mesh([mesh.vertices, mesh.faces])
        .c("#c2cad5")
        .lighting("plastic")
        for _, mesh in parts
    ]
    plotter = vedo.Plotter(offscreen=True, size=(1400, 850), bg="#f4f6f8")
    plotter.show(
        *actors,
        vedo.Text2D(title, pos="top-left", c="#202830", s=0.8),
        axes=0,
        interactive=False,
    )
    bounds = np.asarray([
        [mesh.bounds[0][axis] for _, mesh in parts]
        + [mesh.bounds[1][axis] for _, mesh in parts]
        for axis in range(3)
    ])
    lower = bounds.min(axis=1)
    upper = bounds.max(axis=1)
    center = (lower + upper) / 2.0
    span = float(np.max(upper - lower))
    plotter.camera.SetFocalPoint(*center)
    plotter.camera.SetPosition(
        center[0] + span * 0.3,
        center[1] - span * 1.5,
        center[2] + span * 0.9,
    )
    plotter.camera.SetViewUp(0, 0, 1)
    plotter.render()
    plotter.screenshot(str(path))
    plotter.close()


def write_print_metadata(
    print_path: Path, view_path: Path, stats: dict[str, str]
) -> None:
    for path in (print_path, view_path):
        with ZipFile(path) as archive:
            infos = archive.infolist()
            entries = {item.filename: archive.read(item.filename) for item in infos}
        name = "Metadata/ghouls_grip_print_metadata.xml"
        root = ET.Element("ghouls-grip-print-metadata", version="1")
        values = {
            "status": "verified" if path == print_path else "not-verified",
            "estimatedPrintTimeSeconds": "unknown",
            "filamentUsageGrams": "unknown",
            "filamentUsageMillimeters": "unknown",
            "filamentUsageCubicMillimeters": "unknown",
            "supportFilamentGrams": "unknown",
            "printerProfile": "Anycubic Kobra S1 0.4 nozzle",
            "nozzleDiameterMm": "0.4",
            "processProfile": PROCESS.stem,
            "layerHeightMm": "0.16",
            "filamentProfile": FILAMENT.stem,
            "materialType": "PLA",
            "materialColorName": "Anycubic PLA White",
            "materialColorHex": WHITE,
            "bedType": "Cool Plate",
            "plateCount": "1" if path == print_path else "1",
            "objectCount": "4",
            "supportPolicy": (
                "enable_support=1; tree(auto); 0.16 mm Z distances; "
                "verified G-code has no support extrusion"
                if path == print_path
                else "support status not verified for assembled view"
            ),
        }
        if path == print_path:
            values.update(stats)
        for key, value in values.items():
            ET.SubElement(root, "metadata", name=key, value=value)
        entries[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        tmp = path.with_suffix(".metadata-tmp")
        with ZipFile(tmp, "w", ZIP_DEFLATED) as archive:
            for info in infos:
                archive.writestr(info, entries[info.filename])
            if name not in {info.filename for info in infos}:
                archive.writestr(name, entries[name])
        os.replace(tmp, path)


def main() -> None:
    for required in (ORCA, MACHINE, PROCESS, FILAMENT):
        if not required.is_file():
            raise FileNotFoundError(f"Required slicer profile/tool not found: {required}")
    if not math.isclose(LED_WIDTH, 11.0) or not math.isclose(LED_THICKNESS, 3.0):
        raise AssertionError("Rubber-coated LED strip dimensions changed unexpectedly")

    BUILD.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    IMAGES.mkdir(parents=True, exist_ok=True)
    segments = [
        build_segment(male=False, female=True),
        build_segment(male=True, female=True),
        build_segment(male=True, female=True),
        build_segment(male=True, female=False),
    ]
    q_outer = PROFILE - DIFFUSER_WALL * math.sqrt(2.0)
    q_back = q_outer - (LED_THICKNESS + LED_CLEARANCE) * math.sqrt(2.0)
    half_led_width = LED_WIDTH / 2.0
    led_envelope = section([
        (
            (q + math.sqrt(2.0) * tangent) / 2.0,
            (q - math.sqrt(2.0) * tangent) / 2.0,
        )
        for tangent, q in (
            (-half_led_width, q_outer),
            (half_led_width, q_outer),
            (half_led_width, q_back),
            (-half_led_width, q_back),
        )
    ]).extrude(BODY_LENGTH).translate((0, 0, 1.0))
    led_overlap = trimesh.boolean.intersection(
        [segments[1], section_to_mesh(led_envelope)],
        engine="manifold",
    )
    if float(led_overlap.volume) > 0.01:
        raise RuntimeError(
            f"The 11 x 3 mm coated-strip envelope intersects the channel "
            f"by {led_overlap.volume:.3f} mm^3"
        )
    for index, mesh in enumerate(segments, start=1):
        components = mesh.split(only_watertight=False)
        print(
            f"segment_{index}: faces={len(mesh.faces)}, bounds={mesh.bounds.tolist()}, "
            f"extents={mesh.extents.round(3).tolist()}, watertight={mesh.is_watertight}, "
            f"winding={mesh.is_winding_consistent}, components={len(components)}, "
            f"euler={mesh.euler_number}, volume={mesh.volume:.3f}, "
            f"degenerate={len(mesh.faces) - len(mesh.nondegenerate_faces())}"
        )
        if len(components) != 1 or mesh.euler_number != 2:
            raise RuntimeError(f"Segment {index} is not a single simply connected body")
        if float(mesh.extents[0]) > 250.0 or float(mesh.extents[1]) > 250.0:
            raise RuntimeError("A segment does not fit the 250 x 250 mm build plate")
    effective_run = BODY_PITCH * len(segments)
    if not math.isclose(effective_run, 880.0):
        raise RuntimeError(f"Connected run is {effective_run:.3f} mm, expected 880 mm")
    for joint_index, (previous, following) in enumerate(
        zip(segments, segments[1:]), start=1
    ):
        socket_part = previous.copy()
        for insertion in np.linspace(0.0, CONNECTOR_DEPTH, 13):
            tongue_part = following.copy()
            offset = BODY_PITCH + CONNECTOR_DEPTH - float(insertion)
            tongue_part.apply_translation([0, 0, offset])
            overlap = trimesh.boolean.intersection(
                [socket_part, tongue_part], engine="manifold"
            )
            volume = 0.0 if overlap is None or overlap.is_empty else float(overlap.volume)
            if volume > 0.01:
                raise RuntimeError(
                    f"Connector {joint_index} insertion collision at "
                    f"{insertion:.1f} mm: {volume:.3f} mm^3"
                )
        print(
            f"connector_{joint_index}: dovetail engagement={CONNECTOR_DEPTH:.1f} mm, "
            f"axial sweep=PASS, final interference=0.000 mm^3"
        )

    print(
        f"LED seat={LED_WIDTH + 2.0 * LED_CLEARANCE + 0.24:.2f} x "
        f"{LED_THICKNESS + LED_CLEARANCE:.2f} mm; "
        f"diffuser={DIFFUSER_WALL:.2f} mm; "
        f"outer_section={PROFILE:.1f} x {PROFILE:.1f} mm; assembled_run={effective_run:.1f} mm"
    )
    print(
        f"wall-side entry mouth={MOUTH_HEIGHT:.2f} mm, retention throat={THROAT_HEIGHT:.2f} mm; "
        f"analytical LED diagonal envelope={(LED_WIDTH + LED_THICKNESS) / math.sqrt(2):.2f} mm"
    )
    print(
        f"connector: paired hidden triangular keys, {CONNECTOR_DEPTH:.1f} mm axial "
        f"engagement, {CONNECTOR_RAIL_Q_MAX - CONNECTOR_RAIL_Q_MIN:.1f} mm section depth, "
        f"{CONNECTOR_CLEARANCE:.2f} mm nominal clearance; outside the LED aperture"
    )

    print_parts = [
        (
            f"{STEM}-segment-{index}",
            to_print_world(mesh, 13.0, 48.0 + (index - 1) * 35.0),
        )
        for index, mesh in enumerate(segments, start=1)
    ]
    view_parts = [
        (f"{STEM}-segment-{index}", to_installed_world(mesh, (index - 1) * BODY_PITCH))
        for index, mesh in enumerate(segments, start=1)
    ]
    source_print = BUILD / f"{STEM}-print-source.3mf"
    source_view = BUILD / f"{STEM}-view-source.3mf"
    write_source_3mf(source_print, print_parts)
    write_source_3mf(source_view, view_parts)
    write_project_preview(
        print_parts,
        IMAGES / f"{STEM}-print-preview.png",
        "LED Corner Diffuser - Print Layout",
    )
    write_project_preview(
        view_parts,
        IMAGES / f"{STEM}-view-preview.png",
        "LED Corner Diffuser - Assembled 880 mm Run",
    )

    print_path = MODELS / f"{STEM}-print.3mf"
    view_path = MODELS / f"{STEM}-view.3mf"
    export_project(source_print, print_path, place_on_bed=True)
    export_project(source_view, view_path, place_on_bed=False)
    gcode, _text, stats = slice_print_project(print_path)
    write_print_metadata(print_path, view_path, stats)
    write_support_evidence(gcode)

    print(f"print_project={print_path}")
    print(f"view_project={view_path}")
    print(f"slice_gcode={gcode}")


if __name__ == "__main__":
    main()
