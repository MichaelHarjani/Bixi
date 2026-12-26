"""How much of each city does its bike share actually cover?

  * City boundary: OpenStreetMap administrative relation (Overpass) → data/cities/<city>/boundary.json
  * Population: GHSL GHS-POP 2025 estimate, 3 arc-second (~90 m) grid (EU Joint Research Centre),
    tiles in data/population/
  * Stations: every station with ≥ 52 trips (one a week) started in 2025 (data/cities/_summary/stations.parquet)

For every ~90 m population cell: is it inside the city, and is it within WALK_M (500 m, a ~6-minute walk) of a station?

  data/cities/_summary/coverage.parquet   city, city_pop, covered_pop (in the city, ≤ 500 m), coverage,
                                          served_pop (anyone ≤ 500 m, in or outside the city), trips_2025
  data/cities/_summary/coverage_grid_<city>.npz   downsampled grid for maps

Usage:  uv run python scripts/cities/coverage.py [city ...]
"""
import json
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import rasterio
import rasterio.windows
import shapely
from scipy.spatial import cKDTree
from shapely.ops import polygonize, unary_union

sys.path.insert(0, str(Path(__file__).parent))
from common import CITIES, CITY_INFO  # noqa: E402

POP = Path(__file__).resolve().parents[2] / "data" / "population"
OUT = CITIES / "_summary"
WALK_M = 500

# OSM administrative boundary used as "the city": (name, admin_level). Core city only — several systems also serve
# neighbours (Bluebikes: Cambridge/Somerville/Brookline…; Bay Wheels: Oakland/Berkeley/San José; BIXI: Longueuil,
# Westmount…). Those residents still count in served_pop.
BOUNDARY = {
    "montreal": ("Montréal", "8"), "toronto": ("Toronto", "6|8"), "vancouver": ("Vancouver", "8"),
    "nyc": ("New York", "5"), "chicago": ("Chicago", "8"), "dc": ("District of Columbia", "4"),
    "boston": ("Boston", "8"), "sf": ("San Francisco", "6|8"), "london": ("Greater London", "5"),
    "oslo": ("Oslo", "4|7"), "mexico_city": ("Ciudad de México", "4"),
}


def overpass(q):
    for i in range(6):
        try:
            req = urllib.request.Request("https://overpass-api.de/api/interpreter",
                                         data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "bikeshare-analysis/1.0"})
            return json.loads(urllib.request.urlopen(req, timeout=300).read())
        except Exception as ex:  # noqa: BLE001
            print("  overpass:", ex)
            time.sleep(15 * 2 ** i)
    raise SystemExit("overpass failed")


def boundary(city):
    f = CITIES / city / "boundary.json"
    if not f.exists():
        name, lvl = BOUNDARY[city]
        lat, lng = CITY_INFO[city][2], CITY_INFO[city][3]
        d = overpass(f"""[out:json][timeout:250];
is_in({lat},{lng})->.a;
rel(pivot.a)["boundary"="administrative"]["admin_level"~"^({lvl})$"]["name"="{name}"];
out geom;""")
        if not d["elements"]:
            raise SystemExit(f"no boundary for {city}")
        f.write_text(json.dumps(d["elements"][0]))
    rel = json.loads(f.read_text())
    lines = [shapely.LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
             for m in rel["members"] if m["type"] == "way" and m.get("role") in ("outer", "") and "geometry" in m]
    poly = unary_union(list(polygonize(unary_union(lines))))
    print(f"  {city}: boundary '{rel['tags'].get('name')}' admin_level {rel['tags'].get('admin_level')}")
    return poly


def tile_of(lat, lng):
    # GHSL 3ss tiles are 10° squares offset from whole degrees: R1 starts at 89.0996°N, C1 at 180.0079°W
    return f"R{int((89.0996 - lat) // 10) + 1}_C{int((lng + 180.0079) // 10) + 1}"


