"""One whole city region (41 km square) for the flight game, in local metres round its centre.

    python3 flight_map/fetch_region.py map area.pmtiles OUT CITY      roads, runways, water, land use, names
    python3 flight_map/fetch_region.py buildings - OUT CITY           footprints, Overture Maps
    python3 flight_map/fetch_region.py heights - OUT CITY             ground height, Copernicus DEM

(c) OpenStreetMap contributors, Overture Maps Foundation (ODbL); Copernicus DEM (c) DLR e.V. 2010-2014 and
(c) Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA.
"""
import collections
import gzip
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "karachi_landing"))
import fetch_data as fd  # noqa: E402

HALF = 20480                                              # metres each way, same as the satellite picture


def setup(city):
    c = json.load(open(HERE / "cities.json"))[city]
    fd.ORIGIN = (c["lat"], c["lon"])
    fd.KY = 111319.49
    fd.KX = fd.KY * math.cos(math.radians(c["lat"]))


def get_map(path, out):
    from pmtiles.reader import MmapSource, Reader
    from shapely.geometry import box, shape
    keep = {"roads": ("kind", "kind_detail", "name", "ref", "is_bridge", "is_tunnel"), "water": ("kind", "name"),
            "landuse": ("kind", "name"), "pois": ("kind", "name", "name:en"), "places": ("kind", "name", "name:en")}
    res, kinds = {k: [] for k in keep}, collections.Counter()
    with open(path, "rb") as f:
        reader = Reader(MmapSource(f))
        for tx, ty in sorted(fd.tiles_for(*fd.ORIGIN, HALF, 15)):
            for name, layer in fd.read_tile(reader, 15, tx, ty).items():
                if name not in keep:
                    continue
                ext = layer.get("extent", 4096)
                proj, cell = fd.projector(15, tx, ty, ext), box(0, 0, ext, ext)
                for ft in layer["features"]:
                    g = shape(ft["geometry"])
                    g = (g if g.is_valid else g.buffer(0)).intersection(cell)
                    pr = {k: v for k, v in ft["properties"].items() if k in keep[name] and v not in (None, False)}
                    for p in getattr(g, "geoms", [g]):
                        if p.is_empty:
                            continue
                        if p.geom_type == "Polygon":
                            if p.area < 60:
                                continue
                            p = p.simplify(1.5)
                            xy = [[proj(*c) for c in r.coords[:-1]] for r in (p.exterior, *p.interiors)]
                        elif p.geom_type == "LineString":
                            xy = [proj(*c) for c in p.simplify(1).coords]
                        else:
                            xy = proj(p.x, p.y) if p.geom_type == "Point" else None
                        if xy:
                            res[name].append({**pr, "g": xy})
                            kinds[name, pr.get("kind"), pr.get("kind_detail") if name == "roads" else ""] += 1
    for k, n in kinds.most_common(90):
        print(*k, n)
    with gzip.open(f"{out}/map.json.gz", "wt") as f:
        json.dump(res, f, separators=(",", ":"), ensure_ascii=False)
    assert res["roads"], "no roads"


def pack(rows, out):
    """rows: (ring in metres, height, floors, source) -> small arrays: first corner in 0.1 m, then steps."""
    n, start, step, h, fl, src = [], [], [], [], [], []
    names = sorted({r[3] for r in rows})
    for ring, hh, ff, s in rows:
        q = np.round(np.asarray(ring) * 10).astype("int32")
        d = np.diff(q, axis=0)
        if len(q) < 3 or len(q) > 65535 or abs(d).max() > 32767:
            continue
        n.append(len(q)); start.append(q[0]); step.append(d); h.append(hh or 0); fl.append(ff or 0); src.append(names.index(s))
    np.savez_compressed(f"{out}/buildings.npz", n=np.array(n, "uint16"), start=np.array(start, "int32"),
                        step=np.concatenate(step).astype("int16"), h=np.array(h, "float32"),
                        floors=np.array(fl, "uint16"), src=np.array(src, "uint8"), names=np.array(names))
    return len(n)


