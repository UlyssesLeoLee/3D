"""Owner-only, hash-pinned split input recovery. No IDs or tokens in logs."""
import hashlib,json,os,re,sys,tempfile,zipfile
from pathlib import Path
from private_transfer import service,private,sha
from googleapiclient.http import MediaIoBaseDownload
def validate(m,expected):
    if m.get("sha256")!=expected or not re.fullmatch("[0-9a-f]{64}",expected):raise ValueError("archive hash")
    if not 0<m["bytes"]<=2*1024**3 or len(m["parts"]) not in range(1,65):raise ValueError("archive size")
    names=set()
    for p in m["parts"]:
        n=p["name"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+",n) or n in names or n in {".",".."}:raise ValueError("part name")
        names.add(n)
        if not 0<p["bytes"]<=100*1024**2 or not re.fullmatch("[0-9a-f]{64}",p["sha256"]):raise ValueError("part metadata")
    if sum(p["bytes"] for p in m["parts"])!=m["bytes"]:raise ValueError("part size sum")
def combine(m,folder,archive):
    with archive.open("wb") as out:
        for part in m["parts"]:
            p=folder/part["name"]
            if p.stat().st_size!=part["bytes"] or sha(p)!=part["sha256"]:raise ValueError("part integrity")
            with p.open("rb") as f:
                while chunk:=f.read(4*1024**2):out.write(chunk)
    if archive.stat().st_size!=m["bytes"] or sha(archive)!=m["sha256"]:raise ValueError("archive integrity")
def extract(archive,out):
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        if len(entries)>2000 or sum(e.file_size for e in entries)>2*1024**3:raise ValueError("zip limits")
        names=set()
        for e in entries:
            p=(out/e.filename).resolve()
            if not p.is_relative_to(out.resolve()) or p==out.resolve() or p in names or (e.external_attr>>16)&0o170000==0o120000:raise ValueError("unsafe zip")
            names.add(p)
        out.mkdir(parents=True,exist_ok=False);z.extractall(out)
def fetch(out):
    api=service();folder=os.environ["HA_INPUT_FOLDER_ID"];private(api,folder,True)
    private(api,os.environ["HA_OUTPUT_FOLDER_ID"],True)
    expected=os.environ["HA_INPUT_SHA256"].lower()
    manifest_expected=os.environ["HA_INPUT_MANIFEST_SHA256"].lower()
    rows=[];token=None
    while True:
        res=api.files().list(q="'"+folder+"' in parents and trashed = false",fields="nextPageToken,files(id,name)",pageToken=token,pageSize=100).execute()
        rows.extend(res.get("files",[]));token=res.get("nextPageToken")
        if len(rows)>1000:raise ValueError("input folder too large")
        if not token:break
    by={}
    for item in rows:by.setdefault(item["name"],[]).append(item["id"])
    def dl(name,p,checksum,size=None):
        if len(by.get(name,[]))!=1:raise ValueError("missing/duplicate file")
        fid=by[name][0];meta=private(api,fid)
        if folder not in meta.get("parents",[]) or meta.get("sha256Checksum")!=checksum:raise ValueError("metadata mismatch")
        if size is not None and int(meta["size"])!=size:raise ValueError("metadata size")
        if size is None and int(meta["size"])>65536:raise ValueError("manifest too large")
        with p.open("wb") as f:
            d=MediaIoBaseDownload(f,api.files().get_media(fileId=fid),chunksize=4*1024**2);done=False
            while not done:_,done=d.next_chunk()
        if sha(p)!=checksum or p.stat().st_size!=int(meta["size"]):raise ValueError("download mismatch")
    with tempfile.TemporaryDirectory() as t:
        t=Path(t);mp=t/"manifest.json"
        dl(os.environ.get("HA_INPUT_MANIFEST_NAME","V112_MANIFEST.json"),mp,manifest_expected)
        m=json.loads(mp.read_text());validate(m,expected)
        for part in m["parts"]:dl(part["name"],t/part["name"],part["sha256"],part["bytes"])
        a=t/"archive.zip";combine(m,t,a);extract(a,out)
    print("Private split archive verified and extracted.")
def fixture():
    with tempfile.TemporaryDirectory() as t:
        t=Path(t);a=t/"original.zip"
        with zipfile.ZipFile(a,"w") as z:z.writestr("test.txt","sculpt fixture")
        data=a.read_bytes();parts=[]
        for i,d in enumerate((data[:40],data[40:])):
            p=t/f"p{i}";p.write_bytes(d);parts.append(dict(name=p.name,bytes=len(d),sha256=sha(p)))
        m=dict(sha256=sha(a),bytes=len(data),parts=parts);validate(m,sha(a))
        combine(m,t,t/"joined.zip");extract(t/"joined.zip",t/"out")
        assert (t/"out/test.txt").read_text()=="sculpt fixture"
        (t/"p0").write_bytes(b"x"*40)
        try:combine(m,t,t/"bad.zip")
        except ValueError:pass
        else:raise AssertionError("tampered part accepted")
        b=t/"badpath.zip"
        with zipfile.ZipFile(b,"w") as z:z.writestr("../escape","bad")
        try:extract(b,t/"unsafe")
        except ValueError:pass
        else:raise AssertionError("unsafe zip accepted")
    print("Split integrity and unsafe archive fixtures passed.")
if __name__=="__main__":
    try:
        if sys.argv[1]=="fixture":fixture()
        else:fetch(Path(sys.argv[2]))
    except Exception as e:
        print("Split transfer blocked:",type(e).__name__,file=sys.stderr);sys.exit(1)
