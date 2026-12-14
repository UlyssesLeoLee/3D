"""V019 -> V020: hash-pinned static anime calibration and GLB round trip.
Fixture is synthetic and is never described as production art.
"""
import argparse, hashlib, json, struct
from pathlib import Path
import numpy as np

EXPECTED="098ecd7c67aa5d9a64216fce70759ef0fa97baf4d03ba6a168930530d282889f"
IDS=[0,1,6,7,8,9,10,11,12,52]
DT={5126:"<f4",5125:"<u4",5123:"<u2",5121:"u1"}
DIM={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    r=p.read_bytes()
    assert struct.unpack_from("<4sII",r)==(b"glTF",2,len(r))
    n,t=struct.unpack_from("<I4s",r,12); assert t==b"JSON"
    j=json.loads(r[20:20+n]); l,t=struct.unpack_from("<I4s",r,20+n)
    assert t==b"BIN\0" and 28+n+l==len(r)
    return j,bytearray(r[28+n:])
def write(p,j,b):
    b.extend(b"\0"*((-len(b))%4)); j["buffers"][0]["byteLength"]=len(b)
    s=json.dumps(j,separators=(",",":")).encode();s+=b" "*((-len(s))%4)
    p.write_bytes(struct.pack("<4sII",b"glTF",2,28+len(s)+len(b))+struct.pack("<I4s",len(s),b"JSON")+s+struct.pack("<I4s",len(b),b"BIN\0")+b)
def arr(j,b,i):
    a=j["accessors"][i];v=j["bufferViews"][a["bufferView"]]
    assert "byteStride" not in v and "sparse" not in a and v["buffer"]==0
    return np.ndarray((a["count"],DIM[a["type"]]),dtype=DT[a["componentType"]],buffer=b,offset=v.get("byteOffset",0)+a.get("byteOffset",0)).copy()
def acc(j,b,a,t):
    a=np.ascontiguousarray(a,dtype="<u4" if t=="SCALAR" else "<f4")
    b.extend(b"\0"*((-len(b))%4));o=len(b);b.extend(a.tobytes())
    v=len(j["bufferViews"]);j["bufferViews"].append(dict(buffer=0,byteOffset=o,byteLength=a.nbytes,target=34963 if t=="SCALAR" else 34962))
    d=dict(bufferView=v,componentType=5125 if t=="SCALAR" else 5126,count=len(a),type=t)
    if t=="VEC3":d.update(min=a.min(0).tolist(),max=a.max(0).tolist())
    j["accessors"].append(d);return len(j["accessors"])-1
def geom(j,b,i):
    pr=j["meshes"][i]["primitives"][0]
    return pr,arr(j,b,pr["attributes"]["POSITION"]),arr(j,b,pr["attributes"]["NORMAL"]),arr(j,b,pr["indices"]).reshape(-1,3)
def cross(p,f):return np.cross(p[f[:,1]]-p[f[:,0]],p[f[:,2]]-p[f[:,0]])
def normal(p):return p/np.maximum(np.linalg.norm(p,axis=1,keepdims=True),1e-12)
def linear(x):
    x=np.asarray(x)/255.;return np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)
def warp(p,s):
    x,y,z=p.T;q=p.copy();front=np.clip((z-.065)/.045,0,1);front=front**2*(3-2*front)
    for cx,cy in [(-.052,1.685),(.001,1.698)]:
        g=np.exp(-((x-cx)/.029)**4-((y-cy)/.027)**4)*front
        q[:,0]+=s*g*.12*(x-cx);q[:,1]+=s*g*.22*(y-cy)
    g=np.exp(-((x+.002)/.016)**4-((y-1.659)/.018)**4)*front;q[:,2]-=s*.0025*g
    return q
def active(j):
    found=[];seen=set()
    def visit(i):
        assert i not in seen;seen.add(i);n=j["nodes"][i]
        assert not any(k in n for k in ("matrix","translation","rotation","scale","skin","weights"))
        if "mesh" in n:found.append(n["mesh"])
        for k in n.get("children",[]):visit(k)
    for i in j["scenes"][j.get("scene",0)]["nodes"]:visit(i)
    assert len(found)==len(set(found))==len(j["meshes"])
    return found
def audit_glb(j,b):
    tri=bad=0
    for i in active(j):
        assert len(j["meshes"][i]["primitives"])==1
        pr,p,n,f=geom(j,b,i)
        assert np.isfinite(p).all() and np.isfinite(n).all() and f.min()>=0 and f.max()<len(p)
        tri+=len(f);bad+=int((np.linalg.norm(cross(p,f),axis=1)<=1e-12).sum())
    return tri,bad
