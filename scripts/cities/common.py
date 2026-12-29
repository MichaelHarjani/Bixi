"""Shared pieces of the multi-city bike-share pipeline.

Every city script loads its own raw files into a DuckDB relation with (at least) these columns,
then calls `finalize()`:

  started_at, ended_at   TIMESTAMP, local wall-clock time
  start_station, end_station   VARCHAR (name or id as published)
  start_lat, start_lng, end_lat, end_lng   DOUBLE, NULL where the city doesn't publish them
  member     BOOLEAN, NULL where not published
  bike_type  VARCHAR 'classic' / 'electric', NULL where not published

finalize() derives duration, distance, speed and calendar fields, applies the same cleaning rules
used for BIXI (drop ≤ 60 s, ≥ 24 h, ≥ 50 km/h straight-line, missing end), and writes
data/cities/<city>/trips.parquet.
"""

import csv
import json
import time
import urllib.request
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
CITIES = ROOT / "data" / "cities"

# city -> (display name, system, lat, lng, IANA timezone) — the coordinates are only used for weather
CITY_INFO = {
    "montreal": ("Montréal", "BIXI", 45.508, -73.569, "America/Toronto"),
    "toronto": ("Toronto", "Bike Share Toronto", 43.653, -79.383, "America/Toronto"),
    "sf": ("San Francisco Bay Area", "Bay Wheels", 37.775, -122.418, "America/Los_Angeles"),
    "nyc": ("New York", "Citi Bike", 40.741, -73.990, "America/New_York"),
    "chicago": ("Chicago", "Divvy", 41.882, -87.629, "America/Chicago"),
    "dc": ("Washington, DC", "Capital Bikeshare", 38.900, -77.035, "America/New_York"),
    "boston": ("Boston", "Bluebikes", 42.358, -71.060, "America/New_York"),
    "vancouver": ("Vancouver", "Mobi", 49.283, -123.121, "America/Vancouver"),
    "london": ("London", "Santander Cycles", 51.507, -0.128, "Europe/London"),
    "oslo": ("Oslo", "Oslo Bysykkel", 59.913, 10.739, "Europe/Oslo"),
    "mexico_city": ("Mexico City", "Ecobici", 19.432, -99.133, "America/Mexico_City"),
}


def city_dir(city):
    d = CITIES / city
    d.mkdir(parents=True, exist_ok=True)
    return d


def connect():
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    con.execute("""
    CREATE OR REPLACE MACRO haversine_km(lat1, lng1, lat2, lng2) AS
        2 * 6371 * asin(sqrt(pow(sin(radians(lat2 - lat1) / 2), 2) +
            cos(radians(lat1)) * cos(radians(lat2)) * pow(sin(radians(lng2 - lng1) / 2), 2)))""")
    return con


def finalize(con, relation, city):
    """Derive common fields, clean, write parquet and print a per-year summary."""
    out = city_dir(city) / "trips.parquet"
    con.execute(f"""
    CREATE OR REPLACE TEMP TABLE _all AS
    SELECT '{city}' AS city, started_at, ended_at,
           CAST(epoch(ended_at) - epoch(started_at) AS BIGINT) AS duration_s,
           start_station, end_station, start_lat, start_lng, end_lat, end_lng,
           member, bike_type,
           haversine_km(start_lat, start_lng, end_lat, end_lng) AS distance_km
    FROM ({relation})""")
    stats = con.sql("""
    SELECT count(*) AS raw,
           count(*) FILTER (WHERE started_at IS NULL) AS bad_start_time,
           count(*) FILTER (WHERE ended_at IS NULL OR end_station IS NULL) AS no_end,
           count(*) FILTER (WHERE duration_s <= 60) AS under_1min,
           count(*) FILTER (WHERE duration_s >= 86400) AS over_1day,
           count(*) FILTER (WHERE distance_km / nullif(duration_s / 3600.0, 0) >= 50) AS too_fast
    FROM _all""").df()
    print(stats.T.to_string(header=False))
    con.execute(f"""
    COPY (
        SELECT *,
               CASE WHEN start_station IS DISTINCT FROM end_station AND duration_s > 0
                    THEN distance_km / (duration_s / 3600.0) END AS speed_kph,
               year(started_at) AS year, month(started_at) AS month,
               hour(started_at) AS hour, isodow(started_at) - 1 AS dow
        FROM _all
        WHERE started_at IS NOT NULL AND ended_at IS NOT NULL AND end_station IS NOT NULL
          AND duration_s > 60 AND duration_s < 86400
          AND (distance_km IS NULL OR distance_km / (duration_s / 3600.0) < 50)
        ORDER BY started_at
    ) TO '{out}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 1000000)""")
    print(con.sql(f"""
    SELECT year, count(*) AS trips, count(DISTINCT start_station) AS stations,
           round(avg(member::INT), 3) AS member_share, round(avg((bike_type = 'electric')::INT), 3) AS ebike_share,
           round(avg((start_lat IS NOT NULL)::INT), 3) AS has_coords,
           round(median(duration_s) / 60, 1) AS median_min
    FROM '{out}' GROUP BY 1 ORDER BY 1""").df().to_string(index=False))
    print(f"wrote {out} ({out.stat().st_size / 1e6:.0f} MB)")
    return out


