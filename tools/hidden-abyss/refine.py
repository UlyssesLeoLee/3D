"""Independent static component candidate search. No final assembly claims."""
import argparse, json, hashlib
from pathlib import Path
import numpy as np
import cv2
import trimesh
from PIL import Image
from scipy.sparse import coo_matrix

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def project(v, f, mat, shape):
    q=np.c_[v,np.ones(len(v))] @ np.asarray(mat,float).T
    if not np.isfinite(q).all() or np.max(np.abs(q[:,:2]))>1000000:
        raise ValueError("invalid projection")
    xy=np.rint(q[:,:2]).astype(np.int32)
    mask=np.zeros(shape,np.uint8)
    for tri in xy[f]:
        cv2.fillConvexPoly(mask,tri,1)
    return mask.astype(bool)

def iou(a,b):
    return float((a&b).sum()/max(1,(a|b).sum()))

def mesh(path):
    s=trimesh.load(path,force="scene",process=False)
    if not s.geometry: raise ValueError("empty component")
    # Bake scene transforms into independent static mesh; no rig or material acceptance.
    m=s.to_geometry()
    if not isinstance(m,trimesh.Trimesh): raise ValueError("non-mesh")
    m=trimesh.Trimesh(vertices=m.vertices,faces=m.faces,process=True)
    if not m.is_watertight or not m.is_winding_consistent or not m.is_volume:
        raise ValueError("requires closed consistently oriented component")
    return m

def search(m, anchors, radius, views):
    v=np.array(m.vertices); f=np.array(m.faces)
    if radius<=0 or len(anchors)==0: raise ValueError("explicit mounting anchors required")
    d=np.linalg.norm(v[:,None,:]-np.asarray(anchors)[None,:,:],axis=2).min(axis=1)
    w=np.clip((d-radius)/radius,0,1)[:,None]
    if not np.any(w==0): raise ValueError("no vertices in mounting zone")
    e=m.edges_unique; rows=np.r_[e[:,0],e[:,1]]; cols=np.r_[e[:,1],e[:,0]]
    A=coo_matrix((np.ones(len(rows)),(rows,cols)),shape=(len(v),len(v))).tocsr()
    avg=A@v/np.maximum(1,np.asarray(A.sum(axis=1)))
    base=[project(v,f,P,t.shape) for P,t in views]
    if any(not x.any() for x in base): raise ValueError("empty baseline projection")
    base_scores=[iou(b,t) for b,(_,t) in zip(base,views)]
    center=v.mean(axis=0); baseline_normals=m.face_normals.copy()
    best=None; log=[]
    for strength in [0.,.08,.16,.24,.32]:
        for axis in range(3):
            for scale in [.96,.98,1.,1.02,1.04]:
                delta=strength*(avg-v)
                delta[:,axis]+=(v[:,axis]-center[axis])*(scale-1.)
                p=v+w*delta
                c=trimesh.Trimesh(vertices=p,faces=f,process=False)
                valid=bool(c.is_volume and np.all(c.area_faces>1e-12) and np.all(np.einsum('ij,ij->i',c.face_normals,baseline_normals)>0) and np.array_equal(p[w[:,0]==0],v[w[:,0]==0]))
                masks=[project(p,f,P,t.shape) for P,t in views]
                retention=[iou(a,b) for a,b in zip(masks,base)]
                scores=[iou(a,t) for a,(_,t) in zip(masks,views)]
                ok=valid and min(retention)>=.99 and all(a>=b-1e-12 for a,b in zip(scores,base_scores)) and np.mean(scores)>np.mean(base_scores)+1e-6
                entry=dict(strength=strength,axis=axis,scale=scale,retention=retention,reference_iou=scores,geometry_valid=valid,eligible=bool(ok))
                log.append(entry)
                if ok and (best is None or np.mean(scores)>np.mean(best[0]["reference_iou"])):
                    best=(entry,c,masks)
    return best,base,base_scores,log

def safe(root,name):
    p=(root/name).resolve()
    if not p.is_relative_to(root.resolve()): raise ValueError("path escape")
    return p

