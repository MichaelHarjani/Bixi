"""Montréal basemap helpers for matplotlib.

All layers come from the City of Montréal open-data portal and are fetched by
scripts/download.py into data/geo/:

  boroughs.geojson    limites-administratives-agglomeration (clipped to land so rivers show as water)
  land.geojson        limites-terrestres
  streets.geojson     geobase (street centrelines, with a road-class field)
  bike_lanes.geojson  reseau-cyclable
  parks.geojson       grands-parcs / espaces verts
"""

import json
import re
import unicodedata
from functools import cache
from pathlib import Path

import numpy as np
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.patches import Polygon
from shapely.geometry import shape
from shapely.ops import unary_union

GEO = Path(__file__).resolve().parent.parent / "data" / "geo"
LAT0 = 45.52  # for the equal-distance aspect ratio
WATER, LAND, EDGE = "#e3edf7", "#f3f2ee", "#ffffff"


def key(name):
    """Normalise a borough name so BIXI's and the city's spellings match."""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


@cache
def boroughs():
    """{normalised name: (display name, shapely geometry clipped to land)}"""
    land = unary_union([shape(f["geometry"]) for f in json.load(open(GEO / "land.geojson"))["features"]])
    out = {}
    for f in json.load(open(GEO / "boroughs.geojson"))["features"]:
        name = f["properties"]["NOM"]
        out[key(name)] = (name, shape(f["geometry"]).intersection(land))
    return out


def _patches(geom):
    for p in getattr(geom, "geoms", [geom]):
        if p.geom_type == "Polygon" and p.area > 1e-7:
            yield Polygon(np.asarray(p.exterior.coords), closed=True)


def setup(ax, bounds=(-73.70, -73.49, 45.43, 45.59)):
    """Water background, equal-distance aspect, no axes chrome."""
    x0, x1, y0, y1 = bounds
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect(1 / np.cos(np.radians(LAT0)))
    ax.set_facecolor(WATER)
    ax.grid(False)
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)


def basemap(ax, bounds=(-73.70, -73.49, 45.43, 45.59)):
    """Plain land + borough outlines, for drawing data on top of."""
    setup(ax, bounds)
    patches = [p for _, g in boroughs().values() for p in _patches(g)]
    ax.add_collection(PatchCollection(patches, facecolor=LAND, edgecolor="#d6d4cc", linewidth=0.6, zorder=0))


THEMES = {
    "light": dict(water=WATER, land=LAND, park="#e2ecd9", street="#e2e0d9", arterial="#d0cdc4",
                  bike="#9fcf9f", border="#d6d4cc"),
    "dark": dict(water="#0d1a2b", land="#1b2433", park="#1d3328", street="#273142", arterial="#35415a",
                 bike="#24553f", border="#2c3547"),
}


def _lines(geojson):
    """(coords array, properties) for every LineString part in a GeoJSON file."""
    for f in json.load(open(GEO / geojson))["features"]:
        g = f["geometry"]
        parts = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
        for part in parts:
            yield np.asarray(part)[:, :2], f["properties"]


@cache
def streets():
    """(local streets, arterials): lists of coordinate arrays. CLASSE 5-8 are collectors/arterials/highways."""
    local, major = [], []
    for xy, p in _lines("streets.geojson"):
        (major if p.get("CLASSE") in (5, 6, 7, 8) else local).append(xy)
    return local, major


@cache
def bike_lanes():
    return [xy for xy, p in _lines("bike_lanes.geojson") if p.get("AVANCEMENT_CODE") == "E"]  # existing only


@cache
def parks():
    geoms = [shape(f["geometry"]) for f in json.load(open(GEO / "parks.geojson"))["features"]]
    return [p for g in geoms for p in _patches(g)]


def _in_bounds(lines, bounds, pad=0.01):
    x0, x1, y0, y1 = bounds
    return [l for l in lines if (l[:, 0].max() > x0 - pad and l[:, 0].min() < x1 + pad and
                                 l[:, 1].max() > y0 - pad and l[:, 1].min() < y1 + pad)]


def streetmap(ax, bounds, theme="light", bike=True):
    """Detailed basemap: land, parks, streets (arterials stronger) and, optionally, the bike network."""
    t = THEMES[theme]
    setup(ax, bounds)
    ax.set_facecolor(t["water"])
    land = [p for _, g in boroughs().values() for p in _patches(g)]
    ax.add_collection(PatchCollection(land, facecolor=t["land"], edgecolor=t["border"], linewidth=0.8, zorder=0))
    ax.add_collection(PatchCollection(parks(), facecolor=t["park"], edgecolor="none", zorder=0.1))
    local, major = streets()
    ax.add_collection(LineCollection(_in_bounds(local, bounds), colors=t["street"], linewidths=0.4, zorder=0.2))
    ax.add_collection(LineCollection(_in_bounds(major, bounds), colors=t["arterial"], linewidths=0.9, zorder=0.3))
    if bike:
        ax.add_collection(LineCollection(_in_bounds(bike_lanes(), bounds), colors=t["bike"], linewidths=0.9,
                                         zorder=0.4))
    ax.set_facecolor(t["water"])


