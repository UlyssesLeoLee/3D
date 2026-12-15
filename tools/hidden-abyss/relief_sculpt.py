"""Reference-locked hard-surface relief, never infer absolute depth from an image.
Normal-map integration is an engineering prior. Source buffers and animation stay intact.
"""
import argparse, copy, hashlib, io, json, struct
from pathlib import Path
import numpy as np
import cv2
import trimesh
import vtk
from PIL import Image
from scipy.ndimage import gaussian_filter
from vtk.util.numpy_support import vtk_to_numpy
from assembly_gate import load_glb, world_nodes, projection, poly, overlaps, contacts

def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def integrate(rgb):
    """Least-squares periodic Poisson integration of tangent normal gradients.
    glTF UV uses +v downward in stored image; flip green gradient accordingly.
    Suppress low-frequency curvature and bound the prior, not measured depth.
    """
    n=rgb.astype(np.float64)/127.5-1
    nz=np.maximum(n[:,:,2],.25)
    gx=-n[:,:,0]/nz
    gy=n[:,:,1]/nz
    h,w=gx.shape
    dx=np.exp(2j*np.pi*np.fft.fftfreq(w))[None,:]-1
    dy=np.exp(2j*np.pi*np.fft.fftfreq(h))[:,None]-1
    den=abs(dx)**2+abs(dy)**2
    den[0,0]=1
    z=np.fft.ifft2((np.conj(dx)*np.fft.fft2(gx)+np.conj(dy)*np.fft.fft2(gy))/den).real
    z-=gaussian_filter(z,max(2,min(h,w)/32),mode="wrap")
    z=gaussian_filter(z,.7,mode="wrap")
    scale=np.percentile(abs(z),98)
    if not np.isfinite(scale) or scale<1e-6:return np.zeros_like(z)
    return np.clip(z/scale,-1,1)

def read_blob(path):
    with path.open("rb") as f:
        f.read(12);n,_=struct.unpack("<I4s",f.read(8));f.read(n)
        n,typ=struct.unpack("<I4s",f.read(8));assert typ==b"BIN\0"
        b=f.read(n);assert len(b)==n
        return b

def normal_image(doc,blob,material):
    t=material.get("normalTexture")
    if not t or t.get("texCoord",0)!=0 or t.get("extensions"):raise ValueError("no supported authored normal map")
    tex=doc["textures"][t["index"]]
    if tex.get("extensions"):raise ValueError("unsupported texture extension")
    im=doc["images"][tex["source"]]
    if "bufferView" not in im:raise ValueError("image not embedded")
    v=doc["bufferViews"][im["bufferView"]]
    a=v.get("byteOffset",0);data=blob[a:a+v["byteLength"]]
    with Image.open(io.BytesIO(data)) as img:
        if img.width*img.height>16_777_216:raise ValueError("texture too large")
        return np.array(img.convert("RGB"))

def primitive(doc,acc,node,idx):
    n=doc["nodes"][node];m=doc["meshes"][n["mesh"]];q=m["primitives"][idx]
    if q.get("mode",4)!=4 or q.get("extensions") or q.get("targets") or "skin" in n:
        raise ValueError("unsupported target primitive")
    a=q["attributes"]
    if not {"POSITION","NORMAL","TEXCOORD_0"}<=set(a) or "TANGENT" in a:
        raise ValueError("target requires UV, normals and no stale tangent buffer")
    v=acc(a["POSITION"]).astype(float).copy();normal=acc(a["NORMAL"]).astype(float).copy()
    uv=acc(a["TEXCOORD_0"]).astype(float).copy()
    f=acc(q["indices"]).ravel().astype(int).reshape(-1,3) if "indices" in q else np.arange(len(v)).reshape(-1,3)
    if np.min(f)<0 or np.max(f)>=len(v) or not np.isfinite(v).all() or not np.isfinite(uv).all():raise ValueError("invalid geometry")
    return q,v,normal,uv,f

