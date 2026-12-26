"""Street-route speeds: how much of a city's low straight-line speed is just detours?

For a sample of 2025 weekday 7–9 am A → B trips (1–5 km straight-line), route each station pair on the
OpenStreetMap bike network (scripts/bike_routing.py: bike paths preferred, motorways excluded, one-ways ignored)
and compare the route length with the straight line.

  data/cities/<city>/osm/roads_1.json      OSM streets/paths around the city's stations (Overpass)
  data/cities/_summary/route_speeds.parquet city, bike_type, trips, detour (route km / line km), line km/h, route km/h

Montréal reuses data/geo/osm. Usage:  uv run python scripts/cities/route_speeds.py vancouver mexico_city ...
"""
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
from bike_routing import OSM, Router  # noqa: E402
from common import CITIES  # noqa: E402

OUT = CITIES / "_summary" / "route_speeds.parquet"
HIGHWAYS = ("trunk|trunk_link|primary|primary_link|secondary|secondary_link|tertiary|tertiary_link|unclassified|"
            "residential|living_street|cycleway|path|pedestrian|footway|service|track|bridleway")
SAMPLE = 30_000


def fetch_roads(city, bbox):
    d = CITIES / city / "osm"
    d.mkdir(exist_ok=True)
    dest = d / "roads_1.json"
    if dest.exists():
        return d
    s, w, n, e = bbox
    q = f"""[out:json][timeout:300];
way["highway"~"^({HIGHWAYS})$"]["access"!~"private|no"]["area"!="yes"]({s},{w},{n},{e});
out body geom qt;"""
    for i in range(6):
        try:
            req = urllib.request.Request("https://overpass-api.de/api/interpreter",
                                         data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "bikeshare-analysis/1.0"})
            body = urllib.request.urlopen(req, timeout=400).read()
            if body.lstrip().startswith(b"{"):
                dest.write_bytes(body)
                print(f"  {city}: {len(body) / 1e6:.0f} MB of OSM roads")
                return d
        except Exception as ex:  # noqa: BLE001
            print("  overpass error:", ex)
        time.sleep(20 * 2 ** i)
    raise SystemExit(f"could not fetch OSM roads for {city}")


def run(city):
    p = CITIES / city / "trips.parquet"
    trips = duckdb.sql(f"""SELECT * FROM (
        SELECT start_station AS s, end_station AS e, start_lat AS slat, start_lng AS slng, end_lat AS elat, end_lng AS elng,
               coalesce(bike_type, 'unknown') AS bike_type, distance_km, duration_s
        FROM '{p}' WHERE year = 2025 AND dow < 5 AND hour BETWEEN 7 AND 9 AND start_station <> end_station
          AND distance_km BETWEEN 1 AND 5 AND NOT starts_with(start_station, '~') AND NOT starts_with(end_station, '~'))
        USING SAMPLE {SAMPLE} ROWS (reservoir, 42)""").df()
    lat0 = float(trips.slat.median())
    if city == "montreal":
        osm = OSM
    else:
        pad = 0.01
        lat, lng = np.r_[trips.slat, trips.elat], np.r_[trips.slng, trips.elng]   # quantiles: ignore stray test stations
        bbox = (np.quantile(lat, 0.001) - pad, np.quantile(lng, 0.001) - pad,
                np.quantile(lat, 0.999) + pad, np.quantile(lng, 0.999) + pad)
        osm = fetch_roads(city, bbox)
    r = Router(osm, lat0)
    a, da = r.snap(trips.slng.values, trips.slat.values)
    b, db = r.snap(trips.elng.values, trips.elat.values)
    trips["a"], trips["b"] = a, b
    paths = r.routes(set(zip(a, b)), log=None)
    km = {k: (r.path_m(v) / 1000 if v is not None and len(v) > 1 else np.nan) for k, v in paths.items()}
    trips["route_km"] = [km[k] for k in zip(a, b)]
    ok = (da < 150) & (db < 150) & trips.route_km.notna().values
    print(f"  {city}: {ok.mean():.0%} of {len(trips):,} sampled trips routed")
    trips = trips[ok].copy()
    trips["detour"] = trips.route_km / trips.distance_km
    trips["line_kmh"] = trips.distance_km / (trips.duration_s / 3600)
    trips["route_kmh"] = trips.route_km / (trips.duration_s / 3600)
    trips["city"] = city
    print(f"  {city}: routed {len(trips):,} trips, median detour {trips.detour.median():.2f}, "
          f"{trips.line_kmh.median():.1f} km/h straight-line → {trips.route_kmh.median():.1f} km/h on the street")
    trips.to_parquet(CITIES / city / "route_sample.parquet", index=False)
    return trips


if __name__ == "__main__":
    res = [run(c) for c in sys.argv[1:]]
    summ = pd.concat(res).groupby(["city", "bike_type"]).agg(
        trips=("detour", "size"), detour=("detour", "median"),
        line_kmh=("line_kmh", "median"), route_kmh=("route_kmh", "median")).reset_index()
    if OUT.exists():
        old = pd.read_parquet(OUT)
        summ = pd.concat([old[~old.city.isin(summ.city)], summ])
    summ.to_parquet(OUT, index=False)
    print(summ.round(2).to_string())
