"""Evidence-driven AER for the exact static Duche V019 checkpoint.

An improvement is a numerical diagnostic only. Reference-free or failed holdout
runs never pass likeness. Never use this on Ariadne or another GLB by index.
"""
import argparse, json, hashlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from production import EXPECTED, IDS, read, write, geom, acc, audit_glb, cross, normal, fixture, digest

def require(ok, msg):
    if not ok: raise ValueError(msg)

def kernel(x, centers, width, family):
    r=np.linalg.norm(x[:,None,:]-centers[None,:,:],axis=2)/width
    if family=="wendland_c2":
        return np.maximum(0,1-r)**4*(4*r+1)
    if family=="gaussian":
        return np.exp(-r*r)
    raise ValueError(family)

def rmse(a,b,w):
    return float(np.sqrt(np.average(np.sum((a-b)**2,axis=1),weights=w)))

def folds(p,f):
    e=np.sort(np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]),axis=1)
    owner=np.tile(np.arange(len(f)),3)
    order=np.lexsort((e[:,1],e[:,0]));e=e[order];owner=owner[order]
    matches=np.all(e[1:]==e[:-1],axis=1)
    ix=np.flatnonzero(matches)
    # Only manifold index-adjacency pairs. UV seams are not tested here.
    ix=ix[~(np.r_[False,matches[:-1]][ix] | np.r_[matches[1:],False][ix])]
    return owner[ix],owner[ix+1]

def angle(n,a,b):
    return np.degrees(np.arccos(np.clip(np.sum(n[a]*n[b],axis=1),-1,1)))

def load_reference(path,image,source_hash,p,synthetic):
    d=json.loads(path.read_text())
    require(d["source_sha256"]==source_hash,"anchor manifest belongs to another source")
    require(d["reference_sha256"]==digest(image),"reference hash mismatch")
    require(d["status"]==("SYNTHETIC_FIXTURE" if synthetic else "REVIEWED_VISIBLE_ANCHORS"),"reference not reviewed")
    with Image.open(image) as im: size=list(im.size)
    require(size==d["native_resolution_px"],"reference resolution mismatch")
    M=np.asarray(d["camera"]["matrix"],dtype=float);t=np.asarray(d["camera"]["offset"],dtype=float)
    require(M.shape==(2,3) and t.shape==(2,) and np.isfinite(M).all() and np.isfinite(t).all(),"invalid camera")
    require(np.linalg.matrix_rank(M)==2 and np.linalg.cond(M)<5,"ill-conditioned projection")
    groups={k:[] for k in ("camera","fit","holdout")};seen=set()
    for a in d["anchors"]:
        i=a["vertex"];uv=np.asarray(a["pixel"],float);w=float(a.get("confidence",1))
        require(type(i)==int and 0<=i<len(p) and i not in seen,"duplicate or invalid anchor")
        require(a["role"] in groups and a.get("visible") is True,"invalid or occluded anchor")
        require(uv.shape==(2,) and np.isfinite(uv).all() and np.all(uv>=0) and np.all(uv<np.array(size)) and 0<w<=1,"invalid pixel/confidence")
        # V019 uses world-baked coordinates; isolate the actual face rather than torso.
        require(1.60<=p[i,1]<=1.77 and .065<=p[i,2]<=.20 and -.13<=p[i,0]<=.12,"anchor outside supported face ROI")
        seen.add(i);groups[a["role"]].append((i,uv,w))
    for role,n in (("camera",4),("fit",8),("holdout",6)):
        require(len(groups[role])>=n,"insufficient "+role+" anchors")
        rows=groups[role];ids=np.array([a[0] for a in rows]);uv=np.array([a[1] for a in rows]);w=np.array([a[2] for a in rows])
        groups[role]=(ids,uv,w)
    # Spatial separation is stronger than merely distinct vertex indices.
    for a,b in (("fit","holdout"),("camera","holdout"),("camera","fit")):
        dist=np.linalg.norm(p[groups[a][0]][:,None,:]-p[groups[b][0]][None,:,:],axis=2)
        require(dist.min()>=.002,"anchor roles overlap within 2 mm")
    return d,M,t,groups

