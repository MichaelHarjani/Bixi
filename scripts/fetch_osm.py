"""Fetch OpenStreetMap layers for the day animation from the Overpass API.

  data/geo/osm/water.json      rivers, lakes, canals (St. Lawrence, Rivière des Prairies, Lachine Canal, …)
  data/geo/osm/metro.json      STM metro lines (route relations) and stations
  data/geo/osm/roads_{1-4}.json  every bikeable street and path in the Montréal region, in 4 tiles

Unlike the City of Montréal layers, these cover Laval and the South Shore too, and the road
network includes the bridges, so trips can be routed across the river.
Data © OpenStreetMap contributors, ODbL.

Usage:  uv run python scripts/fetch_osm.py
"""

import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "geo" / "osm"
OUT.mkdir(parents=True, exist_ok=True)
API = "https://overpass-api.de/api/interpreter"
BBOX = (45.38, -73.85, 45.68, -73.38)  # south, west, north, east

HIGHWAYS = ("trunk|trunk_link|primary|primary_link|secondary|secondary_link|tertiary|tertiary_link|unclassified|"
            "residential|living_street|cycleway|path|pedestrian|footway|service|track|bridleway")


def overpass(query, dest, attempts=6):
    if dest.exists() and dest.stat().st_size > 10_000:
        print("have", dest.name)
        return
    data = urllib.parse.urlencode({"data": query}).encode()
    for i in range(attempts):
        try:
            req = urllib.request.Request(API, data=data, headers={"User-Agent": "bixi-analysis/1.0"})
            body = urllib.request.urlopen(req, timeout=360).read()
            if body.lstrip().startswith(b"{"):
                dest.write_bytes(body)
                print(f"wrote {dest.name} ({len(body) / 1e6:.0f} MB)")
                return
        except Exception as e:  # noqa: BLE001 - retry on any network/server error
            print("  error:", e)
        wait = 15 * 2 ** i
        print(f"  server busy, retrying {dest.name} in {wait}s")
        time.sleep(wait)
    raise SystemExit(f"could not fetch {dest.name}")


s, w, n, e = BBOX
overpass(f"""[out:json][timeout:170];
(relation["natural"="water"]({s},{w},{n},{e});
 way["natural"="water"]["water"~"river|lake|canal|basin|reservoir"]({s},{w},{n},{e}););
out geom;""", OUT / "water.json")

overpass(f"""[out:json][timeout:170];
(relation["route"="subway"]({s},{w},{n},{e});
 node["station"="subway"]({s},{w},{n},{e});
 node["railway"="station"]["subway"="yes"]({s},{w},{n},{e}););
out geom;""", OUT / "metro.json")

mid_lat, mid_lng = 45.53, -73.615
tiles = [(s, w, mid_lat, mid_lng), (s, mid_lng, mid_lat, e), (mid_lat, w, n, mid_lng), (mid_lat, mid_lng, n, e)]
for i, (a, b, c, d) in enumerate(tiles, 1):
    overpass(f"""[out:json][timeout:300];
way["highway"~"^({HIGHWAYS})$"]["access"!~"private|no"]["area"!="yes"]({a},{b},{c},{d});
out body geom qt;""", OUT / f"roads_{i}.json")
