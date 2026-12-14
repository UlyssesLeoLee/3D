"""Private Drive transfer for a public GitHub repository. Never log tokens or file IDs."""
import argparse,hashlib,io,json,os,sys
from pathlib import Path
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload,MediaFileUpload
from production import EXPECTED

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def service():
    info=json.loads(os.environ["TOON_DRIVE_AUTHORIZED_USER_JSON"])
    creds=Credentials.from_authorized_user_info(info,scopes=["https://www.googleapis.com/auth/drive"])
    if not creds.valid:creds.refresh(Request())
    return build("drive","v3",credentials=creds,cache_discovery=False)
def private(api,file_id,folder=False):
    meta=api.files().get(fileId=file_id,fields="id,mimeType,sha256Checksum,size,shared,trashed,parents,permissions(type,role)").execute()
    assert not meta.get("trashed") and meta.get("shared") is False
    perms=meta.get("permissions") or []
    assert perms and all(p.get("type")=="user" and p.get("role")=="owner" for p in perms)
    if folder:assert meta["mimeType"]=="application/vnd.google-apps.folder"
    return meta
def fetch(api,source):
    fid=os.environ["TOON_SOURCE_FILE_ID"]
    m=private(api,fid);assert m.get("sha256Checksum")==EXPECTED
    with source.open("wb") as f:
        dl=MediaIoBaseDownload(f,api.files().get_media(fileId=fid),chunksize=4*1024*1024);done=False
        while not done:_,done=dl.next_chunk()
    assert sha(source)==EXPECTED and source.stat().st_size==int(m["size"])
    print("Private source downloaded and SHA256 verified.")
def publish(api,folder):
    parent=os.environ["TOON_OUTPUT_FOLDER_ID"];private(api,parent,True)
    run=os.environ.get("GITHUB_RUN_ID","manual")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    files=sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in (".glb",".json",".jpg",".zip"))
    assert any(p.suffix==".glb" for p in files) and any(p.suffix==".jpg" for p in files)
    for p in files:
        result=api.files().create(body={"name":run+"_"+p.name,"parents":[parent]},media_body=MediaFileUpload(str(p),resumable=True),fields="id,sha256Checksum,size").execute()
        m=private(api,result["id"])
        assert m.get("sha256Checksum")==sha(p) and int(m["size"])==p.stat().st_size and parent in m.get("parents",[])
    print("Private output files uploaded and SHA256 verified:",len(files))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["fetch","publish"]);p.add_argument("path",type=Path);a=p.parse_args()
    try:
        api=service()
        if a.mode=="fetch":fetch(api,a.path)
        else:publish(api,a.path)
    except Exception as e:
        print("Private Drive transfer blocked:",type(e).__name__,file=sys.stderr)
        sys.exit(1)
