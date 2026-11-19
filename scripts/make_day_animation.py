"""Render one day of BIXI trips as an "air-traffic" style animation, midnight to midnight.

Each trip is an arrow that rides an estimated street route (shortest bikeable path on the
OpenStreetMap network, see bike_routing.py) from its start station to its end station at a
constant speed over the trip's real duration, with a short trail behind it.

Colour = direction relative to downtown (the ◎ marker at Peel / René-Lévesque):
  yellow  inbound:  the trip ends closer to downtown than it started
  orange  outbound: the trip ends farther from downtown than it started
Round trips (same start and end station) have no direction and are skipped.

Usage:  uv run python scripts/make_day_animation.py [YYYY-MM-DD] [out.mp4] [--preview HH:MM]
        (default: 2025-06-11, the busiest day on record, -> notebooks/media/day_flow.mp4)
Needs:  scripts/fetch_osm.py to have been run once (roads + water from OpenStreetMap).
"""

import json
import pickle
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FFMpegWriter
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.patches import Polygon as MplPolygon
from shapely.geometry import LineString, Polygon
from shapely.ops import linemerge, polygonize, unary_union

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "notebooks"))
from bike_routing import M_PER_DEG_LAT, M_PER_DEG_LNG, OSM, Router  # noqa: E402
from mtl_map import parks  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--") and ":" not in a]
DAY = date.fromisoformat(args[0]) if args else date(2025, 6, 11)
OUT = Path(args[1]) if len(args) > 1 else ROOT / "notebooks" / "media" / "day_flow.mp4"
PREVIEW = sys.argv[sys.argv.index("--preview") + 1] if "--preview" in sys.argv else None
OUT.parent.mkdir(parents=True, exist_ok=True)

START = datetime.combine(DAY, datetime.min.time())  # midnight → midnight
MINUTES = 24 * 60
STEP = 1.0          # simulated minutes per frame
FPS = 30            # → 48 s of video for 24 h
TRAIL = 3           # minutes of trail behind each bike
DOWNTOWN = (-73.5700, 45.5010)  # Peel / René-Lévesque
MAX_SNAP_M = 400    # stations farther than this from the road network ride a straight line

W, H, DPI = 1280, 720, 100
MAP_W = 0.57        # fraction of the frame used by the map
LAT_RANGE = (45.445, 45.595)
COS = np.cos(np.radians(45.52))
lng_span = (LAT_RANGE[1] - LAT_RANGE[0]) * (MAP_W * W / H) / COS
LNG_C = -73.585
BOUNDS = (LNG_C - lng_span / 2, LNG_C + lng_span / 2, *LAT_RANGE)

LAND, WATER, PARK = "#1b2433", "#0b1626", "#1c3227"
MINOR, MAJOR, BIKE = "#262f40", "#3a465f", "#24553f"
BG, PANEL_TEXT, MUTED = "#0d1a2b", "#f0efec", "#8d96a8"
INBOUND, OUTBOUND = "#ffd23f", "#ff7a3d"

t_start = time.time()
log = lambda msg: print(f"[{time.time() - t_start:5.0f}s] {msg}", flush=True)

# ------------------------------------------------------------------ trips
con = duckdb.connect()
trips = con.sql(f"""
    SELECT start_lng, start_lat, end_lng, end_lat,
           epoch(started_at - TIMESTAMP '{START}') / 60 AS t0,
           epoch(ended_at   - TIMESTAMP '{START}') / 60 AS t1
    FROM '{ROOT / "data/processed/trips.parquet"}'
    -- include trips that started late the evening before and were still riding at midnight
    WHERE started_at >= TIMESTAMP '{START - timedelta(hours=3)}' AND started_at < TIMESTAMP '{START + timedelta(days=1)}'
      AND ended_at > TIMESTAMP '{START}'
      AND start_name IS DISTINCT FROM end_name
""").df()
n_trips = int((trips.t0 >= 0).sum())
log(f"{DAY}: {n_trips:,} trips that day (+{(trips.t0 < 0).sum()} already riding at midnight)")

# ------------------------------------------------------------------ routes
router = Router()
s_node, s_d = router.snap(trips.start_lng.values, trips.start_lat.values)
e_node, e_d = router.snap(trips.end_lng.values, trips.end_lat.values)
routable = (s_d < MAX_SNAP_M) & (e_d < MAX_SNAP_M)
cache = ROOT / "data" / "processed" / f"routes_{DAY}.pkl"
routes = pickle.load(open(cache, "rb")) if cache.exists() else {}
todo = {(a, b) for a, b, ok in zip(s_node, e_node, routable) if ok and (a, b) not in routes}
if todo:
    log(f"routing {len(todo):,} station pairs on the OSM bike network")
    routes.update(router.routes(todo, log=log))
    pickle.dump(routes, open(cache, "wb"))
