"""Interactive map of every station and where the bikes flow, hour by hour (summer 2025).

Writes one self-contained HTML page (no external requests) with an hour slider and a weekday/weekend switch:

  dots    one per station. Size = trips starting or ending there that hour. Colour = net bikes:
          red gains bikes (more arrivals than departures), blue loses them.
  arrows  net movement between ~45 areas of nearby stations: trips A -> B minus trips B -> A.

Everything is an average per day, June to September 2025, from BIXI's published trips. Departures and flows
are counted in the hour the trip started, arrivals in the hour it ended. Trucks aren't in the trip data.

Usage:  uv run python scripts/make_hourly_flow.py [out.html]    (default: notebooks/media/hourly_flow.html)
Needs:  scripts/build_dataset.py, scripts/download.py and scripts/fetch_osm.py to have been run once.
"""

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import shapely
from scipy.spatial.distance import cdist
from shapely.geometry import LineString, Polygon, box
from shapely.ops import linemerge, polygonize, unary_union

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "notebooks"))
from mtl_map import boroughs  # noqa: E402

TEMPLATE = Path(__file__).with_name("hourly_flow_template.html")
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "notebooks" / "media" / "hourly_flow.html"

FROM, TO = "2025-06-01", "2025-10-01"           # TO is exclusive
BOUNDS = (-73.672, -73.512, 45.455, 45.567)     # lng0, lng1, lat0, lat1: the core network, about square
COS = np.cos(np.radians(45.52))
W = 1000                                        # map width in SVG units
H = W * (BOUNDS[3] - BOUNDS[2]) / ((BOUNDS[1] - BOUNDS[0]) * COS)
N_AREAS = 45
TOP_FLOWS = 40                                  # arrows kept per hour
MIN_FLOW = 1.0                                  # ... if they carry at least this many net bikes that hour
DAYS = ["Weekday", "Weekend"]


def project(lng, lat):
    x0, x1, y0, y1 = BOUNDS
    return (np.asarray(lng) - x0) / (x1 - x0) * W, (y1 - np.asarray(lat)) / (y1 - y0) * H


# ------------------------------------------------------------------ trips
con = duckdb.connect()
con.sql(f"""CREATE VIEW trips AS SELECT * FROM '{ROOT / "data/processed/trips.parquet"}'
            WHERE started_at >= TIMESTAMP '{FROM}' - INTERVAL 1 DAY AND started_at < TIMESTAMP '{TO}'""")


def events(end):
    """Trips per station, day type and hour, at the 'start' or 'end' of the trip."""
    return con.sql(f"""
        SELECT {end}_name AS name, (isodow({end}ed_at) > 5)::INT AS weekend, hour({end}ed_at)::INT AS hour,
               count(*)::BIGINT AS n
        FROM trips WHERE {end}ed_at >= TIMESTAMP '{FROM}' AND {end}ed_at < TIMESTAMP '{TO}'
        GROUP BY ALL""").df()


n_days = dict(con.sql(f"""SELECT (isodow(started_at) > 5)::INT, count(DISTINCT started_at::DATE)
                          FROM trips WHERE started_at >= TIMESTAMP '{FROM}' GROUP BY 1""").fetchall())
n_days = np.array([n_days[0], n_days[1]], dtype=float)

stations = con.sql("""
    SELECT name, median(lat) AS lat, median(lng) AS lng, count(*) AS n FROM (
        SELECT start_name AS name, start_lat AS lat, start_lng AS lng FROM trips
        UNION ALL SELECT end_name, end_lat, end_lng FROM trips)
    WHERE name IS NOT NULL AND lat IS NOT NULL AND lng IS NOT NULL
    GROUP BY name ORDER BY name""").df()
n_all = len(stations)
stations["x"], stations["y"] = project(stations.lng, stations.lat)
stations = stations[stations.x.between(0, W) & stations.y.between(0, H)].reset_index(drop=True)
index = {name: i for i, name in enumerate(stations.name)}