def fixture(p):
    # A small non-art GLB with dense planar samples across the deformation field.
    j=dict(asset={"version":"2.0","generator":"synthetic CI fixture"},scene=0,scenes=[{"nodes":list(range(53))}],nodes=[],meshes=[],materials=[],buffers=[{"byteLength":0}],bufferViews=[],accessors=[])
    b=bytearray()
    for i in range(29):
        j["materials"].append(dict(name="Fixture material "+str(i),pbrMetallicRoughness={"baseColorFactor":[.35,.4,.7,1]},extensions={"VRMC_materials_mtoon":{"specVersion":"1.0","shadeColorFactor":[.2,.2,.4]}}))
    j["extensionsUsed"]=["VRMC_materials_mtoon"]
    for i in range(53):
        x,y=np.meshgrid(np.linspace(-.085,.07,32),np.linspace(1.60,1.77,32))
        if i in IDS:z=.12-.6*(x+.01)**2-1.3*(y-1.685)**2-i*.00003
        else:x=x*.1+.25+i*.002;y=y*.3+.1;z=np.full_like(x,.04)
        P=np.stack([x.ravel(),y.ravel(),z.ravel()],axis=1)
        N=np.tile([0,0,1.],(len(P),1));F=[]
        for a in range(31):
            for c in range(31):
                k=a*32+c;F.extend([[k,k+1,k+32],[k+1,k+33,k+32]])
        name="Character | Skin fixture" if i==1 else "Fixture "+str(i)
        j["nodes"].append({"mesh":i});j["meshes"].append(dict(name=name,primitives=[dict(attributes={"POSITION":acc(j,b,P,"VEC3"),"NORMAL":acc(j,b,N,"VEC3")},indices=acc(j,b,np.asarray(F).ravel(),"SCALAR"),material=i%29)]))
    write(p,j,b)
def build(src,out,synthetic=False):
    h=digest(src)
    if not synthetic:assert h==EXPECTED,"Unexpected V019 source SHA256"
    assert src.resolve()!=out.resolve()
    j,b=read(src);assert j["meshes"][1]["name"].startswith("Character | Skin")
    before=audit_glb(j,b);assert before[1]==0
    tests=[]
    for s in (1,.75,.5,.25,0):
        flips=bad=0
        for i in IDS:
            _,p,n,f=geom(j,b,i);a=cross(p,f);c=cross(warp(p,s),f)
            flips+=int(((a*c).sum(1)<=0).sum());bad+=int((np.linalg.norm(c,axis=1)<=1e-12).sum())
        tests.append(dict(strength=s,flips=flips,degenerate=bad))
        if flips==bad==0:break
    assert s>0,"No safe nonzero deformation"
    for i in IDS:
        pr,p,n,f=geom(j,b,i);q=warp(p,s);eps=.0001
        J=np.stack([(warp(p+np.eye(3)[k]*eps,s)-warp(p-np.eye(3)[k]*eps,s))/(2*eps) for k in range(3)],-1)
        assert np.linalg.det(J).min()>0
        nn=normal(np.linalg.solve(J.transpose(0,2,1),n[...,None])[...,0])
        pr["attributes"]["POSITION"]=acc(j,b,q,"VEC3");pr["attributes"]["NORMAL"]=acc(j,b,nn,"VEC3")
    pr,p,n,f=geom(j,b,1);x,y,z=p.T;C=np.tile(linear([253,188,164]),(len(p),1))
    front=np.clip((z-.07)/.035,0,1);front=front**2*(3-2*front)
    u=(x+.008)*.946+(y-1.637)*.324;v=-(x+.008)*.324+(y-1.637)*.946
    def blend(mask,col):
        nonlocal C
        a=np.clip(mask,0,1)[:,None];C=C*(1-a)+linear(col)*a
    blend(np.clip((1-(u/.021)**2-(v/.0085)**2)*9,0,1)*front,[221,112,105])
    blend(np.clip((1-(u/.020)**2-((v-.001)/.0020)**2)*6,0,1)*front,[105,46,55])
    blend(np.clip((1-(u/.010)**2-((v+.0038)/.0018)**2)*5,0,1)*front,[255,189,166])
    for cx,cy in [(-.050,1.658),(.026,1.675)]:
        blend(.30*np.exp(-((x-cx)/.015)**4-((y-cy)/.0055)**4)*front,[242,124,115])
    pr["attributes"]["COLOR_0"]=acc(j,b,C,"VEC3");pr["attributes"].pop("TEXCOORD_0",None)
    m=j["materials"][1];m["pbrMetallicRoughness"].pop("baseColorTexture",None)
    m["pbrMetallicRoughness"].update(baseColorFactor=[1,1,1,1],roughnessFactor=.94)
    mt=m["extensions"]["VRMC_materials_mtoon"];mt.update(shadeColorFactor=[.90,.80,.77],shadingToonyFactor=.96,shadingShiftFactor=-.06);mt.pop("shadeMultiplyTexture",None)
    for i,rgb,k in [(2,[13,18,55],.62),(3,[74,105,220],.62),(4,[17,24,65],.62),(5,[36,54,144],.62),(8,[20,17,35],.62),(9,[20,17,35],.62),(10,[28,25,58],.62),(19,[53,78,170],.55)]:
        m=j["materials"][i];v=linear(rgb);m["pbrMetallicRoughness"]["baseColorFactor"]=[*v.tolist(),1];m["extensions"]["VRMC_materials_mtoon"]["shadeColorFactor"]=(v*k).tolist()
    j["asset"]["generator"]="Duche V020 cloud anime graphic"
    write(out,j,b);j2,b2=read(out);after=audit_glb(j2,b2)
    assert after==before and digest(src)==h
    report=dict(source_sha256=h,sha256=digest(out),triangles=after[0],degenerate=after[1],face_trials=tests,accepted_strength=s,source_preserved=True,mode="SYNTHETIC_FIXTURE" if synthetic else "REAL_V019",art_acceptance="NOT_PASSED",scope="V020 face and materials only; no car, pose or collision acceptance")
    out.with_suffix(".json").write_text(json.dumps(report,indent=2))
    print("Geometry round trip passed; mode:",report["mode"],"strength:",s)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("source",type=Path);a.add_argument("output",type=Path);a.add_argument("--fixture",action="store_true");q=a.parse_args()
    if q.fixture:fixture(q.source)
    build(q.source,q.output,q.fixture)
