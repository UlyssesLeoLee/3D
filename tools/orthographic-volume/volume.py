"""Dual-view volume diagnostic, with independent top holdout.
Binary complete design silhouettes on a shared orthographic Y grid.
Never pass unknown or occluded pixels as observed foreground.
"""
import argparse, json, hashlib
from pathlib import Path
import numpy as np
import cv2
import trimesh
from skimage.measure import marching_cubes

def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def read_mask(p):
    a=cv2.imread(str(p),0)
    assert a is not None and set(np.unique(a)) <= {0,255}
    return a>0

def mesh_mask(mesh,axes,shape):
    xy=mesh.vertices[:,axes]
    a=np.zeros(shape,np.uint8)
    for f in mesh.faces:
        cv2.fillConvexPoly(a,np.round(xy[f]*16).astype(np.int32),1,shift=4)
    return a.astype(bool)

def score(a,b):
    assert a.shape==b.shape
    return dict(iou=float((a&b).sum()/max(1,(a|b).sum())),
                coverage=float((a&b).sum()/max(1,a.sum())),
                missing=float((a&~b).sum()/max(1,a.sum())))

def hull(front,side):
    assert front.shape[0]==side.shape[0]
    assert front.shape[0]*front.shape[1]*side.shape[1] <= 50_000_000, "Downsample with documented scale or use tiled hull"
    v=front[:,:,None]&side[:,None,:]
    assert v.any()
    xyz,f,_,_=marching_cubes(np.pad(v,1).astype(np.float32),.5,allow_degenerate=False)
    m=trimesh.Trimesh((xyz-1)[:,[1,0,2]],f,process=True)
    m.fix_normals()
    return m

def loft(front,side,n):
    rows=np.flatnonzero(front.any(1)&side.any(1))
    assert len(rows)>=3 and np.all(np.diff(rows)==1)
    theta=np.arange(128)*2*np.pi/128
    c=np.cos(theta);s=np.sin(theta);V=[]
    for y in rows:
        X=np.flatnonzero(front[y]);Z=np.flatnonzero(side[y])
        assert len(X)==X[-1]-X[0]+1 and len(Z)==Z[-1]-Z[0]+1
        cx=(X[-1]+X[0])/2;cz=(Z[-1]+Z[0])/2
        rx=max(.35,(X[-1]-X[0])/2);rz=max(.35,(Z[-1]-Z[0])/2)
        V.extend(np.stack([cx+rx*np.sign(c)*abs(c)**(2/n),
                           np.full(128,y),cz+rz*np.sign(s)*abs(s)**(2/n)],axis=1))
    F=[];k=len(rows)
    for j in range(k-1):
        for i in range(128):
            a=j*128+i;b=j*128+(i+1)%128
            F.extend([[a,b,b+128],[a,b+128,a+128]])
    for j in [0,k-1]:
        ix=len(V);V.append(np.mean(np.array(V)[j*128:(j+1)*128],axis=0))
        F.extend([[ix,j*128+i,j*128+(i+1)%128] for i in range(128)])
    m=trimesh.Trimesh(V,F,process=True)
    m.fix_normals()
    return m

def run(front,side,out,scale,top=None,authority="PROVISIONAL"):
    assert front.ndim==2 and side.ndim==2 and front.shape[0]==side.shape[0] and scale>0
    assert front.any() and side.any() and np.array_equal(front.any(1),side.any(1)), "Align vertical support first"
    if top is not None:
        assert top.shape==(side.shape[1],front.shape[1]) and top.any()
    out.mkdir(parents=True,exist_ok=True)
    candidates=[];selected=None
    for method,n in [("visual_hull",None),("superellipse",2),("superellipse",4),("superellipse",8),("superellipse",16)]:
        name=method if n is None else f"{method}_{n}"
        try:
            m=hull(front,side) if n is None else loft(front,side,n)
        except (AssertionError,ValueError):
            candidates.append(dict(name=name,status="BLOCK_INCOMPATIBLE_MASKS"))
            continue
        f=mesh_mask(m,[0,1],front.shape);s=mesh_mask(m,[2,1],side.shape)
        a=score(front,f);b=score(side,s)
        deg=int((m.area_faces<=1e-10).sum())
        ok=bool(m.is_watertight and m.is_winding_consistent and deg==0 and min(a["iou"],b["iou"])>=.95 and max(a["missing"],b["missing"])<=.02)
        report=dict(name=name,front=a,side=b,watertight=bool(m.is_watertight),
                    winding_consistent=bool(m.is_winding_consistent),degenerate=deg,triangles=len(m.faces),
                    status="TRAIN_GATE_PASS" if ok else "REJECT_TRAIN_OR_GEOMETRY")
        candidates.append(report)
        # Predeclared preference for continuous sections, then worst-view fit.
        if ok and (selected is None or (method!="visual_hull",min(a["iou"],b["iou"]))>selected[0]):
            selected=((method!="visual_hull",min(a["iou"],b["iou"])),m,report,f,s)
        m2=m.copy();m2.vertices[:,1]*=-1;m2.invert();m2.apply_scale(1/scale)
        m2.export(out/(name+".glb"))
    audit=dict(authority=authority,status="NO_SAFE_CANDIDATE",candidates=candidates,art_acceptance="NOT_PASSED",
               limits=["No self-intersection proof","No assembly","No independent art acceptance","Superellipse sections, not NURBS","Local export origin requires recorded transform before assembly"])
    if selected:
        _,m,r,f,s=selected
        audit["selected"]=r["name"]
        audit["status"]="BLOCK_INDEPENDENT_VIEW_MISSING"
        if top is not None:
            q=score(top,mesh_mask(m,[0,2],top.shape))
            audit["top_holdout"]=q
            audit["status"]="REJECT_TOP_HOLDOUT" if q["iou"]<.95 or q["missing"]>.02 else "ENVELOPE_DIAGNOSTIC_ONLY"
        for name,a,b in [("front",front,f),("side",side,s)]:
            im=np.zeros(a.shape+(3,),np.uint8)
            im[a&b]=[220,180,50];im[a&~b]=[50,50,240];im[b&~a]=[240,130,50]
            cv2.imwrite(str(out/(name+"_overlay.png")),im)
    audit["hashes"]={p.name:digest(p) for p in out.glob("*.glb")}
    (out/"audit.json").write_text(json.dumps(audit,indent=2))
    return audit

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("front");p.add_argument("side");p.add_argument("output",type=Path)
    p.add_argument("--scale",type=float,required=True);p.add_argument("--top")
    p.add_argument("--authority",default="PROVISIONAL")
    a=p.parse_args()
    r=run(read_mask(a.front),read_mask(a.side),a.output,a.scale,read_mask(a.top) if a.top else None,a.authority)
    r["input_sha256"]={k:digest(v) for k,v in (("front",a.front),("side",a.side),("top",a.top)) if v}
    (a.output/"audit.json").write_text(json.dumps(r,indent=2))
    print(json.dumps(r,indent=2))
