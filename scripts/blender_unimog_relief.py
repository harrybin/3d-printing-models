"""Create reproducible Blender curves for the Unimog concept's raised linework."""

import argparse
import math
import sys
from pathlib import Path

import bpy


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mesh", required=True)
    parser.add_argument("--checkpoint", required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 0.001
    bpy.context.preferences.filepaths.save_version = 0

    def stroke(points, closed=False):
        curve = bpy.data.curves.new("visual_stroke", "CURVE")
        curve.dimensions = "3D"
        curve.resolution_u = 1
        curve.bevel_depth = 0.65
        curve.bevel_resolution = 2
        curve.use_fill_caps = True
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for point, (x, y) in zip(spline.points, points):
            point.co = (x, y, 10.27, 1)
        spline.use_cyclic_u = closed
        obj = bpy.data.objects.new("visual_unimog_stroke", curve)
        bpy.context.collection.objects.link(obj)
        return obj

    def circle(x, y, radius):
        stroke([(x + radius * math.cos(2 * math.pi * i / 64),
                 y + radius * math.sin(2 * math.pi * i / 64))
                for i in range(64)], closed=True)

    for x in (30, 105):
        for radius in (15.0, 10.0, 4.5):
            circle(x, 17, radius)
        for i in range(10):
            angle = 2 * math.pi * i / 10
            stroke([(x + r * math.cos(angle + delta), 17 + r * math.sin(angle + delta))
                    for r, delta in ((11.2, -0.07), (13.7, 0.07))])

    stroke([(12, 48), (62, 48), (62, 38)])
    stroke([(8, 32), (18, 32)])
    stroke([(61, 32), (63, 32), (63, 28), (78, 28)])
    stroke([(66, 50), (67, 74), (71, 77), (102, 77), (108, 72), (110, 56)])
    stroke([(70, 71), (70, 57), (86, 57), (86, 72), (71, 72)], closed=True)
    stroke([(91, 72), (100, 72), (104, 57), (91, 57)], closed=True)
    stroke([(88.5, 75), (88.5, 36), (93, 34)])
    stroke([(78, 53), (84, 53)])
    stroke([(111, 53), (125, 50), (130, 45)])
    stroke([(112, 48), (125, 46)])
    stroke([(119, 39), (126, 39)])
    stroke([(119, 36), (126, 36)])
    stroke([(118, 22), (126, 22)])
    stroke([(12, 45), (20, 45)])

    Path(args.checkpoint).parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=args.checkpoint)
    bpy.ops.object.select_all(action="SELECT")
    bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
    bpy.ops.object.convert(target="MESH")
    bpy.ops.object.join()
    bpy.ops.wm.stl_export(filepath=args.mesh, export_selected_objects=True)


if __name__ == "__main__":
    main()
