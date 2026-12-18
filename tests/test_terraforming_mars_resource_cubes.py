"""Regression checks for the resource cube geometry and 3MF mapping."""

import json
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from terraforming_mars_resource_cubes import COLORS, SIZES, STEM, cube


class ResourceCubeTests(unittest.TestCase):
    def test_round_cubes_are_closed_and_dimensioned(self):
        for size in SIZES:
            with self.subTest(size=size):
                mesh = cube(size)
                self.assertTrue(mesh.is_watertight)
                self.assertTrue(mesh.is_winding_consistent)
                self.assertEqual(mesh.euler_number, 2)
                np.testing.assert_allclose(mesh.extents, [size] * 3, atol=1e-6)
                self.assertLess(mesh.volume, size ** 3)
                # The diagonal support distinguishes the requested round edge
                # from both the old 0.25 mm radius and a sharp or chamfered cube.
                edge_support = np.max(mesh.vertices[:, 0] + mesh.vertices[:, 1])
                self.assertAlmostEqual(
                    edge_support, size - (2 - np.sqrt(2)) * 0.4, delta=0.003
                )
                corner_support = np.max(np.sum(mesh.vertices, axis=1))
                self.assertAlmostEqual(
                    corner_support, 1.5 * size - (3 - np.sqrt(3)) * 0.4,
                    delta=0.003,
                )

    def test_projects_preserve_meshes_and_slots(self):
        for kind in ("print", "view"):
            path = ROOT / "models" / f"{STEM}-{kind}.3mf"
            with self.subTest(kind=kind), ZipFile(path) as archive:
                settings = json.loads(archive.read("Metadata/project_settings.config"))
                self.assertEqual(settings["filament_colour"], list(COLORS))
                config = ET.fromstring(archive.read("Metadata/model_settings.config"))
                objects = config.findall("object")
                self.assertEqual(len(objects), 2)
                self.assertEqual([o.find("metadata[@key='extruder']").get("value") for o in objects], ["1", "2"])
                self.assertEqual(len(config.findall("plate")), 1)
                for key, value in {
                    "layer_height": "0.16", "seam_position": "random",
                    "ironing_type": "top", "enable_support": "1",
                    "support_type": "tree(auto)",
                    "support_top_z_distance": "0.16", "support_bottom_z_distance": "0.16",
                    "bottom_shell_layers": "5", "initial_layer_speed": "20",
                    "initial_layer_infill_speed": "30", "top_surface_speed": "40",
                    "ironing_speed": "20",
                }.items():
                    self.assertEqual(settings[key], value)
                    self.assertIn(key, settings["different_settings_to_system"][0].split(";"))
            scene = trimesh.load(path, force="scene")
            extents = sorted((scene.geometry[scene.graph[n][1]].extents
                              for n in scene.graph.nodes_geometry), key=lambda x: x[0])
            np.testing.assert_allclose(extents, [[7.0] * 3, [8.0] * 3], atol=1e-6)


if __name__ == "__main__":
    unittest.main()
