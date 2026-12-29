"""Santander Cycles, London → common format.

Source: TfL cycling data, https://cycling.data.tfl.gov.uk/ usage-stats/ — ~470 weekly/fortnightly CSVs plus
yearly zips for 2012-2016 that repeat much of the same data, and one week as Excel.
Two formats:
  * 2012 – Aug 2022: Rental Id, Duration, Bike Id, End Date, EndStation Id, …, Start Date, StartStation Id, …
    (UK dates, DD/MM/YYYY HH:MM)
  * Sep 2022+: Number, Start date, Start station number, Start station, End date, …, Bike model
    (CLASSIC / PBSC_EBIKE), Total duration (ms)
Trips are de-duplicated on the rental id/number (the same week appears under several file names and in the
yearly zips). Coordinates from TfL's BikePoint API: old station ids = BikePoints_<id>, new station numbers =
TerminalName. No member/casual field.

Usage:  uv run python scripts/cities/london.py
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import city_dir, connect, download, fetch_weather, finalize, zips_to_parquet  # noqa: E402

CITY = "london"
D = city_dir(CITY)
RAW, PQ = D / "raw", D / "parquet"
RAW.mkdir(exist_ok=True)
PQ.mkdir(exist_ok=True)
BASE = "https://s3-eu-west-1.amazonaws.com/cycling.data.tfl.gov.uk/"

keys, marker = [], ""
while True:
    x = urllib.request.urlopen(f"{BASE}?prefix=usage-stats/" + (f"&marker={urllib.parse.quote(marker)}" if marker else ""),
                               timeout=60).read().decode()
    ks = re.findall(r"<Key>([^<]+)</Key>", x)
    keys += ks
    if "<IsTruncated>true" not in x or not ks:
        break
    marker = ks[-1]
for k in keys:
    if k.lower().endswith((".csv", ".zip", ".xlsx")):
        download(BASE + urllib.parse.quote(k), RAW / urllib.parse.quote(k.split("/", 1)[1], safe=""))

con = connect()
zips_to_parquet(sorted(RAW.glob("*.zip")), PQ, con)
for f in sorted(RAW.iterdir()):
    target = PQ / (re.sub(r"[^A-Za-z0-9]+", "_", f.stem) + ".parquet")
    if target.exists() or f.suffix.lower() not in (".csv", ".xlsx"):
        continue
    if f.suffix.lower() == ".xlsx":
        tmp = f.with_suffix(".tmp.csv")
        pd.read_excel(f, dtype=str).to_csv(tmp, index=False)
        f = tmp
    con.execute(f"""COPY (SELECT * FROM read_csv('{f}', all_varchar=true, normalize_names=true, ignore_errors=true))
                    TO '{target}' (FORMAT parquet, COMPRESSION zstd)""")
    if f.name.endswith(".tmp.csv"):
        f.unlink()
files = sorted(PQ.glob("*.parquet"))
cols = {f: set(duckdb.sql(f"DESCRIBE SELECT * FROM '{f}'").df().column_name) for f in files}
old = [f for f in files if "rental_id" in cols[f]]
new = [f for f in files if "number" in cols[f] and "start_station_number" in cols[f]]
print(f"{len(old)} old-format, {len(new)} new-format, {len(files) - len(old) - len(new)} unrecognised files")

bp = json.loads(urllib.request.urlopen(urllib.request.Request("https://api.tfl.gov.uk/BikePoint",
                                                           headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read())
stations = pd.DataFrame([{"old_id": p["id"].replace("BikePoints_", ""),
                          "terminal": next((a["value"] for a in p["additionalProperties"] if a["key"] == "TerminalName"), None),
                          "lat": p["lat"], "lon": p["lon"]} for p in bp])
con.register("stations", stations)

# Two columns changed names for a while: six files of autumn 2017 write start_station_id, one of 2016 gives terminal numbers instead of ids.
# Terminal numbers lost their leading zeros in August and September 2024, so they are compared as whole numbers.
have = set().union(*(cols[f] for f in old))
def first(*names):
    return "coalesce(" + ", ".join([n for n in names if n in have] + ["NULL"]) + ")"

TS = "['%d/%m/%Y %H:%M', '%d/%m/%Y %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f']"
finalize(con, f"""
WITH st AS (SELECT TRY_CAST(old_id AS INT) AS id, TRY_CAST(terminal AS INT) AS term, lat, lon FROM stations),
o AS (
    SELECT DISTINCT ON (rental_id) try_strptime(start_date, {TS}) AS started_at, try_strptime(end_date, {TS}) AS ended_at,
           TRY_CAST({first("startstation_id", "start_station_id")} AS INT) AS sid, TRY_CAST({first("endstation_id", "end_station_id")} AS INT) AS eid,
           TRY_CAST({first("startstation_logical_terminal")} AS INT) AS sterm, TRY_CAST({first("endstation_logical_terminal")} AS INT) AS eterm,
           {first("startstation_name", "start_station_name")} AS sname, {first("endstation_name", "end_station_name")} AS ename
    FROM read_parquet({[str(f) for f in old]!r}, union_by_name=true) WHERE rental_id IS NOT NULL),
n AS (
    SELECT DISTINCT ON (number) try_strptime(start_date, {TS}) AS started_at, try_strptime(end_date, {TS}) AS ended_at,
           TRY_CAST(start_station_number AS INT) AS sterm, TRY_CAST(end_station_number AS INT) AS eterm, start_station AS sname, end_station AS ename,
           CASE WHEN bike_model ILIKE '%EBIKE%' THEN 'electric' WHEN bike_model IS NOT NULL THEN 'classic' END AS bike_type
    FROM read_parquet({[str(f) for f in new]!r}, union_by_name=true) WHERE number IS NOT NULL)
SELECT started_at, ended_at, sname AS start_station, ename AS end_station,
       s.lat AS start_lat, s.lon AS start_lng, e.lat AS end_lat, e.lon AS end_lng,
       CAST(NULL AS BOOLEAN) AS member, CAST(NULL AS VARCHAR) AS bike_type
FROM o LEFT JOIN st ts ON ts.term = o.sterm LEFT JOIN st te ON te.term = o.eterm
     LEFT JOIN st s ON s.id = coalesce(o.sid, ts.id) LEFT JOIN st e ON e.id = coalesce(o.eid, te.id)
UNION ALL
SELECT started_at, ended_at, sname, ename, s.lat, s.lon, e.lat, e.lon, NULL, bike_type
FROM n LEFT JOIN st s ON s.term = n.sterm LEFT JOIN st e ON e.term = n.eterm
""", CITY)
fetch_weather(CITY)
