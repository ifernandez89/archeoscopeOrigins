"""Audit of the 560 x 398 slide. Inputs are approximate, not surveyed."""
import json
from math import atan2, degrees, hypot
from pathlib import Path
import numpy as np
from giza_relief import terrain, peak, g

def area(a,b,c):
    x,y=b-a
    u,v=c-a
    return abs(x*v-y*u)/2

def audit():
    CX, CY = g.centers()["GIZA_003"]
    # Manual picks in image coordinates, y down.
    t,u,o,l,s = np.array([[127,55],[349,84],[330,150],[312,214],[499,234]],float)
    p,q = np.array([349,129]),np.array([312,173])
    img = dict(top=[area(t,u,o),78*83],bottom=[area(s,l,o),79*82],
               A_B=np.linalg.norm(u-t)/np.linalg.norm(s-l),
               C_D=np.linalg.norm(u-o)/np.linalg.norm(l-o),
               angle_difference=abs(degrees(atan2(*(u-t)[::-1])-atan2(*(s-l)[::-1]))))
    def xy(lat,lon):
        return np.array([(lon-31.1272)*96486,(lat-29.98)*110852])
    a,b=230.3,215.25
    sw,ne=xy(29.97814,31.13316),xy(29.97695,31.13192)
    U,L=sw+[0,a/2],ne-[0,b/2]
    O=(sw+ne)/2
    S=xy(29.97527,31.13757)
    v=S-L
    # If T=U-k*v and O lies on TS, area(U,O,T)=k*area(U,O,U+v).
    base=area(U,O,U+v)
    bottom=area(S,L,O)
    models={'equal_length':1,'side_ratio':a/b,'top_area':a*a/base,
            'through_O':area(U,O,S)/area(S,O,S+v)}
    # Affine transfer anchored to corners and Sphinx; extrapolation only.
    coeff=np.linalg.solve(np.column_stack((q-p,s-p)),t-p)
    pts={k:U-f*v for k,f in models.items()}
    pts['slide_affine']=sw+np.column_stack((ne-sw,S-sw))@coeff
    # Sensitivity to reading each anchor and the tip within +/-3 pixels.
    P,Q,F,T = np.array([p,q,s,t])[:,None,:]+np.random.default_rng(42).uniform(-3,3,(4,10000,2))
    weights=np.linalg.solve(np.stack((Q-P,F-P),axis=2),(T-P)[...,None])[...,0]
    projected=sw+weights@np.stack((ne-sw,S-sw))
    img['tip_shift_median_p95_m']=np.percentile(
        np.linalg.norm(projected-pts['slide_affine'],axis=1),[50,95]).tolist()
    grids={name:terrain(path) for name,path in [('COP30',g.OUT/'data.tif'),
           ('Skadi',g.OUT.with_name('giza-002')/'N29E031.hgt')]}
    rows={}
    for key,T in pts.items():
        lat,lon=29.98+T[1]/110852,31.1272+T[0]/96486
        x,y=g.transform(g.WGS,g.UTM,[lon],[lat])
        rows[key]=dict(lat=lat,lon=lon,offset=hypot(*T),top_area=area(T,U,O),
                       miss_O=2*area(T,O,S)/hypot(*(T-S)))
        for name,(xx,yy,z) in grids.items():
            rows[key][name]=[peak(xx-x[0]+CX, yy-y[0]+CY,z,r)['peak'] for r in (75,150)]
    return dict(pixels=img,base_areas=[a*a,b*b],bottom_area=bottom,
                factors=models,models=rows)

if __name__=='__main__':
    out=Path(__file__).resolve().parents[1]/'benchmarks/giza-002/geometry.json'
    out.write_text(json.dumps(audit(),indent=2,allow_nan=False),encoding='utf8')
    print(out.read_text())
