"""Download CC0 MakeHuman asset packs and Poly Haven surfaces; keep the ones the film needs in a small branch."""
import json
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 one-sea-film/1.0"}
BASE = "https://static.makehumancommunity.org/assets/assetpacks/"
PACKS = ["makehuman_system_assets", "bodyparts05", "skins02", "shirts01", "shirts02", "shirts03", "pants01", "hats01", "hats02", "hats03", "hats04", "poses01", "makehuman_system_poses"]


def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=180).read()


def main(out):
    out = Path(out)
    (out / "zips").mkdir(parents=True, exist_ok=True)
    log = []
    for p in PACKS:
        try:
            page = get(BASE + p + ".html").decode("utf8", "replace")
            (out / f"{p}.txt").write_text(re.sub(r"\s*\n\s*", "\n", re.sub(r"<[^>]+>", "\n", page)))
            links = [urllib.parse.urljoin(BASE, x) for x in re.findall(r'href="([^"]+\.zip)"', page)]
            log.append(f"{p}: {links}")
            for u in links:
                try:
                    data = get(u)
                    f = out / "zips" / f"{p}.zip"
                    f.write_bytes(data)
                    z = zipfile.ZipFile(f)
                    (out / f"{p}.list").write_text("\n".join(f"{i.file_size:>10} {i.filename}" for i in z.infolist()))
                    log.append(f"  ok {len(data) / 1e6:.1f} MB")
                    break
                except Exception as e:
                    log.append(f"  fail {u} {e}")
        except Exception as e:
            log.append(f"{p}: page failed {e}")
    (out / "packs.log").write_text("\n".join(log))
    print("\n".join(log))


if __name__ == "__main__":
    main(sys.argv[1])