dep_all, arr_all = events("start"), events("end")


def per_day(df):
    """[day type, station, hour] average per day, for the stations on the map."""
    df = df[df.name.isin(index)]
    a = np.zeros((2, len(stations), 24))
    a[df.weekend.to_numpy(), df.name.map(index).to_numpy(int), df.hour.to_numpy()] = df.n.to_numpy()
    return a / n_days[:, None, None]


dep, arr = per_day(dep_all), per_day(arr_all)
system = np.zeros((2, 24))
for (we, h), n in dep_all.groupby(["weekend", "hour"]).n.sum().items():
    system[we, h] = n / n_days[we]


# ------------------------------------------------------------------ areas: k-means on station positions
def kmeans(xy, k, seed=1):
    centres = xy[np.random.default_rng(seed).choice(len(xy), k, replace=False)]
    for _ in range(200):
        label = cdist(xy, centres).argmin(axis=1)
        new = np.array([xy[label == j].mean(axis=0) if (label == j).any() else centres[j] for j in range(k)])
        if np.allclose(new, centres):
            break
        centres = new
    return np.unique(label, return_inverse=True)[1]


xy = stations[["x", "y"]].to_numpy()
stations["area"] = kmeans(xy, N_AREAS)
areas = []
for _, g in stations.groupby("area"):           # placed at the trip-weighted centre, named after the busiest station
    areas.append([g.loc[g.n.idxmax(), "name"].split(" (")[0],
                  round(float(np.average(g.x, weights=g.n)), 1), round(float(np.average(g.y, weights=g.n)), 1)])

con.register("station_area", stations[["name", "area"]])
od = con.sql(f"""
    SELECT a.area::INT AS a, b.area::INT AS b, (isodow(started_at) > 5)::INT AS weekend,
           hour(started_at)::INT AS hour, count(*)::BIGINT AS n
    FROM trips JOIN station_area a ON a.name = start_name JOIN station_area b ON b.name = end_name
    WHERE started_at >= TIMESTAMP '{FROM}' GROUP BY ALL""").df()
flow = np.zeros((2, 24, len(areas), len(areas)))
flow[od.weekend.to_numpy(), od.hour.to_numpy(), od.a.to_numpy(), od.b.to_numpy()] = od.n.to_numpy()
flow /= n_days[:, None, None, None]

flows = []                                      # [day type][hour] -> [from, to, net, there, back], biggest first
for d in range(2):
    flows.append([])
    for h in range(24):
        f = flow[d, h]
        net = f - f.T
        top = np.argsort(net, axis=None)[::-1][:TOP_FLOWS]
        flows[d].append([[int(i), int(j), round(float(net[i, j]), 1), round(float(f[i, j]), 1), round(float(f[j, i]), 1)]
                         for i, j in zip(*np.unravel_index(top, net.shape)) if net[i, j] >= MIN_FLOW])


# ------------------------------------------------------------------ basemap
def osm_water():
    """River and lake polygons, islands cut out (same construction as make_day_animation.py)."""
    polys = []
    for e in json.load(open(ROOT / "data/geo/osm/water.json"))["elements"]:
        if e["type"] == "way":
            c = [(p["lon"], p["lat"]) for p in e["geometry"]]
            if len(c) > 3 and c[0] == c[-1]:
                polys.append(Polygon(c).buffer(0))
            continue
        ring = lambda role: [LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
                             for m in e["members"] if m["type"] == "way" and m["role"] == role and "geometry" in m]
        outer = list(polygonize(linemerge(ring("outer")))) if ring("outer") else []
        if not outer:
            continue
        g = unary_union(outer)
        if ring("inner"):
            g = g.difference(unary_union(list(polygonize(linemerge(ring("inner"))))))
        polys.append(g.buffer(0))
    return unary_union(polys)


FRAME = box(-20, -20, W + 20, H + 20)


