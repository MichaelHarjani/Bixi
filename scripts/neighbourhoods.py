"""People, stations and trips by neighbourhood: does BIXI's use follow where people live?

Sources (downloaded once into data/census/):
  * Statistics Canada, 2021 census: population by dissemination area (blocks of ~600 people, table 98-10-0015), how
    residents commute (98-10-0480) and jobs by place of work (98-10-0498), both by census tract, plus the
    boundary files from geo.statcan.gc.ca
  * Ville de Montréal: the 91 "quartiers de référence en habitation" (city neighbourhoods and linked cities)
  * GHSL 2025 population grid (data/population/, see scripts/cities/coverage.py), used only to place each dissemination
    area's residents inside it, so that parks and industrial land stay empty. Totals are the census's.

Writes data/processed/neighbourhoods/:
  units.parquet     one row per borough / linked city / suburb (level 'borough') and per neighbourhood (level 'quartier'):
                    pop, km2, stations, trips (started there in 2025), jobs, workers, car, bike, wkb
  stations.parquet  every station of the 2025 season (May – Oct): trips per day in service, residents and jobs within
                    500 m, other stations within 1 km, km from downtown, share of commuters who drive, new (since 2022)
  new.parquet       the same for every new location since 2022, in its first season. New = more than 120 m from any station
                    of the previous season and in service for 60+ days

Station names that sit within 50 m of each other (renamed or moved across the street) count as one station in units.parquet,
and a station counts if it was used on 30+ days.

Usage:  uv run python scripts/neighbourhoods.py
"""
import json
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "notebooks"), str(ROOT / "scripts" / "cities")]
from coverage import population  # noqa: E402
from mtl_map import boroughs  # noqa: E402

RAW, OUT = ROOT / "data" / "census", ROOT / "data" / "processed" / "neighbourhoods"
RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
TRIPS = ROOT / "data" / "processed" / "trips.parquet"
BOX = (-74.35, 45.25, -73.15, 45.85)                     # greater Montréal
KX, KY = 111_320 * np.cos(np.radians(45.52)), 110_574    # metres per degree
DOWNTOWN = (-73.572, 45.504)
WALK_M = 500
SUBURBS = ["Laval", "Longueuil", "Boucherville", "Saint-Lambert", "Terrebonne", "Sainte-Julie", "Deux-Montagnes",
           "Saint-Eustache"]                             # off the island, with BIXI stations in 2025
QUARTIERS = ("https://donnees.montreal.ca/dataset/f38c91a1-e33f-4475-a112-3b84b1c60c1e/resource/"
             "a80e611f-5336-4306-ba2a-fd657f0f00fa/download/quartierreferencehabitation.geojson")
BOUNDARIES = "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer"
xy = lambda lng, lat: np.c_[np.asarray(lng) * KX, np.asarray(lat) * KY]


# ------------------------------------------------------------------ downloads
def fetch(url, name, data=None):
    dest = RAW / name
    if not dest.exists():
        print("downloading", name)
        req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0 (bike-share-analysis)"})
        dest.write_bytes(urllib.request.urlopen(req, timeout=300).read())
    return dest


def features(path):
    return [(f["properties"], shape(f["geometry"])) for f in json.loads(path.read_text())["features"]]


def boundary(layer, name):
    """All features of one Statistics Canada boundary layer that touch BOX, 1,000 at a time."""
    dest = RAW / name
    if not dest.exists():
        feats = []
        while True:
            q = dict(where="1=1", geometry=",".join(map(str, BOX)), geometryType="esriGeometryEnvelope", inSR=4326, outSR=4326,
                     spatialRel="esriSpatialRelIntersects", outFields="*", f="geojson", geometryPrecision=6,
                     resultOffset=len(feats), resultRecordCount=1000)
            page = json.load(urllib.request.urlopen(f"{BOUNDARIES}/{layer}/query", urllib.parse.urlencode(q).encode(), timeout=300))
            feats += page["features"]
            if len(page["features"]) < 1000:
                break
        dest.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    return features(dest)


def table(pid):
    """Path of a Statistics Canada table's CSV."""
    if not (RAW / f"{pid}.csv").exists():
        with zipfile.ZipFile(fetch(f"https://www150.statcan.gc.ca/n1/en/tbl/csv/{pid}-eng.zip", f"{pid}.zip")) as z:
            z.extract(f"{pid}.csv", RAW)
    return RAW / f"{pid}.csv"


con = duckdb.connect()

# ------------------------------------------------------------------ residents, on a ~90 m grid
da = pd.DataFrame([dict(id=p["DGUID"], g=g) for p, g in boundary(12, "dissemination_areas.geojson")]).drop_duplicates("id", ignore_index=True)
pop = con.sql(f"""SELECT DGUID, try_cast(COLUMNS('.*Population, 2021.*') AS DOUBLE) AS n
                  FROM read_csv('{table("98100015")}', all_varchar=true, strict_mode=false)""").df().drop_duplicates("DGUID").set_index("DGUID").n