log(f"routes ready ({(~routable).sum()} trips fall back to straight lines)")

# ------------------------------------------------------------------ per-frame positions
t0, t1 = trips.t0.values, trips.t1.values
toward = (np.hypot((trips.end_lng - DOWNTOWN[0]) * COS, trips.end_lat - DOWNTOWN[1]) <
          np.hypot((trips.start_lng - DOWNTOWN[0]) * COS, trips.start_lat - DOWNTOWN[1])).values

rows_f, rows_c, rows_xy, rows_h = [], [], [], []
lags = np.array([TRAIL, 2, 1, 0.25, 0], dtype=float)  # trail points, heading point, now
for i in range(len(trips)):
    sx, sy, ex, ey = trips.start_lng.iat[i], trips.start_lat.iat[i], trips.end_lng.iat[i], trips.end_lat.iat[i]
    path = routes.get((s_node[i], e_node[i])) if routable[i] else None
    pts = np.vstack([[sx, sy], router.xy[path], [ex, ey]]) if path is not None else np.array([[sx, sy], [ex, ey]])
    seg = np.hypot(np.diff(pts[:, 0]) * M_PER_DEG_LNG, np.diff(pts[:, 1]) * M_PER_DEG_LAT)
    cum = np.r_[0, np.cumsum(seg)]
    cum = cum / cum[-1] if cum[-1] > 0 else np.linspace(0, 1, len(cum))
    ks = np.arange(max(0, int(np.ceil(t0[i] / STEP))), min(int(MINUTES / STEP), int(np.ceil(t1[i] / STEP))))
    if not len(ks):
        continue
    T = ks[:, None] * STEP - lags[None, :]
    frac = np.clip((T - t0[i]) / max(t1[i] - t0[i], 1e-6), 0, 1)
    x, y = np.interp(frac, cum, pts[:, 0]), np.interp(frac, cum, pts[:, 1])
    hx, hy = (x[:, 4] - x[:, 3]) * COS, y[:, 4] - y[:, 3]
    still = np.hypot(hx, hy) == 0                        # first instant of a trip: use overall direction
    hx[still], hy[still] = (pts[-1, 0] - pts[0, 0]) * COS, pts[-1, 1] - pts[0, 1]
    rows_f.append(ks); rows_c.append(np.full(len(ks), toward[i]))
    rows_xy.append(np.stack([x[:, [0, 1, 2, 4]], y[:, [0, 1, 2, 4]]], axis=-1))
    rows_h.append(np.column_stack([hx, hy]))

frame = np.concatenate(rows_f)
order = np.argsort(frame, kind="stable")
frame, inb = frame[order], np.concatenate(rows_c)[order]
trail_xy = np.concatenate(rows_xy)[order]            # (rows, 4 points, 2)
head = np.concatenate(rows_h)[order]
norm = np.hypot(head[:, 0], head[:, 1]); norm[norm == 0] = 1
head = head / norm[:, None]
frames = np.arange(int(MINUTES / STEP))
bounds_idx = np.searchsorted(frame, np.r_[frames, len(frames)])
in_motion = np.diff(bounds_idx)
NMAX = int(in_motion.max())
started_by = np.searchsorted(np.sort(t0[t0 >= 0]), frames * STEP, side="right")
log(f"positions ready: peak {NMAX:,} bikes in motion")


# ------------------------------------------------------------------ basemap (OpenStreetMap)
def osm_water():
    polys = []
    for e in json.load(open(OSM / "water.json"))["elements"]:
        if e["type"] == "way":
            c = [(p["lon"], p["lat"]) for p in e["geometry"]]
            if len(c) > 3 and c[0] == c[-1]:
                polys.append(Polygon(c).buffer(0))
            continue
        ring = lambda role: [LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
                             for m in e["members"] if m["type"] == "way" and m["role"] == role and "geometry" in m]
        outer = list(polygonize(linemerge(ring("outer")))) if ring("outer") else []
        if not outer:
            continue
        g = unary_union(outer)
        if ring("inner"):
            g = g.difference(unary_union(list(polygonize(linemerge(ring("inner"))))))
        polys.append(g.buffer(0))
    return unary_union(polys)


