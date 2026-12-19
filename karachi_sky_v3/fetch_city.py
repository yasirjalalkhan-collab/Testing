"""Cut buildings and roads around a point out of a Protomaps basemap extract.

    python3 fetch_city.py area.pmtiles city.json --lat 24.8753 --lon 67.0408 --radius 2200

Writes local metre coordinates (x east, y north) relative to the centre point.
If anything fails the script still writes a valid file with ok=false, so the
render falls back to its procedural city instead of stopping.
Map data © OpenStreetMap contributors (ODbL), basemap by Protomaps.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import traceback

Z = 15
ROAD_WIDTH = {"highway": 16.0, "major_road": 11.0, "minor_road": 6.5}


def tile_range(lat, lon, radius):
    dlat = radius / 110574.0
    dlon = radius / (111320.0 * math.cos(math.radians(lat)))
    n = 2 ** Z

    def xy(la, lo):
        x = (lo + 180.0) / 360.0 * n
        r = math.radians(la)
        y = (1.0 - math.asinh(math.tan(r)) / math.pi) / 2.0 * n
        return int(x), int(y)

    x0, y0 = xy(lat + dlat, lon - dlon)
    x1, y1 = xy(lat - dlat, lon + dlon)
    return range(x0, x1 + 1), range(y0, y1 + 1)


def make_projector(tx, ty, extent, lat0, lon0):
    n = 2 ** Z
    kx = 111320.0 * math.cos(math.radians(lat0))

    def proj(px, py):
        lon = (tx + px / extent) / n * 360.0 - 180.0
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + py / extent) / n))))
        return round((lon - lon0) * kx, 2), round((lat - lat0) * 110574.0, 2)

    return proj


def rings(geometry):
    kind = geometry["type"]
    coords = geometry["coordinates"]
    if kind == "Polygon":
        return [coords[0]]
    if kind == "MultiPolygon":
        return [poly[0] for poly in coords]
    return []


def lines(geometry):
    kind = geometry["type"]
    coords = geometry["coordinates"]
    if kind == "LineString":
        return [coords]
    if kind == "MultiLineString":
        return list(coords)
    return []


def run(args):
    from mapbox_vector_tile import decode
    from pmtiles.reader import MmapSource, Reader
    from shapely.geometry import LineString, Polygon, box

    buildings, roads = [], []
    xs, ys = tile_range(args.lat, args.lon, args.radius)
    seen_tiles = 0
    with open(args.pmtiles, "rb") as handle:
        reader = Reader(MmapSource(handle))
        for tx in xs:
            for ty in ys:
                data = reader.get(Z, tx, ty)
                if not data:
                    continue
                if data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                layers = decode(data, default_options={"y_coord_down": True})
                seen_tiles += 1
                for name in ("buildings", "roads"):
                    layer = layers.get(name)
                    if not layer:
                        continue
                    extent = layer.get("extent", 4096)
                    proj = make_projector(tx, ty, extent, args.lat, args.lon)
                    inside = box(0, 0, extent, extent)
                    for feature in layer["features"]:
                        props = feature.get("properties", {})
                        geom = feature["geometry"]
                        if name == "buildings":
                            if props.get("kind") not in ("building", "building_part"):
                                continue
                            for ring in rings(geom):
                                if len(ring) < 4:
                                    continue
                                shape = Polygon(ring)
                                if not shape.is_valid or shape.area < 4:
                                    continue
                                c = shape.centroid
                                # Neighbouring tiles repeat edge buildings: keep each
                                # one only in the tile that holds its centre.
                                if not (0 <= c.x < extent and 0 <= c.y < extent):
                                    continue
                                pts = [proj(px, py) for px, py in
                                       shape.simplify(1.0).exterior.coords[:-1]]
                                if len(pts) < 3:
                                    continue
                                buildings.append({
                                    "p": pts,
                                    "h": props.get("height"),
                                    "mh": props.get("min_height"),
                                })
                        else:
                            kind = props.get("kind")
                            if kind not in ROAD_WIDTH:
                                continue
                            for line in lines(geom):
                                if len(line) < 2:
                                    continue
                                cut = LineString(line).intersection(inside)
                                parts = getattr(cut, "geoms", [cut])
                                for part in parts:
                                    if part.is_empty or part.geom_type != "LineString":
                                        continue
                                    pts = [proj(px, py) for px, py in part.coords]
                                    if len(pts) >= 2:
                                        roads.append({"k": kind, "l": pts})
    r2 = args.radius ** 2
    buildings = [b for b in buildings
                 if b["p"][0][0] ** 2 + b["p"][0][1] ** 2 < r2]
    return {
        "ok": bool(buildings),
        "tiles": seen_tiles,
        "centre": [args.lat, args.lon],
        "buildings": buildings,
        "roads": roads,
        "attribution": "Map data © OpenStreetMap contributors",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pmtiles")
    parser.add_argument("out")
    parser.add_argument("--lat", type=float, default=24.8753)
    parser.add_argument("--lon", type=float, default=67.0408)
    parser.add_argument("--radius", type=float, default=2200)
    args = parser.parse_args()
    try:
        city = run(args)
    except Exception:
        traceback.print_exc()
        city = {"ok": False, "buildings": [], "roads": []}
    with_height = sum(1 for b in city["buildings"] if b.get("h"))
    print(f"tiles={city.get('tiles', 0)} buildings={len(city['buildings'])} "
          f"with_height={with_height} roads={len(city['roads'])} ok={city['ok']}")
    with open(args.out, "w") as handle:
        json.dump(city, handle, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
