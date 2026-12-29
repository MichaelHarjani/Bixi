"""The Lyft-run systems (Citi Bike, Divvy, Capital Bikeshare, Bluebikes) → common format.

All four publish monthly/quarterly/yearly zips on S3 in the standard Lyft format for recent years, and
each had its own "classic" format before that, whose headers drift from file to file:

  nyc      Citi Bike         tripdata              classic → Jan 2021 (tripduration/starttime/… or Trip Duration/Start Time/…)
  chicago  Divvy             divvy-tripdata        classic → Mar 2020 (trip_id/start_time/from_station_name/…; one 2018
                                                   file uses "01 - Rental Details Local Start Time"-style headers); no coordinates
  dc       Capital Bikeshare capitalbikeshare-data classic → Apr 2020 (Start date/Start station/Member type); no coordinates
  boston   Bluebikes         hubway-data           classic → Mar 2023 (same as Citi Bike's)

So the classic files are read one by one: each file's columns are matched by pattern (start time, end time,
start/end station name or id, lat/lng, user type). Classic trips without coordinates borrow their station's
coordinates from the Lyft-format years (station names are mostly stable). Every CSV is converted to Parquet
first (common.zips_to_parquet), so Citi Bike's ~150 GB of CSV never sits on disk.
Bluebikes posted September 2026 as a bare CSV instead of a zip, so monthly CSVs are read too. Its yearly
2011–2014 CSVs are not: Boston starts in 2015 here.

Usage:  uv run python scripts/cities/lyft_systems.py nyc|chicago|dc|boston
"""
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).parent))
from common import CITY_INFO, city_dir, connect, download, fetch_weather, finalize, lyft_trips, zips_to_parquet  # noqa: E402

SYSTEMS = {
    "nyc": ("tripdata", lambda k: not k.startswith("JC")),            # skip Jersey City
    "chicago": ("divvy-tripdata", lambda k: True),
    "dc": ("capitalbikeshare-data", lambda k: True),
    "boston": ("hubway-data", lambda k: True),
}
CITY = sys.argv[1]
TZ = CITY_INFO[CITY][4]
BUCKET, keep = SYSTEMS[CITY]
D = city_dir(CITY)
RAW, PQ = D / "raw", D / "parquet"
RAW.mkdir(exist_ok=True)

keys, token = [], None
while True:
    url = f"https://s3.amazonaws.com/{BUCKET}?list-type=2" + (f"&continuation-token={urllib.parse.quote(token)}" if token else "")
    x = urllib.request.urlopen(url, timeout=60).read().decode()
    keys += re.findall(r"<Key>([^<]+)</Key>", x)
    m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", x)
    if not m:
        break
    token = m.group(1)
zips = [download(f"https://s3.amazonaws.com/{BUCKET}/{k}", RAW / k) for k in keys if k.endswith(".zip") and keep(k)]
print(len(zips), "zips")

con = connect()
zips_to_parquet(sorted(zips), PQ, con)
for k in keys:                                                       # Bluebikes posted September 2026 as a bare CSV
    target = PQ / f"{Path(k).stem}.parquet"
    if re.match(r"\d{6}-.*\.csv$", k) and keep(k) and not target.exists():
        src = download(f"https://s3.amazonaws.com/{BUCKET}/{k}", RAW / k)
        con.execute(f"""COPY (SELECT * FROM read_csv('{src}', all_varchar=true, normalize_names=true,
                                                ignore_errors=true, header=true))
                        TO '{target}' (FORMAT parquet, COMPRESSION zstd)""")
        print(f"  {target.name}", flush=True)

files = sorted(PQ.glob("*.parquet"))
cols = {f: list(duckdb.sql(f"DESCRIBE SELECT * FROM '{f}'").df().column_name) for f in files}
new = [f for f in files if "ride_id" in cols[f]]
stations_files = [f for f in files if f not in new and not any(re.search(r"start|starttime", c) for c in cols[f])]
old = [f for f in files if f not in new and f not in stations_files]
print(f"{len(old)} classic-format files, {len(new)} Lyft-format files, {len(stations_files)} other (station lists) skipped")


def pick(columns, *patterns, exclude=None):
    """First column matching any regex pattern (in pattern order), else NULL."""
    for p in patterns:
        for c in columns:
            if re.search(p, c) and not (exclude and re.search(exclude, c)):
                return c
    return None


TS = ("['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M', '%m/%d/%Y %H:%M:%S', '%m/%d/%Y %H:%M', "
      "'%m/%d/%y %H:%M']")