def get_buildings(out):
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    from pyarrow.fs import FileSelector, S3FileSystem
    from shapely import from_wkb
    s3 = S3FileSystem(anonymous=True, region="us-west-2")
    rel = max(i.path for i in s3.get_file_info(FileSelector("overturemaps-us-west-2/release")) if "alpha" not in i.path and "beta" not in i.path)
    print("release", rel)
    la, lo = fd.ORIGIN
    dy, dx = HALF / fd.KY, HALF / fd.KX
    b = lambda k: pc.field("bbox", k)
    where = (b("xmin") < lo + dx) & (b("xmax") > lo - dx) & (b("ymin") < la + dy) & (b("ymax") > la - dy)
    data = ds.dataset(f"{rel}/theme=buildings/type=building", filesystem=s3, format="parquet")
    rows, marks, stats = [], [], collections.Counter()
    for bt in data.scanner(columns=["geometry", "height", "num_floors", "class", "names", "sources"], filter=where).to_batches():
        for r in bt.to_pylist():
            g = from_wkb(r["geometry"])
            s = r["sources"][0]["dataset"] if r["sources"] else "?"
            nm = (r["names"] or {}).get("primary")
            stats[s] += 1
            stats["with height"] += bool(r["height"])
            stats["with floors"] += bool(r["num_floors"])
            for p in getattr(g, "geoms", [g]):
                ring = [fd.local(y, x) for x, y, *_ in p.exterior.coords[:-1]]
                rows.append((ring, r["height"], r["num_floors"], s))
                if nm:
                    marks.append({"name": nm, "class": r["class"], "h": r["height"], "floors": r["num_floors"], "at": [round(v) for v in ring[0]]})
    print(dict(stats), "kept", pack(rows, out))
    json.dump({"release": rel, "named": marks}, open(f"{out}/named.json", "w"), ensure_ascii=False)


def get_heights(out):
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    from rasterio.vrt import WarpedVRT
    la, lo = fd.ORIGIN
    n = 1024
    res = 2 * HALF / n
    acc = np.full((n, n), np.nan, "float32")
    crs = f"+proj=eqc +lat_ts={la} +lat_0={la} +lon_0={lo} +datum=WGS84 +units=m"
    for y in range(math.floor(la - HALF / fd.KY), math.floor(la + HALF / fd.KY) + 1):
        for x in range(math.floor(lo - HALF / fd.KX), math.floor(lo + HALF / fd.KX) + 1):
            t = f"Copernicus_DSM_COG_10_{'N' if y >= 0 else 'S'}{abs(y):02}_00_{'E' if x >= 0 else 'W'}{abs(x):03}_00_DEM"
            try:
                with rasterio.open(f"https://copernicus-dem-30m.s3.amazonaws.com/{t}/{t}.tif") as src, \
                     WarpedVRT(src, crs=crs, transform=from_origin(-HALF, HALF, res, res), width=n, height=n,
                               resampling=Resampling.bilinear, src_nodata=-9999, nodata=-9999) as v:
                    a = v.read(1)
                acc = np.where(np.isnan(acc) & (a > -9000), a, acc)
                print(t, "ok")
            except rasterio.errors.RasterioIOError as e:
                print(t, "missing", e)
    print("height", np.nanmin(acc), np.nanmax(acc), "empty", float(np.isnan(acc).mean()))
    np.savez_compressed(f"{out}/height.npz", dm=(np.nan_to_num(acc) * 10).round().astype("int16"), res=res, half=HALF)


if __name__ == "__main__":
    what, path, out, city = sys.argv[1:]
    setup(city)
    {"map": lambda: get_map(path, out), "buildings": lambda: get_buildings(out), "heights": lambda: get_heights(out)}[what]()
