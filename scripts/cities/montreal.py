"""BIXI Montréal in the common multi-city format (from data/processed/trips.parquet, see build_dataset.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, connect, fetch_weather, finalize  # noqa: E402

con = connect()
finalize(con, f"""
    SELECT started_at, ended_at, start_name AS start_station, end_name AS end_station,
           start_lat, start_lng, end_lat, end_lng, is_member AS member, CAST(NULL AS VARCHAR) AS bike_type
    FROM '{ROOT / "data/processed/trips.parquet"}'""", "montreal")
fetch_weather("montreal")
