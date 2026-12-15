"""NEMA V814 PCG adapter for independent, static mechanical components.
Uses exact mount locks and affine camera Jacobians. No assembly acceptance.
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
import trimesh
from PIL import Image
from scipy.spatial import cKDTree

from refine import digest, iou, mesh, project, safe


def contour(mask):
    c = mask & ~cv2.erode(mask.astype(np.uint8), np.ones((3,3), np.uint8),
                          borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    y, x = np.nonzero(c)
    return np.column_stack((x,y)).astype(float)


def sample(indices, limit=600):
    return indices[np.linspace(0,len(indices)-1,min(len(indices),limit),dtype=int)]


def mount_locks(v, anchors, radius):
    a = np.asarray(anchors,float)
    if a.ndim != 2 or a.shape[1] != 3 or not len(a) or not np.isfinite(a).all() or not np.isfinite(radius) or radius <= 0:
        raise ValueError("explicit valid mounting anchors required")
    distance = cKDTree(a).query(v)[0]
    fixed = distance <= radius
    if not fixed.any() or fixed.all():
        raise ValueError("need both fixed and movable vertices")
    return fixed


def problem(v, f, edges, fixed, views, step_cap, smooth=2., ridge=.05):
    # Work in world coordinates and use normalized projection Jacobians.
    free = np.flatnonzero(~fixed)
    ids = np.full(len(v), -1, int)
    ids[free] = np.arange(len(free))
    rows = []
    graph = []
    for i,j in edges:
        if not fixed[i] and not fixed[j]:
            graph.append((ids[i],ids[j],1.))
        elif fixed[i] != fixed[j]:
            # Eliminating fixed DOFs gives this boundary term exactly.
            k = ids[j] if fixed[i] else ids[i]
            for axis in np.eye(3):
                rows.append((0.,smooth, k, axis))
    observations=0
    for P,target in views:
        baseline = project(v,f,P,target.shape)
        bc,tc = contour(baseline),contour(target)
        if not len(bc) or not len(tc):
            raise ValueError("empty contour")
        xy = v @ P[:2,:3].T + P[:2,3]
        # Near-silhouette vertices only; rasterized union is checked separately.
        near = cKDTree(bc).query(xy[free])[0]
        cand = free[near <= 2.]
        if not len(cand):
            continue
        q = xy[cand]
        # Symmetric contour correspondences, deduplicated by vertex.
        _, nearest = cKDTree(tc).query(q)
        chosen=sample(np.arange(len(cand)))
        pairs=[(cand[i],tc[nearest[i]]-q[i]) for i in chosen]
        ts=tc[sample(np.arange(len(tc)))]
        dist,rev=cKDTree(q).query(ts)
        pairs.extend((cand[i],t-q[i]) for t,i,d in zip(ts,rev,dist) if d <= 30.)
        J=P[:2,:3]
        scale=float(np.linalg.norm(J,axis=1).mean())
        if not np.isfinite(scale) or scale <= 0:
            raise ValueError("degenerate camera Jacobian")
        for i,residual in pairs:
            if not np.isfinite(residual).all():
                raise ValueError("nonfinite residual")
            # Fixed-weight robust linearization; recompute each outer iteration.
            w=min(1.,4./max(1e-12,float(np.linalg.norm(residual))))
            for axis in range(2):
                rows.append((float(residual[axis]/scale),w,ids[i],J[axis]/scale))
                observations+=1
    if not observations:
        raise ValueError("no usable contour correspondences")
    if len(rows)>100000 or len(graph)>10000000 or len(free)>2000000:
        raise ValueError("upstream solver capacity exceeded; split component")
    lines=[f"{len(free)} {len(graph)} {len(rows)} {smooth} {ridge} {step_cap}"]
    lines.extend(f"{i} {j} {w}" for i,j,w in graph)
    lines.extend(f"{rhs:.17g} {w:.17g} 1 {i} {a[0]:.17g} {a[1]:.17g} {a[2]:.17g}"
                 for rhs,w,i,a in rows)
    return "\n".join(lines)+"\n",free,observations


def solve(exe, data, n):
    with tempfile.TemporaryDirectory() as directory:
        p=Path(directory)/"problem.txt"
        o=Path(directory)/"delta.txt"
        p.write_text(data)
        r=subprocess.run([str(exe.resolve()),str(p),str(o)],capture_output=True,text=True,timeout=120)
        if r.returncode:
            raise RuntimeError(f"PCG rejected: {r.stderr.strip()}")
        values=o.read_text().split()
        if int(values[0])!=n or len(values)!=1+3*n:
            raise ValueError("invalid PCG output length")
        d=np.asarray(values[1:],float).reshape(n,3)
        if not np.isfinite(d).all():
            raise ValueError("nonfinite PCG output")
        return d,r.stdout.strip()


def scores(v,f,views):
    masks=[project(v,f,P,t.shape) for P,t in views]
    return masks,np.array([iou(a,t) for a,(_,t) in zip(masks,views)])


def valid_geometry(v,f,original,fixed,normals):
    if not np.array_equal(v[fixed],original[fixed]):
        return False
    c=trimesh.Trimesh(vertices=v,faces=f,process=False)
    return bool(c.is_watertight and c.is_winding_consistent and c.is_volume
                and np.all(c.area_faces>1e-12)
                and np.all(np.einsum("ij,ij->i",c.face_normals,normals)>0))


def optimize(m, anchors, radius, views, exe, iterations=5):
    original=m.vertices.copy()
    v=original.copy()
    f=np.asarray(m.faces)
    fixed=mount_locks(v,anchors,radius)
    base,base_scores=scores(v,f,views)
    if any(not b.any() for b in base):
        raise ValueError("empty baseline")
    best_scores=base_scores.copy()
    cap=float(np.linalg.norm(np.ptp(v,axis=0))*.008)
    if not np.isfinite(cap) or cap<=0:
        raise ValueError("degenerate geometry")
    log=[]
    for iteration in range(iterations):
        data,free,n=problem(v,f,m.edges_unique,fixed,views,cap)
        try:
            d,diagnostic=solve(exe,data,len(free))
        except RuntimeError as e:
            log.append({"iteration":iteration,"solver_error":str(e)})
            break
        if np.max(np.linalg.norm(d,axis=1))>cap*(1+1e-6)+1e-10:
            raise ValueError("solver step cap violated")
        full=np.zeros_like(v)
        full[free]=d
        best=None
        trials=[]
        for alpha in (1.,.5,.25,.125,.0625):
            p=v+alpha*full
            p[fixed]=original[fixed]
            masks,ref=scores(p,f,views)
            retention=np.array([iou(a,b) for a,b in zip(masks,base)])
            valid=valid_geometry(p,f,original,fixed,m.face_normals)
            accept=bool(valid and np.min(retention)>=.99
                        and np.all(ref>=best_scores-1e-12)
                        and ref.mean()>best_scores.mean()+1e-6)
            trials.append(dict(alpha=alpha,reference_iou=ref.tolist(),
                               retention=retention.tolist(),geometry_valid=valid,eligible=accept))
            if accept and (best is None or ref.mean()>best[1].mean()):
                best=(p,ref)
        log.append(dict(iteration=iteration,observations=n,solver=diagnostic,trials=trials))
        if best is None:
            break
        v,best_scores=best
    return v,base,base_scores,best_scores,fixed,log


def run(contract,out,exe,iterations):
    cfg=json.loads(contract.read_text())
    if not cfg.get("components") or not exe.is_file():
        raise ValueError("components and built Rust executable required")
    out.mkdir(parents=True,exist_ok=False)
    result=[]
    for part in cfg["components"]:
        name=part["name"]
        if not name.replace("_","").replace("-","").isalnum() or any(x["name"]==name for x in result):
            raise ValueError("invalid or duplicate component name")
        src=safe(contract.parent,part["file"])
        m=mesh(src)
        specs={x["name"]:x for x in part["views"]}
        if set(specs)!={"front","right","rear"} or len(part["views"])!=3:
            raise ValueError("exactly three views required")
        views=[]
        for key in ("front","right","rear"):
            spec=specs[key]
            P=np.asarray(spec["matrix"],float)
            t=np.array(Image.open(safe(contract.parent,spec["mask"])).convert("L"))>127
            if P.shape!=(3,4) or not np.isfinite(P).all() or not t.any():
                raise ValueError("invalid projection or mask")
            views.append((P,t))
        v,base,bs,ss,fixed,log=optimize(m,part["anchors"],float(part["anchor_radius"]),views,exe,iterations)
        row=dict(name=name,input_sha256=digest(src),baseline_reference_iou=bs.tolist(),
                 fixed_vertices=int(fixed.sum()),iterations=log,selected=None,
                 assembly_accepted=False,cad_accepted=False,visual_accepted=False)
        final=base
        if ss.mean()>bs.mean()+1e-6:
            path=out/(name+"_NEMA_DIAGNOSTIC.glb")
            candidate=trimesh.Trimesh(vertices=v,faces=m.faces,process=False)
            candidate.export(path)
            rb=mesh(path)
            check,rs=scores(rb.vertices,rb.faces,views)
            retention=np.array([iou(a,b) for a,b in zip(check,base)])
            # GLB is float32; compare locked positions after readback by nearest vertex.
            lock_error=float(cKDTree(rb.vertices).query(m.vertices[fixed])[0].max())
            lock_tol=max(1e-8,float(np.abs(m.vertices).max())*2e-7)
            if np.min(retention)>=.99 and np.all(rs>=bs-1e-12) and rs.mean()>bs.mean()+1e-6 and lock_error<=lock_tol:
                final=check
                row["selected"]=dict(file=path.name,sha256=digest(path),readback_reference_iou=rs.tolist(),
                                     readback_retention=retention.tolist(),mount_readback_error=lock_error)
            else:
                path.unlink()
                row["readback_rejected"]=dict(iou=rs.tolist(),retention=retention.tolist(),mount_error=lock_error)
        panels=[np.concatenate([t,b,c],axis=1) for (_,t),b,c in zip(views,base,final)]
        # Different views may have different image widths; pad rows for preview.
        width=max(p.shape[1] for p in panels)
        Image.fromarray(np.concatenate([np.pad(p,((0,0),(0,width-p.shape[1]))) for p in panels],axis=0).astype(np.uint8)*255).save(out/(name+"_reference_baseline_candidate.png"))
        result.append(row)
    (out/"report.json").write_text(json.dumps(dict(status="diagnostic_only",fixture=bool(cfg.get("fixture",False)),
        solver_upstream="175e56282c240ec1651baa53d143bea59f6e8cd1",components=result),indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("contract",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--solver",required=True,type=Path)
    p.add_argument("--iterations",type=int,default=5,choices=range(1,31))
    a=p.parse_args()
    run(a.contract,a.out,a.solver,a.iterations)
