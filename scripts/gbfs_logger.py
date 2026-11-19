"""Log BIXI's live station status (GBFS) to build a real history of bikes and free docks per station.

BIXI's GBFS feed is only a snapshot of *now* (refreshed every ~10 s, no history). This polls it every
INTERVAL seconds and appends a row for every station whose numbers changed since the previous poll:

  data/gbfs/log/YYYY-MM-DD.csv    polled_at, station_id, last_reported, bikes, ebikes, docks,
                                  bikes_disabled, docks_disabled, is_installed, is_renting, is_returning
  data/gbfs/log/stations_YYYY-MM-DD.json   station_information (names, locations, dock counts), once a day

Only changes are stored (~10 MB/day in summer), so a station's state at any moment is its latest row
before that moment. Stdlib only, so it runs without the project's virtualenv.

Usage:  python3 scripts/gbfs_logger.py [interval_seconds]       (default 60; Ctrl-C to stop)
Load:   duckdb.sql("SELECT * FROM read_csv('data/gbfs/log/*.csv', union_by_name=true)")
"""

import csv
import json
import signal
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

INTERVAL = int(sys.argv[1]) if len(sys.argv) > 1 else 60
BASE = "https://gbfs.velobixi.com/gbfs/2-2/en/"
LOG = Path(__file__).resolve().parent.parent / "data" / "gbfs" / "log"
LOG.mkdir(parents=True, exist_ok=True)
FIELDS = ["polled_at", "station_id", "last_reported", "bikes", "ebikes", "docks", "bikes_disabled",
          "docks_disabled", "is_installed", "is_renting", "is_returning"]
HEADERS = {"User-Agent": "bixi-analysis-logger/1.0", "Accept-Encoding": "identity"}

running = True


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)


def fetch(feed):
    req = urllib.request.Request(BASE + feed, headers=HEADERS)
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def log(msg):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


last = {}            # station_id -> tuple of the values we store
info_day = None
failures = 0
log(f"logging BIXI station status every {INTERVAL}s to {LOG}")
while running:
    started = time.time()
    try:
        now = datetime.now()
        day = now.strftime("%Y-%m-%d")
        if day != info_day:  # station list + dock counts change through the season; keep one copy per day
            (LOG / f"stations_{day}.json").write_text(json.dumps(fetch("station_information.json")))
            info_day = day

        rows = []
        for s in fetch("station_status.json")["data"]["stations"]:
            vals = (s.get("last_reported"), s.get("num_bikes_available"), s.get("num_ebikes_available"),
                    s.get("num_docks_available"), s.get("num_bikes_disabled"), s.get("num_docks_disabled"),
                    s.get("is_installed"), s.get("is_renting"), s.get("is_returning"))
            if last.get(s["station_id"]) != vals:
                last[s["station_id"]] = vals
                rows.append([now.isoformat(timespec="seconds"), s["station_id"], *vals])

        path = LOG / f"{day}.csv"
        new = not path.exists()
        with open(path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(FIELDS)
            w.writerows(rows)
        if failures:
            log(f"recovered after {failures} failed polls")
        failures = 0
        if now.minute == 0 and now.second < INTERVAL:
            log(f"ok: {len(rows)} stations changed in the last poll")
    except Exception as e:  # noqa: BLE001 - network blips must not kill a long-running logger
        failures += 1
        if failures in (1, 5) or failures % 60 == 0:
            log(f"poll failed ({failures} in a row): {e}")
    # sleep until the next interval, waking early on shutdown
    while running and time.time() - started < INTERVAL:
        time.sleep(1)
log("stopped")
