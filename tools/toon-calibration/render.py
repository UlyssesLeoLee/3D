"""Render real static GLB geometry. Diagnostic two-band shader, not a Bevy/MToon runtime."""
import argparse,io,json,math
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from numba import njit
from production import read,arr,geom,active,audit_glb,linear,digest

@njit
def raster(P,N,F,C,depth,img,light,view,shade,alpha,ink):
    H,W=depth.shape
    for a,b,c in F:
        x0,y0,z0=P[a];x1,y1,z1=P[b];x2,y2,z2=P[c]
        lx=max(0,int(math.ceil(min(x0,x1,x2)-.5)));hx=min(W-1,int(math.floor(max(x0,x1,x2)-.5)))
        ly=max(0,int(math.ceil(min(y0,y1,y2)-.5)));hy=min(H-1,int(math.floor(max(y0,y1,y2)-.5)))
        d=(x1-x0)*(y2-y0)-(y1-y0)*(x2-x0)
        if abs(d)<1e-10 or (ink and d>0):continue
        for y in range(ly,hy+1):
            for x in range(lx,hx+1):
                px=x+.5-x0;py=y+.5-y0
                u=(px*(y2-y0)-py*(x2-x0))/d;v=((x1-x0)*py-(y1-y0)*px)/d;w=1-u-v
                if min(u,v,w)<-1e-5:continue
                z=w*z0+u*z1+v*z2
                if z<=depth[y,x]:continue
                n=w*N[a]+u*N[b]+v*N[c];n/=max(1e-10,np.sqrt((n*n).sum()))
                f=min(1.,max(0.,((n*light).sum()-.16)/.055));f=f*f*(3-2*f)
                rim=(1-min(1.,abs((n*view).sum())))**4
                half=light+view;half/=max(1e-10,np.sqrt((half*half).sum()))
                spec=max(0.,min(1.,((n*half).sum()-.88)/.09))**2
                for k in range(3):
                    base=w*C[a,k]+u*C[b,k]+v*C[c,k]
                    col=.001 if ink else base*(shade[k]+(1-shade[k])*f)+rim*.018+spec*.065
                    srgb=12.92*col if col<.0031308 else 1.055*max(0.,col)**(1/2.4)-.055
                    img[y,x,k]=min(255,max(0,alpha*srgb*255+(1-alpha)*img[y,x,k]))
                if alpha>=1:depth[y,x]=z

def load(p):
    j,b=read(p);audit_glb(j,b);ds=[];textures={}
    for i in active(j):
        pr,P,N,F=geom(j,b,i);m=j["materials"][pr["material"]];a=pr["attributes"];pbr=m.get("pbrMetallicRoughness",{})
        rgba=np.array(pbr.get("baseColorFactor",[1,1,1,1]),dtype=np.float32)
        C=np.tile(rgba[:3],(len(P),1))
        shade=np.array(m.get("extensions",{}).get("VRMC_materials_mtoon",{}).get("shadeColorFactor",rgba[:3]*.55),dtype=np.float32)/np.maximum(rgba[:3],1e-5)
        if "TEXCOORD_0" in a and "baseColorTexture" in pbr:
            ix=pbr["baseColorTexture"]["index"];ii=j["textures"][ix]["source"]
            if ii not in textures:
                v=j["bufferViews"][j["images"][ii]["bufferView"]];o=v.get("byteOffset",0)
                textures[ii]=np.asarray(Image.open(io.BytesIO(b[o:o+v["byteLength"]])).convert("RGB"))
            tex=textures[ii];uv=arr(j,b,a["TEXCOORD_0"]);x=np.clip((uv[:,0]%1*tex.shape[1]).astype(int),0,tex.shape[1]-1);y=np.clip((uv[:,1]%1*tex.shape[0]).astype(int),0,tex.shape[0]-1);C*=linear(tex[y,x])
        if "COLOR_0" in a:
            q=arr(j,b,a["COLOR_0"]);q=q.astype(np.float32)/np.iinfo(q.dtype).max if q.dtype.kind!="f" else q
            C*=q[:,:3]
        ink="ink inverted hull" in m.get("name","") or m.get("extras",{}).get("outlineHull",False)
        ds.append((j["meshes"][i]["name"].startswith("Car"),P,N,F,C.astype(np.float32),shade,float(rgba[3] if m.get("alphaMode")=="BLEND" else 1),ink))
    ds.sort(key=lambda d:d[6]<1);return ds

