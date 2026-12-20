import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
import trimesh
from PIL import Image

from scripts.audit_beleuchtete_fotokugel_verbindung import insertion_intersections
from scripts.beleuchtete_fotokugel import (
    COMPATIBLE_FILAMENT_SETTINGS_ID,
    COMPATIBLE_PRINTER_SETTINGS_ID,
    COMPATIBLE_PRINT_SETTINGS_ID,
    COMPATIBLE_PROJECT_VERSION,
    FILAMENT_SOURCE_PROFILE_FILENAME,
    FILAMENT_PROFILE_FILENAME,
    MACHINE_SOURCE_PROFILE_FILENAME,
    MACHINE_PROFILE_FILENAME,
    PROCESS_SOURCE_PROFILE_FILENAME,
    PROCESS_PROFILE_FILENAME,
    _metadata_values,
    _gcode_metrics,
    _patch_print_project,
    build_spherical_shell,
    luminance_to_wall_thickness,
    prepare_slicer_profiles,
    render_backlit_preview,
    simulate_transmitted_brightness,
    write_view_project,
)
from scripts.beleuchtete_fotokugel_verbindung import split_with_tongue_and_groove


class IlluminatedPhotoSphereTests(unittest.TestCase):
    def test_support_usage_excludes_stationary_extrusion_and_uses_slicer_ratio(self):
        metrics = _gcode_metrics(
            "; filament used [g] = 3\n"
            "; filament used [mm] = 1000\n"
            "M83\nG1 X1 Y1\n;TYPE:Support\n"
            "G1 E5\nG1 X2 E2\nG1 E3\n"
        )
        self.assertEqual(metrics["supportFilamentMillimeters"], "2")
        self.assertEqual(metrics["supportFilamentGrams"], "0.006")
        self.assertEqual(len(metrics["supportSegments"]), 1)

    def test_dark_pixels_are_thicker_and_transmit_less_light(self):
        luminance = np.array([[0, 255]], dtype=np.uint8)

        thickness = luminance_to_wall_thickness(luminance)
        transmitted = simulate_transmitted_brightness(thickness)

        self.assertGreater(thickness[0, 0], thickness[0, 1])
        self.assertLess(transmitted[0, 0], transmitted[0, 1])

    def test_hollow_sphere_mesh_is_watertight_with_top_opening(self):
        luminance = np.full((32, 48), 128, dtype=np.uint8)

        shell, _ = build_spherical_shell(
            luminance,
            latitude_steps=48,
            longitude_steps=96,
        )

        self.assertTrue(shell.is_watertight)
        self.assertTrue(shell.is_winding_consistent)
        self.assertGreater(shell.volume, 0)
        self.assertAlmostEqual(shell.bounds[0, 2], 0.0, places=2)
        self.assertGreater(shell.bounds[1, 2], 89.0)

    def test_concealed_tongue_and_groove_preserves_image_and_allows_insertion(self):
        luminance = np.full((32, 48), 128, dtype=np.uint8)
        with patch("scripts.beleuchtete_fotokugel.BASE_WALL_MM", 1.2):
            shell, _ = build_spherical_shell(
                luminance, latitude_steps=48, longitude_steps=96
            )
        front, back = split_with_tongue_and_groove(shell)

        self.assertTrue(front.is_watertight)
        self.assertTrue(back.is_watertight)
        self.assertEqual(len(front.split()), 1)
        self.assertEqual(len(back.split()), 1)
        samples = insertion_intersections(front, back, steps=8)
        self.assertEqual(len(samples), 8)
        for offset, volume in samples:
            self.assertLess(volume, 0.01, f"offset {offset}")

        unmodified_front = trimesh.boolean.intersection(
            (
                shell,
                trimesh.creation.box(
                    extents=(110, 55, 110),
                    transform=trimesh.transformations.translation_matrix(
                        (0, -27.5, 45)
                    ),
                ),
            ),
            engine="manifold",
        )
        unmodified_back = trimesh.boolean.intersection(
            (
                shell,
                trimesh.creation.box(
                    extents=(110, 55, 110),
                    transform=trimesh.transformations.translation_matrix(
                        (0, 27.5, 45)
                    ),
                ),
            ),
            engine="manifold",
        )
        for original, candidate in ((unmodified_front, front), (unmodified_back, back)):
            self.assertLess(
                trimesh.boolean.difference((original, candidate), engine="manifold").volume,
                0.01,
            )
            added = trimesh.boolean.difference((candidate, original), engine="manifold")
            self.assertGreater(added.volume, 0)
            self.assertGreaterEqual(added.bounds[0, 2], 5.99)
            self.assertLessEqual(added.bounds[1, 2], 84.01)
            vertices = added.vertices
            radii = np.linalg.norm(vertices - np.array((0, 0, 45)), axis=1)
            self.assertLessEqual(float(radii.max()), 45.001)
            image_latitudes = np.abs(vertices[:, 2] - 45) <= 45 * np.sin(np.deg2rad(38))
            image_longitudes = np.abs(vertices[:, 0]) <= (
                -vertices[:, 1] * np.tan(np.deg2rad(55))
            )
            self.assertFalse(np.any(image_latitudes & (vertices[:, 1] < 0) & image_longitudes))

        for x, expect_solid in ((40.7, True), (42.5, False)):
            probe = trimesh.creation.box(extents=(0.2, 0.2, 0.2))
            probe.apply_translation((x, -1, 45))
            volume = trimesh.boolean.intersection((front, probe), engine="manifold").volume
            if expect_solid:
                self.assertGreater(volume, 0.007)
            else:
                self.assertLess(volume, 0.0001)

    def test_tongue_and_groove_clearance_is_adjustable_and_bounded(self):
        with patch("scripts.beleuchtete_fotokugel.BASE_WALL_MM", 1.2):
            shell, _ = build_spherical_shell(
                np.full((32, 48), 128, dtype=np.uint8),
                latitude_steps=48,
                longitude_steps=96,
            )
        tight = split_with_tongue_and_groove(shell, radial_clearance_mm=0.1)
        loose = split_with_tongue_and_groove(shell, radial_clearance_mm=0.6)
        self.assertGreater(tight[0].volume, loose[0].volume)
        self.assertGreater(tight[1].volume, loose[1].volume)
        with self.assertRaises(ValueError):
            split_with_tongue_and_groove(shell, radial_clearance_mm=0.05)

    def test_backlit_preview_keeps_the_photo_top_upright(self):
        luminance = np.zeros((64, 96), dtype=np.uint8)
        luminance[:32, :] = 255
        _, wall_thickness = build_spherical_shell(
            luminance,
            latitude_steps=48,
            longitude_steps=96,
        )

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "backlit.png"
            render_backlit_preview(wall_thickness, luminance, output)
            preview = np.asarray(Image.open(output).convert("RGB"))

        upper = float(preview[180:360, 500:860].mean())
        lower = float(preview[520:700, 500:860].mean())
        self.assertGreater(upper, lower)

    def test_020mm_profile_uses_arachne_and_moonraker_overrides(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source_profiles = root / "source"
            source_data = {
                MACHINE_SOURCE_PROFILE_FILENAME: {
                    "printer_settings_id": COMPATIBLE_PRINTER_SETTINGS_ID,
                    "printer_variant": "0.25",
                    "nozzle_diameter": ["0.25"],
                    "nozzle_type": "brass",
                    "host_type": "octoprint",
                    "min_layer_height": ["0.05"],
                    "max_layer_height": ["0.18"],
                },
                PROCESS_SOURCE_PROFILE_FILENAME: {
                    "print_settings_id": COMPATIBLE_PRINT_SETTINGS_ID,
                    "compatible_printers": [COMPATIBLE_PRINTER_SETTINGS_ID],
                    "layer_height": "0.08",
                    "initial_layer_print_height": "0.15",
                    "wall_generator": "classic",
                    "initial_layer_line_width": "0.3",
                    "inner_wall_line_width": "0.3",
                    "internal_solid_infill_line_width": "0.27",
                    "line_width": "0.27",
                    "outer_wall_line_width": "0.27",
                    "sparse_infill_line_width": "0.3",
                    "support_line_width": "0.27",
                    "top_surface_line_width": "0.27",
                },
                FILAMENT_SOURCE_PROFILE_FILENAME: {
                    "filament_settings_id": [COMPATIBLE_FILAMENT_SETTINGS_ID],
                    "compatible_printers": [COMPATIBLE_PRINTER_SETTINGS_ID],
                    "filament_type": ["PLA"],
                    "hot_plate_temp": ["55"],
                    "hot_plate_temp_initial_layer": ["55"],
                },
            }
            for relative_path, data in source_data.items():
                path = source_profiles / relative_path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data), encoding="utf-8")

            machine_path, process_path, filament_path = prepare_slicer_profiles(
                source_profiles, root / "prepared"
            )
            machine = json.loads(machine_path.read_text(encoding="utf-8"))
            process = json.loads(process_path.read_text(encoding="utf-8"))
            filament = json.loads(filament_path.read_text(encoding="utf-8"))

            self.assertEqual(machine["printer_settings_id"], COMPATIBLE_PRINTER_SETTINGS_ID)
            self.assertEqual(machine["nozzle_diameter"], ["0.2"])
            self.assertEqual(machine["printer_variant"], "0.2")
            self.assertEqual(machine["nozzle_type"], "hardened_steel")
            self.assertEqual(machine["host_type"], "moonraker")
            self.assertEqual(machine["retraction_distances_when_cut"], ["18"])
            self.assertEqual(machine["min_layer_height"], ["0.04"])
            self.assertEqual(machine["max_layer_height"], ["0.14"])
            self.assertEqual(process["initial_layer_print_height"], "0.12")
            self.assertEqual(process["wall_generator"], "arachne")
            self.assertEqual(process["support_style"], "tree_strong")
            self.assertEqual(process["support_threshold_angle"], "15")
            self.assertEqual(process["outer_wall_line_width"], "0.22")
            self.assertEqual(process["inner_wall_line_width"], "0.24")
            self.assertEqual(process["initial_layer_line_width"], "0.24")
            self.assertEqual(process["support_on_build_plate_only"], "1")
            self.assertEqual(process["support_top_z_distance"], "0.08")
            self.assertEqual(filament["filament_settings_id"], [COMPATIBLE_FILAMENT_SETTINGS_ID])
            self.assertEqual(filament["hot_plate_temp"], ["35"])

            view_path = root / "view.3mf"
            write_view_project(
                trimesh.creation.icosphere(subdivisions=1),
                view_path,
                machine_profile=machine_path,
                process_profile=process_path,
                filament_profile=filament_path,
            )
            with zipfile.ZipFile(view_path) as archive:
                settings = json.loads(
                    archive.read("Metadata/project_settings.config")
                )
            self.assertEqual(settings["layer_height"], "0.08")
            self.assertEqual(settings["seam_position"], "random")
            self.assertEqual(settings["support_type"], "tree(auto)")
            self.assertEqual(settings["support_style"], "tree_strong")
            self.assertEqual(settings["support_on_build_plate_only"], "1")
            self.assertEqual(settings["support_bottom_z_distance"], "0.08")
            self.assertEqual(settings["nozzle_diameter"], ["0.2"])
            self.assertEqual(settings["nozzle_type"], "hardened_steel")
            self.assertEqual(settings["wall_generator"], "arachne")
            self.assertEqual(settings["host_type"], "moonraker")
            self.assertIn(
                "outer_wall_line_width",
                settings["different_settings_to_system"][0],
            )
            self.assertIn(
                "nozzle_diameter",
                settings["different_settings_to_system"][1],
            )
            self.assertIn("wall_generator", settings["different_settings_to_system"][0])
            self.assertIn("support_style", settings["different_settings_to_system"][0])
            self.assertIn("support_threshold_angle", settings["different_settings_to_system"][0])
            self.assertIn("host_type", settings["different_settings_to_system"][1])

    def test_slice_diagnostics_cannot_be_marked_verified(self):
        metrics = {"layerCount": "1"}
        values = _metadata_values(
            metrics, slicer_version="AnycubicSlicerNext test",
            plate_count=1, slicing_warnings=True,
        )
        self.assertEqual(values["status"], "not-verified")
        self.assertEqual(values["sliceDiagnostics"], "errors detected")
        values = _metadata_values(
            metrics, slicer_version="AnycubicSlicerNext test",
            plate_count=1, slicing_warnings=False,
        )
        self.assertEqual(values["status"], "not-verified")

    def test_print_project_normalizes_compatibility_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            profiles = root / "profiles"
            profiles.mkdir()
            profile_data = {
                MACHINE_PROFILE_FILENAME: {
                    "printer_settings_id": COMPATIBLE_PRINTER_SETTINGS_ID,
                    "nozzle_diameter": ["0.2"],
                    "nozzle_type": "hardened_steel",
                    "host_type": "moonraker",
                    "printer_variant": "0.2",
                    "layer_gcode": "G92 E0",
                    "retraction_distances_when_cut": ["18"],
                },
                PROCESS_PROFILE_FILENAME: {
                    "print_settings_id": COMPATIBLE_PRINT_SETTINGS_ID,
                    "layer_height": "0.08",
                    "initial_layer_print_height": "0.08",
                    "wall_generator": "arachne",
                    "seam_position": "random",
                    "ironing_type": "top",
                    "enable_support": "1",
                    "support_type": "tree(auto)",
                    "support_threshold_angle": "15",
                    "support_on_build_plate_only": "1",
                    "support_top_z_distance": "0.08",
                    "support_bottom_z_distance": "0.08",
                    "line_width": "0.22",
                    "outer_wall_line_width": "0.22",
                    "wall_loops": "4",
                    "sparse_infill_density": "100%",
                },
                FILAMENT_PROFILE_FILENAME: {
                    "filament_settings_id": [COMPATIBLE_FILAMENT_SETTINGS_ID],
                    "filament_colour": ["#FFFFFF"],
                    "hot_plate_temp": ["35"],
                    "hot_plate_temp_initial_layer": ["35"],
                },
            }
            for filename, data in profile_data.items():
                (profiles / filename).write_text(
                    json.dumps(data), encoding="utf-8"
                )

            source = root / "sliced.3mf"
            output = root / "normalized.3mf"
            content_types = (
                b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>'
            )
            model_settings = (
                b'<config><plate><metadata key="bed_type" value="Textured PEI" />'
                b"</plate></config>"
            )
            model = (
                b'<model><metadata name="Application">BambuStudio-02.08.01.55'
                b"</metadata></model>"
            )
            project_settings = {
                "version": "02.08.01.55",
                "print_settings_id": COMPATIBLE_PRINT_SETTINGS_ID,
                "printer_settings_id": COMPATIBLE_PRINTER_SETTINGS_ID,
                "filament_settings_id": [COMPATIBLE_FILAMENT_SETTINGS_ID],
                "nozzle_diameter": ["0.2"],
                "nozzle_type": "hardened_steel",
                "host_type": "moonraker",
                "printer_variant": "0.2",
                "layer_height": "0.08",
                "initial_layer_print_height": "0.08",
                "wall_generator": "arachne",
                "seam_position": "random",
                "ironing_type": "top",
                "enable_support": "1",
                "support_type": "tree(auto)",
                "support_threshold_angle": "15",
                "support_on_build_plate_only": "1",
                "support_top_z_distance": "0.08",
                "support_bottom_z_distance": "0.08",
                "line_width": "0.22",
                "outer_wall_line_width": "0.22",
                "wall_loops": "4",
                "sparse_infill_density": "100%",
                "curr_bed_type": "Textured PEI",
                "different_settings_to_system": ["", "", ""],
                "orca_only_option": "unsupported",
            }
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr(
                    "Metadata/project_settings.config",
                    json.dumps(project_settings).encode("utf-8"),
                )
                archive.writestr("Metadata/model_settings.config", model_settings)
                archive.writestr("[Content_Types].xml", content_types)
                archive.writestr("3D/3dmodel.model", model)

            metrics = {
                "layerCount": "1",
                "estimatedPrintTimeSeconds": "60",
                "filamentUsageGrams": "1",
                "filamentUsageMillimeters": "300",
                "filamentUsageCubicMillimeters": "720",
                "supportFilamentGrams": "0",
                "supportFilamentMillimeters": "0",
                "supportFilamentCubicMillimeters": "0",
            }
            _patch_print_project(
                source,
                output,
                metrics=metrics,
                profile_root=profiles,
                slicer_version="OrcaSlicer test",
                plate_count=1,
            )

            with zipfile.ZipFile(output) as archive:
                settings = json.loads(
                    archive.read("Metadata/project_settings.config")
                )
                self.assertEqual(settings["version"], COMPATIBLE_PROJECT_VERSION)
                self.assertEqual(
                    settings["print_settings_id"], COMPATIBLE_PRINT_SETTINGS_ID
                )
                self.assertNotIn("orca_only_option", settings)
                self.assertIn("layer_height", settings["different_settings_to_system"][0])
                self.assertIn("support_threshold_angle", settings["different_settings_to_system"][0])
                self.assertEqual(settings["support_threshold_angle"], "15")
                self.assertEqual(settings["nozzle_diameter"], ["0.2"])
                self.assertEqual(settings["nozzle_type"], "hardened_steel")
                self.assertEqual(settings["curr_bed_type"], "Cool Plate")

                model_xml = archive.read("3D/3dmodel.model")
                self.assertIn(b"BambuStudio-2.0.0.3", model_xml)
                self.assertIn(
                    b"/Metadata/ghouls_grip_print_metadata.xml",
                    archive.read("[Content_Types].xml"),
                )


if __name__ == "__main__":
    unittest.main()
