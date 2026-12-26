"""Station elevations (OpenTopoData public API, SRTM 30 m DEM; 100 points/request, 1 request/s) → data/cities/_summary/elevation.parquet.

Usage:  uv run python scripts/cities/elevation.py [city ...]     (default: every city in stations.parquet)
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import CITIES  # noqa: E402

OUT = CITIES / "_summary" / "elevation.parquet"
st = duckdb.sql(f"SELECT city, station, lat, lng FROM '{CITIES}/_summary/stations.parquet'").df()
have = pd.read_parquet(OUT) if OUT.exists() else pd.DataFrame(columns=["city", "station", "elev_m"])
cities = sys.argv[1:] or sorted(st.city.unique())
rows = []
for c in cities:
    g = st[(st.city == c) & ~st.station.isin(have[have.city == c].station)].reset_index(drop=True)
    for i in range(0, len(g), 100):
        b = g.iloc[i:i + 100]
        url = "https://api.opentopodata.org/v1/srtm30m?locations=" + "|".join(f"{a:.5f},{o:.5f}" for a, o in zip(b.lat, b.lng))
        e = None
        for wait in (0, 5, 15, 60, 120):
            time.sleep(wait)
            try:
                e = [r["elevation"] for r in json.loads(urllib.request.urlopen(url, timeout=60).read())["results"]]
                break
            except Exception as ex:  # 429 → back off
                print("retry", c, i, ex, flush=True)
        if e is None:
            raise SystemExit(f"elevation API kept failing for {c}")
        rows.append(pd.DataFrame({"city": c, "station": b.station.values, "elev_m": e}))
        time.sleep(1.2)
    have = pd.concat([have] + rows)
    rows = []
    have.to_parquet(OUT, index=False)   # save after every city, so a rate-limit stop keeps what we have
    print(c, len(g), flush=True)
