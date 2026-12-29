"""Buildings, roads and water around the Defence coast (Karachi) as local metres.

    python3 flight_map/fetch_map.py area.pmtiles map.json

Reuses karachi_landing/fetch_data.py with one zone. Map data (c) OpenStreetMap contributors (ODbL).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "karachi_landing"))
import fetch_data  # noqa: E402

LAT, LON = 24.795, 67.055
fetch_data.ORIGIN = (LAT, LON)
fetch_data.KX = 111320.0 * fetch_data.math.cos(fetch_data.math.radians(LAT))
fetch_data.ZONES = {"defence": (LAT, LON, 6500)}
data = fetch_data.run(sys.argv[1])
b = data["buildings"]
data["stats"]["buildings"] = len(b)
data["stats"]["with_height"] = sum(1 for x in b if x["h"])
print(data["stats"], "roads", len(data["roads"]), "water", len(data["water"]))
json.dump(data, open(sys.argv[2], "w"), separators=(",", ":"))
