"""Retiming and pose refinement of the privately fetched Requiem GLB."""
import copy,json,struct
from pathlib import Path
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation as R,Slerp
from refine import read,sha
folder=Path("private-output"); path=folder/"Hidden_Abyss_JiuXiao_Requiem_refined.glb"
d,b=read(path); original=bytes(b); n=d["nodes"]; a=d["animations"][0]; old=copy.deepcopy(a)
a["channels"]=[];a["samplers"]=[];a["name"]="Requiem | Jo Ha Kyu"
def acc(i):
    x=d["accessors"][i];v=d["bufferViews"][x["bufferView"]];k={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}[x["type"]]
    assert x["componentType"]==5126 and "sparse" not in x
    return np.ndarray((x["count"],k),dtype="<f4",buffer=b,offset=v.get("byteOffset",0)+x.get("byteOffset",0),strides=(v.get("byteStride",4*k),4)).copy()
def add(v,typ):
    v=np.ascontiguousarray(v,dtype="<f4");b.extend(b"\0"*((-len(b))%4));off=len(b);b.extend(v.tobytes())
    d["bufferViews"].append(dict(buffer=0,byteOffset=off,byteLength=v.nbytes))
    x=dict(bufferView=len(d["bufferViews"])-1,componentType=5126,count=len(v),type=typ)
    if typ=="SCALAR":x.update(min=[float(v.min())],max=[float(v.max())])
    d["accessors"].append(x);return len(d["accessors"])-1
tracks={}
def track(i,p,t,v):
    t=np.asarray(t,dtype="f4");v=np.asarray(v,dtype="f4")
    assert np.all(np.diff(t)>0) and np.isfinite(v).all()
    if p=="rotation":
        v/=np.linalg.norm(v,axis=1)[:,None]
        for j in range(1,len(v)):
            if np.dot(v[j-1],v[j])<0:v[j]*=-1
    s=len(a["samplers"]);a["samplers"].append(dict(input=add(t,"SCALAR"),output=add(v,"VEC4" if p=="rotation" else "VEC3"),interpolation="LINEAR"))
    a["channels"].append(dict(sampler=s,target=dict(node=i,path=p)));n[i][p]=v[0].tolist();tracks[i,p]=(t,v)
ids={x.get("name"):i for i,x in enumerate(n)}
T=np.array([0,.65,1.5,2.3,2.65,3.65,4.15,4.8,5.55,6.4,6.625,6.75,6.88,7.6,8.4,9.5,10.7,12])
tt=np.unique(np.round(np.r_[np.linspace(0,12,721),T],6))
def rot(name,x,z):
    v=np.column_stack([x,np.zeros(len(T)),z]);track(ids[name],"rotation",tt,R.from_euler("xyz",PchipInterpolator(T,v,axis=0)(tt),degrees=True).as_quat())
rot("Hero | pain resolve recoil",[0,11,18,21,12,-23,-9,10,1,-8,-8,18,11,-1,7,17,11,0],[0,5,8,10,4,-12,8,5,-6,-4,-4,8,5,0,-5,-8,-4,0])
rot("Head | shame resolve exhaustion",[0,16,28,32,16,-28,-10,17,5,-9,-9,6,4,0,15,30,19,0],[0,4,8,10,3,-7,6,4,0,0,0,1,0,-3,-7,-4,0,0])
rot("Arm -1 | restrained struggle",[0,-15,-36,-39,-25,18,4,-14,-15,-10,-10,12,8,0,7,18,10,0],[0,13,29,34,16,-72,-56,-24,-36,-52,-52,-70,-63,-48,-21,8,4,0])
rot("Arm 1 | restrained struggle",[0,-9,-19,-25,-16,-24,-17,-34,-49,-57,-57,-27,-34,-32,-14,8,4,0],[0,-9,-18,-24,-10,76,46,19,35,50,50,73,63,44,19,-9,-4,0])
y=np.array([0,-.22,-.52,-.65,-.2,1.6,1.8,1.55,2,2.35,2.35,1.98,1.85,1.65,1.05,.05,-.12,0])+12
z=[0,0,.12,.2,.08,-.25,-.05,0,.1,.18,.18,-.95,-1.08,-.45,-.25,0,0,0]
track(ids["Hero | pain resolve recoil"],"translation",tt,PchipInterpolator(T,np.column_stack([np.zeros(len(T)),y,z]),axis=0)(tt))
ot=[0,.35,1,2.4,3.2,4.4,5.1,5.95,6.12,6.35,7.45,7.9,8.1,9.6,10.8,12];nt=[0,1.5,2.35,3.1,3.65,4.85,5.75,6.625,6.75,6.88,7.65,8.05,8.2,10,11,12]
for ch in old["channels"]:
    i,p=ch["target"]["node"],ch["target"]["path"];name=n[i].get("name","");s=old["samplers"][ch["sampler"]]
    if (i,p) in tracks or name.startswith("CAM |"):continue
    t=np.interp(acc(s["input"]).ravel(),ot,nt);v=acc(s["output"])
    if p=="scale" and name.startswith(("Qi mote","RUYI |","CHARGE |")):v=np.maximum(v*(.52 if name.startswith("Qi mote") else .72),.0001)
    track(i,p,t,v)