da["n"] = da.id.map(pop).fillna(0)
grid, lon, lat = population(BOX)
LON, LAT = (a.ravel() for a in np.meshgrid(lon, lat))
i, d = shapely.STRtree(da.g.values).query(shapely.points(LON, LAT), predicate="intersects")
cells = pd.DataFrame(dict(i=i, d=d)).drop_duplicates("i")
cells["lng"], cells["lat"], w = LON[cells.i], LAT[cells.i], pd.Series(grid.ravel()[cells.i], index=cells.index)
total, size = w.groupby(cells.d).transform("sum"), w.groupby(cells.d).transform("size")
cells["n"] = da.n.values[cells.d] * np.where(total > 0, w / total.where(total > 0, 1), 1 / size)
small = da.index.difference(cells.d)                     # areas too small to hold a grid cell: one point each
p = shapely.point_on_surface(da.g.values[small])
cells = pd.concat([cells, pd.DataFrame(dict(lng=shapely.get_x(p), lat=shapely.get_y(p), n=da.n.values[small]))], ignore_index=True)
assert abs(cells.n.sum() - da.n.sum()) < 1
print(f"{da.n.sum():,.0f} residents in {len(da):,} dissemination areas")

# ------------------------------------------------------------------ commuting and jobs, by census tract
ct = pd.DataFrame([dict(id=p["DGUID"], g=g) for p, g in boundary(11, "census_tracts.geojson")]).drop_duplicates("id", ignore_index=True)
mode = con.sql(f"""SELECT DGUID, "Main mode of commuting (21)" AS mode, try_cast(COLUMNS('.*Total - Place of work status.*') AS DOUBLE) AS n
                   FROM read_csv('{table("98100480")}', all_varchar=true) WHERE DGUID LIKE '2021S0507462%'
                   AND "Time leaving for work (7)" LIKE 'Total%' AND "Commuting duration (7)" LIKE 'Total%'""").df()
mode = mode.pivot_table(index="DGUID", columns="mode", values="n")
jobs = con.sql(f"""SELECT DGUID, try_cast(COLUMNS('.*Total - Employment income.*') AS DOUBLE) AS n
                   FROM read_csv('{table("98100498")}', all_varchar=true) WHERE DGUID LIKE '2021S0507462%'
                   AND "Place of work status (3)" = 'Usual place of work'""").df().set_index("DGUID").n
ct["jobs"] = ct.id.map(jobs).fillna(0)
for col, name in {"workers": "Total - Main mode of commuting", "car": "Car, truck or van", "bike": "Bicycle"}.items():
    ct[col] = ct.id.map(mode[name]).fillna(0)
ct_tree = shapely.STRtree(ct.g.values)
gx, gy = (a.ravel() for a in np.meshgrid(np.arange(BOX[0], BOX[2], 0.0014), np.arange(BOX[1], BOX[3], 0.001)))
i, c = ct_tree.query(shapely.points(gx, gy), predicate="intersects")
job_pts = pd.DataFrame(dict(i=i, c=c)).drop_duplicates("i")     # jobs spread evenly over their tract, ~110 m apart
job_pts["n"] = ct.jobs.values[job_pts.c] / job_pts.groupby("c").i.transform("size")
job_xy = xy(gx[job_pts.i], gy[job_pts.i])

# ------------------------------------------------------------------ neighbourhoods and boroughs
ev = con.sql(f"""SELECT start_name AS name, start_lat AS lat, start_lng AS lng, started_at::DATE AS d, count(*) AS trips, 0 AS arrivals
                 FROM '{TRIPS}' WHERE year = 2025 AND start_lat IS NOT NULL GROUP BY ALL
                 UNION ALL SELECT end_name, end_lat, end_lng, ended_at::DATE, 0, count(*)
                 FROM '{TRIPS}' WHERE year = 2025 AND end_lat IS NOT NULL GROUP BY ALL""").df()
