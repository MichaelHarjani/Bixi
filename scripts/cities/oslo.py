"""Oslo Bysykkel → common format.

Source: https://oslobysykkel.no/en/open-data/historical — legacy zipped CSVs 2016 – Dec 2018 (station *ids* only,
with separate location + legacy→new id mapping files), then one CSV per month from April 2019
(https://data.urbansharing.com/oslobysykkel.no/trips/v1/YYYY/MM.csv). Clean format: UTC timestamps with an
explicit +00:00 offset (converted to Oslo time) and station coordinates on every trip. No member/casual or
bike-type fields. The system closes for winter (roughly December–March).

Usage:  uv run python scripts/cities/oslo.py
"""
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import city_dir, connect, download, fetch_weather, finalize  # noqa: E402

CITY = "oslo"
RAW = city_dir(CITY) / "raw"
RAW.mkdir(exist_ok=True)
page = urllib.request.urlopen(urllib.request.Request("https://oslobysykkel.no/en/open-data/historical",
                                                     headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read().decode()
urls = sorted(set(re.findall(r"https://data\.urbansharing\.com/oslobysykkel\.no/trips/v1/\d{4}/\d{2}\.csv", page)))
files = [download(u, RAW / ("_".join(u.split("/")[-2:]))) for u in urls]
files = [f for f in files if f.stat().st_size > 200]          # months with no trips (winter) are header-only
print(len(files), "monthly files")

import zipfile  # noqa: E402

legacy_urls = sorted(set(re.findall(r"https://data-legacy\.urbansharing\.com/oslobysykkel\.no/\d{4}/\d{2}\.csv\.zip", page)))
legacy = []
for u in legacy_urls:
    z = download(u, RAW / ("legacy_" + "_".join(u.split("/")[-2:])))
    out = z.with_suffix("")                                   # .csv.zip -> .csv
    if not out.exists():
        with zipfile.ZipFile(z) as zf:
            out.write_bytes(zf.read(next(n for n in zf.namelist() if n.endswith(".csv"))))
    legacy.append(out)
loc = download("https://data-legacy.urbansharing.com/legacy_station_locations.csv", RAW / "legacy_station_locations.csv")
idmap = download("https://data-legacy.urbansharing.com/legacy_new_station_id_mapping.csv", RAW / "legacy_new_station_id_mapping.csv")
print(len(legacy), "legacy monthly files")

con = connect()
con.execute("SET TimeZone = 'UTC'")
# names for legacy station ids: legacy id -> new id -> the name used in the 2019+ files
con.execute(f"""
CREATE TEMP TABLE legacy_names AS
SELECT CAST(m.legacy_id AS VARCHAR) AS legacy_id, any_value(t.start_station_name) AS name,
       median(CAST(t.start_station_latitude AS DOUBLE)) AS lat, median(CAST(t.start_station_longitude AS DOUBLE)) AS lng
FROM read_csv('{idmap}', all_varchar=true) m
JOIN read_csv({[str(f) for f in files]!r}, union_by_name=true, all_varchar=true, ignore_errors=true) t
  ON t.start_station_id = m.new_id
GROUP BY 1""")
finalize(con, f"""
SELECT timezone('Europe/Oslo', CAST(started_at AS TIMESTAMPTZ)) AS started_at,
       timezone('Europe/Oslo', CAST(ended_at AS TIMESTAMPTZ)) AS ended_at,
       start_station_name AS start_station, end_station_name AS end_station,
       CAST(start_station_latitude AS DOUBLE) AS start_lat, CAST(start_station_longitude AS DOUBLE) AS start_lng,
       CAST(end_station_latitude AS DOUBLE) AS end_lat, CAST(end_station_longitude AS DOUBLE) AS end_lng,
       CAST(NULL AS BOOLEAN) AS member, CAST(NULL AS VARCHAR) AS bike_type
FROM read_csv({[str(f) for f in files]!r}, union_by_name=true, all_varchar=true, ignore_errors=true)
UNION ALL
SELECT timezone('Europe/Oslo', strptime("Start time", '%Y-%m-%d %H:%M:%S %z')), timezone('Europe/Oslo', strptime("End time", '%Y-%m-%d %H:%M:%S %z')),
       coalesce(ns.name, 'legacy ' || t."Start station"), coalesce(ne.name, 'legacy ' || t."End station"),
       -- no coordinates for legacy trips: both the legacy location file and the legacy→new id mapping put some
       -- stations in the wrong place (0.3–1M trips came out "faster than 50 km/h"). Counts and times are fine.
       NULL, NULL, NULL, NULL,
       NULL, NULL
FROM read_csv({[str(f) for f in legacy]!r}, union_by_name=true, all_varchar=true, ignore_errors=true) t
LEFT JOIN legacy_names ns ON ns.legacy_id = t."Start station"
LEFT JOIN legacy_names ne ON ne.legacy_id = t."End station"
""", CITY)
fetch_weather(CITY)
