from PIL import Image,ImageDraw,ImageFont
import subprocess,sys
city,place=(sys.argv+['karachi','defence'])[1:3] if len(sys.argv)>2 else ('karachi','defence')
ALT={'karachi':('1-high-3000m','2-middle-720m','3-low-135m'),'london':('1-high-3000m','2-middle-560m','3-low-175m')}[city]
f=ImageFont.truetype(subprocess.check_output(['fc-match','-f','%{file}','DejaVu Sans']).decode(),17)
for s,n in zip(('high','mid','low'),ALT):
    im=Image.open(f'out_{city}_{s}.png').convert('RGB');d=ImageDraw.Draw(im)
    d.text((1905,1065),'© OpenStreetMap contributors  |  Contains modified Copernicus Sentinel data 2026',font=f,fill='white',stroke_width=2,stroke_fill=(20,30,40),anchor='rs')
    im.save(f'{city}-{place}-{n}.jpg',quality=92)