def svg_path(geom, tolerance=0.8, min_area=12):
    """Project a lng/lat geometry, clip it to the frame, simplify it, and return an SVG path (rings, evenodd)."""
    g = shapely.transform(geom, lambda c: np.column_stack(project(c[:, 0], c[:, 1])))
    g = g.buffer(0).intersection(FRAME).simplify(tolerance)
    d = []
    for p in getattr(g, "geoms", [g]):
        if p.geom_type != "Polygon" or p.area < min_area:
            continue
        for r in [p.exterior, *(i for i in p.interiors if Polygon(i).area >= min_area)]:
            d.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in list(r.coords)[:-1]) + "Z")
    return "".join(d)


LABELS = {"Downtown": (-73.5700, 45.4990), "Old Port": (-73.5520, 45.5040), "Plateau": (-73.5800, 45.5250),
          "Mile End": (-73.6000, 45.5240), "Mount Royal": (-73.5930, 45.5050), "Rosemont": (-73.5800, 45.5500),
          "Villeray": (-73.6200, 45.5450), "Hochelaga": (-73.5420, 45.5450), "NDG": (-73.6200, 45.4720),
          "Verdun": (-73.5700, 45.4600)}

# ------------------------------------------------------------------ write the page
net = arr - dep
payload = {
    "w": W, "h": round(H, 1), "days": DAYS, "nDays": n_days.astype(int).tolist(),
    "water": svg_path(osm_water()),
    "boroughs": "".join(svg_path(g) for _, g in boroughs().values()),
    "labels": [[t, *(round(float(v), 1) for v in project(*p))] for t, p in LABELS.items()],
    "stations": [[s.name_, round(s.x, 1), round(s.y, 1)]
                 for s in stations.rename(columns={"name": "name_"}).itertuples()],
    "arr": np.round(arr, 1).tolist(), "dep": np.round(dep, 1).tolist(),
    "system": np.round(system).astype(int).tolist(),
    "areas": areas, "flows": flows,
    "maxTotal": round(float((arr + dep).max()), 1),
    "netLimit": max(5, int(np.ceil(np.quantile(np.abs(net[(arr + dep) >= 1]), 0.98)))),
    "maxFlow": max(f[2] for day in flows for hour in day for f in hour),
}
data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
html = TEMPLATE.read_text(encoding="utf-8")
assert html.count("__DATA__") == 1, "the template needs exactly one __DATA__ placeholder"
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(html.replace("__DATA__", data), encoding="utf-8")

# ------------------------------------------------------------------ numbers to check before quoting any of them
on_map = dep_all[dep_all.name.isin(index)].n.sum() / dep_all.n.sum()
print(f"{OUT}  ({OUT.stat().st_size / 1e6:.1f} MB)")
print(f"{dep_all.n.sum():,} trips over {n_days[0]:.0f} weekdays and {n_days[1]:.0f} weekend days")
print(f"{len(stations):,} of {n_all:,} stations are inside the map; {on_map:.1%} of trips start at one of them")
print(f"{len(areas)} areas; colour limit ±{payload['netLimit']} bikes/h; biggest net flow {payload['maxFlow']} bikes/h")
for d, day in enumerate(DAYS):
    print(f"\n{day}: {system[d].sum():,.0f} trips a day, busiest hour {system[d].argmax()}:00 ({system[d].max():,.0f})")
    for h in (8, 12, 17, 22):
        o = net[d, :, h].argsort()
        name = lambda i: f"{stations.name[i].split(' (')[0]} {net[d, i, h]:+.0f}"
        line = f"  {h:2}:00  gains: {', '.join(map(name, o[::-1][:3]))} | loses: {', '.join(map(name, o[:3]))}"
        if flows[d][h]:
            a, b, v, *_ = flows[d][h][0]
            line += f" | top flow: {areas[a][0]} -> {areas[b][0]} {v:+.0f}"
        print(line)
