import json,sys
from pathlib import Path
p=Path(sys.argv[1]);r=json.loads((p/"report.json").read_text());m=json.loads((p/"pbr_report.json").read_text());c=json.loads((p/"cycles_report.json").read_text())
assert c["fixture"] is False
out={"status":"diagnostic_not_release","sculpt_nodes":r["selected"],"coating_nodes":m["selected"],"native_render_views":c["view_count"],"techniques":{"poisson_relief":"APPLIED" if r["selected"] else "NO_ACCEPTED_CHANGE","coating_roughness_metallic":"APPLIED" if m["selected"] else "NO_ACCEPTED_CHANGE","cycles_render":"EXECUTED","normal_curvature_proxy":"DIAGNOSTIC_ONLY","native_ao_bake":"NOT_RUN","uv_reconstruction":"NOT_RUN","physical_weathering":"NOT_RUN","dynamic_collision":"NOT_RUN","cloth_xpbd":"NOT_RUN","target_viewer":"NOT_RUN","final_art_acceptance":"NOT_RUN"}}
(p/"production_summary.json").write_text(json.dumps(out,indent=2))
