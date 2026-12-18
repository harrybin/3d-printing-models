"""Geometry checks for the three-size Sternenbaum group."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from create_sternenbaum_sapin import (  # noqa: E402
    OPENING_DEPTH_MM,
    OPENING_RADIUS_MM,
    TREE_CENTERS_XY,
    VARIANTS,
    _measure_opening_depth,
    _opening_diameter,
    _print_metadata_xml,
    _section_radii,
    _rim_width_at_z,
    _validate_group,
    build_variant,
    load_source_mesh,
)


class SternenbaumVariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = load_source_mesh()
        cls.meshes = [
            build_variant(cls.source, factor)
            for _, factor in VARIANTS
        ]

    def test_variants_keep_opening_diameter_and_insertion_depth(self) -> None:
        for mesh in self.meshes:
            self.assertAlmostEqual(
                _measure_opening_depth(mesh), OPENING_DEPTH_MM, delta=0.1
            )
            for z in (0.01, 0.5, 1.0, 1.5, 1.6):
                self.assertAlmostEqual(
                    _opening_diameter(mesh, z), OPENING_RADIUS_MM * 2.0, delta=0.1
                )

    def test_height_and_outer_diameter_use_requested_factors(self) -> None:
        source_outer_radius = max(_section_radii(self.source, 0.5))
        source_base_radius = max(
            _section_radii(self.source, 0.01)
        )
        for mesh, (_, factor) in zip(self.meshes, VARIANTS, strict=True):
            self.assertAlmostEqual(
                mesh.extents[2], self.source.extents[2] * factor, delta=0.02
            )
            self.assertAlmostEqual(
                max(mesh.extents[:2]),
                max(self.source.extents[:2]) * factor,
                delta=0.02,
            )
            expected_rim_width = source_outer_radius * factor - OPENING_RADIUS_MM
            self.assertAlmostEqual(
                _rim_width_at_z(mesh, 0.5), expected_rim_width, delta=0.05
            )
            self.assertAlmostEqual(
                max(_section_radii(mesh, 0.01)),
                source_base_radius * factor,
                delta=0.05,
            )
            self.assertTrue(mesh.is_watertight)
            self.assertEqual(len(mesh.split()), 1)

    def test_group_fits_plate_without_tree_overlap(self) -> None:
        records = _validate_group(
            self.meshes,
            [name for name, _ in VARIANTS],
            list(TREE_CENTERS_XY),
        )
        self.assertEqual(len(records), 3)
        for record in records:
            bounds = record["placedBoundsMm"]
            self.assertGreaterEqual(min(bounds[0][:2]), 0.0)
            self.assertLessEqual(max(bounds[1][:2]), 250.0)

    def test_wall_and_star_membranes_keep_source_radial_thickness(self) -> None:
        def intervals(mesh: trimesh.Trimesh, z: float, angle: int) -> np.ndarray:
            segments = trimesh.intersections.mesh_plane(
                mesh, [0, 0, 1], [0, 0, z]
            )[:, :, :2]
            start = segments[:, 0]
            direction = segments[:, 1] - start
            theta = np.radians(angle)
            ray = np.array([np.cos(theta), np.sin(theta)])
            denominator = ray[0] * direction[:, 1] - ray[1] * direction[:, 0]
            valid = np.abs(denominator) > 1e-10
            radii = (
                start[valid, 0] * direction[valid, 1]
                - start[valid, 1] * direction[valid, 0]
            ) / denominator[valid]
            position = (
                start[valid, 0] * ray[1] - start[valid, 1] * ray[0]
            ) / denominator[valid]
            return np.sort(radii[(position >= 0) & (position < 1) & (radii > 0)])

        for mesh, (_, factor) in zip(self.meshes[1:], VARIANTS[1:], strict=True):
            height_scale = (
                self.source.extents[2] * factor - OPENING_DEPTH_MM
            ) / (self.source.extents[2] - OPENING_DEPTH_MM)
            for z, angle in ((2, 170), (8, 5), (20, 29), (40, 35),
                             (52, 72), (80, 340), (101, 71), (120, 60), (127, 150)):
                source_radii = intervals(self.source, z, angle)
                target_z = OPENING_DEPTH_MM + (z - OPENING_DEPTH_MM) * height_scale
                result_radii = intervals(mesh, float(target_z), angle)
                self.assertIn(len(source_radii), (2, 4))
                self.assertEqual(len(result_radii), len(source_radii))
                np.testing.assert_allclose(
                    np.diff(result_radii), np.diff(source_radii), atol=0.06, rtol=0
                )

    def test_unsliced_project_metadata_uses_unknown_values(self) -> None:
        root = ET.fromstring(
            _print_metadata_xml(
                {"printer_settings_id": "Kobra S1"},
                None,
                "not-verified",
                "not run",
                "No slice available.",
            )
        )
        values = {
            node.get("name"): node.get("value")
            for node in root.findall("metadata")
        }
        self.assertEqual(root.get("version"), "1")
        self.assertEqual(values["status"], "not-verified")
        self.assertEqual(values["estimatedPrintTimeSeconds"], "unknown")
        self.assertEqual(values["supportFilamentCubicMillimeters"], "unknown")


if __name__ == "__main__":
    unittest.main()
