"""Bike Share Toronto → common format.

Source: City of Toronto open data, "Bike Share Toronto Ridership Data" (one file per year).
Format quirks handled here:
  * 2014-2015 is only monthly origin-destination *counts* (no times) → not trip-level, skipped
    (its "Station Key" sheet still provides early station coordinates).
  * 2016 is two Excel sheets (Q3, Q4) of trips in UTC, station *names* only, and Excel swapped day/month
    on some rows (Oct 1 stored as Jan 10) → swapped back when the month falls outside the quarter.
  * 2017 Q1–Q2 are day-first and in UTC; 2017-2023 otherwise M/D/YYYY H:MM local times, columns renamed/reordered over the years, text encoding varies
    per file (UTF-8, UTF-8 with BOM, Windows-1252) → everything is re-encoded to UTF-8 first.
  * Part of 2017 uses two-digit years; Nov 2022 is missing from the source; 2022-2023 user-type
    labels are broken (almost everyone "Casual Member" by mid-2023) → member = NULL for those years.
  * 2024+: ISO timestamps and a Bike_Model column (EFIT / EFIT G5 = e-bike, ICONIC = classic).
Station coordinates: today's GBFS station_information, plus the 2014-15 station key; stations
known only by name are matched to an id through the trips that carry both.

Usage:  uv run python scripts/cities/toronto.py
"""

import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import city_dir, connect, download, fetch_weather, finalize  # noqa: E402

CITY = "toronto"
D = city_dir(CITY)
RAW, CSV = D / "raw", D / "csv_utf8"
RAW.mkdir(exist_ok=True)
CSV.mkdir(exist_ok=True)

# ------------------------------------------------------------------ download
pkg = json.loads(urllib.request.urlopen(
    "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=bike-share-toronto-ridership-data",
    timeout=60).read())["result"]
for r in pkg["resources"]:
    download(r["url"], RAW / r["url"].rsplit("/", 1)[1])
print("downloaded", len(pkg["resources"]), "files")

# ------------------------------------------------------------------ re-encode every CSV to UTF-8
for z in sorted(RAW.glob("*.zip")):
    year = z.stem.rsplit("-", 1)[1]
    with zipfile.ZipFile(z) as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.filename.lower().endswith(".csv"):
                continue
            out = CSV / f"{year}_{Path(info.filename).name}"
            if out.exists():
                continue
            raw = zf.read(info)
            for enc in ("utf-8-sig", "cp1252"):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            out.write_text(text, encoding="utf-8")
print("csv files:", len(list(CSV.glob("*.csv"))))

# ------------------------------------------------------------------ 2016 (Excel)
x16 = CSV / "2016_trips.parquet"
if not x16.exists():
    parts = []
    for sheet, months in [("Q3", (7, 8, 9)), ("Q4", (10, 11, 12))]:
        name = next(s for s in pd.ExcelFile(RAW / "bikeshare-ridership-2016.xlsx").sheet_names if sheet in s)
        df = pd.read_excel(RAW / "bikeshare-ridership-2016.xlsx", sheet_name=name)
        for col in ("trip_start_time", "trip_stop_time"):
            t = pd.to_datetime(df[col])
            bad = ~t.dt.month.isin(months) & t.dt.day.isin(months)        # day/month swapped by Excel
            fixed = pd.to_datetime(dict(year=t.dt.year, month=t.dt.day, day=t.dt.month,
                                        hour=t.dt.hour, minute=t.dt.minute), errors="coerce")
            df[col] = t.where(~bad, fixed)
        parts.append(df)
    pd.concat(parts).to_parquet(x16)

# ------------------------------------------------------------------ stations: id -> coordinates
gbfs = json.loads(urllib.request.urlopen(
    "https://toronto.publicbikesystem.net/customer/gbfs/v2/en/station_information", timeout=60).read())
st = pd.DataFrame(gbfs["data"]["stations"])[["station_id", "name", "lat", "lon"]]
key = pd.read_excel(RAW / "bikeshare-ridership-2014-2015.xlsx", sheet_name="Station Key")
key = key.rename(columns={"Terminal": "station_id", "Station": "name", "Latitude": "lat", "Longitude": "lon"})
stations = pd.concat([st.assign(station_id=st.station_id.astype(str)),
                      key[["station_id", "name", "lat", "lon"]].assign(station_id=key.station_id.astype(str))]
                     ).drop_duplicates("station_id")

con = connect()
con.register("stations", stations)
f = lambda pattern: str(CSV / pattern)


def date_format(path):
    """2017-18 files are month-first or day-first depending on the quarter: look for a first field > 12."""
    import csv as _csv
    with open(path, encoding="utf-8") as fh:
        rows = _csv.DictReader(fh)
        col = next(c for c in rows.fieldnames if c.strip().lower() in ("trip_start_time", "start time"))
        firsts = [int(r[col].split("/")[0]) for _, r in zip(range(50_000), rows) if r[col]]
    dayfirst = max(firsts) > 12
    return "%d/%m/%Y %H:%M" if dayfirst else "%m/%d/%Y %H:%M"


