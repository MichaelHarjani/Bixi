"""Bay Wheels (formerly Ford GoBike), San Francisco Bay Area → common format.

Source: https://s3.amazonaws.com/baywheels-data/ (one zip per month; 2017 as one file).
  * 2017 – Mar 2020: Ford GoBike format (duration_sec, start_time, …, user_type Subscriber/Customer).
    Some monthly files contain rides from the following month, so trips are de-duplicated.
  * Apr 2020+: standard Lyft format (see common.lyft_trips), incl. dockless e-bike trips.

Usage:  uv run python scripts/cities/sf.py
"""
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import city_dir, connect, download, fetch_weather, finalize, lyft_trips  # noqa: E402

CITY, BUCKET = "sf", "https://s3.amazonaws.com/baywheels-data"
D = city_dir(CITY)
RAW, CSV = D / "raw", D / "csv"
RAW.mkdir(exist_ok=True)
CSV.mkdir(exist_ok=True)

listing = urllib.request.urlopen(f"{BUCKET}?list-type=2", timeout=60).read().decode()
for key in re.findall(r"<Key>([^<]+\.zip)</Key>", listing):
    z = download(f"{BUCKET}/{key}", RAW / key)
    with zipfile.ZipFile(z) as zf:
        for info in zf.infolist():
            name = Path(info.filename).name
            if info.filename.startswith("__MACOSX") or name.startswith("._") or not name.endswith(".csv"):
                continue
            if not (CSV / name).exists():
                (CSV / name).write_bytes(zf.read(info))

files = sorted(CSV.glob("*.csv"))
old = [f for f in files if open(f).readline().startswith("duration_sec")]
new = [f for f in files if f not in old]
print(f"{len(old)} Ford GoBike-format files, {len(new)} Lyft-format files")

con = connect()
out = finalize(con, f"""
SELECT DISTINCT
       TRY_CAST(start_time AS TIMESTAMP) AS started_at, TRY_CAST(end_time AS TIMESTAMP) AS ended_at,
       coalesce(nullif(start_station_name, ''), '~' || round(TRY_CAST(start_station_latitude AS DOUBLE), 3) || ','
                || round(TRY_CAST(start_station_longitude AS DOUBLE), 3)) AS start_station,
       coalesce(nullif(end_station_name, ''), '~' || round(TRY_CAST(end_station_latitude AS DOUBLE), 3) || ','
                || round(TRY_CAST(end_station_longitude AS DOUBLE), 3)) AS end_station,
       TRY_CAST(start_station_latitude AS DOUBLE) AS start_lat, TRY_CAST(start_station_longitude AS DOUBLE) AS start_lng,
       TRY_CAST(end_station_latitude AS DOUBLE) AS end_lat, TRY_CAST(end_station_longitude AS DOUBLE) AS end_lng,
       user_type = 'Subscriber' AS member,
       CAST(NULL AS VARCHAR) AS bike_type
FROM read_csv({[str(f) for f in old]!r}, all_varchar=true, union_by_name=true, ignore_errors=true)
UNION ALL
{lyft_trips(new)}
""", CITY)
fetch_weather(CITY)