names = ev.groupby("name")[["lat", "lng"]].median()
pairs = cKDTree(xy(names.lng, names.lat)).query_pairs(50, output_type="ndarray")
names["loc"] = connected_components(coo_matrix((np.ones(len(pairs)), pairs.T), shape=(len(names),) * 2), directed=False)[1]
ev["loc"] = ev.name.map(names["loc"])
st = ev.groupby("loc").agg(trips=("trips", "sum"), days=("d", "nunique")).join(names.groupby("loc")[["lat", "lng"]].median())
st["open"] = st.days >= 30
units = [("borough", n, n, g) for n, g in boroughs().values()]
units += [("borough", p["CSDNAME"], p["CSDNAME"], g) for p, g in boundary(9, "municipalities.geojson") if p["CSDNAME"] in SUBURBS]
units += [("quartier", p["nom_qr"], p["nom_arr"] or p["nom_mun"], g) for p, g in features(fetch(QUARTIERS, "quartiers.geojson"))]
cell_pts, st_pts, ct_pts = shapely.points(cells.lng, cells.lat), shapely.points(st.lng, st.lat), shapely.point_on_surface(ct.g.values)
rows = []
for level, name, borough, g in units:
    shapely.prepare(g)
    here, tracts = shapely.contains(g, st_pts), ct[shapely.contains(g, ct_pts)]
    centre = xy([g.centroid.x], [g.centroid.y]) - xy(*[[v] for v in DOWNTOWN])
    rows.append(dict(level=level, name=name, borough=borough, pop=cells.n[shapely.contains(g, cell_pts)].sum(),
                     km2=shapely.transform(g, lambda a: a * [KX, KY]).area / 1e6, stations=int((here & st.open).sum()),
                     trips=int(st.trips[here].sum()), km_downtown=float(np.hypot(*centre.T)[0]) / 1000,
                     **tracts[["jobs", "workers", "car", "bike"]].sum(), wkb=shapely.to_wkb(g)))
units = pd.DataFrame(rows)
units.to_parquet(OUT / "units.parquet", index=False)

# ------------------------------------------------------------------ stations, season by season
panel = con.sql(f"""
    WITH ends AS (SELECT start_name AS name, started_at::DATE AS d, start_lat AS lat, start_lng AS lng FROM '{TRIPS}'
                  WHERE year >= 2021 AND month BETWEEN 5 AND 10
                  UNION ALL SELECT end_name, ended_at::DATE, end_lat, end_lng FROM '{TRIPS}' WHERE year >= 2021 AND month BETWEEN 5 AND 10)
    SELECT name, year(d) AS year, count(*) / 2.0 / count(DISTINCT d) AS per_day, count(DISTINCT d) AS days,
           median(lat) AS lat, median(lng) AS lng FROM ends WHERE lat IS NOT NULL GROUP BY ALL""").df()
cell_tree, job_tree = cKDTree(xy(cells.lng, cells.lat)), cKDTree(job_xy)


def describe(t, season):
    """What surrounds each station of t, given all the stations of its season."""
    at = xy(t.lng, t.lat)
    i, c = ct_tree.query(shapely.points(t.lng, t.lat), predicate="intersects")
    tract = pd.Series(c, index=i).groupby(level=0).first().reindex(range(len(t)))
    drive = (ct.car / ct.workers.where(ct.workers > 0)).reindex(tract).to_numpy()
    return t.assign(km_downtown=np.hypot(*(at - xy(*[[v] for v in DOWNTOWN])).T) / 1000,
                    residents=[cells.n.values[k].sum() for k in cell_tree.query_ball_point(at, WALK_M)],
                    jobs=[job_pts.n.values[k].sum() for k in job_tree.query_ball_point(at, WALK_M)],
                    neighbours=[len(k) - 1 for k in cKDTree(xy(season.lng, season.lat)).query_ball_point(at, 1000)], drive=drive)


new = []
for y in range(2022, panel.year.max() + 1):
    before, now = panel[panel.year == y - 1], panel[(panel.year == y) & (panel.days >= 60)]
    gap = cKDTree(xy(before.lng, before.lat)).query(xy(now.lng, now.lat))[0]
    new.append(describe(now[gap > 120], now))
new = pd.concat(new, ignore_index=True)
new.to_parquet(OUT / "new.parquet", index=False)
season = panel[(panel.year == 2025) & (panel.days >= 60)]
stations = describe(season, season).assign(new=lambda t: t.name.isin(new.name))
stations.to_parquet(OUT / "stations.parquet", index=False)

# ------------------------------------------------------------------ checks
b, q_ = units[units.level == "borough"].set_index("name"), units[units.level == "quartier"]
print(f"{len(b)} boroughs and cities, {len(q_)} neighbourhoods; island population {q_['pop'].sum():,.0f} (census: 2,004,265)")
print(f"{st.open.sum():,} stations; {b.trips.sum() / st.trips.sum():.2%} of 2025 trips start inside a borough or city listed")
far = new.km_downtown > 6
print(f"{len(new)} new locations since 2022; beyond 6 km: {far.mean():.0%} of locations, "
      f"{new.residents[far].sum() / new.residents.sum():.0%} of nearby residents, {new.per_day[far].sum() / new.per_day.sum():.0%} of trips")
for f in RAW.glob("981*.csv"):                           # ~1 GB unpacked; the zips stay
    f.unlink()
