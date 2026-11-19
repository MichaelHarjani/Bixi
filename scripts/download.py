"""Download and extract every trip-history archive listed on BIXI's open-data page.

Usage:  uv run python scripts/download.py [data_dir]

Archives go to <data_dir>/raw/, and each year's CSVs are extracted (flattened)
into <data_dir>/extracted/<year>/. Already-downloaded archives are skipped.
"""

import re
import sys
import urllib.request
import zipfile
from pathlib import Path

PAGE = "https://bixi.com/en/open-data/"
UA = {"User-Agent": "Mozilla/5.0 (bixi-open-data-downloader)"}

data = Path(sys.argv[1] if len(sys.argv) > 1 else "data")
raw, extracted = data / "raw", data / "extracted"
raw.mkdir(parents=True, exist_ok=True)

html = urllib.request.urlopen(urllib.request.Request(PAGE, headers=UA)).read().decode()
urls = sorted(set(re.findall(r"https://cdn\.bixi\.com/[^\"' ]+\.zip", html)))
print(f"found {len(urls)} archives")

for url in urls:
    dest = raw / url.rsplit("/", 1)[1]
    if not dest.exists():
        print("downloading", dest.name)
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA)) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.rename(dest)

    year = re.search(r"20\d\d", dest.name).group()
    out = extracted / year
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            target = out / Path(info.filename).name  # flatten, and never trust archive paths
            if not target.exists() or target.stat().st_size != info.file_size:
                print("  extracting", target)
                with z.open(info) as src, open(target, "wb") as f:
                    while chunk := src.read(1 << 20):
                        f.write(chunk)
# City of Montréal borough boundaries + land outline, for the maps in the notebooks
GEO_URLS = {
    "boroughs.geojson": "https://donnees.montreal.ca/dataset/9797a946-9da8-41ec-8815-f6b276dec7e9/resource/"
                        "e18bfd07-edc8-4ce8-8a5a-3b617662a794/download/limites-administratives-agglomeration.geojson",
    "land.geojson": "https://donnees.montreal.ca/dataset/b628f1da-9dc3-4bb1-9875-1470f891afb1/resource/"
                    "92cb062a-11be-4222-9ea5-867e7e64c5ff/download/limites-terrestres.geojson",
    "streets.geojson": "https://donnees.montreal.ca/dataset/984f7a68-ab34-4092-9204-4bdfcca767c5/resource/"
                       "9d3d60d8-4e7f-493e-8d6a-dcd040319d8d/download/geobase.json",
    "bike_lanes.geojson": "https://donnees.montreal.ca/dataset/5ea29f40-1b5b-4f34-85b3-7c67088ff536/resource/"
                          "0dc6612a-be66-406b-b2d9-59c9e1c65ebf/download/reseau_cyclable.geojson",
    "parks.geojson": "https://donnees.montreal.ca/dataset/2e9e4d2f-173a-4c3d-a5e3-565d79baa27d/resource/"
                     "35796624-15df-4503-a569-797665f8768e/download/espace_vert.json",
}
geo = data / "geo"
geo.mkdir(parents=True, exist_ok=True)
for name, url in GEO_URLS.items():
    if not (geo / name).exists():
        print("downloading", name)
        # the city's portal rejects non-browser user agents
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130"})
        (geo / name).write_bytes(urllib.request.urlopen(req).read())
print("done")
