import os
import unittest
from pathlib import Path
import numpy as np
import trimesh
from nema_refine import mount_locks,problem,solve,valid_geometry
from refine import project

class TestBridge(unittest.TestCase):
    def test_pinned_solver(self):
        exe=Path(os.environ["NEMA_SOLVER"])
        d,log=solve(exe,"1 0 1 1 0.01 10 2 1 1 0 1 0 0\n",1)
        self.assertAlmostEqual(d[0,0],2/1.01,places=8)
        self.assertIn("iterations=",log)
    def test_anchor_elimination(self):
        m=trimesh.creation.icosphere(subdivisions=1)
        v=m.vertices.copy()
        fixed=mount_locks(v,[v[0]],.01)
        P=np.array([[30,0,0,45],[0,0,-30,45],[0,1,0,0]],float)
        t=project(v*np.array([1.08,1,1]),m.faces,P,(90,90))
        data,free,n=problem(v,m.faces,m.edges_unique,fixed,[(P,t)],.02)
        self.assertNotIn(0,free)
        self.assertGreater(n,0)
        d,_=solve(Path(os.environ["NEMA_SOLVER"]),data,len(free))
        self.assertLessEqual(np.linalg.norm(d,axis=1).max(),.02000001)
        p=v.copy();p[free]+=d
        self.assertTrue(np.array_equal(p[fixed],v[fixed]))
        self.assertTrue(valid_geometry(v,m.faces,v,fixed,m.face_normals))
        p[0]+=1
        self.assertFalse(valid_geometry(p,m.faces,v,fixed,m.face_normals))

if __name__=="__main__":
    unittest.main()