def synthetic_ref(src,ref,img):
    j,b=read(src);_,p,_,_=geom(j,b,1)
    M=np.array([[2200.,0,0],[0,-2200.,0]]);t=np.array([420,4000.])
    A=[]
    # Separate calibration, training, and holdout vertices on the grid.
    for role,ys,xs in [
        ("camera",[1,30],[1,30]),
        ("fit",[6,12,18,24],[5,11,17,23,27]),
        ("holdout",[9,15,21],[8,14,20,26])]:
        for y in ys:
            for x in xs:
                i=y*32+x;P=p[i].astype(float)
                delta=np.array([.0021,-.0012,0.])*np.exp(-np.sum(((P-np.array([-.01,1.685,.12]))/.045)**2))
                uv=M@(P+(0 if role=="camera" else delta))+t
                A.append(dict(vertex=i,pixel=uv.tolist(),role=role,visible=True,confidence=1))
    im=Image.new("RGB",(900,900),(25,30,46));dr=ImageDraw.Draw(im)
    for a in A:
        x,y=a["pixel"];dr.ellipse((x-3,y-3,x+3,y+3),fill={"camera":"white","fit":"cyan","holdout":"orange"}[a["role"]])
    im.save(img)
    ref.write_text(json.dumps(dict(source_sha256=digest(src),reference_sha256=digest(img),native_resolution_px=[900,900],status="SYNTHETIC_FIXTURE",camera=dict(matrix=M.tolist(),offset=t.tolist()),anchors=A)))

