# Orthographic volume-first reconstruction
This Duche extension adopts the user's Hidden Abyss V123 volume-first method. It does not modify the mech project. The common module accepts aligned complete binary silhouette masks and outputs a voxel visual hull plus continuous-section superellipse diagnostic candidates, separately scored on each view. It chooses before evaluating the independent top view. No automatic component replacement is performed.

Run `python volume.py front.png side.png output --scale 160 --top top.png`. Front and side must share image rows and world scale; top rows correspond to side horizontal coordinate. Export positions use pixel x, negative pixel y and pixel z divided by scale. A separately recorded transform is required before assembly. Mask threshold is binary 0/255. Occluded or inferred design regions must be reviewed separately before input; this first module is not an occlusion-aware solver.

The local V025 cabin self-projection experiment (not original artwork): selected continuous section candidate front IoU 0.996437, side 0.995821, independent top 0.795934. Rejected. Local actual source and output assets remain private. This is a deliberate example of why two high scores do not establish the 3D form. The repository adds a bounded hull check and fails closed when holdout is missing. The synthetic CI test is separate from that local experiment.

The stages for semantic segmentation, reverse support construction, collision proof, approved reference production, pose and engine validation remain production gates, not implemented claims.
