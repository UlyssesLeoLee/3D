"""Blender-only read-only native Cycles evidence. Never export a round-tripped GLB."""
import bpy,math,sys,json
from pathlib import Path
from mathutils import Vector
def light(name,loc,power,size,target):
    data=bpy.data.lights.new(name,"AREA");data.energy=power;data.shape="DISK";data.size=size
    obj=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(obj);obj.location=loc;obj.rotation_euler=(target-obj.location).to_track_quat("-Z","Y").to_euler()
def main():
    args=sys.argv[sys.argv.index("--")+1:];mode=args[0];out=Path(args[1]);out.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    if bpy.app.version[:3] != (4,5,3):raise RuntimeError("Expected pinned Blender 4.5.3")
    fixture=mode=="fixture"
    if fixture:
        bpy.ops.mesh.primitive_cube_add(size=2)
        obj=bpy.context.object
        bevel=obj.modifiers.new("Functional edge radius","BEVEL");bevel.width=.08;bevel.segments=3
        normal=obj.modifiers.new("Weighted normals","WEIGHTED_NORMAL")
        mat=bpy.data.materials.new("Coating fixture");mat.use_nodes=True
        bs=mat.node_tree.nodes.get("Principled BSDF");bs.inputs["Base Color"].default_value=(.65,.45,.5,1);bs.inputs["Roughness"].default_value=.43
        obj.data.materials.append(mat);body=[obj]
    else:
        bpy.ops.import_scene.gltf(filepath=args[2])
        roots=[o for o in scene.objects if o.name.startswith("SAY / Hover Sovereign / root")]
        if len(roots)!=1:raise RuntimeError("body root ambiguous")
        root=roots[0];body=[]
        todo=[root]
        while todo:
            o=todo.pop();todo.extend(o.children)
            if o.type=="MESH":body.append(o)
        if not body:raise RuntimeError("body absent")
        # Exclude unrelated root particle systems from inspection, not from the GLB.
        for o in scene.objects:
            if o.type=="MESH" and o not in body:o.hide_render=True
    bpy.context.view_layer.update()
    pts=[o.matrix_world@Vector(c) for o in body for c in o.bound_box]
    lo=Vector(tuple(min(p[i] for p in pts) for i in range(3)));hi=Vector(tuple(max(p[i] for p in pts) for i in range(3)));center=(lo+hi)/2;radius=max((p-center).length for p in pts)
    if not math.isfinite(radius) or radius<=0:raise RuntimeError("invalid bounds")
    for i,o in enumerate(body,1):o.pass_index=i
    for i,m in enumerate(bpy.data.materials,1):m.pass_index=i
    scene.render.engine="CYCLES";scene.cycles.device="CPU";scene.cycles.samples=8 if fixture else 24
    scene.cycles.use_denoising=True
    scene.world=bpy.data.worlds.new("Neutral");scene.world.use_nodes=True
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value=(.23,.23,.23,1)
    scene.world.node_tree.nodes.get("Background").inputs[1].default_value=.5
    scene.view_settings.view_transform="Standard";scene.view_settings.exposure=0;scene.view_settings.gamma=1
    for n,d,p in [("Key",(2,-3,4),130),("Fill",(-3,-1,2),65),("Rim",(1,3,3),95)]:
        light(n,center+Vector(d)*radius,p*radius*radius,radius*1.5,center)
    ca=bpy.data.cameras.new("Inspection");camera=bpy.data.objects.new("Inspection",ca);scene.collection.objects.link(camera);scene.camera=camera
    ca.type="ORTHO";ca.ortho_scale=radius*2.15;ca.clip_end=radius*20
    layer=scene.view_layers[0]
    for name in ["z","normal","object_index","material_index","ambient_occlusion","diffuse_color","glossy_direct","emit"]:
        attr="use_pass_"+name
        if hasattr(layer,attr):setattr(layer,attr,True)
    scene.render.resolution_percentage=100;scene.render.film_transparent=False
    def camera_at(az,el):
        a,e=math.radians(az),math.radians(el);d=Vector((math.sin(a)*math.cos(e),-math.cos(a)*math.cos(e),math.sin(e)))
        camera.location=center+radius*4*d
        camera.rotation_euler=(-d).to_track_quat("-Z","Y").to_euler()
    def render(name,size,fmt="PNG"):
        scene.render.resolution_x=size;scene.render.resolution_y=size
        scene.render.image_settings.file_format=fmt
        scene.render.filepath=str(out/name);bpy.ops.render.render(write_still=True)
    views=[(0,0)] if fixture else [(a,0) for a in range(0,360,15)]+[(0,90),(0,-90)]
    if not fixture and len(args)>3 and args[3]=="266":views=[(a,e) for e in range(-75,76,15) for a in range(0,360,15)]+[(0,90),(0,-90)]
    for i,(a,e) in enumerate(views):
        camera_at(a,e);render(f"view_{i:03d}.png",64 if fixture else 512)
    camera_at(0,0)
    render("front_passes.exr",64 if fixture else 1024,"OPEN_EXR_MULTILAYER")
    clay=bpy.data.materials.new("Neutral clay evidence");clay.diffuse_color=(.62,.62,.62,1)
    layer.material_override=clay
    render("front_clay.png",64 if fixture else 1024)
    layer.material_override=None
    evidence={"renderer":"Blender Cycles CPU","blender_version":bpy.app.version_string,"fixture":fixture,"views":views,"view_count":len(views),"pass_flags":{n:bool(getattr(layer,"use_pass_"+n,False)) for n in ["z","normal","object_index","material_index","ambient_occlusion","diffuse_color","glossy_direct","emit"]},"limitations":["Native inspection camera from model bounds; not calibrated reference comparison.","EXR channels not independently verified by this renderer.","No native GLB re-export, no dynamic or material fidelity acceptance."]}
    assert (out/"front_passes.exr").stat().st_size>0 and all((out/f"view_{i:03d}.png").stat().st_size>0 for i in range(len(views)))
    (out/"cycles_report.json").write_text(json.dumps(evidence,indent=2))
if __name__=="__main__":main()
