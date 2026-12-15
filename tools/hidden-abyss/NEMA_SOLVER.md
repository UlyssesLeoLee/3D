# NEMA solver integration

Pinned verbatim Rust CLI from [NEMA V814](https://github.com/UlyssesLeoLee/.NEMA/tree/175e56282c240ec1651baa53d143bea59f6e8cd1/ariadne/labs/v814), source blob 1320662a829aad836c03e4ee9a82a13c45380d3b; original MIT license included. No alternative SciPy solver or handwritten PCG is substituted. The existing component contract and reference masks are unchanged. The new adapter eliminates fixed mount vertex DOFs, converts three affine silhouette residuals to sparse rows, applies robust residual weights, solves with the upstream CLI and validates candidate steps against all three views and original geometry. The 99% original silhouette retention gate is inherited from refine.py and may reject large corrections. This is a static component diagnostic, not an assembly, collision, rig, CAD or material fidelity claim. Contour correspondence is heuristic, not semantic or full differentiable rendering; occlusion can give misleading matches. Independent render and assembly checks are mandatory before integration.

```sh
cargo test --manifest-path tools/hidden-abyss/nema_solver/Cargo.toml
cargo build --release --manifest-path tools/hidden-abyss/nema_solver/Cargo.toml
python -m pip install -r tools/hidden-abyss/requirements.txt
python tools/hidden-abyss/refine.py fixture fixture-input
python tools/hidden-abyss/nema_refine.py fixture-input/contract.json nema-output --solver tools/hidden-abyss/nema_solver/target/release/ariadne_math_bridge
```

Production requires actual component GLBs, masks, measured mounting anchors and calibrated camera matrices. The fixture uses synthetic geometry only; no production GLB is changed by this commit. Shared 2to3 repository extraction remains pending write access.
