"""Station capacity (docks) and elevation, for the station-pressure analysis.

  data/gbfs/station_information.json   BIXI's live GBFS feed: name, location and number of docks per station.
                                       It is a snapshot of *today's* network: in winter it lists only the
                                       winter stations, so some summer-only stations have no capacity.
  data/geo/station_elevation.csv       elevation (m) of every station used in the trip data since 2024,
                                       from the Open-Meteo elevation API (Copernicus 90 m DEM)

Usage:  uv run python scripts/fetch_stations.py
"""

import csv
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
GBFS = ROOT / "data" / "gbfs"
GBFS.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "bixi-analysis/1.0"}


def get(url, attempts=6):
    for i in range(attempts):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == attempts - 1:
                raise
            wait = 10 * 2 ** i
            print(f"  rate-limited, waiting {wait}s")
            time.sleep(wait)


(GBFS / "station_information.json").write_bytes(get("https://gbfs.velobixi.com/gbfs/2-2/en/station_information.json"))
print("wrote station_information.json")

stations = duckdb.sql(f"""
    SELECT start_name AS name, avg(start_lat) AS lat, avg(start_lng) AS lng
    FROM '{ROOT / "data/processed/trips.parquet"}' WHERE year >= 2024 GROUP BY 1 ORDER BY 1""").fetchall()
out = ROOT / "data" / "geo" / "station_elevation.csv"
rows = []
for k in range(0, len(stations), 100):  # the API takes up to 100 points per call
    chunk = stations[k:k + 100]
    lat = ",".join(f"{s[1]:.6f}" for s in chunk)
    lng = ",".join(f"{s[2]:.6f}" for s in chunk)
    elev = json.loads(get(f"https://api.open-meteo.com/v1/elevation?latitude={lat}&longitude={lng}"))["elevation"]
    rows += [(s[0], s[1], s[2], e) for s, e in zip(chunk, elev)]
    time.sleep(2)
with open(out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["name", "lat", "lng", "elevation_m"])
    w.writerows(rows)
print(f"wrote {out} ({len(rows)} stations)")
