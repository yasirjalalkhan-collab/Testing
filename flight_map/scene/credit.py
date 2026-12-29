from PIL import Image,ImageDraw,ImageFont
import subprocess
f=ImageFont.truetype(subprocess.check_output(['fc-match','-f','%{file}','DejaVu Sans']).decode(),17)
for s,n in(('high','1-high-3000m'),('mid','2-middle-720m'),('low','3-low-135m')):
    im=Image.open(f'out_{s}.png').convert('RGB');d=ImageDraw.Draw(im)
    d.text((1905,1065),'© OpenStreetMap contributors  |  Contains modified Copernicus Sentinel data 2026',font=f,fill='white',stroke_width=2,stroke_fill=(20,30,40),anchor='rs')
    im.save(f'karachi-defence-{n}.jpg',quality=92)
