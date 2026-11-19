"""Download daily weather for Montréal from Environment and Climate Change Canada.

Station: MONTREAL INTL A (Montréal–Trudeau airport, climate ID 7025251, station ID 51157),
one CSV per year, combined into data/weather/yul_daily.csv with columns:

  date, tmax, tmin, tmean (°C), rain_mm, snow_cm, precip_mm, gust_kmh

Usage:  uv run python scripts/fetch_weather.py [first_year] [last_year]
"""

import csv
import io
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

STATION = 51157
URL = ("https://climate.weather.gc.ca/climate_data/bulk_data_e.html?format=csv&stationID={s}"
       "&Year={y}&Month=1&Day=1&timeframe=2&submit=Download+Data")
OUT = Path(__file__).resolve().parent.parent / "data" / "weather" / "yul_daily.csv"
OUT.parent.mkdir(parents=True, exist_ok=True)
first = int(sys.argv[1]) if len(sys.argv) > 1 else 2014
last = int(sys.argv[2]) if len(sys.argv) > 2 else date.today().year

COLS = {"Date/Time": "date", "Max Temp (°C)": "tmax", "Min Temp (°C)": "tmin", "Mean Temp (°C)": "tmean",
        "Total Rain (mm)": "rain_mm", "Total Snow (cm)": "snow_cm", "Total Precip (mm)": "precip_mm",
        "Spd of Max Gust (km/h)": "gust_kmh"}

rows = []
for year in range(first, last + 1):
    req = urllib.request.Request(URL.format(s=STATION, y=year), headers={"User-Agent": "Mozilla/5.0"})
    text = urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig")
    got = [{v: r[k] for k, v in COLS.items()} for r in csv.DictReader(io.StringIO(text))]
    got = [r for r in got if r["date"] <= date.today().isoformat()]
    rows += got
    print(year, len(got), "days")
    time.sleep(0.5)

with open(OUT, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(COLS.values()))
    w.writeheader()
    w.writerows(rows)
print("wrote", OUT)
