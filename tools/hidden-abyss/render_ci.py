"""Render the exact static GLB snapshot on the private runner."""
import bpy,sys,math
from pathlib import Path
from mathutils import Vector
args=sys.argv[sys.argv.index("--")+1:];src,dest=args
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(Path(src).resolve()))
scene=bpy.context.scene
cams=[o for o in scene.objects if o.type=="CAMERA" and o.name.startswith("CAM |")]
assert len(cams)==1, "Expected exactly one directed camera"
scene.camera=cams[0]
scene.world=bpy.data.worlds.new("Neutral dark world");scene.world.use_nodes=True
scene.world.node_tree.nodes["Background"].inputs[0].default_value=(.025,.025,.035,1)
scene.world.node_tree.nodes["Background"].inputs[1].default_value=.45
# glTF Y-up imported as Blender Z-up. Area lights only for diagnostic visibility.
for name,loc,power,size in [("Key",(16,-20,25),9000,12),("Fill",(-16,-12,14),5000,10),("Rim",(0,14,24),12000,8)]:
    data=bpy.data.lights.new(name,"AREA");data.energy=power;data.shape="DISK";data.size=size
    obj=bpy.data.objects.new(name,data);scene.collection.objects.link(obj);obj.location=loc;obj.rotation_euler=(Vector((0,0,12))-obj.location).to_track_quat("-Z","Y").to_euler()
scene.render.engine="CYCLES";scene.cycles.device="CPU";scene.cycles.samples=12;scene.cycles.use_denoising=True
scene.render.resolution_x=960;scene.render.resolution_y=720;scene.render.resolution_percentage=100
scene.render.image_settings.file_format="PNG";scene.render.filepath=str(Path(dest).resolve())
bpy.ops.render.render(write_still=True)
assert Path(dest).is_file()
