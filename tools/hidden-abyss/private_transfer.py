"""Owner-only Google Drive transfer; never print IDs or credentials."""
import hashlib,json,os,sys,zipfile,tempfile
from pathlib import Path
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload,MediaFileUpload

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def service():
    creds=Credentials.from_authorized_user_info(json.loads(os.environ["HA_DRIVE_AUTHORIZED_USER_JSON"]),scopes=["https://www.googleapis.com/auth/drive"])
    if not creds.valid:creds.refresh(Request())
    return build("drive","v3",credentials=creds,cache_discovery=False)
def private(api,fid,folder=False):
    m=api.files().get(fileId=fid,fields="id,mimeType,sha256Checksum,size,shared,trashed,parents,permissions(type,role)").execute()
    if m.get("trashed") or m.get("shared") is not False or not m.get("permissions") or not all(p["type"]=="user" and p["role"]=="owner" for p in m["permissions"]):raise ValueError("not owner-only")
    if folder and m["mimeType"]!="application/vnd.google-apps.folder":raise ValueError("not a folder")
    return m
def fetch(api,root):
    fid=os.environ["HA_INPUT_FILE_ID"];expected=os.environ["HA_INPUT_SHA256"].lower()
    m=private(api,fid);private(api,os.environ["HA_OUTPUT_FOLDER_ID"],True)
    if len(expected)!=64 or m.get("sha256Checksum")!=expected:raise ValueError("hash mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"input.zip"
        with p.open("wb") as f:
            dl=MediaIoBaseDownload(f,api.files().get_media(fileId=fid),chunksize=4*1024*1024);done=False
            while not done:_,done=dl.next_chunk()
        if sha(p)!=expected or p.stat().st_size!=int(m["size"]):raise ValueError("download mismatch")
        root.mkdir(parents=True,exist_ok=False)
        with zipfile.ZipFile(p) as z:
            if sum(x.file_size for x in z.infolist())>2*1024**3:raise ValueError("bundle too large")
            for x in z.infolist():
                if not (root/x.filename).resolve().is_relative_to(root.resolve()) or (x.external_attr>>16)&0o170000==0o120000:raise ValueError("unsafe zip")
            z.extractall(root)
    print("Private input verified.")
def publish(api,root):
    parent=os.environ["HA_OUTPUT_FOLDER_ID"];private(api,parent,True)
    run=os.environ.get("GITHUB_RUN_ID","local")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    files=sorted(x for x in root.iterdir() if x.is_file() and x.suffix in {".glb",".png",".json",".exr"})
    if not any(x.name=="report.json" for x in files):raise ValueError("no report")
    for p in files:
        r=api.files().create(body={"name":run+"_"+p.name,"parents":[parent]},media_body=MediaFileUpload(str(p),resumable=True),fields="id").execute()
        m=private(api,r["id"])
        if m.get("sha256Checksum")!=sha(p) or parent not in m.get("parents",[]):raise ValueError("upload verification failed")
    print("Private diagnostics verified:",len(files))
if __name__=="__main__":
    try:
        api=service();mode=sys.argv[1];path=Path(sys.argv[2])
        if mode=="fetch":fetch(api,path)
        elif mode=="publish":publish(api,path)
        else:raise ValueError("mode")
    except Exception as e:
        print("Private transfer blocked:",type(e).__name__,file=sys.stderr);sys.exit(1)
