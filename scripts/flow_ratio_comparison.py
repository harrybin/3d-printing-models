"""Prepare a local-only, experimental 0.2 mm nozzle flow comparison."""

import json
import io
import ipaddress
import math
import re
import statistics
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import trimesh


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "flow-ratio-test"
SOURCE = ROOT / "build" / "fotokugel-drucktest" / "ohne-text.3mf"
ORCA = Path(r"C:\Program Files\OrcaSlicer\orca-slicer.exe")
STOCK_MACHINE = Path(
    r"C:\Program Files\AnycubicSlicerNext\resources\profiles\Anycubic\machine"
    r"\Anycubic Kobra S1 0.4 nozzle.json"
)
SELECTED = {"flowrate_m0.02", "flowrate_m0.01", "flowrate_0",
            "flowrate_0.01", "flowrate_0.02"}
CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
COMPACT_MODIFIERS = {"flow_m5": -5, "flow_0": 0, "flow_p5": 5}


def clean_machine(preset):
    sensitive = ("host", "password", "apikey", "serial_number", "access_code")
    return {
        key: value for key, value in preset.items()
        if not any(term in key.lower() for term in sensitive)
        and not key.endswith("_gcode")
    }


def restore_machine_code(clean, source, stock):
    keys = ("machine_start_gcode", "machine_end_gcode",
            "before_layer_change_gcode", "layer_change_gcode",
            "change_filament_gcode", "machine_pause_gcode")
    for key in keys:
        actual = source.get(key, "")
        expected = stock.get(key, "")
        if not actual:
            continue
        equivalent = re.sub(r"\s+", "", actual) == re.sub(r"\s+", "", expected)
        if key == "machine_start_gcode":
            normalized = actual.replace(
                "[first_layer_bed_temperature]",
                "[bed_temperature_initial_layer_single]",
            )
            equivalent |= re.sub(r"\s+", "", normalized) == re.sub(r"\s+", "", expected)
        if key == "before_layer_change_gcode":
            a, b = actual.splitlines(), expected.splitlines()
            def same_motion_slower_feed(left, right):
                pattern = r"(G1(?:\s+E-?(?:\d+(?:\.\d*)?|\.\d+))?)\s+F(\d+(?:\.\d*)?|\.\d+)\s*"
                actual_move = re.fullmatch(pattern, left)
                stock_move = re.fullmatch(pattern, right)
                return (
                    actual_move is not None
                    and stock_move is not None
                    and actual_move.group(1) == stock_move.group(1)
                    and 0 < float(actual_move.group(2)) <= float(stock_move.group(2))
                )

            equivalent |= len(a) == len(b) and all(
                left == right or same_motion_slower_feed(left, right)
                for left, right in zip(a, b)
            )
        if not equivalent:
            raise ValueError(f"Unverified custom machine code: {key}")
        clean[key] = normalized if key == "machine_start_gcode" else actual
    return clean


def filament_from_project(project):
    allowed = ("filament_", "nozzle_temperature", "textured_plate_temp",
               "hot_plate_temp", "chamber_temperature")
    result = {
        key: value for key, value in project.items()
        if key.startswith(allowed) and not key.endswith("_gcode")
    }
    result.update(name="Flow comparison PLA", type="filament",
                  inherits="", **{"from": "user"})
    return result


