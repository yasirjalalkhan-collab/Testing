import json,math,random,numpy as np
from PIL import Image,ImageDraw,ImageFilter
Image.MAX_IMAGE_PIXELS=None
d=json.load(open('data/map.json'));N=4096;H=20480
g=np.asarray(Image.open('data/ground.jpg')).astype(float);nd=np.asarray(Image.open('data/ndvi.png'))/127.5-1
P=lambda x,y:((x+H)/10,(H-y)/10)
w=Image.new('L',(N,N));dr=ImageDraw.Draw(w)
for r in d['water']: dr.polygon([P(*p) for p in r],fill=255)
poly=np.asarray(w)>0
lum=g.mean(2)
sat=(lum<62)&(nd<0.02)
sat=np.asarray(Image.fromarray((sat*255).astype('uint8')).filter(ImageFilter.MedianFilter(9)))>0
yy,xx=np.mgrid[0:N,0:N];far=np.hypot(xx-2048,yy-2048)>900
m=poly&(lum<115)|(sat&far)
wm=Image.fromarray((m*255).astype('uint8')).filter(ImageFilter.GaussianBlur(1.3))
wm.save('data/water.png');print('water',m.mean(),poly.mean(),sat.mean())
# occupancy at 2 m in +-6500
S=2;R=6600;n=2*R//S;oc=Image.new('L',(n,n));od=ImageDraw.Draw(oc);Q=lambda p:((p[0]+R)/S,(R-p[1])/S)
hw={'highway':9,'major_road':6.5,'minor_road':3.6}
for r in d['roads']: od.line([Q(p) for p in r['l']],fill=255,width=int(2*hw[r['k']]/S)+1)
for b in d['buildings']: od.polygon([Q(p) for p in b['p']],fill=255,outline=255)
O=np.asarray(oc);rnd=random.Random(3);T=[]
for j in range(1390,2706):
  for i in range(1390,2706):
    v=nd[j,i]
    if v<0.16 or m[j,i]: continue
    k=min(4,(v-0.12)*9)
    for _ in range(int(k)+(rnd.random()<k%1)):
      x=i*10-H+rnd.random()*10;y=H-j*10-rnd.random()*10
      if abs(x)>=R-2 or abs(y)>=R-2: continue
      a,b=Q((x,y))
      if O[int(b),int(a)]: continue
      T+= [round(x,1),round(y,1),round(rnd.uniform(2.2,4.6)*(1.15 if v>.35 else 1),2)]
print('trees',len(T)//3);json.dump(T,open('data/trees.json','w'))