def camera(ds,angle,character,face):
    ang=np.deg2rad(angle);view=np.array([np.sin(ang),0,np.cos(ang)],np.float32);right=np.array([np.cos(ang),0,-np.sin(ang)],np.float32);light=-.45*right+.65*np.array([0,1,0],np.float32)+.9*view;light/=np.linalg.norm(light)
    sel=[d for d in ds if not(character and d[0])]
    if face:W,H=640,640;c=np.array([-.045,1.745,.07]);scale=H/.5
    else:
        W,H=(640,1000) if character else (1200,820)
        xx=np.concatenate([d[1]@right for d in sel]);yy=np.concatenate([d[1][:,1] for d in sel])
        scale=min(W*.86/max(.001,xx.max()-xx.min()),H*.86/max(.001,yy.max()-yy.min()))
        c=right*((xx.max()+xx.min())/2)+np.array([0,(yy.max()+yy.min())/2,0])
    return view,right,light,c,scale,W,H

def render(ds,cam,character,face,path):
    view,right,light,c,scale,W,H=cam
    img=np.full((H,W,3),[26,30,45],np.uint8);depth=np.full((H,W),-1e9,np.float32)
    for isc,P,N,F,C,shade,alpha,ink in ds:
        if character and isc:continue
        if face and(P[:,1].max()<1.50 or P[:,1].min()>1.95):continue
        d=P-c;Q=np.empty_like(P);Q[:,0]=d@right*scale+W/2;Q[:,1]=-d[:,1]*scale+H/2;Q[:,2]=d@view
        if Q[:,0].max()<0 or Q[:,0].min()>W or Q[:,1].max()<0 or Q[:,1].min()>H:continue
        raster(Q,N,F,C,depth,img,light,view,shade,alpha,ink)
    mask=depth>-1e8
    Image.fromarray(img).save(path)
    return mask

def main(src,out,folder,fixture):
    folder.mkdir(parents=True,exist_ok=True);a=load(src);b=load(out);results=[]
    views=[("head",0,True,True),("scene",-22,False,False)]
    if not fixture:views += [(f"head_{i:03}",i,True,True) for i in [45,90,270,315]]+[(f"character_{i:03}",i,True,False) for i in [0,45,90,180,270]]+[("scene_3q",12,False,False),("scene_side",63,False,False)]
    for name,angle,character,face in views:
        cam=camera(a,angle,character,face);pa=folder/f"before_{name}.png";pb=folder/f"after_{name}.png"
        ma=render(a,cam,character,face,pa);mb=render(b,cam,character,face,pb)
        assert ma.any() and mb.any(),f"Empty render {name}"
        iou=float((ma&mb).sum()/(ma|mb).sum())
        border=bool(mb[0].any() or mb[-1].any() or mb[:,0].any() or mb[:,-1].any())
        results.append(dict(view=name,mask_iou_vs_baseline=iou,foreground_pixels=int(mb.sum()),border_touched=border))
        x=Image.open(pa).convert("RGB");y=Image.open(pb).convert("RGB");sheet=Image.new("RGB",(x.width*2,x.height+32),(26,30,45));sheet.paste(x,(0,32));sheet.paste(y,(x.width,32));dr=ImageDraw.Draw(sheet);dr.text((12,8),"Before",fill="white");dr.text((x.width+12,8),"After",fill="white");sheet.save(folder/f"compare_{name}.jpg",quality=92)
    (folder/"render_audit.json").write_text(json.dumps(dict(source_sha256=digest(src),candidate_sha256=digest(out),mode="SYNTHETIC_FIXTURE" if fixture else "REAL_V019",shader="software two-band diagnostic; not engine validation",views=results,art_acceptance="NOT_PASSED"),indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("source",type=Path);p.add_argument("candidate",type=Path);p.add_argument("output",type=Path);p.add_argument("--fixture",action="store_true");a=p.parse_args();main(a.source,a.candidate,a.output,a.fixture)
