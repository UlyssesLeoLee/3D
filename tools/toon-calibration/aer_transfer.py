"""Private reference bundle transfer. Reuse the existing OAuth credentials without exposing tokens."""
import argparse, os, sys
from pathlib import Path
from googleapiclient.http import MediaIoBaseDownload,MediaFileUpload
from drive_transfer import service,private,sha

def fetch(api,env,path):
    fid=os.environ[env];meta=private(api,fid)
    with path.open("wb") as f:
        dl=MediaIoBaseDownload(f,api.files().get_media(fileId=fid));done=False
        while not done:_,done=dl.next_chunk()
    assert meta.get("sha256Checksum")==sha(path) and int(meta["size"])==path.stat().st_size

def publish(api,folder):
    parent=os.environ["TOON_OUTPUT_FOLDER_ID"];private(api,parent,True)
    files=sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in (".glb",".json",".jpg",".zip"))
    assert any(p.name=="aer_audit.json" for p in files)
    prefix=os.environ.get("GITHUB_RUN_ID","manual")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","1")+"_"
    for p in files:
        r=api.files().create(body={"name":prefix+p.name,"parents":[parent]},media_body=MediaFileUpload(str(p),resumable=True),fields="id").execute()
        m=private(api,r["id"]);assert m.get("sha256Checksum")==sha(p) and int(m["size"])==p.stat().st_size and parent in m.get("parents",[])
    print("Private AER diagnostic files verified:",len(files))

if __name__=="__main__":
    try:
        api=service()
        if sys.argv[1]=="fetch":
            fetch(api,"TOON_REFERENCE_FILE_ID",Path("reference.png"))
            fetch(api,"TOON_ANCHOR_MANIFEST_FILE_ID",Path("anchors.json"))
        elif sys.argv[1]=="publish":publish(api,Path(sys.argv[2]))
        else:raise ValueError("mode")
    except Exception as e:
        print("Private AER transfer blocked:",type(e).__name__,file=sys.stderr);sys.exit(1)