def object_settings(objects):
    root = ET.Element("config")
    for object_id, name in objects:
        match = re.fullmatch(r"flowrate_(m?)(\d+(?:\.\d+)?)", name)
        if not match:
            raise ValueError(f"Unexpected calibration object: {name}")
        modifier = float(match[2]) * (-1 if match[1] else 1)
        obj = ET.SubElement(root, "object", id=str(object_id))
        for key, value in (
            ("name", name),
            ("extruder", "1"),
            ("print_flow_ratio", str((0.98 + modifier) / 0.98)),
            ("ironing_type", "no ironing"),
            ("top_surface_pattern", "archimedeanchords"),
            ("calib_flowrate_topinfill_special_order", "1"),
            ("wall_loops", "3"),
            ("bottom_shell_layers", "1"),
            ("top_shell_layers", "5"),
        ):
            ET.SubElement(obj, "metadata", key=key, value=value)
    plate = ET.SubElement(root, "plate")
    for key, value in (("plater_id", "1"), ("bed_type", "Textured PEI Plate")):
        ET.SubElement(plate, "metadata", key=key, value=value)
    for object_id, _ in objects:
        instance = ET.SubElement(plate, "model_instance")
        for key, value in (("object_id", str(object_id)), ("instance_id", "0")):
            ET.SubElement(instance, "metadata", key=key, value=value)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def position_objects(resources):
    objects = sorted(resources.findall(f"{CORE}object"), key=lambda o: o.get("name"))
    for index, obj in enumerate(objects):
        vertices = obj.findall(f".//{CORE}vertex")
        center_x = (min(float(v.get("x")) for v in vertices)
                    + max(float(v.get("x")) for v in vertices)) / 2
        center_y = (min(float(v.get("y")) for v in vertices)
                    + max(float(v.get("y")) for v in vertices)) / 2
        target_x, target_y = (89 + (index % 3) * 36, 107 + (index // 3) * 36)
        for vertex in vertices:
            vertex.set("x", str(float(vertex.get("x")) - center_x + target_x))
            vertex.set("y", str(float(vertex.get("y")) - center_y + target_y))
            vertex.set("z", str(float(vertex.get("z")) * 0.3))


def compact_coupons():
    coupons = {}
    for name, notch_count in (("flow_m5", 0), ("flow_0", 1), ("flow_p5", 2)):
        body = trimesh.creation.box(extents=(12, 12, 0.6))
        body.apply_translation((0, 0, 0.3))
        for y in ((-3, 3)[:notch_count]):
            cutter = trimesh.creation.box(extents=(2.4, 2, 1.2))
            cutter.apply_translation((6, y, 0.3))
            body = trimesh.boolean.difference([body, cutter], engine="manifold")
        if not body.is_watertight or not body.is_winding_consistent or body.volume <= 0:
            raise ValueError(f"Invalid coupon geometry: {name}")
        coupons[name] = body
    return coupons


def compact_object_settings(objects):
    root = ET.Element("config")
    for object_id, name in objects:
        if name not in COMPACT_MODIFIERS:
            raise ValueError(f"Unexpected calibration object: {name}")
        obj = ET.SubElement(root, "object", id=str(object_id))
        for key, value in (
            ("name", name),
            ("extruder", "1"),
            ("print_flow_ratio", str(1 + COMPACT_MODIFIERS[name] / 100)),
            ("ironing_type", "no ironing"),
            ("top_surface_pattern", "monotonic"),
            ("wall_loops", "3"),
            ("bottom_shell_layers", "1"),
            ("top_shell_layers", "5"),
        ):
            ET.SubElement(obj, "metadata", key=key, value=value)
    plate = ET.SubElement(root, "plate")
    for key, value in (("plater_id", "1"), ("bed_type", "Textured PEI Plate")):
        ET.SubElement(plate, "metadata", key=key, value=value)
    for object_id, _ in objects:
        instance = ET.SubElement(plate, "model_instance")
        for key, value in (("object_id", str(object_id)), ("instance_id", "0")):
            ET.SubElement(instance, "metadata", key=key, value=value)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def top_extrusion_ratios(gcode):
    mode, obj, feature = "", "", ""
    x = y = width = height = None
    result = {}
    for line in gcode.splitlines():
        if line.startswith("M83"):
            mode = "relative"
        elif line.startswith("M82"):
            mode = "absolute"
        elif line.startswith("; printing object "):
            obj = line.split()[3]
        elif line.startswith("; stop printing object "):
            obj = ""
        elif line.startswith(";TYPE:"):
            feature = line[6:]
        elif line.startswith(";WIDTH:"):
            width = float(line[7:])
        elif line.startswith(";HEIGHT:"):
            height = float(line[8:])
        elif line.startswith(("G0 ", "G1 ")):
            fields = {
                axis: float(value) for axis, value in re.findall(
                    r"([XYE])(-?(?:\d+(?:\.\d*)?|\.\d+))", line.split(";")[0]
                )
            }
            nx, ny = fields.get("X", x), fields.get("Y", y)
            if (mode == "relative" and obj and feature == "Top surface"
                    and None not in (x, y, nx, ny) and "E" in fields
                    and width is not None and height is not None
                    and abs(width - 0.22) < 0.001 and abs(height - 0.08) < 0.001):
                length = math.hypot(nx - x, ny - y)
                if length >= 0.5 and fields["E"] > 0:
                    result.setdefault(obj, []).append(fields["E"] / length)
            x, y = nx, ny
    return result


def sanitize_archive(entries, secrets):
    result = {name: data for name, data in entries.items()
              if not name.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp"))}
    ET.register_namespace("", "http://schemas.openxmlformats.org/package/2006/relationships")
    for name in list(result):
        if name.endswith(".rels"):
            root = ET.fromstring(result[name])
            for child in list(root):
                if child.get("Target", "").lower().endswith(
                    (".png", ".jpg", ".jpeg", ".gif", ".webp")
                ):
                    root.remove(child)
            result[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    if any(secret in data for secret in secrets if secret for data in result.values()):
        raise ValueError("Private baseline data present in project")
    private_networks = tuple(ipaddress.ip_network(net) for net in
                             ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    for data in result.values():
        for match in re.findall(rb"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", data):
            try:
                address = ipaddress.ip_address(match.decode("ascii"))
            except ValueError:
                continue
            if any(address in network for network in private_networks):
                raise ValueError("Private network address present in project")
    return result


def print_metadata(gcode):
    def field(pattern):
        match = re.search(pattern, gcode, re.MULTILINE)
        if not match:
            raise ValueError("Missing slice statistic")
        return match.group(1)

    time_text = field(r"^; estimated printing time \(normal mode\) = ([^\r\n]+)")
    parts = dict((unit, int(value)) for value, unit in re.findall(r"(\d+)([hms])", time_text))
    seconds = parts.get("h", 0) * 3600 + parts.get("m", 0) * 60 + parts.get("s", 0)
    if seconds <= 0:
        raise ValueError("Invalid slice time")
    support = "unknown" if re.search(r"^;TYPE:Support", gcode, re.MULTILINE) else "0"
    values = {
        "status": "not-verified",
        "estimatedPrintTimeSeconds": str(seconds),
        "filamentUsageGrams": field(r"^; filament used \[g\] = ([\d.]+)"),
        "filamentUsageMillimeters": field(r"^; filament used \[mm\] = ([\d.]+)"),
        "filamentUsageCubicMillimeters": str(
            float(field(r"^; filament used \[cm3\] = ([\d.]+)")) * 1000
        ),
        "supportFilamentGrams": support,
        "supportFilamentMillimeters": support,
        "supportFilamentCubicMillimeters": support,
        "printerProfile": "Anycubic Kobra S1",
        "nozzleDiameterMm": "0.2",
        "processProfile": "0.08mm photo 0.2, calibration overrides",
        "layerHeightMm": "0.08",
        "filamentProfile": "White Anycubic PLA+ (generic baseline)",
        "materialType": "PLA",
        "bedType": "Textured PEI Plate",
        "supportPolicy": "Automatic tree",
        "infillDensity": "From baseline",
        "wallLoops": "3",
        "plateCount": "1",
    }
    values["plateDetails"] = json.dumps([dict(values, name="Flow ratio comparison")])
    root = ET.Element("ghouls-grip-print-metadata", version="1")
    for name, value in values.items():
        ET.SubElement(root, "metadata", name=name, value=value)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def check_top_flows(gcode):
    samples = top_extrusion_ratios(gcode)
    if set(samples) != SELECTED:
        raise ValueError("Missing or unexpected top-surface objects")
    area = 0.08 * (0.22 - 0.08) + math.pi * 0.08 ** 2 / 4
    filament_area = math.pi * 1.75 ** 2 / 4
    for name, values in samples.items():
        suffix = name.removeprefix("flowrate_")
        modifier = float(suffix.replace("m", "-"))
        expected = area / filament_area * (0.98 + modifier)
        if len(values) < 100 or abs(statistics.median(values) / expected - 1) > 0.002:
            raise ValueError(f"Unverified extrusion for {name}")
    return {name: statistics.median(values) for name, values in samples.items()}


def validate_compact_top_flows(samples):
    if set(samples) != set(COMPACT_MODIFIERS):
        raise ValueError("Missing or unexpected compact top-surface objects")
    area = 0.08 * (0.22 - 0.08) + math.pi * 0.08 ** 2 / 4
    filament_area = math.pi * 1.75 ** 2 / 4
    for name, values in samples.items():
        expected = area / filament_area * 0.98 * (1 + COMPACT_MODIFIERS[name] / 100)
        if len(values) < 20 or abs(statistics.median(values) / expected - 1) > 0.002:
            raise ValueError(f"Unverified compact extrusion for {name}")
    return {name: statistics.median(values) for name, values in samples.items()}


def assert_compact_budget(gcode):
    root = ET.fromstring(print_metadata(gcode))
    values = {item.get("name"): item.get("value") for item in root}
    if (int(values["estimatedPrintTimeSeconds"]) >= 30 * 60 + 31
            or float(values["filamentUsageGrams"]) >= 0.95):
        raise ValueError("Compact test exceeds the user's rejected time or mass")


def verify_compact_project(entries):
    settings = json.loads(entries["Metadata/project_settings.config"])
    expected = {
        "curr_bed_type": "High Temp Plate",
        "layer_height": "0.08",
        "initial_layer_print_height": "0.12",
        "enable_support": "1",
        "support_type": "tree(auto)",
        "support_top_z_distance": "0.08",
        "support_bottom_z_distance": "0.08",
        "seam_position": "random",
    }
    if any(settings.get(key) != value for key, value in expected.items()):
        raise ValueError("Baseline process or global bed settings did not persist")
    for key, value in (("nozzle_diameter", "0.2"), ("nozzle_type", "hardened_steel"),
                       ("filament_flow_ratio", "0.98")):
        if not settings.get(key) or settings[key][0] != value:
            raise ValueError(f"Incorrect persisted setting: {key}")
    model = ET.fromstring(entries["Metadata/model_settings.config"])
    plate = model.find("./plate/metadata[@key='bed_type']")
    if plate is None or plate.get("value") != "Textured PEI Plate":
        raise ValueError("Textured PEI plate override did not persist")
    objects = {}
    for obj in model.findall("./object"):
        values = {entry.get("key"): entry.get("value") for entry in obj.findall("./metadata")}
        objects[values.get("name")] = values
    if set(objects) != set(COMPACT_MODIFIERS):
        raise ValueError("Compact objects did not persist")
    for name, modifier in COMPACT_MODIFIERS.items():
        values = objects[name]
        if (abs(float(values.get("print_flow_ratio", 0)) - (1 + modifier / 100)) > 1e-6
                or values.get("top_surface_pattern") != "monotonic"
                or values.get("ironing_type") != "no ironing"):
            raise ValueError(f"Compact object override did not persist: {name}")


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=BUILD))
    with ZipFile(SOURCE) as src:
        project = json.loads(src.read("Metadata/project_settings.config"))
        baseline_machine = json.loads(src.read("Metadata/machine_settings_1.config"))
        private_keys = ("print_host", "printhost_password", "printhost_apikey",
                        "printhost_user", "serial_number", "access_code")
        secrets = [value.encode() for key, value in baseline_machine.items()
                   if any(part in key.lower() for part in private_keys)
                   and isinstance(value, str) and len(value) >= 4]
        secrets.append(str(Path.home()).encode())
        for kind in ("machine", "process", "filament"):
            preset = json.loads(src.read(f"Metadata/{kind}_settings_1.config"))
            if kind == "machine":
                stock = json.loads(STOCK_MACHINE.read_text(encoding="utf-8-sig"))
                preset = restore_machine_code(clean_machine(preset), preset, stock)
            if kind == "filament":
                preset = filament_from_project(project)
            if kind == "process":
                preset["curr_bed_type"] = "High Temp Plate"
            preset["from"] = "system"
            preset["type"] = kind
            (work / f"{kind}.json").write_text(json.dumps(preset), encoding="utf-8")
    scene = trimesh.Scene()
    for index, (name, mesh) in enumerate(compact_coupons().items()):
        transform = trimesh.transformations.translation_matrix((105 + index * 20, 125, 0))
        scene.add_geometry(mesh, geom_name=name, node_name=name, transform=transform)
    with ZipFile(io.BytesIO(scene.export(file_type="3mf"))) as src:
        entries = {name: src.read(name) for name in src.namelist()}
    model = ET.fromstring(entries["3D/3dmodel.model"])
    objects = [(int(obj.get("id")), obj.get("name"))
               for obj in model.findall(f".//{CORE}object")]
    if {name for _, name in objects} != set(COMPACT_MODIFIERS):
        raise ValueError("Missing compact calibration objects")
    entries["Metadata/model_settings.config"] = compact_object_settings(objects)
    candidate = work / "compact-input.3mf"
    with ZipFile(candidate, "w", ZIP_DEFLATED) as out:
        for name, data in entries.items():
            out.writestr(name, data)
    cmd = [
        str(ORCA), "--slice", "0", "--load-settings",
        f"{work / 'machine.json'};{work / 'process.json'}",
        "--load-filaments", str(work / "filament.json"),
        "--outputdir", str(work), "--export-3mf", "compact-sliced.3mf",
        str(candidate),
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    (work / "slice.log").write_bytes(result.stdout + result.stderr)
    print("slicer_exit", result.returncode)
    exported = (work / "compact-sliced.3mf").exists()
    gcode_count = len(list(work.glob("plate_*.gcode")))
    print("export_exists", exported)
    print("gcode_count", gcode_count)
    print("run_directory", work.name)
    print("diagnostic_bytes", len(result.stdout) + len(result.stderr))
    if result.returncode or not exported or gcode_count != 1:
        return result.returncode or 1
    gcode = next(work.glob("plate_*.gcode")).read_text(encoding="utf-8", errors="replace")
    if "[first_layer_bed_temperature]" in gcode or "failed to process" in gcode.lower():
        raise ValueError("Unexpanded machine G-code template")
    ratios = validate_compact_top_flows(top_extrusion_ratios(gcode))
    print("verified_top_flow_objects", len(ratios))
    assert_compact_budget(gcode)
    with ZipFile(work / "compact-sliced.3mf") as archive:
        entries = sanitize_archive({name: archive.read(name) for name in archive.namelist()}, secrets)
    entries["Metadata/ghouls_grip_print_metadata.xml"] = print_metadata(gcode)
    safe = work / "flow-ratio-klein-drei-felder.3mf"
    with ZipFile(safe, "w", ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    reload_dir = work / "reimport"
    reload_dir.mkdir()
    result = subprocess.run(
        [str(ORCA), "--slice", "0", "--outputdir", str(reload_dir),
         "--export-3mf", "reimport.3mf", str(safe)],
        capture_output=True, timeout=180, check=False,
    )
    (reload_dir / "slice.log").write_bytes(result.stdout + result.stderr)
    reimported = reload_dir / "reimport.3mf"
    reload_gcodes = list(reload_dir.glob("plate_*.gcode"))
    if result.returncode or not reimported.exists() or len(reload_gcodes) != 1:
        raise ValueError(f"Compact project reimport failed: {result.returncode}")
    with ZipFile(reimported) as archive:
        verify_compact_project({name: archive.read(name) for name in archive.namelist()
                                if name in ("Metadata/project_settings.config",
                                            "Metadata/model_settings.config")})
    reload_gcode = reload_gcodes[0].read_text(encoding="utf-8", errors="replace")
    validate_compact_top_flows(top_extrusion_ratios(reload_gcode))
    assert_compact_budget(reload_gcode)
    if re.search(r"^;TYPE:Support", reload_gcode, re.MULTILINE):
        raise ValueError("Unexpected support generated on reimport")
    initial_metadata = ET.fromstring(print_metadata(gcode))
    reload_metadata = ET.fromstring(print_metadata(reload_gcode))
    for key in ("estimatedPrintTimeSeconds", "filamentUsageGrams", "filamentUsageMillimeters"):
        if (initial_metadata.find(f"./metadata[@name='{key}']").get("value")
                != reload_metadata.find(f"./metadata[@name='{key}']").get("value")):
            raise ValueError(f"Slice statistic changed on reimport: {key}")
    print("reimport_verified", True)
    print("sanitized_project", safe.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