def run(src,ref,image,out,synthetic=False):
    out.mkdir(parents=True,exist_ok=True)
    h=digest(src);require(synthetic or h==EXPECTED,"source SHA256 mismatch")
    j,b=read(src);before=audit_glb(j,b);require(before[1]==0,"source has degenerate triangles")
    require(j["meshes"][1]["name"].startswith("Character | Skin"),"unexpected skin mesh")
    _,skin,_,_=geom(j,b,1)
    d,M,t,groups=load_reference(ref,image,h,skin,synthetic)
    project=lambda p:p@M.T+t
    report=dict(mode="SYNTHETIC_FIXTURE" if synthetic else "REAL_V019",source_sha256=h,reference_sha256=digest(image),manifest_sha256=digest(ref),source_inventory=dict(meshes=len(j["meshes"]),nodes=len(j["nodes"]),triangles=before[0]),art_acceptance="NOT_PASSED",scope="face only; no full collision, pose, vehicle, costume, animation, LOD or native renderer acceptance",trials=[])
    report_path=out/"aer_audit.json"
    def finish(status):
        report["status"]=status
        require(digest(src)==h,"source changed")
        report_path.write_text(json.dumps(report,indent=2,allow_nan=False))
    ci,cu,cw=groups["camera"];fi,fu,fw=groups["fit"];hi,hu,hw=groups["holdout"]
    camera_error=rmse(project(skin[ci]),cu,cw)
    report["fixed_camera_rmse_px"]=camera_error
    if camera_error>4:finish("BLOCK_CAMERA");return
    train0=rmse(project(skin[fi]),fu,fw)
    report["train_baseline_rmse_px"]=train0
    if train0<=.1:finish("NO_MEASURABLE_TRAIN_ERROR");return
    centers=skin[fi].astype(float)
    # Minimum-norm lift into the observed camera plane. No invented target depth.
    delta=(fu-project(centers))@np.linalg.pinv(M).T
    parts={}
    for i in IDS:
        pr,p,n,f=geom(j,b,i)
        require("TANGENT" not in pr["attributes"] and not pr.get("targets"),"unsupported tangent/morph attribute")
        a,c=folds(p,f);old=normal(cross(p,f));ang=angle(old,a,c)
        parts[i]=(p,n,f,a,c,ang)
    def field(P,centers,width,family,coef,s):
        # Smooth front-only taper prevents moving the back of the head.
        z=np.clip((P[:,2]-.065)/.045,0,1);z=z*z*(3-2*z)
        return P+s*kernel(P,centers,width,family)@coef*z[:,None]
    ranked=[]
    # Explore different function families and scales; score on fit data only.
    for family in ("wendland_c2","gaussian"):
        for width in (.025,.045,.070):
            for ridge in (.001,.025):
                K=kernel(centers,centers,width,family)
                z=np.clip((centers[:,2]-.065)/.045,0,1);K*= (z*z*(3-2*z))[:,None]
                weighted=K*np.sqrt(fw[:,None])
                coef=np.linalg.solve(weighted.T@weighted+ridge*np.eye(len(fi)),weighted.T@(delta*np.sqrt(fw[:,None])))
                for s in (1.,.75):
                    pred=field(centers,centers,width,family,coef,s)
                    e=rmse(project(pred),fu,fw)
                    cam=rmse(project(field(skin[ci],centers,width,family,coef,s)),cu,cw)
                    trial=dict(method=family,width_m=width,ridge=ridge,strength=s,train_rmse_px=e,camera_rmse_px=cam,status="RANKED")
                    report["trials"].append(trial)
                    if e<train0*.98 and cam<=max(camera_error+.5,1.0):
                        ranked.append((e,trial,coef))
                    else:trial["status"]="REJECT_FIT_OR_CAMERA"
    selected=None
    for _,trial,coef in sorted(ranked,key=lambda q:q[0]):
        w=trial["width_m"];family=trial["method"];s=trial["strength"]
        def warp(P):return field(P,centers,w,family,coef,s)
        flips=bad=fold=0;max_move=0.;min_jac=1.;p95_growth=0.;data={}
        for i,(p,n,f,a,c,oldangle) in parts.items():
            q=warp(p).astype(np.float32);old=cross(p,f);new=cross(q,f)
            flips+=int(np.sum(np.sum(old*new,axis=1)<=0));bad+=int(np.sum(np.linalg.norm(new,axis=1)<=1e-12))
            max_move=max(max_move,float(np.max(np.linalg.norm(q-p,axis=1))))
            ang=angle(normal(new),a,c)
            fold+=int(np.sum((oldangle<=60)&(ang>60)))
            if len(ang):p95_growth=max(p95_growth,float(np.percentile(ang,95)-np.percentile(oldangle,95)))
            eps=1e-4
            J=np.stack([(warp(p+np.eye(3)[k]*eps)-warp(p-np.eye(3)[k]*eps))/(2*eps) for k in range(3)],-1)
            jac=float(np.min(np.linalg.det(J)));min_jac=min(min_jac,jac)
            if not np.isfinite(J).all() or jac<=0:break
            nn=normal(np.linalg.solve(J.transpose(0,2,1),n[...,None])[...,0]);data[i]=(q,nn)
        trial.update(flips=flips,degenerate=bad,new_folds_gt_60=fold,max_displacement_m=max_move,min_jacobian=min_jac,p95_growth_deg=p95_growth)
        if flips or bad or fold or max_move>.008 or min_jac<.35 or p95_growth>2 or len(data)!=len(parts):
            trial["status"]="REJECT_GEOMETRY";continue
        trial["status"]="SELECTED_ON_TRAIN_AND_GEOMETRY";selected=(trial,data);break
    if selected is None:finish("NO_SAFE_CANDIDATE");return
    trial,data=selected
    # Holdout is evaluated once after selection. No retry using holdout feedback.
    hold0=rmse(project(skin[hi]),hu,hw);hold1=rmse(project(data[1][0][hi]),hu,hw)
    report["holdout"]=dict(baseline_rmse_px=hold0,candidate_rmse_px=hold1,evaluations=1,pass_gate=hold1<=hold0*.98)
    name="AER_numerical_candidate.glb" if hold1<=hold0*.98 else "AER_rejected_holdout.glb"
    dest=out/name
    for i,(q,nn) in data.items():
        pr=j["meshes"][i]["primitives"][0];pr["attributes"]["POSITION"]=acc(j,b,q,"VEC3");pr["attributes"]["NORMAL"]=acc(j,b,nn,"VEC3")
    write(dest,j,b)
    j2,b2=read(dest);require(audit_glb(j2,b2)==before,"GLB round-trip regression")
    report["candidate_sha256"]=digest(dest);report["candidate_file"]=name;report["selected_method"]=trial
    finish("NUMERICAL_DIAGNOSTIC_ONLY" if hold1<=hold0*.98 else "REJECT_HOLDOUT")

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("source",type=Path);a.add_argument("reference",type=Path);a.add_argument("image",type=Path);a.add_argument("output",type=Path);a.add_argument("--fixture",action="store_true");q=a.parse_args()
    if q.fixture:
        fixture(q.source);synthetic_ref(q.source,q.reference,q.image)
    run(q.source,q.reference,q.image,q.output,q.fixture)
