"""Focused geometry checks for the photo-free sphere print test."""

import math
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import trimesh

from scripts.fotokugel_drucktest import RADIUS, build_test_mesh, center_saved_project


class SpherePrintTest(unittest.TestCase):
    def test_connected_watertight_test_piece_and_thickness_bands(self):
        mesh = build_test_mesh()
        self.assertTrue(mesh.is_watertight)
        self.assertTrue(mesh.is_winding_consistent)
        self.assertTrue(mesh.nondegenerate_faces().all())
        self.assertEqual(len(mesh.split()), 1)
        self.assertAlmostEqual(mesh.bounds[0, 2], 0)
        self.assertAlmostEqual(mesh.bounds[1, 2], 9)

        # Probe each shell band above the pad, inside and outside its radial wall.
        z = 5.0
        # Undo the generator's centering using the pad's original minimum Y.
        y_offset = mesh.bounds[0, 1] - 4.5
        for x, thickness in ((-2.0, 0.8), (0.0, 1.2), (2.0, 1.6)):
            outer = math.sqrt(RADIUS**2 - x**2 - (RADIUS - z - 2)**2)
            inner = math.sqrt((RADIUS - thickness)**2 - x**2 - (RADIUS - z - 2)**2)
            for y, expected in (((outer + inner) / 2, True), (inner - 0.3, False), (outer + 0.3, False)):
                probe = trimesh.creation.box(extents=(0.12, 0.12, 0.12))
                probe.apply_translation((x, y + y_offset, z))
                hit = trimesh.boolean.intersection((mesh, probe), engine="manifold")
                with self.subTest(x=x, y=y, expected=expected):
                    self.assertEqual(hit.volume > probe.volume * 0.5, expected)

    def test_saved_project_centering_preserves_user_settings(self):
        source_settings = {
            "host_type": "moonraker",
            "curr_bed_type": "Textured PEI Plate",
            "filament_settings_id": ["base", "custom", "custom", "custom"],
            "filament_max_volumetric_speed": ["12"] * 6 + ["2"] * 18,
            "filament_colour": ["white", "green", "yellow", "gray"],
            "before_layer_change_gcode": "unchanged",
            "different_settings_to_system": [""] * 6,
        }
        model = '<model><build><item transform="1 0 0 0 1 0 0 0 1 0 0 4.5"/></build></model>'
        config = '<config><plate></plate><assemble><assemble_item transform="1 0 0 0 1 0 0 0 1 0 0 4.5"/></assemble></config>'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, template, output = (root / name for name in ("saved.3mf", "template.3mf", "out.3mf"))
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("3D/3dmodel.model", model)
                archive.writestr("Metadata/model_settings.config", config)
                archive.writestr("Metadata/project_settings.config", json.dumps(source_settings))
                archive.writestr("Metadata/filament_settings_1.config", json.dumps({"filament_max_volumetric_speed": ["2"] * 6}))
                archive.writestr("Metadata/machine_settings_1.config", json.dumps({"host_type": "moonraker", "print_host": "private"}))
                archive.writestr("unchanged", b"user data")
            with zipfile.ZipFile(template, "w") as archive:
                archive.writestr("Metadata/project_settings.config", json.dumps({"different_settings_to_system": ["layer_height", "host_type"] + ["filament_max_volumetric_speed"] * 4}))
            center_saved_project(source, output, template)
            with zipfile.ZipFile(output) as archive:
                settings = json.loads(archive.read("Metadata/project_settings.config"))
                self.assertEqual(archive.read("unchanged"), b"user data")
                self.assertIn(b'1 0 0 0 1 0 0 0 1 125 125 4.5', archive.read("3D/3dmodel.model"))
                self.assertIn(b'key="bed_type" value="Textured PEI Plate"', archive.read("Metadata/model_settings.config"))
                self.assertEqual(settings["before_layer_change_gcode"], "unchanged")
                self.assertEqual(settings["filament_colour"], source_settings["filament_colour"])
                self.assertEqual(settings["host_type"], "moonraker")
                self.assertEqual(settings["filament_settings_id"][0], "custom")
                self.assertEqual(set(settings["filament_max_volumetric_speed"]), {"2"})
                machine = json.loads(archive.read("Metadata/machine_settings_1.config"))
                self.assertEqual(machine["host_type"], "moonraker")
                self.assertNotIn("print_host", machine)


if __name__ == "__main__":
    unittest.main()
