"""V120 assembly-aware component search; diagnostic only, no replacement export."""
import argparse, hashlib, itertools, json, struct, types
from pathlib import Path
import numpy as np, cv2, trimesh, vtk
from PIL import Image
from numba import njit
from scipy.spatial.transform import Rotation
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
CENTER=np.array([-.41271451,12.72534194,2.961547])
def load_glb(path):
    with path.open('rb') as f:
        magic,version,total=struct.unpack('<4sII',f.read(12));assert magic==b'glTF' and version==2 and total==path.stat().st_size
        n,typ=struct.unpack('<I4s',f.read(8));assert typ==b'JSON';doc=json.loads(f.read(n))
        n,typ=struct.unpack('<I4s',f.read(8));assert typ==b'BIN\0';buf=f.read(n)
    def acc(i):
        a=doc['accessors'][i];b=doc['bufferViews'][a['bufferView']]
        if 'sparse' in a or b.get('buffer',0)!=0:raise ValueError('unsupported sparse/external accessor')
        dt=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']]);k={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
        return np.ndarray((a['count'],k),dtype=dt,buffer=buf,offset=b.get('byteOffset',0)+a.get('byteOffset',0),strides=(b.get('byteStride',k*dt.itemsize),dt.itemsize))
    return doc,acc

def world_nodes(doc):
    nodes=doc['nodes'];world={};parents={}
    def walk(i,T):
        if i in world:raise ValueError('multiple parents or cycle')
        n=nodes[i];M=np.eye(4)
        if 'matrix' in n:M=np.array(n['matrix']).reshape(4,4).T
        else:
            M[:3,:3]=Rotation.from_quat(n.get('rotation',[0,0,0,1])).as_matrix()@np.diag(n.get('scale',[1,1,1]));M[:3,3]=n.get('translation',[0,0,0])
        world[i]=T@M
        for c in n.get('children',[]):parents[c]=i;walk(c,world[i])
    for i in doc['scenes'][doc.get('scene',0)]['nodes']:walk(i,np.eye(4))
    return world,parents

def basis(y,p):
    y,p=np.deg2rad([y,p]);d=np.array([np.sin(y)*np.cos(p),np.sin(p),np.cos(y)*np.cos(p)]);r=np.array([np.cos(y),0,-np.sin(y)]);return np.stack([r,-np.cross(d,r),d],axis=1)

def projection(v,params,center=CENTER):
    q=(v-center)@basis(*params[:2]);q[:,:2]=q[:,:2]*params[2]+np.array(params[3:]);return q.astype(np.float32)

def iou(a,b):
    u=np.count_nonzero(a|b);return float(np.count_nonzero(a&b)/u) if u else None

def poly(m):
    pts=vtk.vtkPoints();pts.SetData(numpy_to_vtk(np.ascontiguousarray(m.vertices),deep=True));cells=vtk.vtkCellArray();f=np.asarray(m.faces,np.int64)
    cells.SetData(numpy_to_vtkIdTypeArray(np.arange(0,3*(len(f)+1),3,dtype=np.int64),deep=True),numpy_to_vtkIdTypeArray(f.ravel(),deep=True));p=vtk.vtkPolyData();p.SetPoints(pts);p.SetPolys(cells);return p

def overlaps(a,b):return bool(np.all(a[1]>=b[0]) and np.all(b[1]>=a[0]))

def contacts(a,b):
    if not overlaps(a.bounds,b.bounds):return 0
    c=vtk.vtkCollisionDetectionFilter();c.SetInputData(0,poly(a));c.SetInputData(1,poly(b));c.SetMatrix(0,vtk.vtkMatrix4x4());c.SetMatrix(1,vtk.vtkMatrix4x4());c.SetBoxTolerance(0);c.SetCellTolerance(0);c.SetCollisionModeToAllContacts();c.Update();return int(c.GetNumberOfContacts())

@njit(cache=False)
def raster(tris,w,h):
    z=np.full((h,w),-1e20,np.float32);idx=np.full((h,w),-1,np.int32)
    for k in range(len(tris)):
        a,b,c=tris[k];ax,ay,az=a;bx,by,bz=b;cx,cy,cz=c
        den=(by-cy)*(ax-cx)+(cx-bx)*(ay-cy)
        if abs(den)<1e-9:continue
        for y in range(max(0,int(np.floor(min(ay,by,cy)))),min(h-1,int(np.ceil(max(ay,by,cy))))+1):
            for x in range(max(0,int(np.floor(min(ax,bx,cx)))),min(w-1,int(np.ceil(max(ax,bx,cx))))+1):
                l=((by-cy)*(x+.5-cx)+(cx-bx)*(y+.5-cy))/den;m=((cy-ay)*(x+.5-cx)+(ax-cx)*(y+.5-cy))/den;n=1-l-m
                if min(l,m,n)>=-1e-6:
                    v=l*az+m*bz+n*cz
                    if v>z[y,x]:z[y,x]=v;idx[y,x]=k
    return idx,z

