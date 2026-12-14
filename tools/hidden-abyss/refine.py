"""Hash-pinned private Requiem refinement. No private data is committed."""
import hashlib,json,struct,os,sys
from pathlib import Path
import numpy as np
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload,MediaFileUpload
EXPECTED="ec8b83366028341f3bc7f826c165e6e35fe54edf8dba83bdc2416cc5a1873948"
NAME="Hidden_Abyss_JiuXiao_Requiem_staging.glb"
def sha(p):
    with open(p,"rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def api():
    c=Credentials.from_authorized_user_info(json.loads(os.environ["TOON_DRIVE_AUTHORIZED_USER_JSON"]),scopes=["https://www.googleapis.com/auth/drive"])
    if not c.valid:c.refresh(Request())
    return build("drive","v3",credentials=c,cache_discovery=False)
def private(a,fid):
    m=a.files().get(fileId=fid,fields="id,name,mimeType,size,sha256Checksum,shared,trashed,parents,permissions(type,role)").execute()
    assert not m.get("trashed") and m.get("shared") is False
    assert m.get("permissions") and all(p["type"]=="user" and p["role"]=="owner" for p in m["permissions"])
    return m
def fetch():
    a=api(); r=a.files().list(q="trashed = false and name = '"+NAME+"'",fields="nextPageToken,files(id,sha256Checksum)",pageSize=100).execute()
    assert not r.get("nextPageToken")
    ids=[f["id"] for f in r.get("files",[]) if f.get("sha256Checksum")==EXPECTED];assert len(ids)==1
    m=private(a,ids[0]);assert len(m["parents"])==1;parent=m["parents"][0]
    assert private(a,parent)["mimeType"]=="application/vnd.google-apps.folder"
    with open("private-input.glb","wb") as f:
        dl=MediaIoBaseDownload(f,a.files().get_media(fileId=ids[0]),chunksize=8*1024*1024);done=False
        while not done:_,done=dl.next_chunk()
    assert sha("private-input.glb")==EXPECTED and Path("private-input.glb").stat().st_size==int(m["size"])
    Path("private-parent.txt").write_text(parent)
    print("Private source downloaded and SHA256 verified.")
def read(p):
    with open(p,"rb") as f:
        magic,v,total=struct.unpack("<4sII",f.read(12));assert (magic,v,total)==(b"glTF",2,Path(p).stat().st_size)
        n,t=struct.unpack("<I4s",f.read(8));assert t==b"JSON";d=json.loads(f.read(n))
        n,t=struct.unpack("<I4s",f.read(8));assert t==b"BIN\\0";b=bytearray(f.read(n))
    return d,b
def refine():
    assert sha("private-input.glb")==EXPECTED
    d,b=read("private-input.glb");orig=bytes(b)
    def acc(i):
        x=d["accessors"][i];v=d["bufferViews"][x["bufferView"]];k={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}[x["type"]];dt=np.dtype({5126:"<f4",5125:"<u4",5123:"<u2",5121:"u1"}[x["componentType"]])
        assert "sparse" not in x and v.get("buffer",0)==0
        return np.ndarray((x["count"],k),dtype=dt,buffer=b,offset=v.get("byteOffset",0)+x.get("byteOffset",0),strides=(v.get("byteStride",k*dt.itemsize),dt.itemsize)).copy()
    def add_color(c):
        c=np.ascontiguousarray(c,dtype="<f4");b.extend(b"\\0"*((-len(b))%4));off=len(b);b.extend(c.tobytes());d["bufferViews"].append(dict(buffer=0,byteOffset=off,byteLength=c.nbytes,target=34962));d["accessors"].append(dict(bufferView=len(d["bufferViews"])-1,componentType=5126,count=len(c),type="VEC4"));return len(d["accessors"])-1
    edits=[]
    for n in d["nodes"]:
        name=n.get("name","")
        if not name.startswith("LASER | axial layer "):continue
        k=int(name.rsplit(" ",1)[1]);assert 0<=k<5
        for p in d["meshes"][n["mesh"]]["primitives"]:
            v=acc(p["attributes"]["POSITION"]);z=v[:,2];t=np.clip((z-z.min())/max(np.ptp(z),1e-6),0,1)
            # Smooth onset and terminal fading, longitudinal pearl-to-crimson tint.
            onset=np.clip(t/.045,0,1);onset=onset*onset*(3-2*onset)
            end=np.clip((1-t)/.20,0,1);end=end*end*(3-2*end)
            pulse=.91+.09*np.cos(2*np.pi*(3.5*t+k*.13))
            c=np.ones((len(v),4));c[:,1]=1-.16*t if k>=2 else 1-.045*t;c[:,2]=1-.22*t if k>=2 else 1-.08*t
            c[:,3]=(.08+.92*onset)*end*pulse
            p["attributes"]["COLOR_0"]=add_color(c)
            # Unique material per axial shell, preserving shared existing material.
            import copy
            m=copy.deepcopy(d["materials"][p["material"]]);m["name"]="Requiem refined axial shell "+str(k);m["alphaMode"]="BLEND";m["doubleSided"]=True
            colors=[(1,.97,.85,.98),(1,.83,.48,.73),(.95,.065,.13,.46),(.8,.025,.09,.16),(.9,.08,.16,.055)]
            power=[6.5,3.8,2.3,1.0,.42]
            m["pbrMetallicRoughness"]["baseColorFactor"]=list(colors[k]);m["pbrMetallicRoughness"]["metallicFactor"]=0;m["emissiveFactor"]=list(colors[k][:3]);m.setdefault("extensions",{}).setdefault("KHR_materials_emissive_strength",{})["emissiveStrength"]=power[k]
            d["materials"].append(m);p["material"]=len(d["materials"])-1;edits.append({"node":name,"vertices":len(v)})
    assert len(edits)==5 and b[:len(orig)]==orig
    # Temper peripheral illumination to preserve contrast and character readability.
    palette={"Talisman | Imperial gold":([1,.68,.32],1.65),"Pearlescent ivory qi":([.82,.88,.91],.75),"Heavenly core | white gold":([1,.96,.83],4.4),"Cinnabar seal":([.97,.075,.19],1.65),"Crimson translucent aura":([.92,.08,.19],.72)}
    for m in d["materials"]:
        if m.get("name") in palette:
            c,power=palette[m["name"]];m["emissiveFactor"]=c;m["pbrMetallicRoughness"]["baseColorFactor"][:3]=c;m.setdefault("extensions",{}).setdefault("KHR_materials_emissive_strength",{})["emissiveStrength"]=power
    a=d["animations"][0]
    for s in a["samplers"]:
        t=acc(s["input"]).ravel();v=acc(s["output"]);assert len(t)==len(v) and np.all(np.diff(t)>0) and np.isfinite(v).all()
    for ch in a["channels"]:
        if ch["target"]["path"]=="rotation":assert np.max(abs(np.linalg.norm(acc(a["samplers"][ch["sampler"]]["output"]),axis=1)-1))<1e-4
    assert not any("sword" in n.get("name","").lower() or "blade" in n.get("name","").lower() for n in d["nodes"] if n.get("name","").startswith(("LASER |","OPTICAL |","CHARGE |","LOTUS |","RUYI |")))
    d["extras"]["refinement"]="Axial vertex-color gradients, five independently tuned optical shells, restrained palette. Art acceptance pending."
    b.extend(b"\\0"*((-len(b))%4));d["buffers"][0]["byteLength"]=len(b);j=json.dumps(d,separators=(",",":"),ensure_ascii=False).encode();j+=b" "*((-len(j))%4)
    folder=Path("private-output");folder.mkdir(exist_ok=True);out=folder/"Hidden_Abyss_JiuXiao_Requiem_refined.glb"
    with out.open("wb") as f:
        f.write(struct.pack("<4sII",b"glTF",2,12+8+len(j)+8+len(b)));f.write(struct.pack("<I4s",len(j),b"JSON"));f.write(j);f.write(struct.pack("<I4s",len(b),b"BIN\\0"));f.write(b)
    dd,bb=read(out);assert len(dd["animations"][0]["channels"])==len(a["channels"]) and bytes(bb[:len(orig)])==orig
    (folder/"audit.json").write_text(json.dumps({"status":"NUMERICAL_CANDIDATE_NOT_ART_ACCEPTED","source_sha256":EXPECTED,"output_sha256":sha(out),"animation_channels":len(a["channels"]),"beam_shells":edits,"original_binary_preserved":True,"limitations":["Vertex colors modulate base color, not emissive texture in standard glTF","No independent art acceptance or collision check"]},indent=2))
    print("GLB refinement and binary round-trip verified.")
def publish():
    a=api();parent=Path("private-parent.txt").read_text();private(a,parent);folder=Path("private-output")
    files=sorted(folder.glob("*"));assert any(p.suffix==".glb" for p in files) and len([p for p in files if p.suffix==".png"])>=5 and (folder/"audit.json").is_file()
    for p in files:
        if not p.is_file():continue
        r=a.files().create(body={"name":os.environ["GITHUB_RUN_ID"]+"_"+p.name,"parents":[parent]},media_body=MediaFileUpload(str(p),resumable=True),fields="id").execute()
        m=private(a,r["id"]);assert m["sha256Checksum"]==sha(p) and int(m["size"])==p.stat().st_size and parent in m["parents"]
    print("Private GLB and renders uploaded with SHA256 verification.")
if __name__=="__main__":
    try:{"fetch":fetch,"refine":refine,"publish":publish}[sys.argv[1]]()
    except Exception as e:
        print("Requiem pipeline blocked:",type(e).__name__,file=sys.stderr);sys.exit(1)
