"""V115 deterministic spherical inspection grids; only original art is reference truth."""
import math
def grid(count):
    if count==26:
        views=[(a,e) for e in (-45,0,45) for a in range(0,360,45)]+[(0,90),(0,-90)]
    elif count==266:
        views=[(a,e) for e in range(-75,76,15) for a in range(0,360,15)]+[(0,90),(0,-90)]
    else:
        raise ValueError("unsupported spherical grid")
    if len(views)!=count or len(set(views))!=count:
        raise ValueError("duplicate or missing views")
    return views
def direction(a,e):
    a,e=map(math.radians,(a,e))
    return (math.sin(a)*math.cos(e),-math.cos(a)*math.cos(e),math.sin(e))
def fixture():
    for count in (26,266):
        v=grid(count)
        xyz={tuple(round(x,10) for x in direction(*p)) for p in v}
        assert len(xyz)==count
        assert sum(abs(e)==90 for a,e in v)==2
        assert all(abs(sum(x*x for x in direction(*p))-1)<1e-12 for p in v)
    assert sum(e==45 for a,e in grid(26))==8
    assert sum(e==-45 for a,e in grid(26))==8
    print("26 and 266 unique spherical directions verified")
if __name__=="__main__":fixture()
