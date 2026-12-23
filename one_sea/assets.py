"""Fetch CC0 scanned textures and models from Poly Haven into one_sea_assets/ (runs on the GitHub runner)."""
import json
import sys
import urllib.request
from pathlib import Path

UA = {"User-Agent": "one-sea-film/1.0"}
API = "https://api.polyhaven.com"
TEXTURES = {"sand": ["coast_sand_05", "coast_sand_01", "aerial_beach_01", "sandy_gravel_02"]}
MODELS = {"rock_a": ["boulder_01", "coast_rocks_01", "rock_07"], "rock_b": ["coast_rocks_05", "rock_moss_set_01", "namaqualand_boulder_02", "rock_09"]}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read()


def save(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(get(url))


def main(out):
    out, report = Path(out), {}
    for name, options in TEXTURES.items():
        for a in options:
            try:
                f = json.loads(get(f"{API}/files/{a}"))
                got = {}
                for key, want in (("Diffuse", "col"), ("nor_gl", "nor"), ("Rough", "rough"), ("Displacement", "disp")):
                    if key in f:
                        res = f[key].get("2k") or f[key]["1k"]
                        fmt = "jpg" if "jpg" in res else "png"
                        p = out / name / f"{want}.{fmt}"
                        save(res[fmt]["url"], p)
                        got[want] = str(p)
                if "col" in got:
                    report[name] = dict(asset=a, **got)
                    break
            except Exception as e:
                print("skip", a, e)
    for name, options in MODELS.items():
        for a in options:
            try:
                g = json.loads(get(f"{API}/files/{a}"))["gltf"]
                g = (g.get("2k") or g["1k"])["gltf"]
                p = out / name / f"{a}.gltf"
                save(g["url"], p)
                for rel, inc in g["include"].items():
                    save(inc["url"], out / name / rel)
                report[name] = dict(asset=a, gltf=str(p))
                break
            except Exception as e:
                print("skip", a, e)
    (out / "report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