early = []
for p in sorted(CSV.glob("201[78]_*.csv")):
    fmt = date_format(p)
    header = p.open(encoding="utf-8").readline().strip().split(",")
    sid = "from_station_id" if "from_station_id" in header else "NULL"   # some 2017 files have names only
    eid = "to_station_id" if "to_station_id" in header else "NULL"
    print(f"  {p.name}: {fmt}{'' if sid != 'NULL' else ' (no station ids)'}")
    # the day-first files (2017 Q1–Q2) are also in UTC, like 2016: their commute peaks land 4–5 h late
    tz = (lambda c: f"timezone('America/Toronto', timezone('UTC', {c}))") if fmt.startswith("%d") else (lambda c: c)
    early.append(f"""
SELECT {tz(f"fix_year(try_strptime(trip_start_time, ['{fmt}', '{fmt}:%S']))")} AS started_at,
       {tz(f"fix_year(try_strptime(trip_stop_time, ['{fmt}', '{fmt}:%S']))")} AS ended_at,
       CAST({sid} AS VARCHAR) AS start_id, from_station_name AS start_name,
       CAST({eid} AS VARCHAR) AS end_id, to_station_name AS end_name,
       user_type, CAST(NULL AS VARCHAR) AS bike_model
FROM read_csv('{p}', all_varchar=true, ignore_errors=true)""")

# part of 2017 writes two-digit years ("7/1/17"), which parse as year 17 AD
con.execute("CREATE MACRO fix_year(ts) AS CASE WHEN year(ts) < 100 THEN ts + INTERVAL 2000 YEAR ELSE ts END")
con.execute(f"""
CREATE TEMP TABLE raw AS
-- 2017–2018: lower-case names, month-first or day-first depending on the file
{" UNION ALL ".join(early)}
UNION ALL
-- 2019–2023: 'Start Time' MM/DD/YYYY HH:MM
SELECT try_strptime("Start Time", '%m/%d/%Y %H:%M'), try_strptime("End Time", '%m/%d/%Y %H:%M'),
       "Start Station Id", "Start Station Name", "End Station Id", "End Station Name",
       "User Type", NULL
FROM read_csv(['{f("2019_*.csv")}', '{f("202[0-3]_*.csv")}'], all_varchar=true, union_by_name=true, ignore_errors=true)
UNION ALL
-- 2024+: ISO timestamps, bike model
SELECT TRY_CAST(Start_Time AS TIMESTAMP), TRY_CAST(End_Time AS TIMESTAMP),
       Start_Station_Id, Start_Station_Name, regexp_replace(End_Station_Id, '\\.0$', ''), End_Station_Name,
       User_Type, Bike_Model
FROM read_csv('{f("202[4-9]_*.csv")}', all_varchar=true, union_by_name=true, ignore_errors=true)
UNION ALL
-- 2016: names only, and the times are in UTC (the commute peaks land at 0h and 21h) → convert to Toronto time
SELECT timezone('America/Toronto', timezone('UTC', trip_start_time)), timezone('America/Toronto', timezone('UTC', trip_stop_time)),
       NULL, from_station_name, NULL, to_station_name, user_type, NULL
FROM '{x16}'
""")
csv_lines = sum(sum(1 for _ in open(p, encoding="utf-8")) - 1 for p in CSV.glob("*.csv"))
csv_rows = con.sql("SELECT count(*) FROM raw WHERE NOT (year(started_at) = 2016 AND start_id IS NULL)").fetchall()[0][0]
print(f"malformed CSV rows skipped: ~{csv_lines - csv_rows:,} of {csv_lines:,}")
# stations known only by name (2016, some 2017): borrow the id most often paired with that name
con.execute("""
CREATE TEMP TABLE name_id AS
SELECT name, mode(id) AS id FROM (
    SELECT start_name AS name, start_id AS id FROM raw WHERE start_id IS NOT NULL
    UNION ALL SELECT end_name, end_id FROM raw WHERE end_id IS NOT NULL) GROUP BY 1""")
print(con.sql("SELECT year(started_at) y, count(*) n, count(start_id) with_id FROM raw GROUP BY 1 ORDER BY 1").df().to_string(index=False))

out = finalize(con, """
SELECT r.started_at, r.ended_at,
       coalesce(r.start_id, ns.id, r.start_name) AS start_station,
       nullif(coalesce(r.end_id, ne.id, r.end_name), 'NULL') AS end_station,
       s.lat AS start_lat, s.lon AS start_lng, e.lat AS end_lat, e.lon AS end_lng,
       -- 2022-2023 labels are unusable: the share of "Casual Member" climbs until, from Sept 2023, nobody is
       -- labelled an annual member (2024 is back to ~77 % members). Treat those years as unknown.
       CASE WHEN year(r.started_at) IN (2022, 2023) THEN NULL
            WHEN r.user_type ILIKE '%casual%' THEN false WHEN r.user_type ILIKE '%member%' THEN true END AS member,
       CASE WHEN r.bike_model ILIKE 'EFIT%' THEN 'electric' WHEN r.bike_model IS NOT NULL THEN 'classic' END AS bike_type
FROM raw r
LEFT JOIN name_id ns ON r.start_id IS NULL AND ns.name = r.start_name
LEFT JOIN name_id ne ON r.end_id IS NULL AND ne.name = r.end_name
LEFT JOIN stations s ON s.station_id = coalesce(r.start_id, ns.id)
LEFT JOIN stations e ON e.station_id = coalesce(r.end_id, ne.id)
WHERE r.started_at >= TIMESTAMP '2016-01-01' AND r.started_at < now()::TIMESTAMP
""", CITY)
fetch_weather(CITY)
