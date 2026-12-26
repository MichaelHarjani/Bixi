"""Distance-vs-time tables for every city (2025, A→B trips only, i.e. start station ≠ end station):

  speed_bins.parquet   city, bike_type, km bin (0.25 km, ≤ 8 km), trips, p25/median/p75 minutes
  dist_time.parquet    city, bike_type, km bin (0.1 km), minute bin (1 min), trips   — for density plots
  commute.parquet      city, bike_type, trips, median km/h (straight-line) for weekday 7–9 am trips of 1–5 km
  stations.parquet     city, station, lat, lng, trips started there in 2025 (docked stations only)

Distances are straight lines between stations, so speeds understate the real riding speed (streets add ~30%).
Usage:  uv run python scripts/cities/speeds.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import CITIES, CITY_INFO, connect  # noqa: E402

OUT = CITIES / "_summary"
con = connect()
con.execute("SET threads = 16")
YEAR = 2025
ab = []
for c in CITY_INFO:
    p = CITIES / c / "trips.parquet"
    if p.exists():
        ab.append(f"""SELECT '{c}' AS city, coalesce(bike_type, 'unknown') AS bike_type, distance_km, duration_s / 60 AS min,
                             hour, dow FROM '{p}'
                      WHERE year = {YEAR} AND start_station <> end_station AND distance_km > 0.05""")
con.execute(f"CREATE TEMP TABLE ab AS {' UNION ALL '.join(ab)}")
con.execute(f"""COPY (SELECT city, bike_type, floor(distance_km * 4) / 4 + 0.125 AS km, count(*) AS trips,
                             quantile_cont(min, 0.25) AS p25, median(min) AS med, quantile_cont(min, 0.75) AS p75
                      FROM ab WHERE distance_km < 8 GROUP BY ALL) TO '{OUT}/speed_bins.parquet'""")
con.execute(f"""COPY (SELECT city, bike_type, floor(distance_km * 10)::INT AS km10, floor(min)::INT AS minute, count(*) AS trips
                      FROM ab WHERE distance_km < 8 AND min < 60 GROUP BY ALL) TO '{OUT}/dist_time.parquet'""")
con.execute(f"""COPY (SELECT city, bike_type, count(*) AS trips, median(distance_km / (min / 60)) AS kmh,
                             median(distance_km) AS km
                      FROM ab WHERE dow < 5 AND hour BETWEEN 7 AND 9 AND distance_km BETWEEN 1 AND 5 GROUP BY ALL)
                TO '{OUT}/commute.parquet'""")
# Mobi (Vancouver) names switch between '0482 East Blvd & 37th' and 'East Blvd & 37th' for the same station
name = lambda c: "regexp_replace(start_station, '^[0-9]{4} ', '')" if c == 'vancouver' else 'start_station'
st = [f"""SELECT '{c}' AS city, {name(c)} AS station, median(start_lat) AS lat, median(start_lng) AS lng, count(*) AS trips
          FROM '{CITIES / c / "trips.parquet"}' WHERE year = {YEAR} AND start_lat IS NOT NULL
            AND NOT starts_with(start_station, '~') GROUP BY ALL""" for c in CITY_INFO if (CITIES / c / "trips.parquet").exists()]
con.execute(f"COPY ({' UNION ALL '.join(st)}) TO '{OUT}/stations.parquet'")
print(con.sql(f"SELECT city, count(*) stations, sum(trips) trips FROM '{OUT}/stations.parquet' GROUP BY 1 ORDER BY 1").df().to_string())
print(con.sql(f"SELECT * FROM '{OUT}/commute.parquet' ORDER BY city, bike_type").df().to_string())
