"""Independent authored armor material refinement; no invented wear or depth evidence."""
import copy,io,json,sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import laplace,gaussian_filter
from relief_sculpt import read_blob,write,normal_image,integrate,sha
from assembly_gate import load_glb
def maps(rgb,rough,metal):
    a=rgb.astype(np.float64)/255
    old_r=a[:,:,1]*rough;old_m=a[:,:,2]*metal
    # Preserve spatial ordering; remap authored coating roughness into the contract range.
    r=np.clip(.45+.65*(old_r-np.median(old_r)),.28,.58)
    m=np.clip(old_m,0,.15)
    out=rgb.copy();out[:,:,1]=np.rint(r*255).astype(np.uint8);out[:,:,2]=np.rint(m*255).astype(np.uint8)
    return out,{"old_roughness_range":[float(old_r.min()),float(old_r.max())],"new_roughness_range":[float(out[:,:,1].min()/255),float(out[:,:,1].max()/255)],"new_metallic_max":float(out[:,:,2].max()/255)}
def image_bytes(doc,blob,tex_index):
    tex=doc["textures"][tex_index]
    if tex.get("extensions"):raise ValueError("unsupported texture extension")
    im=doc["images"][tex["source"]]
    view=doc["bufferViews"][im["bufferView"]];start=view.get("byteOffset",0)
    with Image.open(io.BytesIO(blob[start:start+view["byteLength"]])) as p:
        if p.width*p.height>16_777_216:raise ValueError("oversize texture")
        return np.array(p.convert("RGB")),tex
def append_image(doc,buf,rgb,name,tex):
    with io.BytesIO() as f:
        Image.fromarray(rgb).save(f,format="PNG");data=f.getvalue()
    offset=len(buf);buf.extend(data);buf.extend(b"\0"*((-len(buf))%4))
    vi=len(doc["bufferViews"]);doc["bufferViews"].append(dict(buffer=0,byteOffset=offset,byteLength=len(data)))
    ii=len(doc["images"]);doc["images"].append(dict(name=name,mimeType="image/png",bufferView=vi))
    ti=len(doc["textures"]);t={"source":ii,"name":name}
    if "sampler" in tex:t["sampler"]=tex["sampler"]
    doc["textures"].append(t);return ti
def run(root,source,out):
    manifest=json.loads((root/"sculpt_manifest.json").read_text())
    doc,_=load_glb(source);old=copy.deepcopy(doc);blob=read_blob(source);buf=bytearray(blob)
    out.mkdir(parents=True,exist_ok=True);records=[];selected=[]
    # Exact scope from the private manifest; no shoulder logos, emitters, gold or cloth.
    for s in manifest["targets"]:
        i,j=s["node"],s["primitive"];n=doc["nodes"][i]
        if n.get("name")!=s["name"]:raise ValueError("identity mismatch")
        rec={"node":i,"name":s["name"],"selected":False}
        try:
            mesh=copy.deepcopy(doc["meshes"][n["mesh"]]);q=mesh["primitives"][j];mat=copy.deepcopy(doc["materials"][q["material"]]);p=mat["pbrMetallicRoughness"]
            if mat.get("alphaMode","OPAQUE")!="OPAQUE" or mat.get("emissiveTexture") or any(mat.get("emissiveFactor",[0,0,0])):raise ValueError("not opaque nonemissive coating")
            if "TEXCOORD_0" not in q["attributes"] or p.get("metallicFactor",1)>.15 or mat.get("extensions",{}).get("KHR_materials_transmission"):raise ValueError("not authorized coating prior")
            info=p["metallicRoughnessTexture"]
            if info.get("texCoord",0)!=0 or info.get("extensions"):raise ValueError("unsupported UV")
            rgb,tex=image_bytes(doc,blob,info["index"])
            new,stats=maps(rgb,p.get("roughnessFactor",1),p.get("metallicFactor",1))
            prior=integrate(normal_image(doc,blob,mat))
            if not np.isfinite(prior).all():raise ValueError("height prior")
            curv=laplace(gaussian_filter(prior,1.0));scale=max(float(np.percentile(abs(curv),98)),1e-9)
            Image.fromarray(np.rint((prior+1)*127.5).astype(np.uint8)).save(out/f"node_{i}_height_prior.png")
            Image.fromarray(np.rint((np.clip(curv/scale,-1,1)+1)*127.5).astype(np.uint8)).save(out/f"node_{i}_normal_curvature_proxy.png")
            Image.fromarray(new).save(out/f"node_{i}_metallic_roughness.png")
            t=append_image(doc,buf,new,f"V113 authored coating {i}",tex)
            p["metallicRoughnessTexture"]={**info,"index":t};p["roughnessFactor"]=1.;p["metallicFactor"]=1.
            mat["name"]=f"V113 coating {i}";mi=len(doc["materials"]);doc["materials"].append(mat)
            q["material"]=mi;doc["nodes"][i]["mesh"]=len(doc["meshes"]);doc["meshes"].append(mesh)
            rec.update(selected=True,stats=stats,material=mi,texture=t);selected.append(i)
        except (KeyError,ValueError) as e:rec["blocked"]=str(e)
        records.append(rec)
    artifact=out/"Say_V113_Surface_DIAGNOSTIC.glb"
    if selected:
        write(doc,buf,artifact);back,_=load_glb(artifact)
        assert read_blob(artifact)[:len(blob)]==blob and back["animations"]==old["animations"]
        assert all(back["nodes"][i]==n for i,n in enumerate(old["nodes"]) if i not in selected)
        assert back["materials"][:len(old["materials"])]==old["materials"]
        assert back["meshes"][:len(old["meshes"])]==old["meshes"]
        assert back["accessors"]==old["accessors"]
        for rec in records:
            if rec["selected"]:
                i=rec["node"];a=old["meshes"][old["nodes"][i]["mesh"]]["primitives"];b=back["meshes"][back["nodes"][i]["mesh"]]["primitives"]
                assert [{k:v for k,v in q.items() if k!="material"} for q in a]==[{k:v for k,v in q.items() if k!="material"} for q in b]
    (out/"pbr_report.json").write_text(json.dumps(dict(source_sha256=sha(source),selected=selected,records=records,output_sha256=sha(artifact) if selected else None,status="diagnostic_only",limitations=["Normal-derived curvature is a proxy, not geometry AO or curvature bake. No new UV, weathering, logo edits, IOR override, or absolute depth claim."]),indent=2))
    print("Coating refinements:",len(selected))
def fixture():
    rgb=np.zeros((16,16,3),np.uint8);rgb[:,:,0]=55;rgb[:,:,1]=np.arange(16)*17;rgb[:,:,2]=255
    n,s=maps(rgb,.86,.1)
    assert np.array_equal(n[:,:,0],rgb[:,:,0]) and n[:,:,1].min()>=71 and n[:,:,1].max()<=148 and n[:,:,2].max()<=39
    assert np.all(np.diff(n[0,:,1].astype(int))>=0)
    print("Coating data-map fixture passed.")
if __name__=="__main__":
    if sys.argv[1]=="fixture":fixture()
    else:run(Path(sys.argv[2]),Path(sys.argv[3]),Path(sys.argv[4]))
