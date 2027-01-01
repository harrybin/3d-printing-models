"""Render both sides of the delivered cake-cover clip project."""

from __future__ import annotations

import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
import vedo
from PIL import Image, ImageDraw

from render_ghouls_grip_print_projects import _plate_meshes


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "models" / "tortenhauben-clip-print.3mf"
OUTPUT = ROOT / "docs" / "images"
BUILD = ROOT / "build"


def main() -> None:
    meshes = _plate_meshes(PROJECT)
    if len(meshes) != 1 or len(meshes[0]) != 1:
        raise ValueError("Expected one clip on one plate")
    mesh = meshes[0][0]
    with ZipFile(PROJECT) as archive:
        settings = json.loads(archive.read("Metadata/project_settings.config"))
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
    extruder = config.find("object/metadata[@key='extruder']")
    slot = int(extruder.get("value")) - 1 if extruder is not None else 0
    color = settings["filament_colour"][slot]
    center = mesh.bounds.mean(axis=0)
    panels = []
    BUILD.mkdir(exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for label, direction in (("Long outer wall", 1), ("Short outer wall", -1)):
        actor = vedo.Mesh(mesh).color(color).lighting("plastic")
        plotter = vedo.Plotter(offscreen=True, size=(850, 1000), bg="#20242c")
        position = center + np.array([45 * direction, 110 * direction, 25])
        plotter.show(
            actor,
            axes=0,
            camera={"pos": tuple(position), "focal_point": tuple(center), "viewup": (0, 0, 1)},
        )
        camera = plotter.renderer.GetActiveCamera()
        camera.ParallelProjectionOn()
        camera.SetParallelScale(41)
        plotter.render()
        path = BUILD / f"tortenhauben-clip-{direction}-render.png"
        plotter.screenshot(str(path))
        plotter.close()
        panels.append((label, path))
    result = Image.new("RGB", (1700, 1040), "#20242c")
    draw = ImageDraw.Draw(result)
    for index, (label, path) in enumerate(panels):
        with Image.open(path) as panel:
            result.paste(panel.convert("RGB"), (index * 850, 40))
        draw.text((index * 850 + 20, 12), label, fill="#ffffff")
        path.unlink()
    for filename in (
        "tortenhauben-clip-presentation.png",
        "tortenhauben-clip-print-preview.png",
        "tortenhauben-clip-view-preview.png",
    ):
        result.save(OUTPUT / filename)
        print(OUTPUT / filename)


if __name__ == "__main__":
    main()
