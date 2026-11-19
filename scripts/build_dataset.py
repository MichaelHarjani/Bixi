"""Unify every BIXI open-data year (2014 → present) into one Parquet file.

The source data comes in three formats:

  * 2014-2020  OD_*.csv (start_date, start_station_code, end_date, end_station_code,
               duration_sec, is_member) + a Stations file per year (code, name, lat, lng)
  * 2021       same trip columns but stations keyed by `emplacement_pk_*` / `pk`
  * 2022+      one CSV per year with station name, borough (arrondissement) and
               coordinates inline and epoch-millisecond timestamps. No member flag
               and no duration column.

Output: data/processed/trips.parquet with one row per trip and these columns

  started_at, ended_at       local Montreal time (naive TIMESTAMP)
  duration_s                 seconds
  start_name, start_lat, start_lng, start_borough
  end_name,   end_lat,   end_lng,   end_borough
  is_member                  BOOLEAN (NULL from 2022 onward, not published)
  era                        'legacy' (2014-2021) or 'modern' (2022+)
  distance_km                straight-line (haversine) start → end
  speed_kph                  distance_km / duration (NULL for round trips)
  year, month, hour, dow     dow: 0=Monday … 6=Sunday

Usage:  uv run python scripts/build_dataset.py [data_dir]
"""

import sys
import time
from pathlib import Path

import duckdb

DATA = Path(sys.argv[1] if len(sys.argv) > 1 else "data").resolve()
SRC = DATA / "extracted"
OUT = DATA / "processed"
OUT.mkdir(parents=True, exist_ok=True)

DB = OUT / "_build.duckdb"  # scratch DB so 90M+ rows can spill to disk
DB.unlink(missing_ok=True)
con = duckdb.connect(str(DB))
con.execute("SET TimeZone = 'America/Montreal'")
con.execute("PRAGMA threads=16")

t0 = time.time()


def step(msg):
    print(f"[{time.time() - t0:7.1f}s] {msg}", flush=True)


# ---------------------------------------------------------------- legacy stations
step("legacy stations")
station_rows = []
for year in range(2014, 2022):
    d = SRC / str(year)
    f = next(p for p in d.iterdir() if "tation" in p.name)
    station_rows.append(
        f"""SELECT {year} AS year, CAST(COLUMNS('(?i)^(code|pk)$') AS VARCHAR) AS code,
                   name, latitude AS lat, longitude AS lng
            FROM read_csv('{f}', header=true, all_varchar=false)"""
    )
con.execute("CREATE OR REPLACE TABLE legacy_stations AS " + " UNION ALL ".join(station_rows))

# ---------------------------------------------------------------- legacy trips
step("legacy trips (2014-2021)")
legacy_files = sorted(str(p) for y in range(2014, 2021) for p in (SRC / str(y)).glob("OD_*.csv"))
con.execute(
    f"""
CREATE OR REPLACE TABLE legacy_raw AS
SELECT CAST(start_date AS TIMESTAMP) AS started_at,
       CAST(end_date AS TIMESTAMP)   AS ended_at,
       CAST(start_station_code AS VARCHAR) AS start_code,
       CAST(end_station_code AS VARCHAR)   AS end_code,
       CAST(duration_sec AS BIGINT) AS duration_s,
       CAST(is_member AS INTEGER) = 1 AS is_member
FROM read_csv({legacy_files!r}, header=true, union_by_name=true,
              types={{'start_station_code':'VARCHAR','end_station_code':'VARCHAR'}})
UNION ALL
SELECT CAST(start_date AS TIMESTAMP), CAST(end_date AS TIMESTAMP),
       CAST(emplacement_pk_start AS VARCHAR), CAST(emplacement_pk_end AS VARCHAR),
       CAST(duration_sec AS BIGINT), CAST(is_member AS INTEGER) = 1
FROM read_csv('{SRC / "2021" / "2021_donnees_ouvertes.csv"}', header=true,
              types={{'emplacement_pk_start':'VARCHAR','emplacement_pk_end':'VARCHAR'}})
"""
)

# ---------------------------------------------------------------- modern trips
step("modern trips (2022+)")
# The same borough is spelled several ways across years; normalise them.
con.execute(r"""
CREATE OR REPLACE MACRO clean_borough(b) AS
    CASE b WHEN 'LÎle-Bizard - Sainte-Geneviève' THEN 'L''Île-Bizard - Sainte-Geneviève'
           WHEN 'Le Vieux-Longueuil' THEN 'Longueuil'
           ELSE regexp_replace(b, '\s*[—–]\s*', ' - ', 'g') END
""")
modern_files = sorted(str(p) for y in range(2022, 2100) if (SRC / str(y)).exists()
                      for p in (SRC / str(y)).glob("*.csv"))
con.execute(
    f"""
CREATE OR REPLACE TABLE modern_raw AS
SELECT STARTSTATIONNAME AS start_name, clean_borough(STARTSTATIONARRONDISSEMENT) AS start_borough,
       STARTSTATIONLATITUDE AS start_lat, STARTSTATIONLONGITUDE AS start_lng,
       ENDSTATIONNAME AS end_name, clean_borough(ENDSTATIONARRONDISSEMENT) AS end_borough,
       ENDSTATIONLATITUDE AS end_lat, ENDSTATIONLONGITUDE AS end_lng,
       -- epoch ms (UTC) -> local Montreal wall-clock time
       CAST(timezone('America/Montreal', make_timestamptz(STARTTIMEMS * 1000)) AS TIMESTAMP) AS started_at,
       CAST(timezone('America/Montreal', make_timestamptz(ENDTIMEMS * 1000))   AS TIMESTAMP) AS ended_at
FROM read_csv({modern_files!r}, header=true, union_by_name=true,
              types={{'STARTTIMEMS':'BIGINT','ENDTIMEMS':'BIGINT',
                     'STARTSTATIONLATITUDE':'DOUBLE','STARTSTATIONLONGITUDE':'DOUBLE',
                     'ENDSTATIONLATITUDE':'DOUBLE','ENDSTATIONLONGITUDE':'DOUBLE'}})
"""
)

