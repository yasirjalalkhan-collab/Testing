"""Buildings, roads and water around one city of cities.json as local metres.

    python3 flight_map/fetch_map.py area.pmtiles map.json CITY

Reuses karachi_landing/fetch_data.py with one zone. Map data (c) OpenStreetMap contributors (ODbL).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "karachi_landing"))
import fetch_data  # noqa: E402

CITY = json.load(open(Path(__file__).with_name("cities.json")))[sys.argv[3]]
LAT, LON = CITY["lat"], CITY["lon"]
fetch_data.ORIGIN = (LAT, LON)
fetch_data.KX = 111319.49 * fetch_data.math.cos(fetch_data.math.radians(LAT))   # same projection as the satellite picture
fetch_data.KY = 111319.49
fetch_data.ZONES = {"city": (LAT, LON, 6500)}
tiles_for = fetch_data.tiles_for
fetch_data.tiles_for = lambda la, lo, r, z: tiles_for(LAT, LON, 21000, z) if z == 13 else tiles_for(la, lo, r, z)
data = fetch_data.run(sys.argv[1])
b = data["buildings"]
data["stats"]["buildings"] = len(b)
data["stats"]["with_height"] = sum(1 for x in b if x["h"])
print(data["stats"], "roads", len(data["roads"]), "water", len(data["water"]))
json.dump(data, open(sys.argv[2], "w"), separators=(",", ":"))
