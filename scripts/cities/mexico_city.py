"""Ecobici, Mexico City → common format.

Source: https://ecobici.cdmx.gob.mx/datos-abiertos/ — one CSV per month, Feb 2010 onward.
Quirks:
  * Header wording drifts (Ciclo_Estacion_Arribo / Ciclo_EstacionArribo / "Fecha Arribo", one file even names
    Hora_Retiro twice, a few have a trailing extra column), but the first 9 columns are always in the same
    order, so files are read by position.
  * Date and time are separate columns; dates are either YYYY-MM-DD or DD/MM/YYYY. Each file's parsed dates
    are checked against the month in its file name.
  * Station numbers sometimes carry leading zeros ("091"), so they're normalised to integers; coordinates come
    from GBFS station_information (short_name = station number).
  * Twelve big stations are published as a pair since 2022 ("271-272", two old stations merged). They keep that name; the
    old single codes get the pair's coordinates (they stood side by side). A few codes carry the prefix "CE-". Event
    stations are called "Temporal 1", etc.; anything else is a typing error.
  * September 2022 mixes two layouts: the old system's rows are DD/MM/YY, the new system's DD/MM/YYYY.
  * October 2022 lacks the old system's trips at the source (232k rows; the city reports 323k trips).
  * December 2016 writes times on a 12-hour clock ("12:00:07 AM").
  * No member/casual or bike-type field.

Usage:  uv run python scripts/cities/mexico_city.py
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import city_dir, connect, download, fetch_weather, finalize  # noqa: E402

CITY = "mexico_city"
RAW = city_dir(CITY) / "raw"
RAW.mkdir(exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0"}

page = urllib.request.urlopen(urllib.request.Request("https://ecobici.cdmx.gob.mx/datos-abiertos/", headers=UA),
                              timeout=60).read().decode()
for href in sorted(set(re.findall(r'href="([^"]+\.csv)"', page))):
    url = href if href.startswith("http") else "https://ecobici.cdmx.gob.mx" + href
    download(url, RAW / url.rsplit("/", 1)[1], ua=UA["User-Agent"])
files = sorted(RAW.glob("*.csv"))
print(len(files), "monthly files")

gbfs = json.loads(urllib.request.urlopen(urllib.request.Request(
    "https://gbfs.mex.lyftbikes.com/gbfs/es/station_information.json", headers=UA), timeout=60).read())
stations = pd.DataFrame(gbfs["data"]["stations"])[["short_name", "lat", "lon"]]
stations["sid"] = stations.short_name.astype(str).str.replace(r"\b0+(?=\d)", "", regex=True)
halves = stations[stations.sid.str.fullmatch(r"\d+-\d+")]
halves = pd.concat([halves.assign(sid=halves.sid.str.split("-").str[i]) for i in (0, 1)])
stations = pd.concat([stations, halves[~halves.sid.isin(stations.sid)]], ignore_index=True)

con = connect()
con.register("stations", stations)
NAMES = ["gender", "age", "bike", "start_id", "start_date", "start_time", "end_id", "end_date", "end_time"]
# %d/%m/%y must come before %d/%m/%Y, which would read "13/09/22" as the year 22
TS = ("['%d/%m/%y %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', "
      "'%d/%m/%Y %H:%M:%S.%f', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y %I:%M:%S %p']")  # Dec 2016: 12:00:07 AM
con.execute(r"""CREATE MACRO station_code(x) AS CASE   -- '091' -> '91', 'CE-642' -> '642', '271-272' stays, 'Temporal 1' stays
    WHEN regexp_full_match(trim(x), '(CE-)?\d+(-\d+)?') THEN regexp_replace(replace(trim(x), 'CE-', ''), '\b0+(\d)', '\1', 'g')
    WHEN x LIKE 'Temporal%' THEN trim(x) END""")
con.execute(f"""
CREATE TEMP TABLE raw AS
SELECT filename,
       try_strptime(trim(start_date) || ' ' || trim(start_time), {TS}) AS started_at,
       try_strptime(trim(end_date) || ' ' || trim(end_time), {TS}) AS ended_at,
       station_code(start_id) AS start_id, station_code(end_id) AS end_id
FROM read_csv({[str(f) for f in files]!r}, header=true, names={NAMES!r}, all_varchar=true, null_padding=true,
              delim=',', quote='"', strict_mode=false,
              ignore_errors=true, filename=true, union_by_name=false)""")

# day/month sanity check: the parsed month should match the month in each file's name
check = con.sql(r"""
SELECT filename, avg((month(started_at) = TRY_CAST(regexp_extract(filename, '(\d{4})-(\d{2})', 2) AS INT))::INT) AS ok
FROM raw WHERE regexp_matches(filename, '\d{4}-\d{2}') GROUP BY 1 HAVING ok < 0.9""").df()
print("files whose dates don't match their month:", len(check))
if len(check):
    print(check.to_string(index=False))

finalize(con, """
SELECT started_at, ended_at, start_id AS start_station, end_id AS end_station,
       s.lat AS start_lat, s.lon AS start_lng, e.lat AS end_lat, e.lon AS end_lng,
       CAST(NULL AS BOOLEAN) AS member, CAST(NULL AS VARCHAR) AS bike_type
FROM raw LEFT JOIN stations s ON s.sid = raw.start_id LEFT JOIN stations e ON e.sid = raw.end_id
WHERE started_at >= TIMESTAMP '2010-01-01'
""", CITY)
fetch_weather(CITY)