def choropleth(ax, values, cmap, norm, bounds=(-73.70, -73.49, 45.43, 45.59), labels=()):
    """Fill each borough by values[normalised name]; boroughs without a value stay plain land."""
    setup(ax, bounds)
    for k, (name, g) in boroughs().items():
        v = values.get(k)
        fc = cmap(norm(v)) if v is not None and v > 0 else LAND
        ax.add_collection(PatchCollection(list(_patches(g)), facecolor=fc, edgecolor=EDGE, linewidth=0.8))
    # labels: a list of names, or {name: spec} where spec is None (full name, in place),
    # "Short" (short name, in place), (dx, dy) or ("Short", (dx, dy)) (off to the side, with a leader line)
    specs = labels if isinstance(labels, dict) else dict.fromkeys(labels)
    for l, spec in specs.items():
        name, g = boroughs()[key(l)]
        v = values.get(key(l))
        c = g.representative_point()
        if isinstance(spec, str):
            text, off = spec, None
        elif isinstance(spec, tuple) and isinstance(spec[0], str):
            text, off = spec
        else:
            text, off = None, spec
        text = text or (name.replace("-", "-\n", 1) if len(name) > 14 else name)
        if off:
            ax.annotate(text, (c.x, c.y), xytext=(c.x + off[0], c.y + off[1]), ha="center", va="center",
                        fontsize=8, color="#0b0b0b", arrowprops=dict(arrowstyle="-", color="#52514e", lw=0.7),
                        bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.9))
        else:
            dark = v is not None and norm(v) > 0.6
            ax.annotate(text, (c.x, c.y), ha="center", va="center", fontsize=8,
                        color="white" if dark else "#0b0b0b")


# ---------------------------------------------------------------------------- STM metro (OpenStreetMap)
METRO_COLOURS = {"verte": "#069037", "orange": "#D06D07", "jaune": "#F1CE00", "bleue": "#3465B4"}
METRO_NAMES = {"verte": "Green", "orange": "Orange", "jaune": "Yellow", "bleue": "Blue"}


@cache
def metro():
    """(lines, stations) from data/geo/osm/metro.json (scripts/fetch_osm.py).

    lines:    {line: [coordinate arrays]}, line in verte / orange / jaune / bleue
    stations: DataFrame name, lines ('orange', 'orange/verte', …), lng, lat. Only stations on a metro
              line are kept, which drops the REM / commuter-rail stops OSM also tags as stations.
    """
    import pandas as pd

    elements = json.load(open(GEO / "osm" / "metro.json"))["elements"]
    lines = {}
    for r in (e for e in elements if e["type"] == "relation"):
        line = r["tags"]["name"].split(" vers ")[0].replace("Ligne ", "")
        lines.setdefault(line, []).extend(np.array([(p["lon"], p["lat"]) for p in m["geometry"]])
                                          for m in r["members"] if m["type"] == "way" and "geometry" in m)
    cos = np.cos(np.radians(LAT0))
    rows = []
    for n in (e for e in elements if e["type"] == "node"):
        for line, segs in lines.items():
            pts = np.vstack(segs)
            if np.min(np.hypot((pts[:, 0] - n["lon"]) * cos, pts[:, 1] - n["lat"])) * 111_320 < 200:
                rows.append((n["tags"].get("name"), line, n["lon"], n["lat"]))
    st = (pd.DataFrame(rows, columns=["name", "line", "lng", "lat"])
          .groupby("name").agg(lines=("line", lambda s: "/".join(sorted(set(s)))), lng=("lng", "mean"),
                               lat=("lat", "mean")).reset_index())
    st["name"] = st.name.str.replace("Station ", "", regex=False)
    return lines, st


def draw_metro(ax, lines=("orange", "verte", "bleue", "jaune"), emphasis=("orange", "verte"),
               labels=True, label_bounds=None, zorder=2.5, station_zorder=None, skip_labels_near=None):
    """Metro lines in STM colours (emphasised lines thicker), stations as white dots.

    station_zorder lets stations + names sit above data drawn over the lines; skip_labels_near=(lng, lat, metres)
    leaves station names out inside a crowded area (e.g. downtown)."""
    sz = station_zorder if station_zorder is not None else zorder + 0.1
    import matplotlib.patheffects as pe

    ln, st = metro()
    for line in lines:
        strong = line in emphasis
        ax.add_collection(LineCollection(ln[line], colors=METRO_COLOURS[line], linewidths=4.5 if strong else 2,
                                         alpha=0.9 if strong else 0.5, zorder=zorder, capstyle="round"))
    keep = st[st["lines"].str.split("/").apply(lambda ls: any(l in lines for l in ls))]
    ax.scatter(keep.lng, keep.lat, s=40, facecolor="white", edgecolor="#0b0b0b", linewidth=1.4, zorder=sz)
    if labels:
        x0, x1, y0, y1 = label_bounds or (*ax.get_xlim(), *ax.get_ylim())
        vis = keep[keep.lng.between(x0, x1) & keep.lat.between(y0, y1)]
        vis = vis[vis["lines"].str.split("/").apply(lambda ls: any(l in emphasis for l in ls))]
        if skip_labels_near:
            lng0, lat0, r = skip_labels_near
            far = np.hypot((vis.lng - lng0) * np.cos(np.radians(LAT0)), vis.lat - lat0) * 111_320 > r
            vis = vis[far]
        for _, s in vis.iterrows():
            ax.annotate(s["name"], (s.lng, s.lat), xytext=(6, 4), textcoords="offset points", fontsize=8,
                        color="#0b0b0b", fontweight="bold", zorder=sz + 0.1,
                        path_effects=[pe.withStroke(linewidth=2.5, foreground="white")])