# ---------------------------------------------------------------- borough lookup
# Legacy station files have no borough. Borrow it from the nearest modern station
# (within 400 m) that the 2022+ data labels with an arrondissement.
step("borough lookup for legacy stations")
con.execute(
    """
CREATE OR REPLACE TABLE modern_stations AS
SELECT name, borough, avg(lat) AS lat, avg(lng) AS lng FROM (
    SELECT start_name AS name, start_borough AS borough, start_lat AS lat, start_lng AS lng FROM modern_raw
    UNION ALL
    SELECT end_name, end_borough, end_lat, end_lng FROM modern_raw
) WHERE name IS NOT NULL AND borough IS NOT NULL AND lat BETWEEN 45 AND 46
GROUP BY ALL
"""
)
con.execute(
    """
CREATE OR REPLACE MACRO haversine_km(lat1, lng1, lat2, lng2) AS
    2 * 6371 * asin(sqrt(
        pow(sin(radians(lat2 - lat1) / 2), 2) +
        cos(radians(lat1)) * cos(radians(lat2)) * pow(sin(radians(lng2 - lng1) / 2), 2)));

CREATE OR REPLACE TABLE legacy_stations_b AS
SELECT s.*, arg_min(m.borough, haversine_km(s.lat, s.lng, m.lat, m.lng)) FILTER (
           WHERE haversine_km(s.lat, s.lng, m.lat, m.lng) < 0.4) AS borough
FROM legacy_stations s, modern_stations m
GROUP BY ALL;
"""
)

# ---------------------------------------------------------------- unify
step("unify + derive features")
con.execute(
    """
CREATE OR REPLACE TABLE trips_all AS
WITH legacy AS (
    SELECT t.started_at, t.ended_at, t.duration_s,
           s.name AS start_name, s.lat AS start_lat, s.lng AS start_lng, s.borough AS start_borough,
           e.name AS end_name,   e.lat AS end_lat,   e.lng AS end_lng,   e.borough AS end_borough,
           t.is_member, 'legacy' AS era
    FROM legacy_raw t
    LEFT JOIN legacy_stations_b s ON s.year = year(t.started_at) AND s.code = t.start_code
    LEFT JOIN legacy_stations_b e ON e.year = year(t.started_at) AND e.code = t.end_code
), modern AS (
    SELECT started_at, ended_at,
           CAST(epoch(ended_at) - epoch(started_at) AS BIGINT) AS duration_s,
           start_name, start_lat, start_lng, start_borough,
           end_name, end_lat, end_lng, end_borough,
           CAST(NULL AS BOOLEAN) AS is_member, 'modern' AS era
    FROM modern_raw
)
SELECT *,
       haversine_km(start_lat, start_lng, end_lat, end_lng) AS distance_km,
       CASE WHEN duration_s > 0 AND start_name IS DISTINCT FROM end_name
            THEN haversine_km(start_lat, start_lng, end_lat, end_lng) / (duration_s / 3600.0) END AS speed_kph,
       year(started_at) AS year, month(started_at) AS month,
       hour(started_at) AS hour, isodow(started_at) - 1 AS dow
FROM (SELECT * FROM legacy UNION ALL SELECT * FROM modern)
"""
)

# ---------------------------------------------------------------- clean
# Same spirit as the BayWheels filters: drop trips that can't be real.
step("clean")
counts = con.execute(
    """
SELECT count(*) AS total,
       count(*) FILTER (WHERE ended_at IS NULL OR end_name IS NULL) AS no_end,
       count(*) FILTER (WHERE duration_s <= 60) AS under_1min,
       count(*) FILTER (WHERE duration_s >= 86400) AS over_1day,
       count(*) FILTER (WHERE speed_kph >= 50) AS too_fast,
       count(*) FILTER (WHERE start_lat NOT BETWEEN 45.3 AND 45.8 OR start_lng NOT BETWEEN -74.1 AND -73.3) AS outside_mtl
FROM trips_all
"""
).df()
print(counts.T.to_string(header=False))

con.execute(
    """
CREATE OR REPLACE TABLE trips AS
SELECT * FROM trips_all
WHERE ended_at IS NOT NULL AND end_name IS NOT NULL
  AND duration_s > 60 AND duration_s < 86400
  AND (speed_kph IS NULL OR speed_kph < 50)
  AND start_lat BETWEEN 45.3 AND 45.8 AND start_lng BETWEEN -74.1 AND -73.3
ORDER BY started_at
"""
)

step("write parquet")
con.execute(f"COPY trips TO '{OUT / 'trips.parquet'}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 1000000)")
con.execute("DROP TABLE legacy_raw; DROP TABLE modern_raw; DROP TABLE trips_all;")

print(con.execute(
    "SELECT year, era, count(*) AS trips, avg(is_member::INT) AS member_share, "
    "avg(start_borough IS NOT NULL::INT) AS has_borough FROM trips GROUP BY ALL ORDER BY year"
).df().to_string(index=False))
con.close()
DB.unlink(missing_ok=True)
step("done")
