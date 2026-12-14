# Hidden Abyss modular production (V120 bootstrap)

V118 is the 32-component reassembly baseline; V119 is the later surface diagnostic. Neither is accepted final art. This independent pipeline does not modify the Duche/Nemesis workflow.

The component candidate engine evaluates feature-preserving Laplacian smoothing and independent local-axis scaling, with fixed mounting zones, three explicit reference projections, separate original-mask retention and reference IoU, and geometry checks. It exports an isolated diagnostic candidate, not a replacement whole-body GLB. True CAD feature trees, exact collision / contact verification, full assembly, PBR and visual acceptance are still required; no numerical metric certifies these.

## Input
A private ZIP contains contract.json, the baseline component GLBs and three binary PNG masks per component, all in a shared calibrated coordinate system. Each component specifies file, anchors (local XYZ in model units), anchor_radius, and three views (3x4 affine projection matrices mapping XYZ1 to pixel x, y, camera depth, masks, unique names front/right/rear). Use actual original-art component masks, not old model masks. Component assets must be static baked geometry without rig/morph data. Geometry candidates are untextured diagnostics.

## Run
```
pip install -r tools/hidden-abyss/requirements.txt
python tools/hidden-abyss/refine.py fixture fixture-input
python tools/hidden-abyss/refine.py run fixture-input/contract.json fixture-output
```
For private production configure repository secrets HA_DRIVE_AUTHORIZED_USER_JSON, HA_INPUT_FILE_ID, HA_INPUT_SHA256, HA_OUTPUT_FOLDER_ID, and run the Hidden Abyss workflow manually after merging. The input is an explicitly prepared ZIP, not automatically the legacy V118 split archive. Only synthetic outputs are GitHub artifacts; actual model, masks and renders remain private in Drive. Configure an owner-only output folder. The workflow fails closed on missing private credentials or hash mismatch. No CAD or final art acceptance is claimed.

Next: use V118 assembly interface contracts to prepare explicit calibrated masks for right shoulder, right forearm, chest, head, thighs, shins, feet. Independently reconstruct CAD feature trees and verify exact assembly before replacing the baseline.