lr=types.SimpleNamespace(load_glb=load_glb,world_nodes=world_nodes,basis=basis,projection=projection,iou=iou,poly=poly,overlaps=overlaps,contacts=contacts,raster=raster)
def transformed(mesh, scale, shift):
    v=mesh.vertices; c=(v.min(0)+v.max(0))/2
    return trimesh.Trimesh((v-c)*scale+c+shift,mesh.faces,process=False)

def masks_for(i,scale):
    out={}
    for k,c0 in cams.items():
        c=np.array(c0,float); c[2:]/=scale
        w,h=860//scale,1160//scale
        # single concatenation, per-view depth
        tri=np.concatenate([lr.projection(p.vertices,c)[p.faces] for j,p in parts.items() if j!=i])
        _,bg=lr.raster(tri,w,h)
        target=np.array(Image.open(O/f'{k}_reference_silhouette.png').convert('L').resize((w,h),Image.Resampling.NEAREST))>127
        p=ann['regions'].get(str(rev[i]),{}).get(k)
        local=None
        if p:
            local=np.zeros((h,w),np.uint8);cv2.fillPoly(local,[np.rint(np.array(p)/scale).astype(np.int32)],1);local=local.astype(bool)
        out[k]=(c,bg,target,local)
    return out

def evalm(mesh,bgs):
    out={}
    for k,(c,bg,target,local) in bgs.items():
        h,w=bg.shape
        ind,z=lr.raster(lr.projection(mesh.vertices,c)[mesh.faces],w,h)
        vis=(ind>=0)&(z>=bg-1e-5)
        whole=(bg>-1e19)|(ind>=0)
        out[k]=(lr.iou(vis,local) if local is not None else None, lr.iou(whole,target),vis,whole)
    return out

def eligible(base,new,min_delta=.002):
    loc=[new[k][0]-base[k][0] for k in base if base[k][0] is not None]
    glob=[new[k][1]-base[k][1] for k in base]
    ret=[lr.iou(new[k][3],base[k][3]) for k in base]
    return min(loc)>=-1e-10 and np.mean(loc)>=min_delta and min(glob)>=-1e-10 and min(ret)>=.99, float(np.mean(loc)),float(min(ret))

def pairs(base, proposal,i):
    result=[]
    for j,other in parts.items():
        if j==i:continue
        if not (lr.overlaps(base.bounds,other.bounds) or lr.overlaps(proposal.bounds,other.bounds)):continue
        a=lr.contacts(base,other);b=lr.contacts(proposal,other)
        result.append([int(j),a,b])
    # exact zero/nonzero preservation and no count increases; this is not a volume/contact-force test.
    return result,all((a>0)==(b>0) and b<=a for _,a,b in result)

def search(i):
    old=parts[i];bg=masks_for(i,2);base=evalm(old,bg);trial=[]
    params=[]
    for s in [-.12,-.06,.06,.12]:
        for k in range(3):
            sh=np.zeros(3);sh[k]=s;params.append((np.ones(3),sh))
    for s in [.94,.97,1.03,1.06]:
        for k in range(3):
            sc=np.ones(3);sc[k]=s;params.append((sc,np.zeros(3)))
    for x,y in itertools.product([-.06,.06],repeat=2):
        for a,b in [(0,1),(0,2),(1,2)]:
            sh=np.zeros(3);sh[a]=x;sh[b]=y;params.append((np.ones(3),sh))
    for sc,sh in params:
        new=transformed(old,sc,sh);r=evalm(new,bg);ok,delta,ret=eligible(base,r)
        trial.append(dict(scale=sc.tolist(),shift=sh.tolist(),screen_ok=bool(ok),delta=delta,global_ret=ret,local={k:r[k][0] for k in r},whole={k:r[k][1] for k in r}))
    cands=sorted([x for x in trial if x['screen_ok']],key=lambda x:-x['delta'])
    checks=[];selected=None
    if cands:
        bg=masks_for(i,1);base_full=evalm(old,bg)
        for p in cands[:5]:
            new=transformed(old,np.array(p['scale']),np.array(p['shift']))
            rr=evalm(new,bg);ok,delta,ret=eligible(base_full,rr)
            ck=dict(params=p,full_ok=bool(ok),full_delta=delta,full_ret=ret,
                    full_before={k:base_full[k][:2] for k in rr},full_after={k:rr[k][:2] for k in rr})
            if ok:
                ps,passc=pairs(old,new,i);ck.update(pair_checks=ps,contacts_ok=passc)
                if passc:
                    selected=ck;parts[i]=new;break
            checks.append(ck)
    return dict(source_node=rev[i],name=doc['nodes'][i]['name'],baseline_half={k:base[k][:2] for k in base},trials=trial,checks=checks,selected=selected)

