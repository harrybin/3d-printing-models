from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tortenhauben_clip


class CakeCoverClipProjectTests(unittest.TestCase):
    def test_required_production_namespace_prefix_is_preserved(self):
        mesh = trimesh.creation.box(
            extents=(tortenhauben_clip.LENGTH,
                     tortenhauben_clip.OUTER_WIDTH,
                     tortenhauben_clip.BODY_HEIGHT))
        mesh.apply_translation([0, 0, tortenhauben_clip.BODY_HEIGHT / 2])
        files = tortenhauben_clip.project_files(mesh)

        model = files["3D/3dmodel.model"]
        model_root = ET.fromstring(model)
        self.assertEqual(model_root.get("requiredextensions"), "p")
        self.assertIn(b'xmlns:p="', model)

        component_path = next(
            name for name in files
            if name.startswith("3D/Objects/") and name.endswith(".model")
        )
        component_model = files[component_path]
        component_root = ET.fromstring(component_model)
        self.assertEqual(component_root.get("requiredextensions"), "p")
        self.assertIn(b'xmlns:p="', component_model)
        self.assertIn(b"p:UUID=", component_model)

    def test_new_project_does_not_inherit_slice_results(self):
        mesh = trimesh.creation.box(extents=(1, 1, 1))
        files = tortenhauben_clip.project_files(mesh)
        metadata = ET.fromstring(files["Metadata/ghouls_grip_print_metadata.xml"])
        fields = {node.get("name"): node.get("value") for node in metadata}
        self.assertEqual(fields["status"], "not-verified")
        self.assertEqual(fields["estimatedPrintTimeSeconds"], "unknown")
        self.assertEqual(fields["supportFilamentGrams"], "unknown")
        self.assertNotIn("Metadata/slice_info.config", files)
        settings = json.loads(files["Metadata/project_settings.config"])
        self.assertEqual(settings["print_settings_id"], tortenhauben_clip.PROCESS_PROFILE)
        self.assertEqual(settings["layer_height"], "0.16")
        self.assertIn("layer_height", settings["different_settings_to_system"][0].split(";"))

    def test_rebuild_preserves_edited_orientation_and_settings(self):
        mesh = trimesh.creation.box(extents=(1, 1, 1))
        files = tortenhauben_clip.project_files(mesh)
        model = ET.fromstring(files["3D/3dmodel.model"])
        item = model.find(f"{{{tortenhauben_clip.CORE}}}build/{{{tortenhauben_clip.CORE}}}item")
        original_transform = [0, 0, -1, 0, 1, 0, 1, 0, 0, 123, 124, 9]
        item.set("transform", " ".join(map(str, original_transform)))
        files["3D/3dmodel.model"] = ET.tostring(model)
        settings = json.loads(files["Metadata/project_settings.config"])
        settings["brim_type"] = "outer_only"
        files["Metadata/project_settings.config"] = json.dumps(settings).encode()
        files["Metadata/slice_info.config"] = b"stale"
        files["Metadata/plate_1.gcode"] = b"stale"
        rebuilt = tortenhauben_clip.rebuild_edited_project(mesh, files)
        model = ET.fromstring(rebuilt["3D/3dmodel.model"])
        item = model.find(f"{{{tortenhauben_clip.CORE}}}build/{{{tortenhauben_clip.CORE}}}item")
        transform = [float(value) for value in item.get("transform").split()]
        self.assertEqual(transform[:11], original_transform[:11])
        centered = mesh.vertices.copy()
        centered[:, 2] -= tortenhauben_clip.BODY_HEIGHT / 2
        self.assertAlmostEqual((centered @ np.array(transform[:9]).reshape(3, 3)
                                + transform[9:])[:, 2].min(), 0)
        settings = json.loads(rebuilt["Metadata/project_settings.config"])
        self.assertEqual(settings["brim_type"], "outer_only")
        self.assertNotIn("Metadata/slice_info.config", rebuilt)
        self.assertNotIn("Metadata/plate_1.gcode", rebuilt)


class CakeCoverClipGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mesh = tortenhauben_clip.build_clip()

    def probe(self, center, extents=(0.2, 0.2, 0.2)):
        box = trimesh.creation.box(extents=extents)
        box.apply_translation(center)
        return trimesh.boolean.intersection([self.mesh, box], engine="manifold").volume

    def test_tabs_and_noses_are_localized_at_both_ends(self):
        c = tortenhauben_clip
        nose_y = c.INNER_WIDTH / 2 - c.TAB_GAP - c.TAB_THICKNESS / 2
        self.assertTrue(self.mesh.is_watertight)
        self.assertEqual(len(self.mesh.split()), 1)
        self.assertTrue(np.allclose(self.mesh.extents, [70.5, 17.33, 22.96], atol=0.02))
        for side in (-1, 1):
            self.assertGreater(self.probe((side * 33, nose_y, 8)), 0.007)
            for offset in (-0.85, 0.85):
                self.assertGreater(self.probe((side * 33, nose_y + offset, 8)), 0.007)
            for offset in (-1.2, 1.2):
                self.assertLess(self.probe((side * 33, nose_y + offset, 8)), 1e-8)
            self.assertGreater(self.probe((side * 34.65, nose_y, 14)), 0.007)
            self.assertGreater(self.probe((side * 31.9, nose_y - 1.15, 3.3)), 0.007)
            self.assertLess(self.probe((side * 33, 5.32, 8)), 1e-8)
        self.assertLess(self.probe((0, nose_y, 8)), 1e-8)

    def test_top_wall_end_corners_are_rounded(self):
        c = tortenhauben_clip
        y = c.OUTER_WIDTH / 2 - c.WALL_T / 2
        for side in (-1, 1):
            self.assertLess(self.probe((side * 33, y, 22)), 1e-8)
            self.assertGreater(self.probe((side * 30, y, 22)), 0.007)

    def test_grip_grooves_are_shallow_on_both_outer_walls(self):
        c = tortenhauben_clip
        for z in (7.0, 11.0, 15.0):
            self.assertLess(self.probe((0, c.OUTER_WIDTH / 2 - 0.12, z)), 1e-8)
            self.assertGreater(self.probe((0, c.OUTER_WIDTH / 2 - 0.65, z)), 0.007)
        for z in (4.5, 6.7, 8.9):
            self.assertLess(self.probe((0, -c.OUTER_WIDTH / 2 + 0.12, z)), 1e-8)
            self.assertGreater(self.probe((0, -c.OUTER_WIDTH / 2 + 0.65, z)), 0.007)
        self.assertGreater(self.probe((0, 0, 0.12)), 0.007)


if __name__ == "__main__":
    unittest.main()
