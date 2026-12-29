Three stills of the Defence coast, drawn with Three.js. Run inside this folder:
put the files of branch flight-map-out in data/, then `npm i three@0.184`, `python3 prep.py`, `python3 jet.py` (needs bpy),
`python3 shot.py high,mid,low 1920x1080`, `python3 credit.py`.
Map data (c) OpenStreetMap contributors (ODbL). Contains modified Copernicus Sentinel data 2026.
London: put branch flight-map-out-london in london/, then `python3 prep_city.py london`,
`python3 shot.py high,mid,low 1920x1080 london`, `python3 credit.py london thames`.