def lock_contacts(i):
    a=parts[i];lock=np.zeros(len(a.vertices),bool); neighbors=[]
    pa=lr.poly(a)
    for j,b in parts.items():
        if i==j or not lr.overlaps(a.bounds,b.bounds):continue
        c=vtk.vtkCollisionDetectionFilter();c.SetInputData(0,pa);c.SetInputData(1,lr.poly(b));c.SetMatrix(0,vtk.vtkMatrix4x4());c.SetMatrix(1,vtk.vtkMatrix4x4());c.SetBoxTolerance(0);c.SetCellTolerance(0);c.SetCollisionModeToAllContacts();c.Update()
        n=c.GetNumberOfContacts()
        if n:
            from vtk.util.numpy_support import vtk_to_numpy
            fi=vtk_to_numpy(c.GetContactCells(0)).ravel()
            lock[a.faces[fi].ravel()]=True
            neighbors.append((j,n))
    # Weld for consistent seams; a lock on one duplicated corner locks all coincident corners.
    _,inv=np.unique(np.round(a.vertices,7),axis=0,return_inverse=True)
    inv=np.asarray(inv).ravel();flag=np.zeros(inv.max()+1,bool);flag[inv[lock]]=True
    lock=flag[inv]
    # Use nearest distance from contact vertices, not mesh-space topology.
    from scipy.spatial import cKDTree
    if lock.any():d=cKDTree(a.vertices[lock]).query(a.vertices)[0]
    else:d=np.ones(len(a.vertices))
    return lock,d,neighbors

def search_locked(i):
    old=parts[i];lk,d,nb=lock_contacts(i);bg=masks_for(i,2);base=evalm(old,bg);trial=[]
    ctr=(old.bounds[0]+old.bounds[1])/2
    def make(sc,sh,band):
        w=np.clip(d/band,0,1);w=w*w*(3-2*w)
        v=old.vertices+w[:,None]*((old.vertices-ctr)*(sc-1)+sh)
        return trimesh.Trimesh(v,old.faces,process=False)
    for band in [.12,.3]:
        for kind in ['translate','scale']:
            for axis in range(3):
                for a in ([-.16,-.08,.08,.16] if kind=='translate' else [.90,.95,1.05,1.10]):
                    sc=np.ones(3);sh=np.zeros(3)
                    if kind=='translate':sh[axis]=a
                    else:sc[axis]=a
                    new=make(sc,sh,band);r=evalm(new,bg);ok,delta,ret=eligible(base,r)
                    trial.append(dict(scale=sc.tolist(),shift=sh.tolist(),band=band,screen_ok=bool(ok),delta=delta,global_ret=ret,local={k:r[k][0] for k in r},whole={k:r[k][1] for k in r}))
    checks=[];selected=None
    cands=sorted([x for x in trial if x['screen_ok']],key=lambda x:-x['delta'])
    if cands:
        bg=masks_for(i,1);base_full=evalm(old,bg)
        for p in cands[:8]:
            new=make(np.array(p['scale']),np.array(p['shift']),p['band'])
            rr=evalm(new,bg);ok,delta,ret=eligible(base_full,rr)
            area=old.area_faces>1e-10
            norm_ok=bool(np.all(new.area_faces[area]>1e-10) and np.all(np.einsum('ij,ij->i',new.face_normals[area],old.face_normals[area])>0))
            ck=dict(params=p,full_ok=bool(ok),normal_ok=norm_ok,full_delta=delta,full_ret=ret,
                    full_before={k:base_full[k][:2] for k in rr},full_after={k:rr[k][:2] for k in rr})
            if ok and norm_ok:
                ps,passc=pairs(old,new,i);ck.update(pair_checks=ps,contacts_ok=passc)
                if passc:
                    selected=ck;parts[i]=new;changes[i]=(old,new);break
            checks.append(ck)
    return dict(source_node=rev[i],name=doc['nodes'][i]['name'],locked_vertices=int(lk.sum()),total_vertices=len(lk),baseline_half={k:base[k][:2] for k in base},trials=trial,checks=checks,selected=selected)