shots=[(0,2.3,[8,17,24],[0,17,1]),(2.3,3.65,[-21,12,39],[0,13,0]),(3.65,4.8,[15,8,43],[0,13,0]),(4.8,6.625,[-8,17,29],[0,16,3]),(6.625,8.15,[37,18,35],[0,15,14]),(8.15,12,[17,13,40],[0,12,0])]
ct=[];cp=[];cq=[]
for start,end,p,target in shots:
    for t,s in [(start,1),(end-.001 if end<12 else end,.94)]:
        pos=np.array(target)+(np.array(p)-target)*s;z=pos-target;z=z/np.linalg.norm(z);x=np.cross([0,1,0],z);x=x/np.linalg.norm(x)
        ct.append(t);cp.append(pos);cq.append(R.from_matrix(np.column_stack([x,np.cross(z,x),z])).as_quat())
track(ids["CAM | cinematic tracking"],"translation",ct,cp);track(ids["CAM | cinematic tracking"],"rotation",ct,cq)
assert len(tracks)==len(a["channels"]) and bytes(b[:len(original)])==original
assert len(a["channels"])==len(old["channels"])
def save(p,doc,buf):
    doc["buffers"][0]["byteLength"]=len(buf);j=json.dumps(doc,separators=(",",":"),ensure_ascii=False).encode();j+=b" "*((-len(j))%4)
    p.write_bytes(struct.pack("<4sII",b"glTF",2,28+len(j)+len(buf))+struct.pack("<I4s",len(j),b"JSON")+j+struct.pack("<I4s",len(buf),b"BIN\0")+buf)
def at(i,p,t):
    ts,v=tracks[i,p];t=np.clip(t,ts[0],ts[-1])
    return Slerp(ts,R.from_quat(v))([t]).as_quat()[0] if p=="rotation" else np.array([np.interp(t,ts,v[:,j]) for j in range(v.shape[1])])
metrics={}
for name in ["Hero | pain resolve recoil","Head | shame resolve exhaustion","Arm -1 | restrained struggle","Arm 1 | restrained struggle"]:
    r=R.from_quat([at(ids[name],"rotation",t) for t in [2.3,3.65,6.4,6.625,6.75]])
    metrics[name]={"open_deg":float(np.rad2deg((r[0].inv()*r[1]).magnitude())),"hold_deg":float(np.rad2deg((r[2].inv()*r[3]).magnitude())),"release_deg":float(np.rad2deg((r[3].inv()*r[4]).magnitude()))}
assert all(v["hold_deg"]<.001 for v in metrics.values())
d["extras"]["direction_pass"]={"status":"DIAGNOSTIC_NOT_ART_ACCEPTED","hold_seconds":.225,"shots":shots}
out=folder/"Hidden_Abyss_Requiem_Direction_CI.glb";save(out,d,b)
dd,bb=read(out);assert len(dd["animations"][0]["channels"])==len(tracks) and bytes(bb[:len(original)])==original
audit=json.loads((folder/"audit.json").read_text());audit.update(status="DIAGNOSTIC_NOT_ART_ACCEPTED",output_sha256=sha(out),hold_seconds=.225,pose_metrics=metrics,animation_channels=len(tracks),limitations=["Rigid arm groups; not a verified skeletal rig","Collision and independent AAA visual acceptance pending","CI render is diagnostic"])
(folder/"audit.json").write_text(json.dumps(audit,indent=2));path.unlink()
snaps=Path("private-snapshots");snaps.mkdir(exist_ok=True)
for t in [1.5,3.65,6.5,6.9,9.5]:
    snap=copy.deepcopy(d)
    for i,p in tracks:snap["nodes"][i][p]=at(i,p,t).tolist()
    snap.pop("animations");save(snaps/("frame_%s.glb"%t),snap,b)
print("Direction GLB and five exact-time snapshots verified.")