def all_parts(doc,acc,world,root):
    todo=[root];parts={}
    while todo:
        i=todo.pop();n=doc["nodes"][i];todo.extend(n.get("children",[]))
        if "mesh" not in n:continue
        M=world[i];m=doc["meshes"][n["mesh"]];vs=[];fs=[];off=0
        for q in m["primitives"]:
            if q.get("mode",4)!=4 or q.get("extensions") or "POSITION" not in q["attributes"]:continue
            v=acc(q["attributes"]["POSITION"]).astype(float).copy()
            for w,t in zip(n.get("weights",m.get("weights",[])),q.get("targets",[])):
                if w and "POSITION" in t:v+=w*acc(t["POSITION"])
            f=acc(q["indices"]).ravel().astype(int).reshape(-1,3) if "indices" in q else np.arange(len(v)).reshape(-1,3)
            vs.append(v@M[:3,:3].T+M[:3,3]);fs.append(f+off);off+=len(v)
        if vs:
            a=trimesh.Trimesh(np.vstack(vs),np.vstack(fs),process=False)
            if a.area>1e-12:parts[i]=a
    return parts

def lock_vertices(v,f,neighbors,M):
    # Weld duplicate corner positions for locks and displacement continuity.
    _,inv=np.unique(np.round(v,7),axis=0,return_inverse=True);inv=inv.ravel()
    m=trimesh.Trimesh(v@M[:3,:3].T+M[:3,3],f,process=False)
    lock=np.zeros(len(v),bool)
    e=np.sort(inv[f[:,[0,1,1,2,2,0]]].reshape(-1,2),axis=1)
    es,c=np.unique(e,axis=0,return_counts=True)
    bad=np.unique(es[c!=2]);lock|=np.isin(inv,bad)
    for other in neighbors:
        if not overlaps(m.bounds,other.bounds):continue
        d=vtk.vtkCollisionDetectionFilter()
        d.SetInputData(0,poly(m));d.SetInputData(1,poly(other))
        d.SetMatrix(0,vtk.vtkMatrix4x4());d.SetMatrix(1,vtk.vtkMatrix4x4())
        d.SetBoxTolerance(0);d.SetCellTolerance(0);d.SetCollisionModeToAllContacts();d.Update()
        if d.GetNumberOfContacts():
            ids=vtk_to_numpy(d.GetContactCells(0)).ravel()
            lock[f[ids].ravel()]=True
    group=np.zeros(inv.max()+1,bool);group[inv[lock]]=True
    return group[inv],inv

def normals_delta(v,q,f,n):
    a=np.zeros_like(v);b=np.zeros_like(v)
    for verts,dst in [(v,a),(q,b)]:
        tri=verts[f];c=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        for k in range(3):np.add.at(dst,f[:,k],c)
        dst/=np.maximum(np.linalg.norm(dst,axis=1)[:,None],1e-12)
    nn=n+b-a
    return nn/np.maximum(np.linalg.norm(nn,axis=1)[:,None],1e-12)

def deform(v,n,uv,f,height,locked,inv,amplitude):
    # Bilinear UV samples, no texture paint or material mutation.
    h,w=height.shape
    xy=(uv%1)*[w,h]-.5
    sampled=cv2.remap(height.astype(np.float32),xy[:,0].astype(np.float32).reshape(-1,1),
                       xy[:,1].astype(np.float32).reshape(-1,1),cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_WRAP).ravel()
    count=np.bincount(inv)
    d=np.zeros((len(count),3))
    np.add.at(d,inv,n*sampled[:,None]);d/=count[:,None]
    d=d[inv]*amplitude;d[locked]=0
    q=v+d
    return q,normals_delta(v,q,f,n)

def valid(v,q,f,locked):
    if not np.array_equal(v[locked],q[locked]) or not np.isfinite(q).all():return False
    def cross(x):
        t=x[f];return np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    a,b=cross(v),cross(q);sel=np.linalg.norm(a,axis=1)>1e-10
    return bool(np.all(np.linalg.norm(b[sel],axis=1)>1e-10) and np.all(np.einsum("ij,ij->i",a[sel],b[sel])>0))

def mask(m,params,shape):
    xy=np.rint(projection(m.vertices,params)[:,:2]).astype(np.int32)
    a=np.zeros(shape,np.uint8)
    for tri in xy[m.faces]:cv2.fillConvexPoly(a,tri,1)
    return a.astype(bool)

def make_full(old,first,last,world_v):
    v=old.vertices.copy()
    if len(world_v)!=last-first:raise ValueError("primitive vertex layout mismatch")
    v[first:last]=world_v
    return trimesh.Trimesh(v,old.faces,process=False)

def append_vec(doc,buf,a):
    a=np.ascontiguousarray(a,dtype="<f4");offset=len(buf);buf.extend(a.tobytes())
    k=len(doc["bufferViews"]);doc["bufferViews"].append({"buffer":0,"byteOffset":offset,"byteLength":a.nbytes,"target":34962})
    i=len(doc["accessors"]);doc["accessors"].append({"bufferView":k,"componentType":5126,"count":len(a),"type":"VEC3","min":a.min(0).tolist(),"max":a.max(0).tolist()})
    return i