def init(root):
    global O, cams, ann, rev, idx, doc, parts, changes
    O=root
    source=root/'source.glb'
    manifest=json.loads((root/'assembly_manifest.json').read_text())
    ann=json.loads((root/'annotations.json').read_text())
    cams={k:v['parameters'] for k,v in json.loads((root/'camera_recovered.json').read_text()).items()}
    rev=sorted(set(i for mod in manifest['modules'] for i in mod['source_indices']['nodes']))
    idx={v:i for i,v in enumerate(rev)}
    doc,acc=lr.load_glb(source)
    if len(doc['nodes'])!=len(rev):raise ValueError("source node inventory mismatch")
    world,_=lr.world_nodes(doc)
    parts={};changes={}
    for i,T in world.items():
        n=doc['nodes'][i]
        if 'mesh' not in n:continue
        if 'skin' in n:raise ValueError("skinned input unsupported")
        mesh=doc['meshes'][n['mesh']];vs=[];fs=[];off=0
        for p in mesh['primitives']:
            if p.get('mode',4)!=4 or p.get('extensions'):raise ValueError("unsupported primitive")
            v=acc(p['attributes']['POSITION']).astype(float).copy()
            for w,ta in zip(n.get('weights',mesh.get('weights',[0]*len(p.get('targets',[])))),p.get('targets',[])):
                if w and 'POSITION' in ta:v+=w*acc(ta['POSITION'])
            f=acc(p['indices']).ravel().astype(int).reshape(-1,3) if 'indices' in p else np.arange(len(v)).reshape(-1,3)
            if np.linalg.det(T[:3,:3])<0:f=f[:,::-1]
            vs.append(v@T[:3,:3].T+T[:3,3]);fs.append(f+off);off+=len(v)
        parts[i]=trimesh.Trimesh(np.vstack(vs),np.vstack(fs),process=False)
    return source

def run(root,out):
    source=init(root)
    out.mkdir(parents=True,exist_ok=True)
    wanted={325:"R_shoulder_main_shell",344:"R_chest_upper",296:"R_thigh_main_plate",283:"R_shin_outer_plate",269:"R_foot_shell"}
    baseline=parts.copy();rigid=[];locked=[]
    for n,name in wanted.items():
        if idx[n] not in parts or doc['nodes'][idx[n]].get('name')!=name:raise ValueError("unverified source node identity")
        rigid.append(search(idx[n]))
    # independent experiments from the identical baseline
    parts.clear();parts.update(baseline)
    for n in wanted:
        locked.append(search_locked(idx[n]))
    parts.clear();parts.update(baseline)
    with source.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    result={"status":"diagnostic_only","source_sha256":digest,"rigid":rigid,"locked":locked,
            "assembly_accepted":False,"visual_accepted":False,"limitations":["approximate historical visible-part annotations","static triangle contact counts, not clearance volume","no replacement geometry exported"]}
    (out/'report.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    return result

def fixture():
    a=trimesh.creation.box(extents=[1,1,1])
    b=trimesh.creation.box(extents=[1,1,1]);b.apply_translation([.8,0,0])
    c=b.copy();c.apply_translation([4,0,0])
    assert contacts(a,b)>0 and contacts(a,c)==0
    d=transformed(a,np.ones(3),np.zeros(3))
    assert np.array_equal(a.vertices,d.vertices)
    f=np.array([[[10.,10.,1.],[30.,10.,1.],[10.,30.,1.]]],dtype=np.float32)
    ids,z=raster(f,40,40)
    assert (ids>=0).sum()>0 and z[12,12]==1.
    print("Synthetic static contact, transform and depth-raster tests passed; no real model acceptance.")

if __name__=='__main__':
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True)
    s.add_parser('fixture')
    a=s.add_parser('run');a.add_argument('root',type=Path);a.add_argument('out',type=Path)
    a=p.parse_args()
    if a.cmd=='fixture':fixture()
    else:run(a.root,a.out)
