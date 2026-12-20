"""Cut Karachi map data for the landing film out of a Protomaps basemap extract.

    python3 fetch_data.py area.pmtiles map.json

Coordinates are local metres (x east, y north) from the origin below
(Mazar-e-Quaid). Buildings and roads are kept only inside the zones the
camera flies over; sea polygons cover the whole area.
If anything fails the file is still written, with ok=false, and the render
falls back to procedural ground.
Map data © OpenStreetMap contributors (ODbL), basemap by Protomaps.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import traceback

ORIGIN = (24.8753, 67.0408)          # lat, lon
# name: (lat, lon, radius m)
ZONES = {
    "mazar": (24.8753, 67.0408, 2300),
    "coast": (24.7880, 67.0620, 2600),
    "airport": (24.9060, 67.1600, 2800),
    "approach": (24.9160, 67.2020, 2200),
}
ROAD_KINDS = ("highway", "major_road", "minor_road")
KX = 111320.0 * math.cos(math.radians(ORIGIN[0]))
KY = 110574.0


def local(lat, lon):
    return (lon - ORIGIN[1]) * KX, (lat - ORIGIN[0]) * KY


def tile_xy(lat, lon, z):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
    return int(x), int(y)


def tiles_for(lat, lon, radius, z):
    dlat = radius / KY
    dlon = radius / KX
    x0, y0 = tile_xy(lat + dlat, lon - dlon, z)
    x1, y1 = tile_xy(lat - dlat, lon + dlon, z)
    return {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}


def projector(z, tx, ty, extent):
    n = 2 ** z

    def proj(px, py):
        lon = (tx + px / extent) / n * 360.0 - 180.0
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + py / extent) / n))))
        x, y = local(lat, lon)
        return round(x, 2), round(y, 2)

    return proj


def polys(geometry):
    kind, coords = geometry["type"], geometry["coordinates"]
    if kind == "Polygon":
        return [coords]
    if kind == "MultiPolygon":
        return list(coords)
    return []


def lines(geometry):
    kind, coords = geometry["type"], geometry["coordinates"]
    if kind == "LineString":
        return [coords]
    if kind == "MultiLineString":
        return list(coords)
    return []


def read_tile(reader, z, x, y):
    from mapbox_vector_tile import decode
    data = reader.get(z, x, y)
    if not data:
        return {}
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return decode(data, default_options={"y_coord_down": True})


def in_zone(x, y):
    for lat, lon, r in ZONES.values():
        cx, cy = local(lat, lon)
        if (x - cx) ** 2 + (y - cy) ** 2 < r * r:
            return True
    return False


def run(path):
    from pmtiles.reader import MmapSource, Reader
    from shapely.geometry import LineString, Polygon, box

    buildings, roads, water = [], [], []
    stats = {"z15_tiles": 0, "z13_tiles": 0}
    with open(path, "rb") as handle:
        reader = Reader(MmapSource(handle))
        z15 = set()
        for lat, lon, r in ZONES.values():
            z15 |= tiles_for(lat, lon, r, 15)
        for tx, ty in sorted(z15):
            layers = read_tile(reader, 15, tx, ty)
            if not layers:
                continue
            stats["z15_tiles"] += 1
            for name in ("buildings", "roads"):
                layer = layers.get(name)
                if not layer:
                    continue
                extent = layer.get("extent", 4096)
                proj = projector(15, tx, ty, extent)
                inside = box(0, 0, extent, extent)
                for feature in layer["features"]:
                    props = feature.get("properties", {})
                    geom = feature["geometry"]
                    if name == "buildings":
                        if props.get("kind") not in ("building", "building_part"):
                            continue
                        for poly in polys(geom):
                            ring = poly[0]
                            if len(ring) < 4:
                                continue
                            shape = Polygon(ring)
                            if not shape.is_valid or shape.area < 4:
                                continue
                            c = shape.centroid
                            if not (0 <= c.x < extent and 0 <= c.y < extent):
                                continue
                            pts = [proj(px, py) for px, py in shape.simplify(1.0).exterior.coords[:-1]]
                            if len(pts) < 3 or not in_zone(*pts[0]):
                                continue
                            buildings.append({"p": pts, "h": props.get("height"),
                                              "mh": props.get("min_height")})
                    else:
                        kind = props.get("kind")
                        if kind not in ROAD_KINDS:
                            continue
                        for line in lines(geom):
                            if len(line) < 2:
                                continue
                            cut = LineString(line).intersection(inside)
                            for part in getattr(cut, "geoms", [cut]):
                                if part.is_empty or part.geom_type != "LineString":
                                    continue
                                pts = [proj(px, py) for px, py in part.coords]
                                if len(pts) >= 2 and (in_zone(*pts[0]) or in_zone(*pts[-1])):
                                    roads.append({"k": kind, "l": pts})
        # sea and large water at zoom 13 over the whole film area
        lat_c, lon_c = 24.850, 67.110
        for tx, ty in sorted(tiles_for(lat_c, lon_c, 14000, 13)):
            layers = read_tile(reader, 13, tx, ty)
            layer = layers.get("water") if layers else None
            if not layer:
                continue
            stats["z13_tiles"] += 1
            extent = layer.get("extent", 4096)
            proj = projector(13, tx, ty, extent)
            inside = box(0, 0, extent, extent)
            for feature in layer["features"]:
                for poly in polys(feature["geometry"]):
                    shape = Polygon(poly[0]).buffer(0).intersection(inside)
                    for part in getattr(shape, "geoms", [shape]):
                        if part.is_empty or part.geom_type != "Polygon" or part.area < 50:
                            continue
                        pts = [proj(px, py) for px, py in part.simplify(2.0).exterior.coords[:-1]]
                        if len(pts) >= 3:
                            water.append(pts)
    return {
        "ok": bool(buildings),
        "origin": ORIGIN,
        "zones": {k: [*local(v[0], v[1]), v[2]] for k, v in ZONES.items()},
        "stats": stats,
        "buildings": buildings,
        "roads": roads,
        "water": water,
        "attribution": "Map data © OpenStreetMap contributors",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pmtiles")
    parser.add_argument("out")
    args = parser.parse_args()
    try:
        data = run(args.pmtiles)
    except Exception:
        traceback.print_exc()
        data = {"ok": False, "buildings": [], "roads": [], "water": []}
    print(f"stats={data.get('stats')} buildings={len(data['buildings'])} "
          f"roads={len(data['roads'])} water={len(data['water'])} ok={data['ok']}")
    with open(args.out, "w") as handle:
        json.dump(data, handle, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
