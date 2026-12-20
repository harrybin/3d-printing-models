import unittest
import json
import xml.etree.ElementTree as ET

from scripts.flow_ratio_comparison import (
    clean_machine,
    assert_compact_budget,
    compact_coupons,
    compact_object_settings,
    filament_from_project,
    object_settings,
    position_objects,
    print_metadata,
    restore_machine_code,
    sanitize_archive,
    top_extrusion_ratios,
    validate_compact_top_flows,
    verify_compact_project,
)


class FlowRatioComparisonTests(unittest.TestCase):
    def test_machine_connection_fields_are_not_exported(self):
        preset = {
            "print_host": "192.0.2.1",
            "printhost_apikey": "secret",
            "printhost_password": "secret",
            "machine_start_gcode": "private",
            "nozzle_diameter": ["0.2"],
        }
        result = clean_machine(preset)
        self.assertNotIn("print_host", result)
        self.assertNotIn("printhost_apikey", result)
        self.assertNotIn("printhost_password", result)
        self.assertNotIn("machine_start_gcode", result)
        self.assertEqual(result["nozzle_diameter"], ["0.2"])

    def test_additive_yolo_modifiers_are_converted_to_multipliers(self):
        xml = object_settings([(1, "flowrate_m0.02"), (2, "flowrate_0.02")])
        root = ET.fromstring(xml)
        factors = [
            float(o.find("./metadata[@key='print_flow_ratio']").get("value"))
            for o in root.findall("./object")
        ]
        self.assertAlmostEqual(factors[0] * 0.98, 0.96)
        self.assertAlmostEqual(factors[1] * 0.98, 1.00)
        self.assertEqual(
            root.find("./plate/metadata[@key='bed_type']").get("value"),
            "Textured PEI Plate",
        )
        self.assertEqual(
            root.find("./object/metadata[@key='top_surface_pattern']").get("value"),
            "archimedeanchords",
        )

    def test_unknown_object_name_is_rejected(self):
        with self.assertRaises(ValueError):
            object_settings([(1, "unknown")])

    def test_filament_profile_does_not_inherit_missing_system_preset(self):
        project = {
            "filament_flow_ratio": ["0.98"],
            "nozzle_temperature": ["220"],
            "print_host": "192.0.2.1",
        }
        filament = filament_from_project(project)
        self.assertEqual(filament["inherits"], "")
        self.assertEqual(filament["filament_flow_ratio"], ["0.98"])
        self.assertNotIn("print_host", filament)

    def test_scaled_coupon_remains_on_bed_and_has_seven_layer_height(self):
        ns = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
        resources = ET.fromstring(
            f'<resources xmlns="{ns}"><object name="flowrate_0">'
            '<mesh><vertices><vertex x="0" y="0" z="0"/>'
            '<vertex x="30" y="30" z="2"/></vertices></mesh>'
            '</object></resources>'
        )
        position_objects(resources)
        vertices = resources.findall(".//{*}vertex")
        self.assertEqual(float(vertices[0].get("z")), 0)
        self.assertAlmostEqual(float(vertices[1].get("z")), 0.6)

    def test_untrusted_machine_code_is_rejected(self):
        source = {"machine_start_gcode": "G9111 bedTemp=private"}
        stock = {"machine_start_gcode": "G9111 bedTemp=standard"}
        with self.assertRaises(ValueError):
            restore_machine_code({}, source, stock)

    def test_known_bed_placeholder_and_numeric_motion_are_preserved(self):
        source = {
            "machine_start_gcode": "G9111 bedTemp=[first_layer_bed_temperature]",
            "before_layer_change_gcode": "G1 E0.8 F45",
        }
        stock = {
            "machine_start_gcode": "G9111 bedTemp=[bed_temperature_initial_layer_single]",
            "before_layer_change_gcode": "G1 E0.8 F2400",
        }
        result = restore_machine_code({}, source, stock)
        self.assertEqual(result["before_layer_change_gcode"], "G1 E0.8 F45")
        self.assertEqual(result["machine_start_gcode"], stock["machine_start_gcode"])

    def test_layer_code_rejects_changed_motion_or_faster_feed(self):
        stock = {"before_layer_change_gcode": "G1 E0.8 F2400"}
        for line in ("G1 X200 F45", "G1 E9 F45", "G1 E0.8 F2500"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                restore_machine_code({}, {"before_layer_change_gcode": line}, stock)

    def test_sanitization_removes_images_and_thumbnail_relationships(self):
        entries = {
            "Metadata/plate_1.png": b"private image",
            "_rels/.rels": (
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="1" Target="/Metadata/plate_1.png" Type="thumbnail"/>'
                b'<Relationship Id="2" Target="/3D/3dmodel.model" Type="model"/>'
                b'</Relationships>'
            ),
            "3D/3dmodel.model": b"mesh",
        }
        result = sanitize_archive(entries, [])
        self.assertNotIn("Metadata/plate_1.png", result)
        self.assertNotIn(b"plate_1.png", result["_rels/.rels"])
        self.assertIn(b"3dmodel.model", result["_rels/.rels"])
        self.assertIn(b"<Relationships xmlns=", result["_rels/.rels"])

    def test_sanitization_refuses_a_private_host_value(self):
        with self.assertRaises(ValueError):
            sanitize_archive({"Metadata/config": b"host=192.0.2.1"}, [b"192.0.2.1"])

    def test_top_extrusion_accepts_fractional_gcode_without_leading_zero(self):
        gcode = (
            "M83\n;HEIGHT:0.08\n;WIDTH:0.22\n;TYPE:Top surface\n"
            "; printing object flowrate_0 id:0 copy 0\n"
            "G1 X0 Y0\nG1 X1 Y0 E.00661\n"
            "; stop printing object flowrate_0 id:0 copy 0\n"
        )
        self.assertAlmostEqual(top_extrusion_ratios(gcode)["flowrate_0"][0], 0.00661)

    def test_metadata_refuses_missing_slicer_time(self):
        with self.assertRaises(ValueError):
            print_metadata("; filament used [g] = 2.50\n")

    def test_sanitization_rejects_private_ipv4_not_in_source_secrets(self):
        with self.assertRaises(ValueError):
            sanitize_archive({"Metadata/config": b"host=192.168.10.1"}, [])

    def test_compact_coupons_preserve_top_area_and_distinct_notches(self):
        coupons = compact_coupons()
        self.assertEqual(set(coupons), {"flow_m5", "flow_0", "flow_p5"})
        for mesh in coupons.values():
            self.assertTrue(mesh.is_watertight)
            self.assertTrue(mesh.is_winding_consistent)
            self.assertAlmostEqual(mesh.extents[0], 12.0)
            self.assertAlmostEqual(mesh.extents[1], 12.0)
            self.assertAlmostEqual(mesh.extents[2], 0.6)
            self.assertEqual(len(mesh.split()), 1)
        self.assertAlmostEqual(coupons["flow_m5"].volume, 86.4, places=4)
        self.assertAlmostEqual(coupons["flow_0"].volume, 84.96, places=4)
        self.assertAlmostEqual(coupons["flow_p5"].volume, 83.52, places=4)

    def test_compact_percent_modifiers_are_applied_to_the_baseline(self):
        root = ET.fromstring(compact_object_settings(
            [(1, "flow_m5"), (2, "flow_0"), (3, "flow_p5")]
        ))
        objects = root.findall("./object")
        multipliers = [
            float(o.find("./metadata[@key='print_flow_ratio']").get("value"))
            for o in objects
        ]
        for multiplier, expected in zip(multipliers, (0.931, 0.98, 1.029)):
            self.assertAlmostEqual(multiplier * 0.98, expected)
        self.assertEqual(
            root.find("./object/metadata[@key='top_surface_pattern']").get("value"),
            "monotonic",
        )

    def test_compact_flow_verification_rejects_identical_extrusion(self):
        with self.assertRaises(ValueError):
            validate_compact_top_flows({
                "flow_m5": [0.00661129] * 30,
                "flow_0": [0.00661129] * 30,
                "flow_p5": [0.00661129] * 30,
            })

    def test_compact_budget_rejects_old_excessive_material(self):
        gcode = (
            "; estimated printing time (normal mode) = 10m 0s\n"
            "; filament used [g] = 0.95\n"
            "; filament used [mm] = 100\n"
            "; filament used [cm3] = 0.2\n"
        )
        with self.assertRaises(ValueError):
            assert_compact_budget(gcode)

    def test_reimport_rejects_discarded_object_flow_override(self):
        project = {
            "curr_bed_type": "High Temp Plate",
            "nozzle_diameter": ["0.2"],
            "nozzle_type": ["hardened_steel"],
            "filament_flow_ratio": ["0.98"],
            "layer_height": "0.08",
            "initial_layer_print_height": "0.12",
            "enable_support": "1",
            "support_type": "tree(auto)",
            "support_top_z_distance": "0.08",
            "support_bottom_z_distance": "0.08",
            "seam_position": "random",
        }
        config = compact_object_settings(
            [(1, "flow_m5"), (2, "flow_0"), (3, "flow_p5")]
        )
        entries = {
            "Metadata/project_settings.config": json.dumps(project).encode(),
            "Metadata/model_settings.config": config,
        }
        verify_compact_project(entries)
        entries["Metadata/model_settings.config"] = config.replace(
            b'value="0.95"', b'value="1"'
        )
        with self.assertRaises(ValueError):
            verify_compact_project(entries)