def population(bounds):
    """(pop[rows, cols], lon[cols], lat[rows]) for a lon/lat box, mosaicking tiles where needed (London spans 0°)."""
    from rasterio.merge import merge
    w, s, e, n = bounds
    tiles = sorted({tile_of(la, lo) for la in (s, n) for lo in (w, e)})
    srcs = []
    for t in tiles:
        z = POP / f"GHS_POP_E2025_GLOBE_R2023A_4326_3ss_V1_0_{t}.zip"
        tif = next(x for x in zipfile.ZipFile(z).namelist() if x.endswith(".tif"))
        srcs.append(rasterio.open(f"zip://{z}!/{tif}"))
    arr, t = merge(srcs, bounds=(w, s, e, n), nodata=0)
    for src in srcs:
        src.close()
    pop = arr[0].astype(float)
    pop[pop < 0] = 0
    lon = t.c + (np.arange(pop.shape[1]) + 0.5) * t.a
    lat = t.f + (np.arange(pop.shape[0]) + 0.5) * t.e
    return pop, lon, lat


def run(city):
    poly = boundary(city)
    st = duckdb.sql(f"""SELECT lat, lng, trips FROM '{OUT}/stations.parquet'
                        WHERE city = '{city}' AND trips >= 52""").df()
    # keep stations within 30 km of the city (drops test stations far away, e.g. Citi Bike's Los Angeles one)
    c = poly.centroid
    st = st[np.hypot((st.lng - c.x) * np.cos(np.radians(c.y)), st.lat - c.y) * 111 < 30]
    pad = 0.02
    w, s, e, n = poly.bounds
    w, s, e, n = min(w, st.lng.min()) - pad, min(s, st.lat.min()) - pad, max(e, st.lng.max()) + pad, max(n, st.lat.max()) + pad
    pop, lon, lat = population((w, s, e, n))
    LON, LAT = np.meshgrid(lon, lat)
    kx = 111_320 * np.cos(np.radians(c.y))
    tree = cKDTree(np.c_[st.lng * kx, st.lat * 110_574])
    d, _ = tree.query(np.c_[LON.ravel() * kx, LAT.ravel() * 110_574], distance_upper_bound=WALK_M + 1)
    near = (d <= WALK_M).reshape(pop.shape)
    inside = shapely.contains_xy(poly, LON, LAT)
    trips = duckdb.sql(f"SELECT trips FROM '{OUT}/yearly.parquet' WHERE city = '{city}' AND year = 2025").fetchall()[0][0]
    row = dict(city=city, boundary=BOUNDARY[city][0], city_pop=pop[inside].sum(), covered_pop=pop[inside & near].sum(),
               served_pop=pop[near].sum(), stations=len(st), trips_2025=trips,
               city_area_km2=inside.sum() * (abs(lon[1] - lon[0]) * kx) * (abs(lat[1] - lat[0]) * 110_574) / 1e6,
               covered_area_km2=(inside & near).sum() * (abs(lon[1] - lon[0]) * kx) * (abs(lat[1] - lat[0]) * 110_574) / 1e6)
    row["coverage"] = row["covered_pop"] / row["city_pop"]
    print(f"  {city}: {row['city_pop'] / 1e6:.2f}M residents, {row['coverage']:.0%} within {WALK_M} m of a station; "
          f"{row['served_pop'] / 1e6:.2f}M served in total")
    # downsample ×3 (~270 m) for maps
    k = 3
    h, wd = pop.shape[0] // k * k, pop.shape[1] // k * k
    agg = lambda a, f: f(a[:h, :wd].reshape(h // k, k, wd // k, k), axis=(1, 3))
    np.savez_compressed(OUT / f"coverage_grid_{city}.npz", pop=agg(pop, np.sum), near=agg(near.astype(float), np.mean) > 0.5,
                        inside=agg(inside.astype(float), np.mean) > 0.5, lon=lon[:wd].reshape(-1, k).mean(1),
                        lat=lat[:h].reshape(-1, k).mean(1),
                        boundary=np.array(shapely.to_wkt(poly), dtype=object), allow_pickle=True)
    return row


if __name__ == "__main__":
    cities = sys.argv[1:] or list(BOUNDARY)
    rows = [run(c) for c in cities]
    f = OUT / "coverage.parquet"
    df = pd.DataFrame(rows)
    if f.exists():
        old = pd.read_parquet(f)
        df = pd.concat([old[~old.city.isin(df.city)], df])
    df.to_parquet(f, index=False)
    print(df.round(3).to_string())
