import hashlib, json, struct, sys
from pathlib import Path

EXPECTED = "62643ad9cd1e2de000ccab0f8eeacbb92b64cf1e258dcd9f2f4b8ae81b26be91"
def inspect(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    if h.hexdigest() != EXPECTED:
        raise ValueError("V137 baseline hash mismatch")
    with path.open("rb") as f:
        magic, version, size = struct.unpack("<4sII", f.read(12))
        if magic != b"glTF" or version != 2 or size != path.stat().st_size:
            raise ValueError("Invalid GLB header")
        n, kind = struct.unpack("<I4s", f.read(8))
        if kind != b"JSON":
            raise ValueError("Missing JSON chunk")
        model = json.loads(f.read(n))
    views = [{"azimuth": a, "elevation": e} for e in [-60,-30,0,30,60] for a in range(0,360,15)]
    views += [{"azimuth":0,"elevation":e} for e in [-90,90]]
    return {"baseline_sha256":h.hexdigest(),"nodes":len(model.get("nodes",[])), "views":views,"status":"preflight_only","geometry_modified":False,"accepted":False}

if __name__ == "__main__":
    print(json.dumps(inspect(Path(sys.argv[1])), indent=2))
