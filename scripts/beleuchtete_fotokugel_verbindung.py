"""Experimental internal tongue-and-groove joint for the photo sphere."""

import math

import numpy as np
import trimesh

from scripts.beleuchtete_fotokugel import RADIUS_MM

# These are design estimates, not measured fits for the user's nozzle or PLA.
GUIDE_INNER_RADIUS_MM = 41.8
GUIDE_DEPTH_MM = 2.5
FLANGE_OUTER_RADIUS_MM = 44.7
FLANGE_DEPTH_MM = 1.2
GROOVE_INNER_WALL_MIN_MM = 40.1
GROOVE_WALL_START_Y_MM = -3.6
GROOVE_BASE_START_Y_MM = -3.9
GROOVE_BASE_END_Y_MM = -3.5
GROOVE_BASE_OUTER_RADIUS_MM = 44.4
GUIDE_Z_MIN_MM = 6.0
GUIDE_Z_MAX_MM = 84.0
ASSUMED_JOIN_WALL_MM = 1.2
DEFAULT_RADIAL_CLEARANCE_MM = 0.4


def _band(
    inner_radius: float, outer_radius: float, y_min: float, y_max: float
) -> trimesh.Trimesh:
    band = trimesh.creation.annulus(
        r_min=inner_radius,
        r_max=outer_radius,
        height=y_max - y_min,
        sections=256,
    )
    band.apply_transform(
        trimesh.transformations.rotation_matrix(np.pi / 2, (1, 0, 0))
    )
    band.apply_translation((0, (y_min + y_max) / 2, RADIUS_MM))
    clip = trimesh.creation.box(
        extents=(100, 10, GUIDE_Z_MAX_MM - GUIDE_Z_MIN_MM)
    )
    clip.apply_translation((0, 0, (GUIDE_Z_MIN_MM + GUIDE_Z_MAX_MM) / 2))
    return trimesh.boolean.intersection((band, clip), engine="manifold")


def split_with_tongue_and_groove(
    shell: trimesh.Trimesh,
    *,
    radial_clearance_mm: float = DEFAULT_RADIAL_CLEARANCE_MM,
) -> tuple[trimesh.Trimesh, trimesh.Trimesh]:
    """Split a 1.2 mm base-wall sphere; fit and retention require physical tests."""
    if not math.isfinite(radial_clearance_mm) or not 0.1 <= radial_clearance_mm <= 0.6:
        raise ValueError("Radial clearance must be between 0.1 and 0.6 mm.")
    inner_radius_at_tip = math.sqrt(
        (RADIUS_MM - ASSUMED_JOIN_WALL_MM) ** 2 - GUIDE_DEPTH_MM**2
    )
    guide_outer_radius = inner_radius_at_tip - radial_clearance_mm
    groove_wall_outer_radius = GUIDE_INNER_RADIUS_MM - radial_clearance_mm
    halves = []
    for y_center in (-27.5, 27.5):
        clip = trimesh.creation.box(extents=(110, 55, 110))
        clip.apply_translation((0, y_center, RADIUS_MM))
        halves.append(trimesh.boolean.intersection((shell, clip), engine="manifold"))
    front, back = halves
    guide = _band(GUIDE_INNER_RADIUS_MM, guide_outer_radius, -GUIDE_DEPTH_MM, 0.5)
    flange = _band(GUIDE_INNER_RADIUS_MM, FLANGE_OUTER_RADIUS_MM, 0, FLANGE_DEPTH_MM)
    groove_wall = _band(
        GROOVE_INNER_WALL_MIN_MM,
        groove_wall_outer_radius,
        GROOVE_WALL_START_Y_MM,
        -0.1,
    )
    groove_base = _band(
        GROOVE_INNER_WALL_MIN_MM,
        GROOVE_BASE_OUTER_RADIUS_MM,
        GROOVE_BASE_START_Y_MM,
        GROOVE_BASE_END_Y_MM,
    )
    front = trimesh.boolean.union((front, groove_wall, groove_base), engine="manifold")
    back = trimesh.boolean.union((back, guide, flange), engine="manifold")
    for name, part in (("front", front), ("back", back)):
        if (
            not isinstance(part, trimesh.Trimesh)
            or not part.is_watertight
            or not part.is_winding_consistent
            or part.volume <= 0
            or len(part.split()) != 1
        ):
            raise ValueError(f"{name} alignment candidate is not a single valid mesh")
    return front, back