def osm_roads(bounds, pad=0.02):
    x0, x1, y0, y1 = bounds
    minor, major, bike = [], [], []
    for f in sorted(OSM.glob("roads_*.json")):
        for way in json.load(open(f))["elements"]:
            xy = np.array([(p["lon"], p["lat"]) for p in way["geometry"]])
            if (xy[:, 0].max() < x0 - pad or xy[:, 0].min() > x1 + pad or
                    xy[:, 1].max() < y0 - pad or xy[:, 1].min() > y1 + pad):
                continue
            t = way.get("tags", {})
            hw = t.get("highway")
            if (hw == "cycleway" or t.get("bicycle") == "designated" or
                    any(k.startswith("cycleway") and t[k] in ("track", "lane") for k in t)):
                bike.append(xy)
            elif hw in ("trunk", "primary", "secondary", "tertiary", "trunk_link", "primary_link", "secondary_link"):
                major.append(xy)
            elif hw not in ("footway", "path", "service", "track", "bridleway"):
                minor.append(xy)
    return minor, major, bike


def polygons(geom):
    """(water patches, island patches) - islands are the holes inside the river polygons."""
    water, islands = [], []
    for p in getattr(geom, "geoms", [geom]):
        if p.geom_type == "Polygon" and p.area > 1e-8:
            water.append(MplPolygon(np.asarray(p.exterior.coords), closed=True))
            islands += [MplPolygon(np.asarray(h.coords), closed=True) for h in p.interiors]
    return water, islands


def make_fig():
    fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI, facecolor=BG)
    ax = fig.add_axes([0, 0, MAP_W, 1])
    ax.set_xlim(BOUNDS[:2]); ax.set_ylim(BOUNDS[2:])
    ax.set_aspect(1 / COS, adjustable="datalim")
    ax.set_axis_off()
    return fig, ax


log("drawing basemap")
bg_fig, bg_ax = make_fig()
bg_ax.add_patch(plt.Rectangle((BOUNDS[0] - 1, BOUNDS[2] - 1), 3, 3, color=LAND, zorder=0))
water, islands = polygons(osm_water())
bg_ax.add_collection(PatchCollection(water, facecolor=WATER, edgecolor="none", zorder=1))
bg_ax.add_collection(PatchCollection(islands, facecolor=LAND, edgecolor="none", zorder=1.1))
bg_ax.add_collection(PatchCollection(parks(), facecolor=PARK, edgecolor="none", zorder=1.2))
minor, major, bike = osm_roads(BOUNDS)
bg_ax.add_collection(LineCollection(minor, colors=MINOR, linewidths=0.35, zorder=2))
bg_ax.add_collection(LineCollection(major, colors=MAJOR, linewidths=0.8, zorder=2.1))
bg_ax.add_collection(LineCollection(bike, colors=BIKE, linewidths=0.7, zorder=2.2))
bg_ax.set_xlim(BOUNDS[:2]); bg_ax.set_ylim(BOUNDS[2:])
bg_fig.canvas.draw()
background = np.asarray(bg_fig.canvas.buffer_rgba()).copy()
plt.close(bg_fig)

# ------------------------------------------------------------------ animated figure
fig, ax = make_fig()
fig.figimage(background, zorder=-10)
ax.patch.set_alpha(0)
# downtown reference marker, drawn above the bikes so it stays readable
import matplotlib.patheffects as pe  # noqa: E402
halo = [pe.withStroke(linewidth=3, foreground=BG)]
ax.plot(*DOWNTOWN, marker="o", ms=18, mfc="none", mec="white", mew=1.6, zorder=6, path_effects=halo)
ax.plot(*DOWNTOWN, marker="o", ms=3.5, color="white", zorder=6)
ax.annotate("DOWNTOWN", DOWNTOWN, xytext=(-16, -16), textcoords="offset points", ha="right", va="top",
            color="white", fontsize=9, fontweight="bold", zorder=6, path_effects=halo)
trails = LineCollection([], linewidths=1.0, alpha=0.4, zorder=2)
ax.add_collection(trails)
off = np.full(NMAX, -999.0)
quiver = ax.quiver(off, off, np.ones(NMAX), np.zeros(NMAX), color=INBOUND, angles="uv", units="dots",
                   scale_units="dots", scale=1 / 9, width=2.0, headwidth=3.2, headlength=3.6,
                   headaxislength=3.2, pivot="middle", zorder=3)