parts = []
for f in old:
    cs = cols[f]
    st = pick(cs, r"^start_?time$", r"^start_?date$", r"start_time$", r"^starttime$", r"local_start_time")
    et = pick(cs, r"^stop_?time$", r"^end_?time$", r"^end_?date$", r"end_time$", r"^stoptime$", r"local_end_time")
    sn = pick(cs, r"^start_station_name$", r"^from_station_name$", r"^start_station$", r"start_station_name$")
    en = pick(cs, r"^end_station_name$", r"^to_station_name$", r"^end_station$", r"end_station_name$")
    sid = pick(cs, r"^start_station_id$", r"^from_station_id$", r"^start_station_number$", r"start_station_id$")
    eid = pick(cs, r"^end_station_id$", r"^to_station_id$", r"^end_station_number$", r"end_station_id$")
    slat, slng = pick(cs, r"^start_station_latitude$", r"^start_lat"), pick(cs, r"^start_station_longitude$", r"^start_lng", r"^start_lon")
    elat, elng = pick(cs, r"^end_station_latitude$", r"^end_lat"), pick(cs, r"^end_station_longitude$", r"^end_lng", r"^end_lon")
    ut = pick(cs, r"^user_?type$", r"^member_type$", r"user_type$", r"^member_casual$")
    bike = pick(cs, r"^bike_?id$", r"^bike_number$", r"bike_?id$")
    if not (st and et and (sn or sid) and (en or eid)):
        print(f"  skipping {f.name}: unrecognised columns {cs}")
        continue
    q = lambda c: f'"{c}"' if c else "NULL"
    # Some files are silently in UTC (e.g. Bluebikes Jan 2021 – Aug 2022). Real weekday evening peaks are at
    # 16–18h local, so a peak at 20h or later means UTC → convert those files to local time.
    pm_peak = con.sql(f"""
        SELECT hour(t) FROM (SELECT try_strptime({q(st)}, {TS}) AS t FROM '{f}')
        WHERE isodow(t) <= 5 AND hour(t) >= 12 GROUP BY 1 ORDER BY count(*) DESC LIMIT 1""").fetchall()
    utc = bool(pm_peak) and pm_peak[0][0] >= 20
    loc = lambda col: (f"timezone('{TZ}', timezone('UTC', try_strptime({q(col)}, {TS})))" if utc
                       else f"try_strptime({q(col)}, {TS})")
    if utc:
        print(f"  {f.name}: evening peak at {pm_peak[0][0]}h → treating as UTC")
    parts.append(f"""
    SELECT {loc(st)} AS started_at, {loc(et)} AS ended_at,
           coalesce({q(sn)}, {q(sid)}) AS start_station, coalesce({q(en)}, {q(eid)}) AS end_station,
           TRY_CAST({q(slat)} AS DOUBLE) AS start_lat, TRY_CAST({q(slng)} AS DOUBLE) AS start_lng,
           TRY_CAST({q(elat)} AS DOUBLE) AS end_lat, TRY_CAST({q(elng)} AS DOUBLE) AS end_lng,
           CASE WHEN lower({q(ut)}) IN ('subscriber', 'member', 'registered', 'annual member') THEN true
                WHEN lower({q(ut)}) IN ('customer', 'casual', 'dependent', 'casual member') THEN false END AS member,
           CAST(NULL AS VARCHAR) AS bike_type, {q(bike)} AS bike_id
    FROM '{f}'""")

con.execute(f"CREATE TEMP TABLE lyft AS {lyft_trips(new)}")
# Some yearly zips hold each month twice (a full-month CSV *and* the same month split into parts, e.g. Citi
# Bike 2013 and 2018), so classic trips are de-duplicated on time, stations and bike.
con.execute(f"""CREATE TEMP TABLE classic AS
    SELECT DISTINCT ON (started_at, ended_at, start_station, end_station, bike_id) * EXCLUDE (bike_id)
    FROM ({' UNION ALL '.join(parts)})""")
# classic trips without coordinates: borrow the station's coordinates from the Lyft-format years
con.execute("""
CREATE TEMP TABLE coords AS
SELECT start_station AS name, median(start_lat) AS lat, median(start_lng) AS lng
FROM lyft WHERE NOT starts_with(start_station, '~') AND start_lat IS NOT NULL GROUP BY 1""")
print(con.sql("""SELECT year(started_at) AS y, count(*) AS n, round(avg((start_lat IS NOT NULL)::INT), 3) AS own_coords,
                        round(avg((start_lat IS NOT NULL OR s.lat IS NOT NULL)::INT), 3) AS after_fill
                 FROM classic LEFT JOIN coords s ON s.name = start_station GROUP BY 1 ORDER BY 1""").df().to_string(index=False))
finalize(con, """
SELECT started_at, ended_at, start_station, end_station,
       coalesce(c.start_lat, s.lat) AS start_lat, coalesce(c.start_lng, s.lng) AS start_lng,
       coalesce(c.end_lat, e.lat) AS end_lat, coalesce(c.end_lng, e.lng) AS end_lng, member, bike_type
FROM classic c LEFT JOIN coords s ON s.name = c.start_station LEFT JOIN coords e ON e.name = c.end_station
WHERE started_at >= TIMESTAMP '2010-01-01'
UNION ALL
SELECT * FROM lyft""", CITY)
fetch_weather(CITY)
