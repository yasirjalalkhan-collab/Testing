"""Landmark parts, bridges and trees for a detailed OSM city:  python3 prep_city.py london"""
import json,math,random,sys
import numpy as np
from PIL import Image,ImageDraw,ImageFilter
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
D=sys.argv[1];d=json.load(open(f'{D}/map.json'));N=4096;H=20480
CAMS=[(2050,-330),(-2700,-1350)]
g=np.asarray(Image.open(f'{D}/ground.jpg')).astype(float);nd=np.asarray(Image.open(f'{D}/ndvi.png'))/127.5-1;lum=g.mean(2)
w=Image.new('L',(N*2,N*2));dr=ImageDraw.Draw(w)
for r in d['water']: dr.polygon([((x+H)/5,(H-y)/5) for x,y in r],fill=255)
w=w.filter(ImageFilter.GaussianBlur(1.2));w.save(f'{D}/water.png')
# a building outline is dropped when its mapped 3D parts already fill it
B=d['buildings'];P=[Polygon(b['p']).buffer(0) for b in B];T=STRtree(P);drop=set();base=[]
for i,(b,p) in enumerate(zip(B,P)):
    if not b['h'] or b['mh'] or p.area<60: continue
    k=[j for j in T.query(p) if j!=i and B[j]['h'] and P[j].area<p.area*.98 and P[j].intersection(p).area>.9*P[j].area]
    if len(k)>1 and unary_union([P[j] for j in k]).area>.6*p.area and max(B[j]['h'] for j in k)>=b['h']*.6:
        drop.add(i)
        low=[P[j] for j in k if not B[j]['mh']];m=min(B[j]['mh'] or 0 for j in k if B[j]['mh']) if any(B[j]['mh'] for j in k) else 0
        if m>3 and (not low or unary_union(low).area<.4*p.area): base.append({'p':b['p'],'h':m,'mh':0.01})   # parts start above ground: keep the shaft
for i,b in enumerate(B):                                 # the flat slab that stands for the whole London Eye
    if D=='london' and b['h']==136.5 and b['mh']==1.5 and P[i].area>800: drop.add(i)
print('outlines replaced by parts',len(drop))
d['buildings']=[b for i,b in enumerate(B) if i not in drop]+base
print('shafts added',len(base),[round(b['h']) for b in base][:20])
# roads and boats: resample, lift the bridges
R=6600;S=4;n=2*R//S;wm=Image.new('L',(n,n));q=ImageDraw.Draw(wm)
for r in d['water']: q.polygon([((x+R)/S,(R-y)/S) for x,y in r],fill=255)
wm=np.asarray(wm.filter(ImageFilter.MinFilter(5)))>0
def wet(x,y):
    a,b=int((x+R)/S),int((R-y)/S);return 0<=a<n and 0<=b<n and wm[b,a]
boats=0
for b in d['buildings']:
    c=[sum(p[i] for p in b['p'])/len(b['p']) for i in(0,1)]
    if wet(*c) and not b['mh'] and (b['h'] or 0)<20 and Polygon(b['p']).area<700: b['boat']=1;b['h']=2.8;boats+=1
print('boats and pontoons',boats)
out=[];br=0
for r in d['roads']:
    L=[]
    for (x0,y0),(x1,y1) in zip(r['l'],r['l'][1:]):
        k=max(1,int(math.hypot(x1-x0,y1-y0)/10));L+=[(x0+(x1-x0)*t/k,y0+(y1-y0)*t/k) for t in range(k)]
    L.append(tuple(r['l'][-1]));f=[wet(*p) for p in L]
    if not any(f): out.append({'k':r['k'],'l':r['l']});continue
    if sum(f)*10>120 and L[0][0]>1600: continue            # tunnels under the river east of Tower Bridge
    s=[0]+[0]*(len(L)-1)
    for i in range(1,len(L)): s[i]=s[i-1]+math.dist(L[i],L[i-1])
    ws=[s[i] for i in range(len(L)) if f[i]];z=[]
    for i in range(len(L)):
        t=max(0,1-min(abs(s[i]-v) for v in ws)/70);z.append(round(9*t*t*(3-2*t),2))
    out.append({'k':r['k'],'l':[[round(x,1),round(y,1)] for x,y in L],'z':z});br+=1
print('bridge pieces',br);d['roads']=out;d.pop('water')
json.dump(d,open(f'{D}/scene.json','w'),separators=(',',':'))
S=2;n=2*R//S;oc=Image.new('L',(n,n));od=ImageDraw.Draw(oc);Q=lambda p:((p[0]+R)/S,(R-p[1])/S);hw={'highway':8,'major_road':6,'minor_road':3.4}
for r in out: od.line([Q(p) for p in r['l']],fill=255,width=int(2*hw[r['k']]/S)+1)
for b in d['buildings']: od.polygon([Q(p) for p in b['p']],fill=255,outline=255)
O=np.asarray(oc);rnd=random.Random(3);T=[];W=np.asarray(w.resize((N,N)))
for j in range(1390,2706):
  for i in range(1390,2706):
    v=nd[j,i];x0,y0=i*10-H,H-j*10
    if v<.30 or W[j,i]>60 or min(math.hypot(x0-a,y0-b) for a,b in CAMS)>3000: continue
    k=min(1.5,(v-.24)*3)*(1 if lum[j,i]<78 else .12)
    for _ in range(int(k)+(rnd.random()<k%1)):
      x=x0+rnd.random()*10;y=y0-rnd.random()*10
      if abs(x)>=R-2 or abs(y)>=R-2: continue
      a,b=Q((x,y))
      if not O[int(b),int(a)]: T+=[round(x,1),round(y,1),round(rnd.uniform(3.2,6.2),2)]
print('trees',len(T)//3,'lum',np.percentile(lum[nd>.3],[10,50,90]));json.dump(T,open(f'{D}/trees.json','w'))