px = MAP_W + 0.04
fig.text(px, 0.91, "A day of BIXI", color=PANEL_TEXT, fontsize=22, fontweight="bold")
fig.text(px, 0.865, f"{DAY:%A, %B} {DAY.day}, {DAY.year} · {n_trips:,} trips", color=MUTED, fontsize=11)
clock = fig.text(px, 0.70, "", color=PANEL_TEXT, fontsize=54, fontweight="bold", family="monospace")
moving = fig.text(px, 0.635, "", color=PANEL_TEXT, fontsize=14)
started = fig.text(px, 0.595, "", color=MUTED, fontsize=11)
for i, (c, label, sub) in enumerate([(INBOUND, "Inbound", "trip ends closer to downtown ◎"),
                                     (OUTBOUND, "Outbound", "trip ends farther from downtown ◎")]):
    y = 0.525 - i * 0.06
    fig.text(px, y, "▶", color=c, fontsize=13)
    fig.text(px + 0.025, y + 0.002, label, color=PANEL_TEXT, fontsize=11, fontweight="bold")
    fig.text(px + 0.11, y + 0.002, sub, color=MUTED, fontsize=10)

spark = fig.add_axes([px, 0.1, 0.95 - px, 0.22])
spark.set_facecolor(BG)
for s in spark.spines.values():
    s.set_visible(False)
spark.plot(frames * STEP, in_motion, color="#3a4a66", lw=1.2)
fill = [spark.fill_between([], [], color=INBOUND, alpha=0.25, lw=0)]
cursor = spark.axvline(0, color=INBOUND, lw=1.2)
spark.set_xlim(0, MINUTES); spark.set_ylim(0, NMAX * 1.1)
hours = np.arange(0, 25, 4)
spark.set_xticks(hours * 60, [f"{h}h" for h in hours], color=MUTED, fontsize=9)
spark.set_yticks([0, NMAX], ["0", f"{NMAX:,}"], color=MUTED, fontsize=9)
spark.tick_params(length=0)
spark.set_title("bikes in motion", color=MUTED, fontsize=10, loc="left")
fig.text(px, 0.025, "Routes estimated as the shortest bikeable path on the OpenStreetMap network.\n"
         "Data: BIXI Montréal · © OpenStreetMap contributors · Ville de Montréal",
         color="#556070", fontsize=7, linespacing=1.5)


def draw(k):
    a, b = bounds_idx[k], bounds_idx[k + 1]
    n = b - a
    X, Y, U, V = off.copy(), off.copy(), np.ones(NMAX), np.zeros(NMAX)
    X[:n], Y[:n] = trail_xy[a:b, -1, 0], trail_xy[a:b, -1, 1]
    U[:n], V[:n] = head[a:b, 0], head[a:b, 1]
    C = np.where(np.r_[inb[a:b], np.ones(NMAX - n, bool)], INBOUND, OUTBOUND)
    quiver.set_offsets(np.column_stack([X, Y]))
    quiver.set_UVC(U, V)
    quiver.set_color(list(C))
    trails.set_segments(trail_xy[a:b])
    trails.set_color(list(C[:n]))

    t = frames[k] * STEP
    now = START + timedelta(minutes=float(t))
    clock.set_text(f"{now:%H:%M}")
    moving.set_text(f"{n:,} bikes in motion")
    started.set_text(f"{started_by[k]:,} trips started so far")
    fill[0].remove()
    fill[0] = spark.fill_between(frames[: k + 1] * STEP, in_motion[: k + 1], color=INBOUND, alpha=0.25, lw=0)
    cursor.set_xdata([t, t])


if PREVIEW:
    hh, mm = map(int, PREVIEW.split(":"))
    draw(int((hh * 60 + mm) / STEP))
    fig.savefig(OUT.with_suffix(f".{hh:02d}{mm:02d}.png"), dpi=DPI, facecolor=BG)
    log("preview written")
    sys.exit(0)

writer = FFMpegWriter(fps=FPS, codec="libx264", bitrate=-1,
                      extra_args=["-pix_fmt", "yuv420p", "-crf", "24", "-preset", "medium", "-movflags", "+faststart"])
with writer.saving(fig, str(OUT), dpi=DPI):
    for k in range(len(frames)):
        draw(k)
        writer.grab_frame(facecolor=BG)
        if k % 240 == 0:
            log(f"frame {k}/{len(frames)}")

draw(int(17.5 * 60 / STEP))  # a still of the evening rush, for README / quick previews
fig.savefig(OUT.with_suffix(".png"), dpi=DPI, facecolor=BG)
log(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")
