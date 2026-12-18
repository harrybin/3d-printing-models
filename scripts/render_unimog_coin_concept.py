"""Render the Unimog projects and support paths from their actual slice G-code."""

from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import json
import trimesh
import vedo

from render_ghouls_grip_supports import support_actor, support_segments

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
OUT = ROOT / "docs" / "images"
SLICES = ROOT / "build" / "unimog-round-final"


def project_meshes(path: Path):
    with ZipFile(path) as archive:
        settings = ET.fromstring(archive.read("Metadata/model_settings.config"))
        colors = json.loads(archive.read("Metadata/project_settings.config"))["filament_colour"]
    plates = {}
    for plate, element in enumerate(settings.findall("plate")):
        for instance in element.findall("model_instance"):
            object_id = next(n.get("value") for n in instance.findall("metadata")
                             if n.get("key") == "object_id")
            plates[object_id] = plate
    assignments = {}
    for obj in settings.findall("object"):
        object_id = obj.get("id")
        object_name = next(n.get("value") for n in obj.findall("metadata") if n.get("key") == "name")
        default = next((n.get("value") for n in obj.findall("metadata")
                        if n.get("key") == "extruder"), "1")
        assignments[object_name] = (plates[object_id], colors[int(default) - 1])
        for part in obj.findall("part"):
            slot = next((n.get("value") for n in part.findall("metadata")
                         if n.get("key") == "extruder"), default)
            assignments[part.get("id")] = (plates[object_id], colors[int(slot) - 1])
    scene = trimesh.load(path, force="scene")
    result = []
    for node in scene.graph.nodes_geometry:
        transform, geometry = scene.graph[node]
        mesh = scene.geometry[geometry].copy()
        mesh.apply_transform(transform)
        plate, color = assignments[str(node)]
        result.append((plate, color, mesh))
    return result


def render_project(path: Path) -> None:
    meshes = project_meshes(path)
    bounds = trimesh.util.concatenate([mesh for _, _, mesh in meshes]).bounds
    center = bounds.mean(axis=0)
    extent = max(bounds[1] - bounds[0])
    actors = [vedo.Mesh(mesh).color(color).lighting("plastic") for _, color, mesh in meshes]
    plotter = vedo.Plotter(offscreen=True, size=(1800, 900), bg="#d6dadd")
    plotter.show(*actors, vedo.Text2D("Green                            Green + black",
                                     pos="top-center", c="#202124", s=1.1),
                 axes=0, camera={"pos": center + [0, -extent * 0.30, extent * 1.65],
                                 "focal_point": center, "viewup": (0, 1, 0)})
    output = OUT / f"{path.stem}-preview.png"
    plotter.screenshot(str(output))
    plotter.close()
    print(output)


def render_supports(path: Path) -> None:
    meshes = project_meshes(path)
    for plate in (0, 1):
        segments = support_segments(SLICES / f"plate_{plate + 1}.gcode")
        actors = []
        for mesh_plate, color, mesh in meshes:
            if mesh_plate == plate:
                local = mesh.copy()
                local.apply_translation((-plate * 300, 0, 0))
                actors.append(vedo.Mesh(local).color(color).alpha(0.25))
        if len(segments):
            actors.append(support_actor(segments))
        title = f"Plate {plate + 1}: " + (
            "orange = actual support extrusion" if len(segments) else "no support extrusion")
        plotter = vedo.Plotter(offscreen=True, size=(1100, 900), bg="#f5f6f8")
        plotter.show(*actors, vedo.Text2D(title, pos="top-left", c="#202124", s=0.8),
                     axes=0, camera={"pos": (125, 60, 350), "focal_point": (125, 125, 2),
                                     "viewup": (0, 1, 0)})
        output = OUT / f"{path.stem}-plate-{plate + 1}-supports.png"
        plotter.screenshot(str(output))
        plotter.close()
        print(f"{output}: {len(segments)} support segments")


def render_slot_section(path: Path) -> None:
    mesh = next(mesh for plate, _, mesh in project_meshes(path) if plate == 0)
    slab = trimesh.creation.box(extents=(65, 0.3, 14))
    slab.apply_translation((177, 112, 7))
    section = trimesh.boolean.intersection([mesh, slab], engine="manifold")
    if section.is_empty:
        raise ValueError("Slot section contains no geometry")
    plotter = vedo.Plotter(offscreen=True, size=(1400, 550), bg="#f5f6f8")
    plotter.show(
        vedo.Mesh(section).color("#258445").lighting("plastic"),
        vedo.Text2D("Midline section: coin slot opens into the round aperture",
                    pos="top-left", c="#202124", s=0.85),
        axes=0, camera={"pos": (177, 0, 7), "focal_point": (177, 112, 7),
                        "viewup": (0, 0, 1)},
    )
    output = OUT / "unimog-coin-concept-slot-section.png"
    plotter.screenshot(str(output))
    plotter.close()
    print(output)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    print_project = MODELS / "unimog-coin-concept-print.3mf"
    view_project = MODELS / "unimog-coin-concept-view.3mf"
    render_project(view_project)
    render_project(print_project)
    render_supports(print_project)
    render_slot_section(view_project)
