import gzip
import hashlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import unimog_coin_concept as model


def intersection_volume(a, b):
    return abs(trimesh.boolean.intersection([a, b], engine="manifold").volume)


class CoinConceptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.body = model.build_body()
        source = (model.ROOT / "scripts" / "blender_unimog_relief.py").read_bytes()
        source_hash = hashlib.sha256(source.replace(b"\r\n", b"\n")).hexdigest()
        if source_hash != "902a5a28a25e31fbee136e76982b3e5ff6031ffaeb04a67517f3f4dc7ef4ea24":
            raise AssertionError("Blender relief source changed; regenerate the regression fixture")
        fixture = model.ROOT / "assets" / "unimog-relief-test.stl.gz"
        details = trimesh.load_mesh(io.BytesIO(gzip.decompress(fixture.read_bytes())), file_type="stl")
        with patch.object(model.subprocess, "run", side_effect=AssertionError("Blender must not run in CI")):
            cls.relief = model.build_relief(cls.body, details=details)

    def test_one_watertight_body_fits_bed(self):
        model.validate(self.relief)
        self.assertLess(max(self.relief.extents[:2]), 250)

    def test_no_coin_storage_pocket_in_bed(self):
        probe = model.cylinder(4, 1, (45, 38, model.BODY_THICKNESS - 0.5))
        self.assertAlmostEqual(intersection_volume(self.relief, probe), probe.volume, places=3)

    def test_coin_can_enter_window_and_slide_into_seat(self):
        z = model.OPENER_POCKET_FLOOR + model.OPENER_COIN_THICKNESS / 2
        x, y = model.OPENER_COIN_CENTER
        for height in np.linspace(z, model.BODY_THICKNESS + 2, 20):
            coin = model.cylinder(model.OPENER_COIN_DIAMETER / 2, model.OPENER_COIN_THICKNESS,
                                  (model.OPENER_WINDOW_CENTER[0], y, height))
            self.assertLess(intersection_volume(self.relief, coin), 0.001)
        # Virtual relaxed clearance: the actual grip nubs intentionally interfere.
        relaxed = trimesh.boolean.difference([self.relief, *model.coin_grip_nubs()], engine="manifold")
        for center_x in np.linspace(model.OPENER_WINDOW_CENTER[0], x, 45):
            coin = model.cylinder(model.OPENER_COIN_DIAMETER / 2, model.OPENER_COIN_THICKNESS,
                                  (center_x, y, z))
            self.assertLess(intersection_volume(relaxed, coin), 0.001)
        window = model.cylinder(model.OPENER_WINDOW_DIAMETER / 2, model.BODY_THICKNESS,
                                (*model.OPENER_WINDOW_CENTER, model.BODY_THICKNESS / 2))
        self.assertGreater(intersection_volume(coin, window), 1)

    def test_round_opening_and_hidden_internal_slot(self):
        x, y = model.OPENER_WINDOW_CENTER
        radius = model.OPENER_WINDOW_DIAMETER / 2
        for dx, dy in ((0, 0), (0, radius - 1), (radius - 1, 0)):
            probe = model.cylinder(0.3, model.BODY_THICKNESS - 0.5,
                                   (x + dx, y + dy, model.BODY_THICKNESS / 2))
            self.assertLess(intersection_volume(self.relief, probe), 0.001)
        outside_circle = model.cylinder(0.3, 0.5, (x + 11, y + 11, 3))
        self.assertAlmostEqual(intersection_volume(self.relief, outside_circle),
                               outside_circle.volume, places=3)
        slot = model.box((1, 2, 1), (x - radius - 0.6, y, model.OPENER_POCKET_FLOOR + 1))
        roof = model.box((1, 2, 1), (x - radius - 0.6, y, model.BODY_THICKNESS - 0.5))
        self.assertLess(intersection_volume(self.relief, slot), 0.001)
        self.assertAlmostEqual(intersection_volume(self.relief, roof), roof.volume, places=3)
        hidden_seat_roof = model.cylinder(0.5, 0.5, (*model.OPENER_COIN_CENTER,
                                                     model.BODY_THICKNESS - 0.25))
        self.assertAlmostEqual(intersection_volume(self.relief, hidden_seat_roof),
                               hidden_seat_roof.volume, places=3)

    def test_grip_nubs_interfere_with_nominal_coin(self):
        x, y = model.OPENER_COIN_CENTER
        z = model.OPENER_POCKET_FLOOR + model.OPENER_COIN_THICKNESS / 2
        coin = model.cylinder(model.OPENER_COIN_DIAMETER / 2, model.OPENER_COIN_THICKNESS, (x, y, z))
        for nub in model.coin_grip_nubs():
            self.assertGreater(intersection_volume(coin, nub), 0.01)
        self.assertAlmostEqual(model.OPENER_POCKET_FLOOR + model.OPENER_COIN_THICKNESS
                               - model.GRIP_UNDERSIDE, 0.07)

    def test_seat_has_floor_and_restrains_vertical_motion(self):
        x, y = model.OPENER_COIN_CENTER
        floor = model.OPENER_POCKET_FLOOR
        floor_probe = model.cylinder(1, 0.5, (x, y, floor - 0.25))
        self.assertAlmostEqual(intersection_volume(self.relief, floor_probe), floor_probe.volume, places=3)
        raised_coin = model.cylinder(model.OPENER_COIN_DIAMETER / 2, model.OPENER_COIN_THICKNESS,
                                     (x, y, floor + model.OPENER_POCKET_HEIGHT))
        self.assertGreater(intersection_volume(self.relief, raised_coin), 1)

    def test_relief_does_not_remove_base_material(self):
        self.assertGreater(self.relief.bounds[1, 2], model.BODY_THICKNESS)
        removed = trimesh.boolean.difference([self.body, self.relief], engine="manifold")
        self.assertLess(abs(removed.volume), 0.01)

    def test_layer_audit_handles_relative_decimal_extrusion_and_tool_changes(self):
        layers, support = model.analyze_layers(
            "M83\nT0\n;Z:0.16\n;TYPE:Support\n"
            "G1 X1 Y2 E.05\nG1 E-.2\nG1 E.2\n"
            ";Z:0.32\nT1\n;TYPE:Outer wall\nG1 X3 E.12\n"
        )
        self.assertEqual(layers, {0.16: {0}, 0.32: {1}})
        self.assertAlmostEqual(support[0], 0.05)


if __name__ == "__main__":
    unittest.main()
