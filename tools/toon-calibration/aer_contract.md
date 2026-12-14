# Duche AER adaptation (V021 experiment)
The user supplied a partial V969 Ariadne master contract. This is an independent Duche-specific implementation of its evidence-driven checkpoint discipline, not a reproduction of Ariadne, and not a completed art asset.

## Source and reference authority
- Pin the actual V019 static GLB SHA256 to 098ecd7c67aa5d9a64216fce70759ef0fa97baf4d03ba6a168930530d282889f.
- Use the latest user-supplied Duche original artwork, its exact native pixels, and reviewed visible anchors. The generated concept board is a hypothesis, not measured ground truth.
- The real reference manifest must bind the source hash, image hash, native pixel resolution, a fixed calibrated 2x3 weak-perspective camera matrix and offset, and unique skin vertex indices with observed pixel positions, visibility, confidence and role (camera, fit, holdout). Minimum counts 4/8/6. Roles must be spatially separated. No fabricated target coordinates, no hidden anatomy inference.
- The initial AER implementation uses two different RBF families with widths, regularization and strength. Fit and geometry determine selection; holdout is evaluated once and failure ends the experiment. A new holdout must be established before any subsequent method evolution based on its results.
- Geometry gates: no new degeneracy or orientation reversals, no new index-adjacent manifold folds above 60 degrees, no P95 fold growth above 2 degrees, max 8 mm displacement, finite positive Jacobian with determinant >= 0.35. These are proposed diagnostic thresholds, not established artistic tolerances. UV seams and self-collisions are not covered.
- The projection constrains only observed directions, not reliable depth. The current exact-source face ROI and known mesh IDs are intentionally not a general humanoid parser.
- Never modify the source. Preserve each failed candidate audit and rejected final GLB separately. A numerical success is not visual acceptance.
- Synthetic CI creates an explicitly synthetic reference and GLB; success cannot be labeled production art.
- Remaining independent production gates: continuous vehicle joins; costume cut-pattern, contact and collision; crossed-leg pose; independent native face and body reference; groom and graphic render; engine validation and four LOD levels; animation. All remain UNKNOWN or NOT_PASSED until evidence exists.
- Private inputs and outputs must not appear in public Git history or public workflow artifacts.

## Reference manifest
The structure below is illustrative, not a usable manifest. The actual numbers must come from verified reference annotation and camera calibration.
```json
{"source_sha256":"<actual>","reference_sha256":"<actual>","native_resolution_px":[1101,1376],"status":"REVIEWED_VISIBLE_ANCHORS","camera":{"matrix":[["..."],["..."]],"offset":["...","..."]},"anchors":[{"vertex":0,"pixel":["...","..."],"role":"fit","visible":true,"confidence":1}]}
```

## Private production
The existing three TOON secrets are required; AER also requires TOON_REFERENCE_FILE_ID and TOON_ANCHOR_MANIFEST_FILE_ID. These refer to exact private Drive inputs. No actual reference manifest has been independently calibrated yet. AER is a face-only diagnostic experiment, not the full V969 contract.
