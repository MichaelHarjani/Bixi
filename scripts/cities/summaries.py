"""Aggregate every city's trips.parquet into small comparison tables (data/cities/_summary/):

  daily.parquet     city, date, trips, members, casuals, ebike, median_min  (+ that day's weather)
  hourly.parquet    city, year, weekend, hour, trips
  duration.parquet  city, minute bucket (1-min, up to 60), trips   (last full year with data)
  yearly.parquet    city, year, trips, stations, member_share, ebike_share, median_min, median_km, months

Usage:  uv run python scripts/cities/summaries.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import CITIES, CITY_INFO, connect  # noqa: E402

OUT = CITIES / "_summary"
OUT.mkdir(exist_ok=True)
con = connect()
con.execute("SET threads = 16")
cities = [c for c in CITY_INFO if (CITIES / c / "trips.parquet").exists()]
print("cities:", ", ".join(cities))


def per_city(sql_template, name):
    parts = []
    for c in cities:
        p = CITIES / c / "trips.parquet"
        parts.append(sql_template.format(city=c, p=p))
        print(f"  {name}: {c}", flush=True)
    con.execute(f"COPY ({' UNION ALL '.join(parts)}) TO '{OUT / name}.parquet' (FORMAT parquet)")


per_city("""
SELECT d.*, w.tmax, w.tmin, w.tmean, w.precip_mm, w.rain_mm, w.snow_cm, w.wind_max_kmh FROM (
    SELECT '{city}' AS city, started_at::DATE AS date, count(*) AS trips,
           count(*) FILTER (WHERE member) AS members, count(*) FILTER (WHERE NOT member) AS casuals,
           count(*) FILTER (WHERE bike_type = 'electric') AS ebike, median(duration_s) / 60 AS median_min
    FROM '{p}' GROUP BY 2) d
LEFT JOIN read_csv('""" + str(CITIES) + """/{city}/weather_daily.csv') w USING (date)""", "daily")

per_city("""
SELECT '{city}' AS city, year, dow >= 5 AS weekend, hour, count(*) AS trips FROM '{p}' GROUP BY ALL""", "hourly")

per_city("""
SELECT '{city}' AS city, year, least(floor(duration_s / 60), 60)::INT AS minute, count(*) AS trips
FROM '{p}' GROUP BY ALL""", "duration")

per_city("""
SELECT '{city}' AS city, year, count(*) AS trips,
       -- Mobi names switch between '0482 East Blvd & 37th' and 'East Blvd & 37th' (same station)
       count(DISTINCT CASE WHEN '{city}' = 'vancouver' THEN regexp_replace(start_station, '^[0-9]{{4}} ', '') ELSE start_station END)
           FILTER (WHERE NOT starts_with(start_station, '~')) AS stations,
       avg(member::INT) AS member_share, avg((bike_type = 'electric')::INT) AS ebike_share,
       median(duration_s) / 60 AS median_min, median(distance_km) FILTER (WHERE start_station <> end_station) AS median_km,
       count(DISTINCT month) AS months, avg((start_station = end_station)::INT) AS round_trip_share
FROM '{p}' GROUP BY ALL""", "yearly")
print("wrote", OUT)
