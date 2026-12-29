"""Mobi by Rogers, Vancouver → common format.

Source: https://www.mobibikes.ca/en/system-data — one file per month (2018+, plus "ALL of 2017"), linked
from Google Drive (CSV or Excel; two months are Google Sheets, exported as Excel).
Quirks:
  * May 2025 alone writes dates as 2025/05/31 23:59:42, April 2019 as 4/30/19 23:51.
  * The May and June 2025 files are stamped in UTC, 7 hours ahead of local time → converted. The first 7 hours of May's
    file are then the evening of 30 April, which April's file already covers → dropped.
  * Departure/Return times are rounded to the nearest hour (privacy), so trip durations come from the
    "Duration (sec.)" column and ended_at = started_at + duration. Hour-of-day analysis is fine;
    minute-level analysis isn't possible for Vancouver.
  * Column names drift: "Membership type" / "Membership Type" / "Memebership type" / "Formula";
    "Electric bike" / "Electric Bike" / "Electric". Matched by pattern, file by file.
  * One unlabelled Drive file duplicates "ALL of 2017" → de-duplicated.
  * Station names start with a 4-digit id ("0064 Expo & Smithe") that matches GBFS station_id → coordinates.
Membership: annual / 365-day / corporate / community / 30-day passes = member; pay-per-ride, pay-as-you-go,
day passes = casual.

Usage:  uv run python scripts/cities/vancouver.py
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import city_dir, connect, fetch_weather, finalize  # noqa: E402

CITY = "vancouver"
D = city_dir(CITY)
RAW, CSV = D / "raw", D / "csv"
RAW.mkdir(exist_ok=True)
CSV.mkdir(exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0"}

# ------------------------------------------------------------------ download (Google Drive / Sheets links)
page = urllib.request.urlopen(urllib.request.Request("https://www.mobibikes.ca/en/system-data", headers=UA)).read().decode()
links = re.findall(r'<a[^>]+href="(https://(?:drive|docs)\.google\.com/[^"]+)"[^>]*>(.*?)</a>', page, re.S)
for url, text in links:
    label = re.sub(r"<[^>]+>", "", text).strip()
    fid = re.search(r"/d/([A-Za-z0-9_-]+)", url).group(1)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_")
    if not slug or slug == "nbsp":  # an unlabelled link that duplicates "ALL of 2017"
        continue
    if list(RAW.glob(slug + ".*")):
        continue
    if "spreadsheets" in url:
        src, ext = f"https://docs.google.com/spreadsheets/d/{fid}/export?format=xlsx", "xlsx"
    else:
        src, ext = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t", None
    r = urllib.request.urlopen(urllib.request.Request(src, headers=UA), timeout=300)
    if ext is None:
        m = re.search(r'filename="?[^"]*\.([A-Za-z0-9]+)"?', r.headers.get("Content-Disposition", ""))
        ext = m.group(1).lower() if m else "bin"
    (RAW / f"{slug}.{ext}").write_bytes(r.read())
    print("downloaded", slug)
    time.sleep(0.3)

# ------------------------------------------------------------------ normalise every file to a small CSV
COLS = {  # target: patterns over the original header
    "departure": [r"^departure$"], "ret": [r"^return$"],
    "dep_station": [r"^departure station$"], "ret_station": [r"^return station$"],
    "membership": [r"^membership type$", r"^memebership type$", r"^formula$"],
    "electric": [r"^electric( bike)?$"], "duration_s": [r"^duration \(sec\.?\)$"],
}
for f in sorted(RAW.iterdir()):
    out = CSV / f"{f.stem}.csv"
    if out.exists() or f.suffix not in (".csv", ".xlsx"):
        continue
    df = (pd.read_csv(f, dtype=str, encoding_errors="replace", on_bad_lines="skip") if f.suffix == ".csv"
          else pd.read_excel(f, dtype=str))
    df.columns = [str(c).strip() for c in df.columns]
    pick = {t: next((c for c in df.columns for p in ps if re.search(p, c, re.I)), None) for t, ps in COLS.items()}
    norm = pd.DataFrame({t: (df[c] if c else None) for t, c in pick.items()})
    norm.to_csv(out, index=False)
print("normalised files:", len(list(CSV.glob("*.csv"))))

gbfs = json.loads(urllib.request.urlopen(urllib.request.Request(
    "https://gbfs.kappa.fifteen.eu/gbfs/2.2/mobi/en/station_information.json", headers=UA), timeout=60).read())
stations = pd.DataFrame(gbfs["data"]["stations"])[["station_id", "name", "lat", "lon"]]

con = connect()
con.register("stations", stations)
TS = "['%m/%d/%y %H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y/%m/%d %H:%M:%S', '%Y/%m/%d %H:%M', '%m/%d/%Y %H:%M', '%Y-%m-%d']"  # order matters: Apr 2019 is 4/1/19 0:05 (would also fit %Y/%m/%d), May 2025 is 2025/05/31 23:59:42
finalize(con, f"""
WITH raw AS (
    SELECT *, try_strptime(departure, {TS})
              - to_hours(CASE WHEN regexp_matches(filename, '(May|June)_2025') THEN 7 ELSE 0 END) AS started_at
    FROM read_csv('{CSV}/*.csv', all_varchar=true, union_by_name=true, ignore_errors=true, filename=true)),
t AS (
    SELECT DISTINCT
           started_at, started_at + to_seconds(TRY_CAST(TRY_CAST(duration_s AS DOUBLE) AS BIGINT)) AS ended_at,
           dep_station AS start_station, ret_station AS end_station,
           regexp_extract(dep_station, '^(\\d{{4}})') AS sid, regexp_extract(ret_station, '^(\\d{{4}})') AS eid,
           CASE WHEN membership ~* '(pay|per ride|24 ?h|single|90 min|guest)'
                  OR (membership ~* 'day pass' AND membership !~* '365') THEN false
                WHEN membership ~* '(365|annual|corporate|community|30 day|founding|ubc|plus|standard|pass)' THEN true
           END AS member,
           CASE WHEN lower(electric) IN ('true', '1', 'yes') THEN 'electric'
                WHEN lower(electric) IN ('false', '0', 'no') THEN 'classic' END AS bike_type
    FROM raw WHERE NOT (filename LIKE '%May_2025%' AND started_at < TIMESTAMP '2025-05-01'))
SELECT started_at, ended_at, start_station, end_station,
       s.lat AS start_lat, s.lon AS start_lng, e.lat AS end_lat, e.lon AS end_lng, member, bike_type
-- June 2025 dropped the 4-digit id from names ("Stanley Park - Vancouver Aquarium"): fall back to the name
FROM t LEFT JOIN stations s ON s.station_id = t.sid OR (t.sid = '' AND lower(s.name) = lower(trim(t.start_station)))
       LEFT JOIN stations e ON e.station_id = t.eid OR (t.eid = '' AND lower(e.name) = lower(trim(t.end_station)))
WHERE started_at >= TIMESTAMP '2017-01-01'
""", CITY)
fetch_weather(CITY)
