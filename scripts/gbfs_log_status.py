"""Health check for the live GBFS log: coverage per day and any gaps between polls.

Usage:  uv run python scripts/gbfs_log_status.py
"""

from pathlib import Path

import duckdb

LOG = Path(__file__).resolve().parent.parent / "data" / "gbfs" / "log"
files = sorted(LOG.glob("*.csv"))
if not files:
    raise SystemExit(f"no logs in {LOG}")

con = duckdb.connect()
con.execute(f"CREATE VIEW log AS SELECT * FROM read_csv({[str(f) for f in files]!r}, union_by_name=true)")
polls = con.sql("SELECT DISTINCT polled_at FROM log ORDER BY 1").df().polled_at

print(f"{len(files)} day file(s), {sum(f.stat().st_size for f in files) / 1e6:.1f} MB, "
      f"{polls.iloc[0]} → {polls.iloc[-1]}")
print(con.sql("""
    SELECT polled_at::DATE AS day, count(DISTINCT polled_at) AS polls_with_changes, count(*) AS rows,
           count(DISTINCT station_id) AS stations, min(polled_at)::TIME AS first, max(polled_at)::TIME AS last
    FROM log GROUP BY 1 ORDER BY 1"""))

# polls only write rows when something changed, so quiet nights can skip a few minutes legitimately;
# anything over 15 minutes is almost certainly the machine being off/asleep or the network down
gaps = polls.diff().dt.total_seconds().div(60)
big = gaps[gaps > 15]
if big.empty:
    print("no gaps longer than 15 minutes")
else:
    print("gaps longer than 15 minutes:")
    for i in big.index:
        print(f"  {polls[i - 1]} → {polls[i]}  ({big[i]:.0f} min)")