def write(doc,buf,path):
    doc["buffers"][0]["byteLength"]=len(buf)
    j=json.dumps(doc,separators=(",",":"),ensure_ascii=False).encode();j+=b" "*((-len(j))%4)
    with path.open("wb") as f:
        f.write(struct.pack("<4sII",b"glTF",2,12+8+len(j)+8+len(buf)))
        f.write(struct.pack("<I4s",len(j),b"JSON"));f.write(j)
        f.write(struct.pack("<I4s",len(buf),b"BIN\0"));f.write(buf)

def run(root,out):
    manifest=json.loads((root/"sculpt_manifest.json").read_text())
    path=root/"source.glb";digest=sha(path)
    if digest!=manifest["source_sha256"]:raise ValueError("source checksum mismatch")
    doc,acc=load_glb(path);original=copy.deepcopy(doc);blob=read_blob(path);buf=bytearray(blob)
    world,_=world_nodes(doc);parts=all_parts(doc,acc,world,manifest["body_root"])
    cams={k:v["parameters"] for k,v in json.loads((root/"camera_recovered.json").read_text()).items()}
    if set(cams)!={"front","right","rear"}:raise ValueError("three calibrated views required")
    refs={k:np.array(Image.open(root/f"{k}_reference_silhouette.png").convert("L"))>127 for k in cams}
    def score(a,t):return float((a&t).sum()/max(1,(a|t).sum()))
    def union(omit=None):
        d={k:np.zeros_like(t) for k,t in refs.items()}
        for i,m in parts.items():
            if i!=omit:
                for k in cams:d[k]|=mask(m,cams[k],refs[k].shape)
        return d
    initial=union();records=[];selected=[]
    out.mkdir(parents=True,exist_ok=True)
    for spec in manifest["targets"]:
        i,j=spec["node"],spec["primitive"]
        if doc["nodes"][i].get("name")!=spec["name"] or i not in parts:raise ValueError("target identity mismatch")
        rec={"node":i,"name":spec["name"],"selected":None}
        try:
            if j!=0:raise ValueError("only first primitive supported")
            q,v,n,uv,f=primitive(doc,acc,i,j)
            height=integrate(normal_image(doc,blob,doc["materials"][q["material"]]))
            M=world[i];old=parts[i]
            near={k:a for k,a in parts.items() if k!=i and np.all(a.bounds[0]<=old.bounds[1]+.05) and np.all(a.bounds[1]>=old.bounds[0]-.05)}
            locked,inv=lock_vertices(v,f,list(near.values()),M)
            rec.update(vertices=len(v),locked=int(locked.sum()),height_prior_std=float(height.std()),trials=[])
            if locked.all() or height.std()<1e-6:raise ValueError("no free relief")
            bg=union(i);oldc={k:contacts(old,a) for k,a in near.items()}
            base={k:score(bg[k]|mask(old,cams[k],refs[k].shape),refs[k]) for k in cams}
            # Distinct geometry-only candidate steps; bounded by local component extent and 0.01 world units.
            cap=min(.002*float(np.linalg.norm(np.ptp(v,axis=0))),.01/max(np.linalg.norm(M[:3,:3],2),1e-9))
            for alpha in [1.,.5,.25,.125]:
                vv,nn=deform(v,n,uv,f,height,locked,inv,cap*alpha)
                if not valid(v,vv,f,locked):continue
                # Validate the exact float32 representation that will be exported.
                vv=vv.astype(np.float32).astype(float);nn=nn.astype(np.float32)
                if not valid(v,vv,f,locked) or np.max(abs(vv-v))<1e-8:continue
                new=make_full(old,0,len(v),vv@M[:3,:3].T+M[:3,3])
                after={k:score(bg[k]|mask(new,cams[k],refs[k].shape),refs[k]) for k in cams}
                if any(after[k]<base[k]-1e-12 for k in cams):
                    rec["trials"].append({"alpha":alpha,"projection":after,"accepted":False});continue
                newc={k:contacts(new,a) for k,a in near.items()}
                safe=all((oldc[k]>0)==(newc[k]>0) and newc[k]<=oldc[k] for k in near)
                # Do not permit any unseen new AABB overlap with untested nodes.
                safe=safe and all(not overlaps(new.bounds,a.bounds) for k,a in parts.items() if k!=i and k not in near)
                rec["trials"].append({"alpha":alpha,"projection":after,"accepted":bool(safe)})
                if not safe:continue
                mesh=copy.deepcopy(doc["meshes"][doc["nodes"][i]["mesh"]])
                mesh["primitives"][j]["attributes"]["POSITION"]=append_vec(doc,buf,vv)
                mesh["primitives"][j]["attributes"]["NORMAL"]=append_vec(doc,buf,nn)
                doc["nodes"][i]["mesh"]=len(doc["meshes"]);doc["meshes"].append(mesh)
                parts[i]=new;selected.append(i)
                rec["selected"]={"amplitude":cap*alpha,"max_displacement":float(np.linalg.norm(vv-v,axis=1).max()),"projection_before":base,"projection_after":after,"old_contacts":sum(oldc.values()),"new_contacts":sum(newc.values())}
                break
        except ValueError as e:rec["blocked"]=str(e)
        records.append(rec)
    output=out/"Say_V112_Relief_DIAGNOSTIC.glb"
    if selected:
        write(doc,buf,output)
        back,backacc=load_glb(output);bb=read_blob(output)
        assert bb[:len(blob)]==blob and back["animations"]==original["animations"] and back["materials"]==original["materials"]
        assert all(back["nodes"][i]==n for i,n in enumerate(original["nodes"]) if i not in selected)
        assert back["meshes"][:len(original["meshes"])]==original["meshes"]
        parts=all_parts(back,backacc,world,manifest["body_root"])
    final=union()
    before={k:score(initial[k],refs[k]) for k in cams};after={k:score(final[k],refs[k]) for k in cams}
    assert all(after[k]>=before[k]-1e-12 for k in cams)
    # Reference, initial outline, final outline: a geometry diagnostic, not a beauty render.
    for k in cams:
        rgb=np.array(Image.open(root/f"{k}_reference_rgb.png").convert("RGB"))
        panels=[]
        for m in [initial[k],final[k]]:
            a=(rgb*.6+230*.4).astype(np.uint8)
            edge=m&~cv2.erode(m.astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
            a[edge]=[240,120,35];panels.append(a)
        Image.fromarray(np.concatenate([rgb,*panels],axis=1)).save(out/f"{k}_comparison.png")
    result={"source_sha256":digest,"selected":selected,"components":records,"whole_projection_before":before,"whole_projection_after":after,"output_sha256":sha(output) if selected else None,"status":"diagnostic_only","limitations":["Authored normal-map integration is an inferred relief prior, not a reference depth measurement.","No new geometry topology or missing UV reconstruction. Original normal maps retained, potential double-counting must be checked in PBR.","Static triangle intersection only; no containment, dynamic clearance or final art acceptance."]}
    (out/"report.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print("Private sculpt evaluated; selected:",len(selected))

def fixture():
    y,x=np.mgrid[:64,:64];z=np.sin(2*np.pi*x/16)*np.sin(2*np.pi*y/16)*.3
    gx=np.roll(z,-1,axis=1)-z;gy=np.roll(z,-1,axis=0)-z
    n=np.stack([-gx,gy,np.ones_like(z)],axis=-1);n/=np.linalg.norm(n,axis=-1)[...,None]
    h=integrate(np.rint((n+1)*127.5).astype(np.uint8))
    assert np.corrcoef(h.ravel(),z.ravel())[0,1]>.97
    assert np.max(abs(integrate(np.tile(np.array([128,128,255],np.uint8),(32,32,1)))))<1e-6
    v=np.array([[0.,0,0],[1.,0,0],[1.,1,0],[0.,1,0],[.5,.5,0]])
    f=np.array([[0,1,4],[1,2,4],[2,3,4],[3,0,4]])
    lock,inv=lock_vertices(v,f,[],np.eye(4));assert lock.tolist()==[True,True,True,True,False]
    q,nn=deform(v,np.tile([0.,0,1.],(5,1)),np.array([[0,0],[1,0],[1,1],[0,1],[.125,.125]]),f,np.ones((32,32)),lock,inv,.01)
    assert valid(v,q,f,lock) and abs(q[4,2]-.01)<1e-7 and np.isfinite(nn).all()
    print("Poisson normal integration and boundary-locked relief fixture passed.")

if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="cmd",required=True);sub.add_parser("fixture")
    a=sub.add_parser("run");a.add_argument("root",type=Path);a.add_argument("out",type=Path)
    args=p.parse_args()
    if args.cmd=="fixture":fixture()
    else:run(args.root,args.out)