def run(contract,out):
    cfg=json.loads(contract.read_text()); root=contract.parent
    if not cfg.get("components"): raise ValueError("no components")
    out.mkdir(parents=True,exist_ok=True); results=[]
    for part in cfg["components"]:
        name=part["name"]
        if not name.replace("_","").replace("-","").isalnum(): raise ValueError("bad component name")
        if any(x["name"]==name for x in results): raise ValueError("duplicate component")
        source=safe(root,part["file"]); m=mesh(source)
        by_name={x["name"]:x for x in part["views"]}
        if set(by_name)!={"front","right","rear"} or len(part["views"])!=3: raise ValueError("exactly three views required")
        views=[]
        for key in ["front","right","rear"]:
            spec=by_name[key]; mat=np.asarray(spec["matrix"],float)
            target=np.array(Image.open(safe(root,spec["mask"])).convert("L"))>127
            if mat.shape!=(3,4) or not np.isfinite(mat).all() or not target.any(): raise ValueError("bad view")
            views.append((mat,target))
        best,base,scores,log=search(m,part["anchors"],float(part["anchor_radius"]),views)
        row={"name":name,"input_sha256":digest(source),"baseline_reference_iou":scores,"trials":log,"selected":None,"assembly_accepted":False,"cad_accepted":False,"visual_accepted":False}
        final=base
        if best:
            entry,c,final=best
            path=out/(name+"_DIAGNOSTIC.glb"); c.export(path)
            reread=mesh(path)
            check=[project(reread.vertices,reread.faces,P,t.shape) for P,t in views]
            ret=[iou(a,b) for a,b in zip(check,base)]
            ref=[iou(a,t) for a,(_,t) in zip(check,views)]
            if min(ret)<.99 or any(a<b-1e-12 for a,b in zip(ref,scores)) or np.mean(ref)<=np.mean(scores)+1e-6:
                path.unlink(); final=base
            else:
                final=check
                row["selected"]={**entry,"readback_retention":ret,"readback_reference_iou":ref,"sha256":digest(path),"file":path.name}
        panels=[]
        for (_,t),b,c in zip(views,base,final):
            # Exact projected silhouettes, not a photoreal render.
            panels.append(np.concatenate([np.uint8(x)*255 for x in (t,b,c)],axis=1))
        Image.fromarray(np.concatenate(panels,axis=0)).save(out/(name+"_reference_baseline_candidate.png"))
        results.append(row)
    (out/"report.json").write_text(json.dumps({"fixture":bool(cfg.get("fixture",False)),"status":"diagnostic_only","components":results},indent=2))

def fixture(root):
    root.mkdir(parents=True,exist_ok=True)
    m=trimesh.creation.icosphere(subdivisions=2); m.export(root/"shell.glb")
    target=m.copy(); target.vertices[:,0]*=1.015
    views=[]
    for name,axes in [("front",(0,2,1)),("right",(1,2,0)),("rear",(0,2,1))]:
        P=np.zeros((3,4)); P[0,axes[0]]=65 if name!="rear" else -65;P[1,axes[1]]=-65;P[2,axes[2]]=1;P[:2,3]=90
        mask=project(target.vertices,target.faces,P,(180,180))
        Image.fromarray(mask.astype(np.uint8)*255).save(root/(name+".png"))
        views.append({"name":name,"matrix":P.tolist(),"mask":name+".png"})
    (root/"contract.json").write_text(json.dumps({"fixture":True,"components":[{"name":"synthetic_shell","file":"shell.glb","anchors":[m.vertices[0].tolist()],"anchor_radius":.09,"views":views}]}))
if __name__=="__main__":
    p=argparse.ArgumentParser();s=p.add_subparsers(dest="cmd",required=True)
    a=s.add_parser("fixture");a.add_argument("root",type=Path)
    a=s.add_parser("run");a.add_argument("contract",type=Path);a.add_argument("out",type=Path)
    a=p.parse_args()
    if a.cmd=="fixture":fixture(a.root)
    else:run(a.contract,a.out)
