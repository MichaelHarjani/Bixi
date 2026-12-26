"""Usage per resident: how many of the people living near a station ride, and who rides in the rush hours?

Typical summer weekday = Monday – Friday, May – October 2025 (comparable across cities whatever their winter).
  * Residents near a station: GHSL 2025 population cells within 500 m of a station (see coverage.py), each cell assigned
    to its nearest station, so every resident is counted once.
  * Morning rush = trips starting 7 – 10 am; evening rush = trips starting 4 – 7 pm.
  * Bikes in motion = trips per hour × mean trip duration (Little's law), per hour of the day.

  data/cities/_summary/rush_city.parquet      per city: residents, weekday trips, AM/PM rush trips, peak bikes in motion
  data/cities/_summary/rush_stations.parquet  per station: residents, AM departures, PM arrivals (per weekday)

Trips are not people: the data has no rider id. A commuter rides twice a day, so riders ≈ trips / 2 at most.
Visitors and people who work (not live) near stations also ride, so per-resident figures are upper bounds.

Usage:  uv run python scripts/cities/rush.py [city ...]
"""
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
import coverage as cv  # noqa: E402
from common import CITIES  # noqa: E402

OUT = CITIES / "_summary"
WHERE = "year = 2025 AND month BETWEEN 5 AND 10 AND dow < 5"


def run(city):
    p = CITIES / city / "trips.parquet"
    name = "regexp_replace({col}, '^[0-9]{{4}} ', '')" if city == "vancouver" else "{col}"
    s_name, e_name = name.format(col="start_station"), name.format(col="end_station")
    days = duckdb.sql(f"SELECT count(DISTINCT started_at::DATE) FROM '{p}' WHERE {WHERE}").fetchall()[0][0]
    hourly = duckdb.sql(f"""SELECT hour, count(*) / {days} AS trips, avg(duration_s) / 3600 AS mean_h
                           FROM '{p}' WHERE {WHERE} GROUP BY 1 ORDER BY 1""").df()
    hourly["in_motion"] = hourly.trips * hourly.mean_h          # Little's law, per hour
    am = hourly[hourly.hour.between(7, 9)]
    pm = hourly[hourly.hour.between(16, 18)]

    # residents per station: population cells within 500 m, assigned to the nearest station
    st = duckdb.sql(f"""SELECT station, lat, lng FROM '{OUT}/stations.parquet'
                        WHERE city = '{city}' AND trips >= 52""").df()
    poly = cv.boundary(city)
    c = poly.centroid
    st = st[np.hypot((st.lng - c.x) * np.cos(np.radians(c.y)), st.lat - c.y) * 111 < 30].reset_index(drop=True)
    pad = 0.02
    w, s, e, n = poly.bounds
    w, s, e, n = min(w, st.lng.min()) - pad, min(s, st.lat.min()) - pad, max(e, st.lng.max()) + pad, max(n, st.lat.max()) + pad
    pop, lon, lat = cv.population((w, s, e, n))
    LON, LAT = np.meshgrid(lon, lat)
    kx = 111_320 * np.cos(np.radians(c.y))
    d, idx = cKDTree(np.c_[st.lng * kx, st.lat * 110_574]).query(
        np.c_[LON.ravel() * kx, LAT.ravel() * 110_574], distance_upper_bound=cv.WALK_M + 1)
    ok = d <= cv.WALK_M
    st["residents"] = np.bincount(idx[ok], weights=pop.ravel()[ok], minlength=len(st))[:len(st)]
    flows = duckdb.sql(f"""
        SELECT station, sum(am_out) / {days} AS am_departures, sum(pm_in) / {days} AS pm_arrivals,
               sum(am_in) / {days} AS am_arrivals, sum(pm_out) / {days} AS pm_departures FROM (
            SELECT {s_name} AS station, count(*) FILTER (WHERE hour BETWEEN 7 AND 9) AS am_out,
                   count(*) FILTER (WHERE hour BETWEEN 16 AND 18) AS pm_out, 0 AS am_in, 0 AS pm_in
            FROM '{p}' WHERE {WHERE} GROUP BY 1
            UNION ALL
            SELECT {e_name}, 0, 0, count(*) FILTER (WHERE hour(ended_at) BETWEEN 7 AND 9),
                   count(*) FILTER (WHERE hour(ended_at) BETWEEN 16 AND 18)
            FROM '{p}' WHERE {WHERE} GROUP BY 1) GROUP BY 1""").df()
    st = st.merge(flows, on="station", how="left").fillna(0)
    st["city"] = city
    served = st.residents.sum()
    row = dict(city=city, weekdays=days, residents_near=served, weekday_trips=hourly.trips.sum(),
               am_trips=am.trips.sum(), pm_trips=pm.trips.sum(),
               am_peak_in_motion=am.in_motion.max(), pm_peak_in_motion=pm.in_motion.max(),
               peak_in_motion=hourly.in_motion.max(), peak_hour=int(hourly.loc[hourly.in_motion.idxmax(), "hour"]),
               # trips that start at a station with residents around it, in the morning: "leaving home"
               am_departures_residential=st.am_departures.sum(), pm_arrivals_residential=st.pm_arrivals.sum())
    row["trips_per_100"] = 100 * row["weekday_trips"] / served
    row["am_per_100"] = 100 * row["am_trips"] / served
    row["pm_per_100"] = 100 * row["pm_trips"] / served
    print(f"  {city}: {served / 1e6:.2f}M residents near stations; {row['weekday_trips']:,.0f} trips/weekday = "
          f"{row['trips_per_100']:.1f} per 100; AM {row['am_trips']:,.0f} ({row['am_per_100']:.1f}/100), "
          f"PM {row['pm_trips']:,.0f} ({row['pm_per_100']:.1f}/100); peak in motion {row['peak_in_motion']:,.0f} at {row['peak_hour']}h")
    hourly["city"] = city
    return row, st, hourly


if __name__ == "__main__":
    cities = sys.argv[1:] or list(cv.BOUNDARY)
    res = [run(c) for c in cities]
    pd.DataFrame([r for r, _, _ in res]).to_parquet(OUT / "rush_city.parquet", index=False)
    pd.concat([s for _, s, _ in res]).to_parquet(OUT / "rush_stations.parquet", index=False)
    pd.concat([h for _, _, h in res]).to_parquet(OUT / "rush_hourly.parquet", index=False)
    print("wrote", OUT / "rush_city.parquet")
