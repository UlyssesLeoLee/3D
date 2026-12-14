from pathlib import Path
import tempfile
import numpy as np
from volume import run
# Synthetic, intentionally ambiguous pair of rectangles. Third projection
# rejects the ellipse despite its high fit score. No real asset involved.
f=np.zeros((36,44),bool);s=np.zeros((36,54),bool)
f[6:30,5:39]=True;s[6:30,5:49]=True
t=np.zeros((54,44),bool);t[5:49,5:39]=True
with tempfile.TemporaryDirectory() as d:
    a=run(f,s,Path(d),100.,t,"SYNTHETIC_FIXTURE")
    print(a["status"],a.get("top_holdout"))
    assert a["status"]=="REJECT_TOP_HOLDOUT"
    assert a["art_acceptance"]=="NOT_PASSED"
    assert min(next(c for c in a["candidates"] if c["name"]==a["selected"])["front"]["iou"],next(c for c in a["candidates"] if c["name"]==a["selected"])["side"]["iou"])>=.95