def download(url, dest, ua="Mozilla/5.0 (bike-share-analysis)"):
    """Download url to dest unless it already exists (resumes nothing; re-run deletes partials)."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.rename(dest)
    return dest


def fetch_weather(city, start="2010-01-01", end=None):
    """Daily weather for the city centre from Open-Meteo's historical archive (ERA5 reanalysis),
    so every city is measured the same way. Writes data/cities/<city>/weather_daily.csv."""
    import datetime as dt

    _, _, lat, lng, tz = CITY_INFO[city]
    end = end or (dt.date.today() - dt.timedelta(days=6)).isoformat()  # archive lags ~5 days
    url = ("https://archive-api.open-meteo.com/v1/archive?"
           f"latitude={lat}&longitude={lng}&start_date={start}&end_date={end}&timezone={tz}"
           "&daily=temperature_2m_max,temperature_2m_min,temperature_2m_mean,precipitation_sum,"
           "rain_sum,snowfall_sum,wind_speed_10m_max")
    for i in range(6):
        try:
            d = json.loads(urllib.request.urlopen(url, timeout=120).read())["daily"]
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == 5:
                raise
            time.sleep(15 * 2 ** i)
    out = city_dir(city) / "weather_daily.csv"
    cols = {"time": "date", "temperature_2m_max": "tmax", "temperature_2m_min": "tmin",
            "temperature_2m_mean": "tmean", "precipitation_sum": "precip_mm", "rain_sum": "rain_mm",
            "snowfall_sum": "snow_cm", "wind_speed_10m_max": "wind_max_kmh"}
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols.values())
        w.writerows(zip(*(d[k] for k in cols)))
    print(f"wrote {out} ({len(d['time'])} days)")
    return out


def zips_to_parquet(zips, out_dir, con=None):
    """Convert every CSV inside the given zips (recursing into zips-within-zips) to one zstd Parquet file
    each, all columns as text with normalised names (lower case, spaces → underscores). CSVs go through a
    temporary file that is deleted right away, so big systems never need their full CSV size on disk.
    Already-converted files are skipped, so this is safe to re-run."""
    import io
    import tempfile
    import zipfile

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    con = con or connect()

    def walk(zf, prefix):
        for info in zf.infolist():
            name = Path(info.filename).name
            if info.is_dir() or info.filename.startswith("__MACOSX") or name.startswith("._"):
                continue
            if name.lower().endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(zf.read(info))) as inner:
                    yield from walk(inner, prefix)
            elif name.lower().endswith(".csv"):
                yield zf, info, f"{prefix}{Path(name).stem}"

    import re

    for z in zips:
        zdate = re.match(r"\d{6}", Path(z).name)
        with zipfile.ZipFile(z) as zf:
            for src, info, stem in walk(zf, ""):
                # Divvy's 202601 zip holds a CSV mislabelled 202501 (it is January 2026): trust the zip's date
                if zdate and re.match(r"\d{6}", stem) and not stem.startswith(zdate.group()):
                    stem = f"{zdate.group()}__{stem}"
                target = out_dir / f"{stem}.parquet"
                if target.exists():
                    continue
                with tempfile.NamedTemporaryFile(suffix=".csv", dir=out_dir) as tmp:
                    with src.open(info) as fh:
                        while chunk := fh.read(1 << 24):
                            tmp.write(chunk)
                    tmp.flush()
                    con.execute(f"""COPY (SELECT * FROM read_csv('{tmp.name}', all_varchar=true, normalize_names=true,
                                                            ignore_errors=true, header=true))
                                    TO '{target}.part' (FORMAT parquet, COMPRESSION zstd)""")
                Path(f"{target}.part").rename(target)
                print(f"  {target.name}", flush=True)


def lyft_trips(files):
    """SELECT over the standard Lyft trip format (ride_id, rideable_type, started_at, …, member_casual),
    used by Bay Wheels (Apr 2020+), Citi Bike (Feb 2021+), Divvy (Apr 2020+), Capital Bikeshare (May 2020+)
    and Bluebikes (Apr 2023+).

    E-bikes can be left outside stations, so those trips have no station name. Rather than dropping them,
    they get a pseudo-station from their coordinates rounded to ~100 m ("~37.776,-122.418"). Duplicate
    ride_ids (files that overlap a month) are removed, and so are Divvy's scooter trips (September 2024 only)."""
    files = [str(f) for f in files]
    reader = (f"read_parquet({files!r}, union_by_name=true)" if files[0].endswith(".parquet") else
              f"read_csv({files!r}, all_varchar=true, union_by_name=true, ignore_errors=true)")
    return f"""
    SELECT TRY_CAST(started_at AS TIMESTAMP) AS started_at, TRY_CAST(ended_at AS TIMESTAMP) AS ended_at,
           coalesce(nullif(start_station_name, ''),
                    '~' || round(TRY_CAST(start_lat AS DOUBLE), 3) || ',' || round(TRY_CAST(start_lng AS DOUBLE), 3)) AS start_station,
           coalesce(nullif(end_station_name, ''),
                    '~' || round(TRY_CAST(end_lat AS DOUBLE), 3) || ',' || round(TRY_CAST(end_lng AS DOUBLE), 3)) AS end_station,
           TRY_CAST(start_lat AS DOUBLE) AS start_lat, TRY_CAST(start_lng AS DOUBLE) AS start_lng,
           TRY_CAST(end_lat AS DOUBLE) AS end_lat, TRY_CAST(end_lng AS DOUBLE) AS end_lng,
           member_casual = 'member' AS member,
           CASE WHEN rideable_type ILIKE '%electric%' THEN 'electric'
                WHEN rideable_type ILIKE '%classic%' OR rideable_type ILIKE '%docked%' THEN 'classic' END AS bike_type
    FROM {reader}
    WHERE coalesce(rideable_type, '') NOT ILIKE '%scooter%'
    QUALIFY row_number() OVER (PARTITION BY ride_id ORDER BY started_at) = 1"""
