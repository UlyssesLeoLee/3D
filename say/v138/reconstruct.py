"""Blender background entry point. Requires manually registered evidence contours.
Coordinates are world-space metres; no inferred depth is silently assigned.
"""
import bpy, json, sys, math
from mathutils import Vector
from mathutils.geometry import tessellate_polygon
from pathlib import Path

def relief(feature):
    if feature["kind"] != "raised_relief":
        raise ValueError("Only raised relief is implemented; recesses require separate boolean validation")
    if not feature.get("reference_crop") or not feature.get("reference_description_en"):
        raise ValueError("Missing reference evidence")
    host = bpy.data.objects.get(feature["host"])
    if host is None or host.type != "MESH":
        raise ValueError("Missing host")
    points = [Vector(p) for p in feature["contour_world"]]
    height = float(feature["relief_height"])
    if not math.isfinite(height) or height <= 0 or len(points) < 3:
        raise ValueError("Invalid contour or relief height")
    inv = host.matrix_world.inverted()
    base, top = [], []
    for p in points:
        ok, q, normal, _ = host.closest_point_on_mesh(inv @ p)
        if not ok:
            raise ValueError("Surface projection failed")
        q = host.matrix_world @ q
        n = (inv.transposed().to_3x3() @ normal).normalized()
        if (q-p).length > feature["max_projection_error"]:
            raise ValueError("Contour registration error")
        base.append(q)
        top.append(q + height*n)
    count = len(base)
    triangles = tessellate_polygon([base])
    if not triangles:
        raise ValueError("Invalid polygon")
    indices = {tuple(p): i for i,p in enumerate(base)}
    faces = []
    for t in triangles:
        ids = [indices[tuple(p)] for p in t]
        faces.extend([tuple(reversed(ids)), tuple(i+count for i in ids)])
    faces.extend((i,(i+1)%count,(i+1)%count+count,i+count) for i in range(count))
    mesh = bpy.data.meshes.new(feature["id"])
    mesh.from_pydata(base+top, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(feature["id"], mesh)
    bpy.context.collection.objects.link(obj)
    mat = bpy.data.materials.get(feature["material"])
    if mat is None:
        raise ValueError("Missing approved material")
    obj.data.materials.append(mat)
    bevel = obj.modifiers.new("Relief bevel", "BEVEL")
    bevel.width = min(float(feature["bevel_radius"]), height/2)
    bevel.segments = 3
    return obj

def main():
    baseline, registry, output = sys.argv[sys.argv.index("--")+1:]
    if Path(baseline).resolve() == Path(output).resolve():
        raise ValueError("Baseline must remain unchanged")
    features = json.loads(Path(registry).read_text())["features"]
    if not features or len({f["id"] for f in features}) != len(features):
        raise ValueError("Empty or duplicate feature registry")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=baseline)
    for feature in features:
        relief(feature)
    bpy.ops.export_scene.gltf(filepath=output, export_format="GLB", export_apply=True)
    print("DIAGNOSTIC ONLY: geometry generated; no visual acceptance claimed")

if __name__ == "__main__":
    main()
