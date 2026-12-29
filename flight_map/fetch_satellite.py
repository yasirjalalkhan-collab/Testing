"""Cloud-free Sentinel-2 ground picture, reprojected to local metres round the scene origin.

    python3 flight_map/fetch_satellite.py OUTDIR

Contains modified Copernicus Sentinel data. Source: public sentinel-cogs archive through Earth Search.
"""
import json
import sys
import urllib.request
from collections import defaultdict

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT

LAT, LON, HALF = 24.795, 67.055, 20480          # metres each way
out = sys.argv[1]
body = {"collections": ["sentinel-2-l2a"], "bbox": [66.86, 24.62, 67.25, 24.97],
        "datetime": "2025-10-01T00:00:00Z/2026-12-28T00:00:00Z",
        "query": {"eo:cloud_cover": {"lt": 3}}, "limit": 200}
req = urllib.request.Request("https://earth-search.aws.element84.com/v1/search",
                             json.dumps(body).encode(), {"Content-Type": "application/json"})
items = json.load(urllib.request.urlopen(req, timeout=60))["features"]
days = defaultdict(list)
for it in items:
    days[it["properties"]["datetime"][:10]].append(it)
print({d: len(v) for d, v in days.items()})
crs = f"+proj=eqc +lat_ts={LAT} +lat_0={LAT} +lon_0={LON} +datum=WGS84 +units=m"
env = rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR")


def mosaic(its, asset, res, bands):
    n = int(2 * HALF / res)
    tr = from_origin(-HALF, HALF, res, res)
    acc = np.zeros((bands, n, n), "float32")
    for it in its:
        with rasterio.open(it["assets"][asset]["href"]) as src, \
             WarpedVRT(src, crs=crs, transform=tr, width=n, height=n, resampling=Resampling.cubic) as v:
            a = v.read(list(range(1, bands + 1))).astype("float32")
        hole = acc.max(0) == 0
        acc[:, hole] = a[:, hole]
    return acc


with env:
    order = sorted(days, key=lambda d: (np.mean([i["properties"]["eo:cloud_cover"] for i in days[d]]), d))
    for day in order[:12]:
        if (mosaic(days[day], "visual", 160, 3).max(0) > 0).mean() > 0.995:
            break
    else:
        raise SystemExit("no full day")
    its = days[day]
    rgb = mosaic(its, "visual", 10, 3)
    red, nir = mosaic(its, "red", 10, 1)[0], mosaic(its, "nir", 10, 1)[0]
Image.fromarray(rgb.clip(0, 255).astype("uint8").transpose(1, 2, 0)).save(f"{out}/ground.jpg", quality=93)
ndvi = (nir - red) / np.maximum(nir + red, 1)
Image.fromarray(((ndvi + 1) * 127.5).clip(0, 255).astype("uint8")).save(f"{out}/ndvi.png")
json.dump({"day": day, "half": HALF, "lat": LAT, "lon": LON, "ids": [i["id"] for i in its],
           "credit": f"Contains modified Copernicus Sentinel data {day[:4]}"}, open(f"{out}/ground.json", "w"))
print("day", day)
