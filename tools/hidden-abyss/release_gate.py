"""Do not turn diagnostics into releases. Verify evidence file bindings and fail closed."""
import json,sys,hashlib
from pathlib import Path
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def evaluate(root):
    s=json.loads((root/"production_summary.json").read_text())
    required=["poisson_relief","coating_roughness_metallic","cycles_render","native_ao_bake","uv_reconstruction","physical_weathering","dynamic_collision","cloth_xpbd","target_viewer","final_art_acceptance"]
    missing=[k for k in required if s["techniques"].get(k) not in {"PASS"}]
    # APPLIED/EXECUTED are evidence of execution, not acceptance. Additional contract gates must be verified separately.
    result={"release_accepted":False,"status":"BLOCKED_DIAGNOSTIC_ONLY","unverified_techniques":missing,"unverified_contract_gates":["semantic reference fidelity","logo source pixel equality","all functional recesses and wall thickness","native PBR fidelity","all animation samples and cloth clearance","independent target viewer","human design review"],"artifacts":[{"name":p.name,"bytes":p.stat().st_size,"sha256":sha(p)} for p in sorted(root.glob("*.glb"))]}
    (root/"release_gate.json").write_text(json.dumps(result,indent=2))
    print("Release blocked; diagnostic artifacts only.")
if __name__=="__main__":evaluate(Path(sys.argv[1]))
