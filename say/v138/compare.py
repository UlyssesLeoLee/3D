import cv2
import numpy as np
import json, sys
from pathlib import Path

def compare(reference, candidate):
    a = cv2.imread(str(reference), cv2.IMREAD_UNCHANGED)
    b = cv2.imread(str(candidate), cv2.IMREAD_UNCHANGED)
    if a is None or b is None or a.shape != b.shape or a.ndim != 3 or a.shape[2] != 4:
        raise ValueError("Paired renders require identical dimensions and explicit alpha masks")
    ma, mb = a[:,:,3]>127, b[:,:,3]>127
    union = np.count_nonzero(ma|mb)
    if not union or not ma.any() or not mb.any():
        raise ValueError("Empty foreground")
    ea = cv2.Canny(cv2.cvtColor(a[:,:,:3],cv2.COLOR_BGR2GRAY),50,150)>0
    eb = cv2.Canny(cv2.cvtColor(b[:,:,:3],cv2.COLOR_BGR2GRAY),50,150)>0
    ea &= ma
    eb &= mb
    if not ea.any() or not eb.any():
        raise ValueError("Missing edge evidence")
    da = cv2.distanceTransform((~ea).astype(np.uint8),cv2.DIST_L2,5)
    db = cv2.distanceTransform((~eb).astype(np.uint8),cv2.DIST_L2,5)
    p = float(np.mean(da[eb]<=2))
    r = float(np.mean(db[ea]<=2))
    f1 = 2*p*r/(p+r) if p+r else 0
    iou = float(np.count_nonzero(ma&mb)/union)
    return {"silhouette_iou":iou,"edge_f1_2px":f1,"image_gate":iou>=.98 and f1>=.95,"final_acceptance":False}

if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1]),Path(sys.argv[2])),indent=2))
