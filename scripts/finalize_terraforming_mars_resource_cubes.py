"""Attach actual OrcaSlicer slice evidence to the resource-cube print project."""

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from render_ghouls_grip_supports import support_segments
from update_ghouls_grip_slice_metadata import _number, _patch, _seconds, _support_filament_mm

ROOT = Path(__file__).resolve().parents[1]
STEM = "terraforming-mars-resource-cubes-print"
GCODE = ROOT / "build" / "resource-cubes-slice" / "plate_1.gcode"
PREVIEW = ROOT / "docs" / "images" / f"{STEM}-preview.png"
SUPPORT_PREVIEW = ROOT / "docs" / "images" / f"{STEM}-plate-1-supports.png"


def main() -> None:
    text = GCODE.read_text(encoding="utf-8", errors="replace")
    segments = support_segments(GCODE)
    support_mm = _support_filament_mm(text)
    if len(segments) or support_mm:
        raise RuntimeError("Support paths are present; do not generate a no-support screenshot")
    seconds = _seconds(text)
    changes = re.search(r"^; total filament change = (\d+)$", text, re.MULTILINE)
    if not changes:
        raise RuntimeError("Missing color-change count in G-code")
    log = (GCODE.parent / "slice.log").read_text(encoding="utf-8", errors="replace")
    warnings = re.findall(r"^got warnings: (.+)$", log, re.MULTILINE)
    note = f"OrcaSlicer plate 1; no support extrusion; {changes.group(1)} color changes"
    if warnings:
        note += "; warnings: " + " | ".join(warnings)
    grams = sum(_number(text, "filament used [g]", i) for i in range(2))
    millimeters = sum(_number(text, "filament used [mm]", i) for i in range(2))
    volume = sum(_number(text, "filament used [cm3]", i) for i in range(2)) * 1000
    _patch(ROOT / "models" / f"{STEM}.3mf", {
        "status": "verified",
        "estimatedPrintTimeSeconds": str(seconds),
        "filamentUsageGrams": f"{grams:.2f}",
        "filamentUsageMillimeters": f"{millimeters:.2f}",
        "filamentUsageCubicMillimeters": f"{volume:.0f}",
        "supportFilamentGrams": "0.00",
        "supportFilamentMillimeters": "0.00",
        "supportFilamentCubicMillimeters": "0",
        "validationNotes": note,
    })
    image = Image.open(PREVIEW).convert("RGB")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, image.height - 70, image.width, image.height), fill="#171b22")
    font = ImageFont.load_default(size=24)
    draw.text((30, image.height - 48), "Plate 1: no support extrusion in sliced G-code", font=font, fill="white")
    image.save(SUPPORT_PREVIEW)
    print(f"Slice: {seconds} s, {grams:.2f} g, {len(segments)} support segments")


if __name__ == "__main__":
    main()
