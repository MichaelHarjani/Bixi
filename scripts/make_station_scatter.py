"""Bikes coming in vs bikes leaving, one dot per station, for the average summer day (June to September 2025).

  station_scatter.png   whole-day totals
  station_scatter.gif   the same dots through the day: a one-hour window that moves in 15-minute steps

Dots on the diagonal are in balance. Below it more bikes arrive than leave; above it more leave than arrive.
Each station is averaged over the days it was in service (its first to last trip of the season, weekends included), so
stations that opened mid-season aren't understated. Stations in service for under MIN_DAYS days are left out.
Bikes moved by truck aren't in the trip data. Both axes use a square-root scale, because a few stations are
far busier than the rest.

Usage:  uv run python scripts/make_station_scatter.py [out_dir]     (default: notebooks/media)
Needs:  scripts/build_dataset.py to have been run once, and ffmpeg.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "notebooks" / "media"
FROM, TO = "2025-06-01", "2025-10-01"  # TO is exclusive
MIN_DAYS = 14
BINS = 96                              # 15-minute steps
WINDOW = 4                             # ... summed over an hour
FPS = 10

PAGE, SURFACE, INK, INK2, GRID, AXIS = "#0a0a0a", "#191919", "#efefef", "#9c9c9c", "#303030", "#5a5a5a"
GROUPS = [("Everywhere else", "#8a8a8a"), ("Plateau", "#00a888"), ("Downtown (Ville-Marie)", "#e76624")]
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Liberation Sans", "Arial", "DejaVu Sans"],
                     "text.color": INK, "figure.facecolor": PAGE})

# ------------------------------------------------------------------ data
con = duckdb.connect()
con.sql(f"""
    CREATE TABLE events AS
    WITH t AS (SELECT * FROM '{ROOT / "data/processed/trips.parquet"}'
               WHERE started_at >= TIMESTAMP '{FROM}' - INTERVAL 1 DAY AND started_at < TIMESTAMP '{TO}')
    SELECT start_name AS station, start_borough AS borough, started_at AS ts, 0 AS arrives FROM t
    UNION ALL SELECT end_name, end_borough, ended_at, 1 FROM t""")
con.sql(f"DELETE FROM events WHERE ts < TIMESTAMP '{FROM}' OR ts >= TIMESTAMP '{TO}'")
st = con.sql("""SELECT station, mode(borough) AS borough, date_diff('day', min(ts), max(ts)) + 1 AS in_service,
                       count(*) AS n FROM events GROUP BY station ORDER BY station""").df()
n_all, n_events = len(st), st.n.sum()
st = st[st.in_service >= MIN_DAYS].reset_index(drop=True)
index = {s: i for i, s in enumerate(st.station)}
b = con.sql("""SELECT station, arrives, (hour(ts) * 4 + minute(ts) // 15)::INT AS slot, count(*) AS n
               FROM events GROUP BY ALL""").df()
b = b[b.station.isin(index)]
counts = np.zeros((2, BINS, len(st)))  # [leaves / arrives, 15-minute slot, station], average per day in service
counts[b.arrives.to_numpy(), b.slot.to_numpy(), b.station.map(index).to_numpy(int)] = b.n.to_numpy()
counts /= st.in_service.to_numpy()
day_out, day_in = counts.sum(axis=1)
hourly = sum(np.roll(counts, -k, axis=1) for k in range(WINDOW))  # window starting at each slot, wrapping at midnight
hour_out, hour_in = hourly

group = np.select([st.borough == "Le Plateau-Mont-Royal", st.borough == "Ville-Marie"], [1, 2], 0)
colours = np.array([c for _, c in GROUPS])[group]
order = np.random.default_rng(0).permutation(len(st))  # so no group always sits on top of the others


# ------------------------------------------------------------------ drawing
def find(prefix):
    hits = [i for s, i in index.items() if s.startswith(prefix)]
    return max(hits, key=lambda i: st.n[i])


def clock(slot):
    h, m = divmod(slot % BINS * 15, 60)
    return f"{h % 12 or 12}:{m:02} {'am' if h < 12 else 'pm'}"


def axes(ax, top, ticks, unit):
    """Square-root axes are drawn by plotting sqrt(value) and labelling the ticks with the real values."""
    ax.set_facecolor(SURFACE)
    lim = np.sqrt(top)
    ax.set_xlim(-lim * 0.015, lim); ax.set_ylim(-lim * 0.015, lim)
    ax.set_aspect("equal")
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_ticks(np.sqrt(ticks), [f"{t:,}" for t in ticks])
    ax.grid(color=GRID, lw=0.8); ax.set_axisbelow(True)
    ax.tick_params(length=0, colors=INK2, labelsize=11, pad=6)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xlabel(f"Bikes coming in {unit}", color=INK, fontsize=13, labelpad=8)
    ax.set_ylabel(f"Bikes leaving {unit}", color=INK, fontsize=13, labelpad=8)
    ax.plot([0, lim], [0, lim], color=AXIS, lw=1.5, zorder=1)
    ax.text(0.03, 0.965, "More leave than arrive", transform=ax.transAxes, color=INK2, fontsize=12, va="top")
    ax.text(0.97, 0.035, "More arrive than leave", transform=ax.transAxes, color=INK2, fontsize=12, ha="right")
    ax.text(lim * 0.93, lim * 0.945, "in = out", color=INK2, fontsize=11, rotation=45, ha="center", va="center",
            rotation_mode="anchor", path_effects=[pe.withStroke(linewidth=5, foreground=SURFACE)])


def dots(ax, x, y, size):
    return ax.scatter(np.sqrt(x[order]), np.sqrt(y[order]), s=size, c=colours[order], edgecolors=SURFACE,
                      linewidths=0.7, zorder=3)


def legend(fig, y):
    x = 0.105
    for name, c in reversed(GROUPS):
        fig.text(x, y, "●", color=c, fontsize=13, va="center")
        t = fig.text(x + 0.022, y, name, color=INK2, fontsize=12, va="center")
        x += 0.022 + t.get_window_extent(fig.canvas.get_renderer()).width / fig.bbox.width + 0.03


def label(ax, i, x, y, text, dx, dy):
    return ax.annotate(text, (np.sqrt(x[i]), np.sqrt(y[i])), xytext=(dx, dy), textcoords="offset points", fontsize=11,
                       color=INK, ha="left" if dx > 0 else "right", va="center", zorder=5,
                       path_effects=[pe.withStroke(linewidth=3, foreground=SURFACE)])


# ------------------------------------------------------------------ still: the whole day
OUT.mkdir(parents=True, exist_ok=True)
fig = plt.figure(figsize=(9, 10), dpi=150)
ax = fig.add_axes([0.105, 0.085, 0.86, 0.774])
axes(ax, 800, [0, 10, 50, 100, 200, 300, 400, 600, 800], "per day")
dots(ax, day_in, day_out, 34)
for name, text, dx, dy in [("Métro Mont-Royal (", "Métro Mont-Royal", -9, 4), ("Laurier / St-Denis", "Laurier / St-Denis", -9, 4),
                           ("Berri / Cherrier", "Berri / Cherrier", -9, 4), ("Square-Victoria (", "Square-Victoria", 9, -4),
                           ("Métro St-Laurent (", "Métro St-Laurent", 9, -4),
                           ("de la Commune / Place Jacques", "Place Jacques-Cartier", 9, -4)]:
    label(ax, find(name), day_in, day_out, text, dx, dy)
fig.text(0.105, 0.966, "Bikes in and out of every BIXI station on an average day", fontsize=19, fontweight="bold", va="center")
fig.text(0.105, 0.932, f"June to September 2025. One dot per station ({len(st):,}). Square-root scale.", color=INK2,
         fontsize=12, va="center")
legend(fig, 0.893)
fig.text(0.965, 0.015, "Source: BIXI open data. Truck moves not included.", color=INK2, fontsize=10, ha="right")
fig.savefig(OUT / "station_scatter.png", facecolor=PAGE)
plt.close(fig)

# ------------------------------------------------------------------ gif: through the day
fig = plt.figure(figsize=(8, 10.4), dpi=100)
ax = fig.add_axes([0.105, 0.2, 0.86, 0.6615])
top = 1.08 * hourly.max()
axes(ax, top, [t for t in (0, 1, 5, 10, 20, 40, 60, 80, 100) if t <= top], "that hour")
sc = dots(ax, hour_in[0], hour_out[0], 30)
tracked = [(find("Square-Victoria ("), "Square-Victoria"), (find("Métro Mont-Royal ("), "Métro Mont-Royal")]
notes = [label(ax, i, hour_in[0], hour_out[0], text, 0, 13) for i, text in tracked]
for note in notes:
    note.set_ha("center")
rings = ax.scatter([0, 0], [0, 0], s=44, facecolors="none", edgecolors=INK, linewidths=1.5, zorder=4)
fig.text(0.105, 0.966, "Bikes in and out of every BIXI station", fontsize=18, fontweight="bold", va="center")
fig.text(0.105, 0.934, "Average day, June to September 2025. One dot per station. Square-root scale.", color=INK2,
         fontsize=11.5, va="center")
legend(fig, 0.893)

strip = fig.add_axes([0.105, 0.045, 0.86, 0.05], facecolor=PAGE)
bars = strip.bar(np.arange(BINS) + 0.5, counts[0].sum(axis=1), width=0.8, color="#474747")
strip.set_xlim(0, BINS); strip.set_yticks([])
strip.set_xticks(np.arange(0, BINS + 1, 24), ["12 am", "6 am", "12 pm", "6 pm", "12 am"])
strip.tick_params(length=0, colors=INK2, labelsize=10)
for s in strip.spines.values():
    s.set_visible(False)
when = fig.text(0.105, 0.116, "", fontsize=18, fontweight="bold", va="center")
fig.text(0.965, 0.112, "Trips started through the day", color=INK2, fontsize=10.5, ha="right", va="center")

first = 4 * 4  # start the loop at 4 am, the quietest hour
with tempfile.TemporaryDirectory() as tmp:
    for f in range(BINS):
        k = (first + f) % BINS
        sc.set_offsets(np.column_stack([np.sqrt(hour_in[k][order]), np.sqrt(hour_out[k][order])]))
        spots = [(np.sqrt(hour_in[k][i]), np.sqrt(hour_out[k][i])) for i, _ in tracked]
        rings.set_offsets(spots)
        for note, xy, (i, _) in zip(notes, spots, tracked):
            note.xy = xy
            note.set_visible(bool(hour_in[k][i] + hour_out[k][i] >= 6))  # no names while everything sits in the corner
        when.set_text(f"{clock(k)} to {clock(k + WINDOW)}")
        live = {(k + j) % BINS for j in range(WINDOW)}
        for j, bar in enumerate(bars):
            bar.set_color(INK if j in live else "#474747")
        fig.savefig(f"{tmp}/{f:03}.png", facecolor=PAGE)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{tmp}/%03d.png", "-filter_complex",
                    "split[a][b];[a]palettegen=max_colors=96:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                    "-loop", "0", str(OUT / "station_scatter.gif")], check=True)
plt.close(fig)

# ------------------------------------------------------------------ numbers to check before quoting any of them
print(f"{len(st):,} of {n_all:,} stations drawn ({n_all - len(st)} in service under {MIN_DAYS} days); "
      f"{st.n.sum() / n_events:.2%} of all arrivals and departures")
off = np.abs(day_in - day_out) / ((day_in + day_out) / 2)
print(f"median station: {np.median(day_in):.0f} in, {np.median(day_out):.0f} out per day; {np.mean(off <= 0.1):.0%} are within 10% of balance")
for g, (name, _) in enumerate(GROUPS):
    for title, k in (("8-9 am", 32), ("5-6 pm", 68)):
        i, o = hour_in[k][group == g], hour_out[k][group == g]
        print(f"  {name:24} {title}: in {i.sum():6.0f}  out {o.sum():6.0f}  stations with more in than out: {np.mean(i > o):.0%}")
net = day_in - day_out
for t, idx in (("gain most per day", net.argsort()[::-1][:5]), ("lose most per day", net.argsort()[:5])):
    print(t + ":", "; ".join(f"{st.station[i].split(' (')[0]} {day_in[i]:.0f} in / {day_out[i]:.0f} out" for i in idx))
for p in ("station_scatter.png", "station_scatter.gif"):
    print(OUT / p, f"{(OUT / p).stat().st_size / 1e6:.1f} MB")
