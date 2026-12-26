"""Estimate the street route of BIXI trips on the OpenStreetMap bike network.

BIXI only publishes start and end stations, not GPS traces, so each trip is given the
shortest *bikeable* path between its stations: bike paths are preferred (cost × 0.6), big
arterials are avoided (× 1.5 – 2), sidewalks/footpaths are a last resort (× 2.5), motorways
are excluded. One-way restrictions are ignored, since many BIXI riders ride contraflow on
Montréal's contraflow bike lanes.

The network is built from scripts/fetch_osm.py's roads_*.json and cached as a .npz. Other cities pass their own
OSM folder and latitude: Router(osm_dir, lat0) (see scripts/cities/route_speeds.py).
"""

import json
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

OSM = Path(__file__).resolve().parent.parent / "data" / "geo" / "osm"
CACHE = OSM / "network.npz"
LAT0 = 45.52
M_PER_DEG_LAT = 111_320.0
M_PER_DEG_LNG = M_PER_DEG_LAT * np.cos(np.radians(LAT0))

COST = {
    "cycleway": 0.6,
    "residential": 1.0, "living_street": 1.0, "unclassified": 1.0, "pedestrian": 1.3, "track": 1.3,
    "tertiary": 1.1, "tertiary_link": 1.1, "service": 1.3,
    "secondary": 1.4, "secondary_link": 1.4,
    "primary": 1.6, "primary_link": 1.6,
    "trunk": 2.5, "trunk_link": 2.5,
    "path": 1.6, "bridleway": 2.0, "footway": 2.5,
}


def _way_cost(tags):
    hw = tags.get("highway")
    c = COST.get(hw, 2.0)
    bike = tags.get("bicycle")
    if bike == "no" or (hw == "trunk" and bike not in ("yes", "designated")):
        return None
    if bike == "designated" or any(k.startswith("cycleway") and tags[k] in ("track", "lane", "separate")
                                   for k in tags):
        c = min(c, 0.6 if hw in ("path", "footway", "cycleway") else 0.8)
    elif bike == "yes" and hw in ("path", "footway", "pedestrian"):
        c = min(c, 1.2)
    return c


def build_network(osm=OSM, lat0=LAT0):
    """Return (xy[N,2] lng/lat, (src, dst, weight, length_m)) for the roads_*.json in `osm`."""
    cache = osm / "network.npz"
    m_lng = M_PER_DEG_LAT * np.cos(np.radians(lat0))
    if cache.exists():
        z = np.load(cache)
        return z["xy"], (z["src"], z["dst"], z["w"], z["length"])
    ids, xy, src, dst, w, length = {}, [], [], [], [], []

    def nid(osm_id, lon, lat):
        i = ids.get(osm_id)
        if i is None:
            i = ids[osm_id] = len(xy)
            xy.append((lon, lat))
        return i

    for f in sorted(osm.glob("roads_*.json")):
        for way in json.load(open(f))["elements"]:
            c = _way_cost(way.get("tags", {}))
            if c is None:
                continue
            nodes = [nid(n, p["lon"], p["lat"]) for n, p in zip(way["nodes"], way["geometry"])]
            for a, b in zip(nodes, nodes[1:]):
                if a != b:
                    src.append(a); dst.append(b); w.append(c)
    xy = np.asarray(xy)
    src, dst, w = np.asarray(src), np.asarray(dst), np.asarray(w)
    d = np.hypot((xy[src, 0] - xy[dst, 0]) * m_lng, (xy[src, 1] - xy[dst, 1]) * M_PER_DEG_LAT)
    length = d
    w = w * d
    np.savez(cache, xy=xy, src=src, dst=dst, w=w, length=length)
    return xy, (src, dst, w, length)


class Router:
    def __init__(self, osm=OSM, lat0=LAT0):
        self.scale = np.array([M_PER_DEG_LAT * np.cos(np.radians(lat0)), M_PER_DEG_LAT])
        self.xy, (src, dst, w, self.length) = build_network(osm, lat0)
        self.src, self.dst = src, dst
        n = len(self.xy)
        g = coo_matrix((np.r_[w, w], (np.r_[src, dst], np.r_[dst, src])), shape=(n, n)).tocsr()
        # keep the largest connected component so every snapped station can reach every other
        _, labels = connected_components(g, directed=False)
        main = np.bincount(labels).argmax()
        self.ok = np.flatnonzero(labels == main)
        self.g = g
        pts = self.xy[self.ok] * self.scale
        self.tree = cKDTree(pts)

    def snap(self, lng, lat):
        """Nearest network node for each point, and the snap distance in metres."""
        d, i = self.tree.query(np.column_stack([lng, lat]) * self.scale)
        return self.ok[i], d

    def routes(self, pairs, batch=64, log=print):
        """{(start_node, end_node): array of node indices} for each pair."""
        out = {}
        by_start = {}
        for a, b in pairs:
            by_start.setdefault(a, set()).add(b)
        starts = list(by_start)
        for k in range(0, len(starts), batch):
            chunk = starts[k:k + batch]
            _, pred = dijkstra(self.g, indices=chunk, return_predecessors=True, limit=40_000)
            for row, a in enumerate(chunk):
                p = pred[row]
                for b in by_start[a]:
                    path = [b]
                    while path[-1] != a and path[-1] >= 0:
                        path.append(p[path[-1]])
                    out[(a, b)] = np.asarray(path[::-1]) if path[-1] == a else None
            if log and k % (batch * 4) == 0:
                log(f"  routed from {min(k + batch, len(starts))}/{len(starts)} start stations")
        return out

    def path_m(self, path):
        """Length in metres of a node path."""
        return float(np.hypot(*((self.xy[path[1:]] - self.xy[path[:-1]]) * self.scale).T).sum())
