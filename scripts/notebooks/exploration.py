import sys
import nbformat as nbf

out = sys.argv[1]
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# BIXI Montréal Ridership Exploration
## by Michael Harjani

BIXI is Montréal's bike-share system. It publishes every trip since 2014 on its
[open-data page](https://bixi.com/en/open-data/). This notebook follows the same
gather → assess → clean → explore arc as my earlier
[Bay Wheels project](https://github.com/MichaelHarjani/BayWheels), on a much bigger
dataset: **~91 million trips over 13 seasons (2014 – Aug 2026).**

Because the data is roughly 15× the size of Bay Wheels', the heavy lifting is done in
[DuckDB](https://duckdb.org) straight off a Parquet file, and only aggregates are pulled
into pandas for plotting.
""")

code("""
import duckdb
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import seaborn as sb
from matplotlib.colors import LogNorm, Normalize
from mtl_map import basemap, choropleth, key

%matplotlib inline
pd.set_option('display.float_format', '{:,.2f}'.format)

con = duckdb.connect()
con.execute("SET enable_progress_bar = false")
con.execute("CREATE VIEW trips AS SELECT * FROM '../data/processed/trips.parquet'")
q = lambda sql: con.sql(sql).df()

# Colours (validated colour-blind-safe categorical slots)
MEMBER, CASUAL = '#2a78d6', '#eb6834'
USER_COLOURS = {'Member': MEMBER, 'Casual': CASUAL}
BLUE = MEMBER
INK, MUTED = '#0b0b0b', '#52514e'

plt.rcParams.update({
    'figure.figsize': (10, 4.5), 'figure.dpi': 110, 'axes.spines.top': False,
    'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#e8e7e3',
    'grid.linewidth': 0.8, 'axes.axisbelow': True, 'axes.edgecolor': '#b8b7b1',
    'axes.titlesize': 14, 'axes.titleweight': 'bold', 'axes.titlelocation': 'left',
    'axes.labelcolor': MUTED, 'xtick.color': MUTED, 'ytick.color': MUTED,
    'font.size': 11, 'legend.frameon': False,
})
millions = mtick.FuncFormatter(lambda x, _: '0' if x == 0 else f'{x/1e6:g}M' if x >= 1e6 else f'{x/1e3:g}k')
thousands = mtick.FuncFormatter(lambda x, _: f'{x/1e3:,.0f}k' if x else '0')
DOW = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
""")

# ------------------------------------------------------------------ gather / assess
md("""
## Gather

`scripts/download.py` scrapes the open-data page for every `.zip` archive (13 of them,
2.1 GB compressed, 12 GB of CSV) and extracts each into `data/extracted/<year>/`.

## Assess

Just like Bay Wheels (which changed format in April 2020), BIXI's files changed shape
over time. There are **three eras**:
""")
code("""
from pathlib import Path
SRC = Path('../data/extracted')
for f in [SRC/'2014'/'OD_2014-04.csv', SRC/'2021'/'2021_donnees_ouvertes.csv',
          next((SRC/'2024').glob('*.csv'))]:
    print(f'── {f.parent.name}/{f.name}')
    display(con.sql(f"SELECT * FROM read_csv('{f}') LIMIT 3").df())
""")
md("""
| | 2014 – 2020 | 2021 | 2022 → |
|---|---|---|---|
| Files | one CSV per month (one per year in 2020) + `Stations_YYYY.csv` | one CSV + stations file | one CSV per year |
| Station key | `start_station_code` → stations file | `emplacement_pk_start` → `pk` | station **name**, borough and lat/lng inline |
| Times | local `YYYY-MM-DD HH:MM[:SS]` | local, with ms | **epoch milliseconds (UTC)** |
| Duration | `duration_sec` | `duration_sec` | — (derive from times) |
| Member flag | `is_member` | `is_member` | **— not published** |
| Borough | — | — | `STARTSTATIONARRONDISSEMENT` |

Issues found while assessing:

* **Station IDs are per-year.** Codes are re-used and re-numbered, so trips must be joined to the stations file *of the same year*.
* **2022+ timestamps are UTC epochs**; everything before is local wall-clock time. Left alone, the 2022+ commute peak lands at 12–13h instead of 8h.
* **No member flag after 2021.** Any member-vs-casual analysis is limited to 2014 – 2021 (≈ 35M trips, still plenty).
* **No borough before 2022.** I borrow it from the nearest 2022+ station (within 400 m), which covers > 99.9 % of legacy trips.
* **Inconsistent borough spellings**, e.g. `Villeray—Saint-Michel—Parc-Extension` (2024+) vs `Villeray - Saint-Michel - Parc-Extension` (2022-23), `LÎle-Bizard` missing its apostrophe.
* **2025+ contains open trips** with no end station or end time.
* The usual impossible trips: a second long, a week long, or 200 km/h.
""")

md("""
## Clean

All of the fixes above live in `scripts/build_dataset.py`, which turns the 12 GB of CSV
into a single 2.4 GB Parquet file in about a minute. Following the Bay Wheels approach,
trips are dropped when they:

* have no end station / end time (unfinished or lost bikes)
* last **≤ 60 seconds** (BIXI's own convention, usually a re-dock) or **≥ 24 hours**
* average **≥ 50 km/h** in a straight line
* start outside the Montréal area (test stations at 0,0 etc.)

The cleaned dataset has these columns:
""")
code("""
q("DESCRIBE trips")[['column_name', 'column_type']].T
""")
code("""
q('''SELECT count(*) AS trips, min(started_at) AS first_trip, max(started_at) AS last_trip,
            count(DISTINCT start_name) AS station_names, count(DISTINCT start_borough) AS boroughs
     FROM trips''')
""")

# ------------------------------------------------------------------ univariate
md("""
## Univariate Exploration

### Duration
""")
code("""
# Histogram computed in DuckDB over all ~91M trips (log-spaced bins)
step = 0.025
dur = q(f'''SELECT floor(log10(duration_s) / {step}) * {step} AS b, count(*) AS n
           FROM trips GROUP BY 1 ORDER BY 1''')
fig, ax = plt.subplots()
ax.bar(10 ** dur.b, dur.n, width=10 ** (dur.b + step) - 10 ** dur.b, align='edge', color=BLUE, linewidth=0)
ax.set_xscale('log')
ticks = [60, 120, 300, 600, 1200, 1800, 3600, 7200]
ax.set_xticks(ticks, [t // 60 for t in ticks]); ax.minorticks_off()
ax.set_xlim(60, 7200); ax.set_xlabel('minutes (log scale)')
ax.yaxis.set_major_formatter(millions)
ax.set_title('Trip duration')
plt.show()
q("SELECT median(duration_s)/60 AS median_min, avg(duration_s)/60 AS mean_min, quantile_cont(duration_s, 0.9)/60 AS p90_min FROM trips")
""")
md("""
Like Bay Wheels, duration is long-tailed, and on a log scale it looks like an almost symmetric bell
curve. The median BIXI trip is **about 11 minutes** (mean 14.5), and 90 % of trips are under
~28 minutes. Very few trips go past 45 minutes, which is when members start paying overage fees.
""")

md("### Distance & speed")
code("""
dist = q('''SELECT floor(distance_km * 10) / 10 AS b, count(*) AS n FROM trips
            WHERE distance_km < 10 GROUP BY 1 ORDER BY 1''')
spd = q('''SELECT floor(speed_kph * 4) / 4 AS b, count(*) AS n FROM trips
           WHERE speed_kph < 30 GROUP BY 1 ORDER BY 1''')
fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.2))
a1.bar(dist.b, dist.n, width=0.1, align='edge', color=BLUE, linewidth=0)
a1.set_xlabel('straight-line distance (km)'); a1.set_title('Distance')
a2.bar(spd.b, spd.n, width=0.25, align='edge', color=BLUE, linewidth=0)
a2.set_xlabel('average straight-line speed (km/h)'); a2.set_title('Speed')
for a in (a1, a2): a.yaxis.set_major_formatter(millions)
plt.show()
q('''SELECT median(distance_km) AS median_km, median(speed_kph) AS median_kph,
            avg((start_name = end_name)::INT) AS round_trip_share FROM trips''')
""")
md("""
The median trip covers **1.5 km** as the crow flies at **~9.5 km/h**. The spike at 0 km is round
trips (same start and end station), **2.6 %** of all trips, slightly less than Bay Wheels' 2.7 %.
Those have no meaningful speed, so they're excluded from the speed chart.
""")

md("### When do people ride? Hour of day and day of week")
code("""
hr = q("SELECT hour, count(*) AS n FROM trips GROUP BY 1 ORDER BY 1")
dw = q("SELECT dow, count(*) AS n FROM trips GROUP BY 1 ORDER BY 1")
fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.2), gridspec_kw={'width_ratios': [2, 1]})
a1.bar(hr.hour, hr.n, color=BLUE, width=0.85)
a1.set_xticks(range(0, 24, 3)); a1.set_xlabel('hour of day'); a1.set_title('Trips by hour')
a2.bar(DOW, dw.n, color=[BLUE] * 5 + ['#8fb8ea'] * 2, width=0.75)
a2.set_title('Trips by day of week')
for a in (a1, a2): a.yaxis.set_major_formatter(millions)
plt.show()
""")
md("""
The same bimodal commuter shape as Bay Wheels: a sharp **8 am** peak and a bigger, wider
**5 pm** peak. The evening peak is larger because the ride home absorbs errands, socialising and leisure trips.
Unlike Bay Wheels, where weekend days had under 60 % of weekday trips, Montréal's
weekends stay busy: Saturday carries ~95 % and Sunday ~85 % of an average weekday's trips.
""")

md("### Boroughs (arrondissements)")
md("""
Bay Wheels spans three cities. BIXI is mostly one city, but Montréal's **boroughs** play the same role.
""")
code("""
bor = q('''SELECT coalesce(start_borough, 'Unknown') AS borough, count(*) AS n FROM trips
           GROUP BY 1 ORDER BY n DESC''')
bor['share'] = bor.n / bor.n.sum()
top = bor.head(10).copy()
top.loc[len(top)] = ['Other (' + str(len(bor) - 10) + ' boroughs & cities)', bor.n[10:].sum(), bor.share[10:].sum()]
fig, ax = plt.subplots(figsize=(10, 5))
ax.barh(top.borough[::-1], top.n[::-1], color=BLUE, height=0.7)
for y, (n, s) in enumerate(zip(top.n[::-1], top.share[::-1])):
    ax.text(n, y, f'  {s:.0%}', va='center', color=MUTED, fontsize=10)
ax.xaxis.set_major_formatter(millions); ax.grid(axis='y', visible=False)
ax.set_title('Trips by starting borough, 2014 – 2026')
plt.show()
""")
md("""
Two boroughs dominate: **Le Plateau-Mont-Royal (35 %)** and **Ville-Marie (downtown, 26 %)**. Add
Rosemont – La Petite-Patrie and more than **73 % of all trips** start in three boroughs.
This is even more concentrated than San Francisco's 75 % of Bay Wheels trips, and here it's
inside a single city.
""")
code("""
b25 = q("SELECT start_borough AS borough, count(*) AS n FROM trips WHERE year = 2025 GROUP BY 1")
vals = {key(b): n for b, n in zip(b25.borough, b25.n)}
norm = LogNorm(vmin=1e3, vmax=b25.n.max())
fig, ax = plt.subplots(figsize=(9, 8))
choropleth(ax, vals, plt.cm.Blues, norm, bounds=(-73.98, -73.47, 45.40, 45.71),
           labels={'Le Plateau-Mont-Royal': 'Plateau', 'Ville-Marie': (0.06, -0.035),
                   'Rosemont-La Petite-Patrie': 'Rosemont', 'Le Sud-Ouest': 'Sud-Ouest',
                   'Ahuntsic-Cartierville': None, 'Saint-Laurent': None, 'Verdun': None, 'Lachine': None})
fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap='Blues'), ax=ax, shrink=0.55,
             label='trips started in 2025 (log scale)', format=millions)
ax.set_title('Where BIXI trips start, 2025')
plt.show()
""")
md("""
On the map the concentration is even clearer. BIXI is dense in the centre of the island, around Mount Royal,
and fades out toward the west and east ends, where several municipalities have no stations at all (blank).
Longueuil and Laval are served too, across the river, but aren't on the island map.
""")

md("### Members vs. casual riders (2014 – 2021 only)")
code("""
mem = q('''SELECT CASE WHEN is_member THEN 'Member' ELSE 'Casual' END AS user_type, count(*) AS n
           FROM trips WHERE era = 'legacy' GROUP BY 1 ORDER BY n DESC''')
fig, ax = plt.subplots(figsize=(6, 3.5))
ax.bar(mem.user_type, mem.n, color=[USER_COLOURS[u] for u in mem.user_type], width=0.6)
for x, n in enumerate(mem.n): ax.text(x, n, f'{n / mem.n.sum():.0%}', ha='center', va='bottom', color=MUTED)
ax.yaxis.set_major_formatter(millions); ax.set_title('Trips by user type, 2014 – 2021')
plt.show()
""")
md("""
Members take **82 %** of trips, a bigger share than Bay Wheels' 77 %. BIXI stopped publishing
the member flag in 2022, so every member/casual comparison below uses 2014 – 2021 only.
""")

# ------------------------------------------------------------------ bivariate
md("## Bivariate Exploration\n\n### Growth year over year")
code("""
yr = q('''SELECT year, count(*) AS trips, count(DISTINCT start_name) AS stations FROM trips GROUP BY 1 ORDER BY 1''')
cur = int(yr.year.max())
mo_cur = q(f"SELECT year, month, count(*) AS n FROM trips WHERE year >= {cur - 2} GROUP BY ALL")
piv = mo_cur.pivot(index='month', columns='year', values='n')
last_month = int(piv[cur].last_valid_index())
actual = piv[cur].sum()

# Projection: this year's actual months + last year's remaining months, scaled by how this
# summer (Jun–Aug) compared with last summer.
summer_yoy = piv.loc[6:8, cur].sum() / piv.loc[6:8, cur - 1].sum()
remaining = piv.loc[last_month + 1:12, cur - 1].sum()
projection = actual + remaining * summer_yoy
# Cross-check: the share of a year's trips that land in Jan–Aug, averaged over the last two years
ytd_share = np.mean([piv.loc[:last_month, y].sum() / piv[y].sum() for y in (cur - 2, cur - 1)])
projection_alt = actual / ytd_share

fig, ax = plt.subplots()
ax.bar(yr.year, yr.trips, color=BLUE, width=0.75)
ax.bar(cur, projection - actual, bottom=actual, width=0.75, facecolor='none',
       edgecolor=BLUE, linestyle=(0, (3, 2)), linewidth=1.5)
ax.text(cur, projection, f'≈{projection / 1e6:.1f}M\\nprojected', ha='center', va='bottom', color=MUTED, fontsize=9)
ax.text(cur, actual / 2, 'Jan–\\nAug', ha='center', va='center', color='white', fontsize=8)
ax.set_xticks(yr.year); ax.yaxis.set_major_formatter(millions)
ax.set_ylim(0, projection * 1.15)
ax.set_title(f'Trips per year (dotted: {cur} projection)'); ax.grid(axis='x', visible=False)
plt.show()
print(f'{cur} through month {last_month}: {actual/1e6:.2f}M | summer vs last year: {summer_yoy - 1:+.1%} | '
      f'projection {projection/1e6:.2f}M (seasonal-share method: {projection_alt/1e6:.2f}M)')
yr
""")
md("""
Ridership grew **4.5×**, from 3.1M trips in 2014 to **14.0M in 2025**, with two sharp breaks:

* **2020**: COVID cut the season to 3.3M trips (-42 % vs 2019).
* **2022**: a jump of +59 % over 2021, with almost the same number of stations (866 vs 824). Trips per
  station went from ~6,600 to ~10,000. 2022 is also the first year in the new export format, so part
  of the jump *could* be a change in what BIXI counts. The data alone can't separate the two.

**2026 projection:** through August there are 9.33M trips. Taking 2025's September – December and scaling
it by how this summer compared with last summer (-2.8 %) gives **≈13.9M for the year**. The cross-check
method (Jan – Aug is normally ~66 % of a year) gives 14.2M. Either way, 2026 should land roughly level with
2025, the first flat year apart from 2020.
""")

md("### Is 2026 slowing down?")
code("""
cmp = q(f'''
SELECT month, count(*) FILTER (WHERE year = {cur - 1}) AS last, count(*) FILTER (WHERE year = {cur}) AS this
FROM trips WHERE year >= {cur - 1} AND month <= {last_month} GROUP BY 1 ORDER BY 1''')
cmp['chg'] = cmp['this'] / cmp['last'] - 1

summer = f"year >= {cur - 1} AND month BETWEEN 6 AND 8"
seg = q(f'''
SELECT seg, count(*) FILTER (WHERE year = {cur}) / count(*) FILTER (WHERE year = {cur - 1}) - 1 AS chg FROM (
    SELECT year, 'All summer trips' AS seg FROM trips WHERE {summer}
    UNION ALL SELECT year, CASE WHEN dow < 5 THEN 'Weekdays' ELSE 'Weekends' END FROM trips WHERE {summer}
    UNION ALL SELECT year, 'Weekday 6–9 am' FROM trips WHERE {summer} AND dow < 5 AND hour BETWEEN 6 AND 8
    UNION ALL SELECT year, 'After 9 pm' FROM trips WHERE {summer} AND hour >= 21
    UNION ALL SELECT year, start_borough FROM trips WHERE {summer} AND start_borough IN
        ('Ville-Marie', 'Le Plateau-Mont-Royal', 'Rosemont - La Petite-Patrie',
         'Côte-des-Neiges - Notre-Dame-de-Grâce', 'Le Sud-Ouest')
) GROUP BY 1''')
order = ['All summer trips', 'Weekdays', 'Weekends', 'Weekday 6–9 am', 'After 9 pm', 'Rosemont - La Petite-Patrie',
         'Le Sud-Ouest', 'Le Plateau-Mont-Royal', 'Ville-Marie', 'Côte-des-Neiges - Notre-Dame-de-Grâce']
seg = seg.set_index('seg').loc[order].reset_index()

UP, DOWN = BLUE, CASUAL
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.6), gridspec_kw={'width_ratios': [1, 1.15]})
mnames = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
a1.bar([mnames[m - 1] for m in cmp.month], cmp.chg, color=[UP if c > 0 else DOWN for c in cmp.chg], width=0.7)
a1.axhline(0, color='#b8b7b1', lw=1)
for x, c in enumerate(cmp.chg):
    a1.text(x, c, f'{c:+.0%}', ha='center', va='bottom' if c > 0 else 'top', fontsize=9, color=MUTED)
a1.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); a1.grid(axis='x', visible=False)
a1.set_title(f'{cur} vs {cur - 1}, by month')
a2.barh(seg.seg[::-1], seg.chg[::-1], color=[UP if c > 0 else DOWN for c in seg.chg[::-1]], height=0.65)
a2.axvline(0, color='#b8b7b1', lw=1)
for y, c in enumerate(seg.chg[::-1]):
    a2.text(c, y, f' {c:+.1%} ' , ha='left' if c > 0 else 'right', va='center', fontsize=9, color=MUTED)
a2.xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); a2.grid(axis='y', visible=False)
a2.set_xlim(seg.chg.min() * 1.6, max(seg.chg.max(), 0) * 1.6 + 0.01)
a2.set_title(f'Summer (Jun–Aug) {cur} vs {cur - 1}, by segment')
plt.tight_layout(); plt.show()
q(f'''SELECT year, count(DISTINCT start_name) AS stations, count(*) AS summer_trips,
            count(*) / count(DISTINCT start_name) AS trips_per_station
     FROM trips WHERE year >= {cur - 2} AND month BETWEEN 6 AND 8 GROUP BY 1 ORDER BY 1''')
""")
md("""
2026 started strong. April was up 26 % on 2025, helped by an early season, and May was up 6 %. Then **June
fell 7 %**, and July and August were each about 1 % below 2025. **Summer 2026 is down 2.8 %**, even though
the network has ~7 % more stations, so trips per station fell about 9 %.

The drop is not spread evenly:

* **Commuting held up.** Weekday trips are down only 1.3 %, and the weekday 6 – 9 am rush is *up* 3.8 %.
* **Leisure riding fell.** Weekend trips are down 6.8 % and late-evening trips 7 %. Downtown (Ville-Marie, -6.5 %)
  and Côte-des-Neiges – NDG (-11 %) dropped most, while residential Rosemont grew.

That pattern, with weekends and tourist areas down and commutes steady, is what a rainy June would look like,
and the weather section below confirms June 2026 was very wet.
""")

md("### Seasonality: the Montréal winter")
code("""
mo = q('''SELECT year, month, count(*) AS n FROM trips GROUP BY ALL''')
grid = mo.pivot(index='year', columns='month', values='n').reindex(columns=range(1, 13))
fig, ax = plt.subplots(figsize=(11, 5.5))
ax.grid(False)
sb.heatmap(grid / 1e6, cmap='Blues', annot=True, fmt='.2f', annot_kws={'fontsize': 8},
           linewidths=2, linecolor='white', cbar_kws={'label': 'trips (millions)'}, ax=ax,
           mask=grid.isna())
ax.set_xticklabels(['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'])
ax.set_xlabel(''); ax.set_ylabel(''); ax.set_title('Trips by month (millions); blank = no service')
plt.yticks(rotation=0)
plt.show()
""")
md("""
Until 2023 BIXI was a **seasonal** system, open mid-April to mid-November (blank cells; the 2019
file stops on Oct 31, so Nov 2019 is missing data rather than a closure). In
December 2023 it started **year-round service** with a reduced winter network. Winter trips
are real but small: about **2.5 – 3 % of the year's trips** happen December to March. The summer
months (June – September) now each carry more than 2M trips.
""")

md("""
### Weather: how much do rain and temperature matter?

Daily weather comes from Environment Canada's Montréal–Trudeau airport station (`scripts/fetch_weather.py`).
Raw daily counts mix weather with everything else: the system grew every year, weekends differ from weekdays,
and July is busier than April for reasons beyond the weather. So each day is compared with what's *normal for
its year, month and day of the week*, using a regression of log(daily trips) on year × month, day of week,
rainfall bucket and temperature bucket. The effects below are "% change in trips compared with an otherwise
identical day". Only regular-season days are used (April – November, excluding each season's first and last week).
""")
code("""
import warnings
import statsmodels.formula.api as smf
warnings.filterwarnings('ignore', message='The design matrix is rank-deficient')  # year:month dummies overlap the intercept; contrasts are still estimable

wx = pd.read_csv('../data/weather/yul_daily.csv', parse_dates=['date'])
daily = q("SELECT started_at::DATE AS date, count(*) AS n FROM trips GROUP BY 1")
daily['date'] = pd.to_datetime(daily.date)
d = daily.merge(wx, on='date')
d['year'], d['month'], d['dow'] = d.date.dt.year, d.date.dt.month, d.date.dt.day_of_week
first, last = d.groupby('year').date.transform('min'), d.groupby('year').date.transform('max')
season = d[d.month.between(4, 11) & (d.date >= first + pd.Timedelta(days=7)) & (d.date <= last - pd.Timedelta(days=7))]
season = season.dropna(subset=['tmax', 'precip_mm']).copy()

RAIN_BINS, RAIN_LABELS = [-0.1, 0.2, 2, 5, 10, 20, 500], ['Dry', '0.2–2', '2–5', '5–10', '10–20', '20+']
TEMP_BINS, TEMP_LABELS = [-30, 5, 10, 15, 20, 25, 28, 31, 45], ['<5', '5–10', '10–15', '15–20', '20–25', '25–28', '28–31', '31+']
season['rain'] = pd.cut(season.precip_mm, RAIN_BINS, labels=RAIN_LABELS)
season['temp'] = pd.cut(season.tmax, TEMP_BINS, labels=TEMP_LABELS)
model = smf.ols("np.log(n) ~ C(year):C(month) + C(dow) + C(rain) + C(temp, Treatment('20–25'))", data=season).fit()

def effects(prefix, labels, ref):
    rows = []
    for lab in labels:
        if lab == ref:
            rows.append((lab, 0, 0, 0)); continue
        k = next(k for k in model.params.index if k.startswith(prefix) and k.endswith(f'[T.{lab}]'))
        lo, hi = model.conf_int().loc[k]
        rows.append((lab, np.exp(model.params[k]) - 1, np.exp(lo) - 1, np.exp(hi) - 1))
    return pd.DataFrame(rows, columns=['bucket', 'effect', 'lo', 'hi'])

rain_fx = effects('C(rain)', RAIN_LABELS, 'Dry')
temp_fx = effects('C(temp', TEMP_LABELS, '20–25')
rain_fx['days'] = season.rain.value_counts().reindex(RAIN_LABELS).values
temp_fx['days'] = season.temp.value_counts().reindex(TEMP_LABELS).values

RAINY, SUNNY = BLUE, CASUAL
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.8))
a1.bar(rain_fx.bucket, rain_fx.effect, color=[SUNNY] + [RAINY] * 5, width=0.65)
a1.errorbar(rain_fx.bucket, rain_fx.effect, yerr=[rain_fx.effect - rain_fx.lo, rain_fx.hi - rain_fx.effect],
            fmt='none', ecolor=MUTED, capsize=3, lw=1)
for x, (e, n) in enumerate(zip(rain_fx.effect, rain_fx.days)):
    a1.text(x, min(e, 0) - 0.03, f'{e:+.0%}' if x else 'baseline', ha='center', va='top', fontsize=9, color=INK)
    a1.text(x, 0.03, f'{n} days', ha='center', va='bottom', fontsize=8, color=MUTED)
a1.axhline(0, color='#b8b7b1', lw=1); a1.set_ylim(-0.62, 0.1)
a1.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); a1.grid(axis='x', visible=False)
a1.set_xlabel('rain + snow that day (mm)'); a1.set_title('Rain: trips vs. a dry day')

a2.plot(temp_fx.bucket, temp_fx.effect, color=SUNNY, lw=2, marker='o', ms=7)
a2.fill_between(temp_fx.bucket, temp_fx.lo, temp_fx.hi, color=SUNNY, alpha=0.15, lw=0)
for x, e in enumerate(temp_fx.effect):
    a2.text(x, e + 0.035, f'{e:+.0%}' if temp_fx.bucket[x] != '20–25' else 'baseline', ha='center', fontsize=9, color=INK)
a2.axhline(0, color='#b8b7b1', lw=1); a2.set_ylim(-0.75, 0.2)
a2.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); a2.grid(axis='x', visible=False)
a2.set_xlabel('daily high (°C)'); a2.set_title('Temperature: trips vs. a 20–25 °C day')
fig.suptitle('Weather effect on daily trips, same year, month and weekday (95% CI)', x=0.01, ha='left', fontsize=10, color=MUTED, y=0.995)
plt.tight_layout(); plt.show()
print(f"model R² = {model.rsquared:.2f} on {len(season):,} days")
""")
md("""
**BIXI is very weather-dependent, and rain matters more than heat or cold.**

* **Rain** cuts ridership roughly in proportion to how much falls. A drizzle (0.2 – 2 mm) costs ~9 % of trips,
  a proper rainy day (5 – 10 mm) ~27 %, and a downpour (20 mm+) about half (-49 %).
* **Temperature** works the opposite way from "hotter = fewer riders". Ridership climbs steadily with temperature:
  a 10 – 15 °C day has ~28 % fewer trips than a 20 – 25 °C day *in the same month*, and a day below 5 °C has ~63 % fewer.
  Ridership peaks on 28 – 31 °C days (+8 %) and only dips slightly above 31 °C (+5 %). Montréal summers are rarely hot enough to keep people off bikes.
  Cold, on the other hand, clearly does.

Together, year, month, weekday and weather explain 91 % of the day-to-day variation in trips.
""")

code("""
idx = smf.ols("np.log(n) ~ C(year):C(month) + C(dow)", data=season).fit()
season['index'] = np.exp(idx.resid)              # 1.0 = a normal day for its year, month and weekday
fig, ax = plt.subplots(figsize=(11, 5))
for wet, c, lab in [(False, SUNNY, 'dry (< 2 mm)'), (True, RAINY, 'rainy (≥ 2 mm)')]:
    g = season[(season.precip_mm >= 2) == wet]
    ax.scatter(g.tmax, g['index'], s=10, color=c, alpha=0.45, lw=0, label=lab)
    b = g.groupby(pd.cut(g.tmax, np.arange(-4, 38, 3)), observed=True).agg(t=('tmax', 'mean'), i=('index', 'median'), k=('index', 'size'))
    b = b[b.k >= 15]                                 # skip sparse bins (very cold days)
    ax.plot(b.t, b.i, color=c, lw=2.5)
ax.axhline(1, color='#b8b7b1', lw=1)
ax.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); ax.set_ylim(0, 1.6)
ax.set_xlabel('daily high (°C)'); ax.set_ylabel('trips vs. a normal day')
ax.legend(loc='lower right'); ax.set_title('Every regular-season day, 2014 – 2026 (lines: median)')
plt.show()
""")
md("""
Each dot is one day, scaled so 100 % is a normal day for that year, month and weekday. Dry days (orange) sit
on a rising curve that flattens out above ~27 °C. Rainy days (blue) follow the same temperature curve but about
a quarter lower all the way along. A warm rainy day is still worse than a cool dry one.
""")

code("""
# A rainy vs. sunny pair: same weekday, one week apart, similar temperature
wd = season[(season.dow < 5) & season.month.between(6, 9) & (season.year >= 2023)]
pairs = wd.merge(wd, on='dow', suffixes=('_dry', '_wet'))
pairs = pairs[(pairs.date_wet - pairs.date_dry).abs().eq(pd.Timedelta(days=7)) & (pairs.precip_mm_dry == 0)
              & (pairs.precip_mm_wet >= 15) & ((pairs.tmax_dry - pairs.tmax_wet).abs() <= 4)]
pair = pairs.sort_values('precip_mm_wet', ascending=False).iloc[0]
hours = q(f\'\'\'SELECT started_at::DATE AS date, hour, count(*) AS n FROM trips
              WHERE started_at::DATE IN ('{pair.date_dry:%Y-%m-%d}', '{pair.date_wet:%Y-%m-%d}') GROUP BY ALL\'\'\')
hours['date'] = pd.to_datetime(hours.date)
fig, ax = plt.subplots()
for dt, c, wet in [(pair.date_dry, SUNNY, False), (pair.date_wet, RAINY, True)]:
    g = hours[hours.date == dt].sort_values('hour')
    r = pair.precip_mm_wet if wet else pair.precip_mm_dry
    t = pair.tmax_wet if wet else pair.tmax_dry
    ax.plot(g.hour, g.n, color=c, lw=2.5, label=f'{dt:%a %b %-d, %Y}: {r:.0f} mm, high {t:.0f} °C, {g.n.sum():,} trips')
ax.set_xticks(range(0, 24, 3)); ax.set_xlabel('hour'); ax.yaxis.set_major_formatter(thousands)
ax.legend(loc='upper left'); ax.set_title('A sunny and a rainy weekday, one week apart')
plt.show()
""")
md("""
Same weekday, same month, similar temperature, one week apart. July 10, 2024 is the day the remnants of Hurricane
Beryl dropped ~79 mm on Montréal. The morning commute is almost identical to the dry week after, because the rain
hadn't arrived yet. From late morning the curves split. The afternoon and the evening rush collapse, the 5 pm peak is
less than half its usual height, and the day ends with **52 % fewer trips**. Riders decide trip by trip, so the timing of the rain matters as much as the daily total.
""")

code("""
summer = wx[wx.date.dt.month.between(6, 8) & wx.date.dt.year.isin([cur - 1, cur])].copy()
summer['year'] = summer.date.dt.year
summer['weekend'] = summer.date.dt.day_of_week >= 5
wsum = summer.groupby('year').agg(rain_mm=('precip_mm', 'sum'), rainy_days=('precip_mm', lambda s: (s >= 2).sum()),
                                  rainy_weekend_days=('precip_mm', lambda s: (s[summer.loc[s.index, 'weekend']] >= 2).sum()),
                                  mean_high=('tmax', 'mean'))
# weather-only expected ridership: average multiplier from the rain + temperature effects
fx = dict(zip(rain_fx.bucket, rain_fx.effect)) | {('t', k): v for k, v in zip(temp_fx.bucket, temp_fx.effect)}
s2 = summer.dropna(subset=['tmax', 'precip_mm']).copy()
s2['mult'] = [(1 + fx[r]) * (1 + fx[('t', t)]) for r, t in zip(pd.cut(s2.precip_mm, RAIN_BINS, labels=RAIN_LABELS),
                                                              pd.cut(s2.tmax, TEMP_BINS, labels=TEMP_LABELS))]
wsum['weather_multiplier'] = s2.groupby('year').mult.mean()
expected = wsum.weather_multiplier[cur] / wsum.weather_multiplier[cur - 1] - 1
actual = summer_yoy - 1
print(f"Summer {cur} vs {cur - 1}: actual {actual:+.1%}, expected from weather alone {expected:+.1%}, "
      f"weather-adjusted {(1 + actual) / (1 + expected) - 1:+.1%}")
wsum.round(2)
""")
md("""
**This explains most of the 2026 summer dip.** Summer 2026 had 388 mm of rain on 30 rainy days, against 248 mm
on 18 days in 2025. June alone got 151 mm against 40 mm, and 5 of June's 8 weekend days were rainy, against 2 of 9. Applying
the weather effects above, 2026's weather alone predicts a summer 3.6 % lower than 2025's. Actual ridership
was 2.8 % lower, so **weather-adjusted, summer 2026 was roughly flat to slightly up (+0.8 %)**. Growth has stalled,
but the rain explains the dip. That fits the earlier
finding that weekends and evenings (leisure, the riding most sensitive to rain) took the biggest hit while commuting held steady.
""")

md("### Member vs. casual: how they ride")
code("""
uc = q('''SELECT CASE WHEN is_member THEN 'Member' ELSE 'Casual' END AS user_type,
                 floor(log10(duration_s) / 0.025) * 0.025 AS b, count(*) AS n
          FROM trips WHERE era = 'legacy' GROUP BY ALL ORDER BY b''')
uc['density'] = uc.n / uc.groupby('user_type').n.transform('sum')
fig, ax = plt.subplots()
for u, g in uc.groupby('user_type'):
    ax.plot(10 ** g.b, g.density, color=USER_COLOURS[u], lw=2, label=u)
ax.set_xscale('log'); ax.set_xticks(ticks, [t // 60 for t in ticks]); ax.minorticks_off()
ax.set_xlim(60, 7200); ax.set_xlabel('minutes (log scale)'); ax.set_yticks([])
ax.legend(); ax.set_title('Trip duration distribution by user type, 2014 – 2021')
plt.show()
q('''SELECT CASE WHEN is_member THEN 'Member' ELSE 'Casual' END AS user_type,
            median(duration_s)/60 AS median_min, median(distance_km) AS median_km,
            median(speed_kph) AS median_kph, avg((start_name = end_name)::INT) AS round_trip_share,
            avg((dow >= 5)::INT) AS weekend_share
     FROM trips WHERE era = 'legacy' GROUP BY 1''')
""")
md("""
The same pattern Bay Wheels showed: casual riders are, well, casual.

| | Member | Casual |
|---|---|---|
| Median trip | 9.9 min | 16.9 min |
| Median distance | 1.46 km | 1.76 km |
| Median speed | 9.7 km/h | 7.5 km/h |
| Round trips | 1.8 % | 5.0 % |
| Weekend share | 23 % | 41 % |

Casuals go a little farther, take much longer to do it, and are almost three times as likely to
return to where they started. That is sightseeing behaviour.
""")

# ------------------------------------------------------------------ multivariate
md("## Multivariate Exploration\n\n### Hour × day of week, by user type")
code("""
hd = q('''SELECT CASE WHEN is_member THEN 'Member' ELSE 'Casual' END AS user_type, dow, hour,
                 count(*) AS n FROM trips WHERE era = 'legacy' GROUP BY ALL''')
fig, axes = plt.subplots(1, 2, figsize=(14, 4.2), sharey=True)
for ax, u in zip(axes, ['Member', 'Casual']):
    ax.grid(False)
    g = hd[hd.user_type == u].pivot(index='dow', columns='hour', values='n')
    g = g / g.values.sum()
    sb.heatmap(g, cmap='Blues', cbar=False, linewidths=1, linecolor='white', ax=ax)
    ax.set_xticks(np.arange(0, 24, 3) + 0.5, range(0, 24, 3), rotation=0)
    ax.set_yticklabels(DOW, rotation=0); ax.set_xlabel('hour'); ax.set_ylabel('')
    ax.set_title(f'{u}s: share of trips')
plt.show()
""")
md("""
Members' week has two hot stripes at 8h and 17h, Monday to Friday, with a softer
weekend afternoon. Casual riders show almost no morning commute. Their trips pile up on
**Saturday and Sunday afternoons** and on weekday evenings.
""")

md("### Hourly trips by day of week")
code("""
DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
DAY_COLOURS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6']   # categorical slots 1–7
hw = q(\'\'\'WITH t AS (SELECT dow, hour, count(*) AS n FROM trips WHERE year = 2025 AND month BETWEEN 5 AND 10 GROUP BY ALL),
               d AS (SELECT dow, count(DISTINCT started_at::DATE) AS ndays FROM trips
                     WHERE year = 2025 AND month BETWEEN 5 AND 10 GROUP BY 1)
          SELECT dow, hour, n / ndays AS per_day FROM t JOIN d USING (dow) ORDER BY dow, hour\'\'\')
fig, ax = plt.subplots(figsize=(11, 4.6))
for d, (name, c) in enumerate(zip(DAYS, DAY_COLOURS)):
    g = hw[hw.dow == d]
    ax.plot(g.hour, g.per_day, color=c, lw=2, label=name)
ax.set_xticks(range(0, 24, 3), ['Midnight', '3am', '6am', '9am', 'Noon', '3pm', '6pm', '9pm'])
ax.set_xlim(0, 23); ax.set_ylim(0, None); ax.yaxis.set_major_formatter(thousands)
ax.set_xlabel('hour the trip started'); ax.set_ylabel('trips per hour (average day)')
ax.legend(loc='upper left', bbox_to_anchor=(1.01, 1))
ax.set_title('Hourly trips per day of week (May – October 2025)')
plt.show()
hw.pivot(index='hour', columns='dow', values='per_day').set_axis(DAYS, axis=1).round(0).astype(int).agg(['sum', 'max']).T
""")
md("""
**Weekdays are two-humped**: Monday to Thursday have a morning peak at 8 am (4,200 – 5,500 trips an hour) and a bigger
evening peak at 5 pm (6,900 – 8,400). The evening trip home also picks up errands, dinners and casual riders. **Wednesday is the
busiest day** (74,600 trips on an average summer Wednesday, 8,400 in its 5 pm hour alone), and Tuesday and Thursday are close
behind. **Monday and Friday are the soft commuting days**: Friday's 8 am peak is more than a third below Wednesday's,
probably hybrid workers staying home at either end of the week.

**Weekends have one broad hump** from late morning to early evening, peaking around 3 pm at about 4,600 trips an hour.
And the nights belong to the weekend: at midnight to 3 am, Saturday and Sunday mornings (i.e. Friday and Saturday
nights) carry **two to four times** the weekday traffic (up to 4.5× at 2 – 3 am). Friday night starts building from 10 pm. **Sunday is the
quietest day** overall (58,400 trips).
""")

exec(open(__import__('pathlib').Path(__file__).with_name('exploration_rush.py')).read())
md("### Do the boroughs ride differently?")
code("""
TOP = ['Ville-Marie', 'Le Plateau-Mont-Royal', 'Rosemont - La Petite-Patrie', 'Le Sud-Ouest']
BOR_COLOURS = dict(zip(TOP, ['#2a78d6', '#eb6834', '#1baf7a', '#6250d6']))
bh = q(f'''SELECT start_borough AS borough, hour, count(*) AS n FROM trips
           WHERE dow < 5 AND start_borough IN {tuple(TOP)} GROUP BY ALL ORDER BY hour''')
bh['share'] = bh.n / bh.groupby('borough').n.transform('sum')
fig, ax = plt.subplots()
for b in TOP:
    g = bh[bh.borough == b]
    ax.plot(g.hour, g.share, lw=2, color=BOR_COLOURS[b], label=b)
ax.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
ax.set_xticks(range(0, 24, 3)); ax.set_xlabel('hour of day (weekdays)')
ax.set_title('Share of weekday departures by hour, by starting borough'); ax.legend()
plt.show()
""")
md("""
The boroughs split along a home/work line. **Ville-Marie (downtown)** has a muted morning peak and a
huge 17h peak, because people *arrive* there in the morning and *leave* in the evening. The residential
boroughs (Rosemont, Plateau) are the mirror image: a strong 8h departure peak and a flatter evening.
""")

md("### Morning tide: where bikes flow at 7 – 10 am")
code("""
flow = q('''
WITH dep AS (SELECT start_name AS name, avg(start_lat) AS lat, avg(start_lng) AS lng, count(*) AS out_n
             FROM trips WHERE year = 2025 AND dow < 5 AND hour BETWEEN 7 AND 9 GROUP BY 1),
     arr AS (SELECT end_name AS name, count(*) AS in_n
             FROM trips WHERE year = 2025 AND dow < 5 AND hour(ended_at) BETWEEN 7 AND 9 GROUP BY 1)
SELECT dep.*, coalesce(in_n, 0) AS in_n, coalesce(in_n, 0) - out_n AS net
FROM dep LEFT JOIN arr USING (name)
WHERE lat BETWEEN 45.42 AND 45.62 AND lng BETWEEN -73.68 AND -73.50''')
lim = flow.net.abs().quantile(0.98)
fig, ax = plt.subplots(figsize=(9, 9))
basemap(ax, bounds=(-73.68, -73.50, 45.42, 45.62))
s = ax.scatter(flow.lng, flow.lat, c=flow.net.clip(-lim, lim), cmap='RdBu_r', vmin=-lim, vmax=lim,
               s=8 + flow[['in_n', 'out_n']].max(axis=1) / 60, edgecolor='white', linewidth=0.4, zorder=3)
fig.colorbar(s, ax=ax, shrink=0.6, label='net trips (arrivals – departures)')
ax.set_title('Weekday 7–10 am net flow per station, 2025 (red gains bikes, blue loses)')
plt.show()
flow.sort_values('net').iloc[np.r_[0:5, -5:0]][['name', 'out_n', 'in_n', 'net']]
""")
md("""
Each dot is a station, sized by volume. Every weekday morning bikes drain out of the residential
Plateau, Rosemont and Villeray (blue) and pile up downtown and around the universities (red). This is
the imbalance BIXI's rebalancing trucks have to undo before the evening rush runs it in reverse.
""")

md("### Zooming in: the morning tide and the evening ebb")
code("""
import matplotlib.patheffects as pe
from mtl_map import streetmap

def net_flow(h0, h1, year=2025):
    \'\'\'Weekday net flow (arrivals - departures) per station between h0:00 and h1:00.\'\'\'
    return q(f\'\'\'
    WITH dep AS (SELECT start_name AS name, avg(start_lat) AS lat, avg(start_lng) AS lng, count(*) AS out_n
                 FROM trips WHERE year = {year} AND dow < 5 AND hour >= {h0} AND hour < {h1} GROUP BY 1),
         arr AS (SELECT end_name AS name, avg(end_lat) AS lat, avg(end_lng) AS lng, count(*) AS in_n
                 FROM trips WHERE year = {year} AND dow < 5 AND hour(ended_at) >= {h0} AND hour(ended_at) < {h1}
                 GROUP BY 1)
    SELECT name, coalesce(dep.lat, arr.lat) AS lat, coalesce(dep.lng, arr.lng) AS lng,
           coalesce(out_n, 0) AS out_n, coalesce(in_n, 0) AS in_n, coalesce(in_n, 0) - coalesce(out_n, 0) AS net
    FROM dep FULL JOIN arr USING (name)\'\'\')

am, pm = net_flow(7, 10), net_flow(16, 19)
ZOOM = (-73.615, -73.545, 45.493, 45.545)
LANDMARKS = {'Mount Royal': (-73.5900, 45.5040), 'McGill': (-73.5772, 45.5050), 'Downtown': (-73.5700, 45.4990),
             'Old Port': (-73.5520, 45.5040), 'Plateau': (-73.5800, 45.5250), 'Mile End': (-73.6000, 45.5240),
             'Quartier Latin': (-73.5640, 45.5140)}
lim = max(am.net.abs().quantile(0.98), pm.net.abs().quantile(0.98))
x0, x1, y0, y1 = ZOOM
fig, axes = plt.subplots(1, 2, figsize=(15, 7.6))
for ax, df, title in zip(axes, [am, pm], ['Morning, 7–10 am', 'Evening, 4–7 pm']):
    streetmap(ax, ZOOM)
    d = df[df.lng.between(x0, x1) & df.lat.between(y0, y1)].sort_values('net', key=abs)
    s = ax.scatter(d.lng, d.lat, c=d.net.clip(-lim, lim), cmap='RdBu_r', vmin=-lim, vmax=lim,
                   s=10 + d[['in_n', 'out_n']].max(axis=1) / 40, edgecolor='white', linewidth=0.5, zorder=3)
    for name, (x, y) in LANDMARKS.items():
        ax.text(x, y, name, ha='center', va='center', fontsize=9, color='#3d3c39', zorder=4, style='italic',
                path_effects=[pe.withStroke(linewidth=3, foreground='white')])
    ax.set_title(title, loc='left')
fig.colorbar(s, ax=axes, shrink=0.7, pad=0.02, label='net trips per station, weekdays 2025 (arrivals – departures)')
plt.show()

both = am.merge(pm, on='name', suffixes=('_am', '_pm'))
print(f"correlation of morning vs evening net flow per station: {both.net_am.corr(both.net_pm):.2f}")
pd.concat([both.nlargest(5, 'net_am'), both.nsmallest(5, 'net_am')])[['name', 'net_am', 'net_pm']]
""")
md("""
Zoomed in to the core, with streets, parks (Mount Royal) and bike lanes (green) for reference.

* **Morning:** the office core between McGill and the Old Port turns solid red. Square-Victoria, McTavish
  (McGill), Complexe Desjardins and Métro Peel each net 10 – 23k extra arrivals over the year, while the
  Plateau and Mile End turn blue.
* **Evening:** the colours flip. Downtown becomes the biggest source of bikes and most of the Plateau turns
  pale red as riders come home. The exception is a few big blue stations in the Plateau around **Métro Mont-Royal**.
  People arrive there by metro and finish the trip home by bike.

Per station, the morning and evening net flows have a correlation of **-0.61**. Mostly it's one tide going
in and coming back out. Not perfectly, though: Complexe Desjardins fills up in the morning but doesn't empty
by bike in the evening, so those riders presumably go home some other way, and the trucks have to move those bikes.
""")

md("""
### Bike + metro: the reverse-flow stations

Some stations in the Plateau and Rosemont fill up in the morning and empty in the evening. That mirrors downtown and is the
opposite of the residential streets around them. The hypothesis: they sit at **metro stations**, and people
bike to the metro, then ride it downtown. Below are the same flow maps with the STM metro lines drawn on top
(Orange and Green lines; line and station data from OpenStreetMap).
""")
code("""
from scipy.spatial import cKDTree
from mtl_map import draw_metro, metro, METRO_COLOURS, METRO_NAMES
from matplotlib.lines import Line2D

_, metro_st = metro()
ZOOM_M = (-73.630, -73.528, 45.488, 45.562)
x0, x1, y0, y1 = ZOOM_M
fig, axes = plt.subplots(1, 2, figsize=(16, 8.4))
for ax, df, title in zip(axes, [am, pm], ['Morning, 7–10 am', 'Evening, 4–7 pm']):
    streetmap(ax, ZOOM_M, bike=False)
    draw_metro(ax, lines=('orange', 'verte'), zorder=2.5, station_zorder=4, skip_labels_near=(-73.567, 45.503, 1300))
    d = df[df.lng.between(x0, x1) & df.lat.between(y0, y1)].sort_values('net', key=abs)
    sc = ax.scatter(d.lng, d.lat, c=d.net.clip(-lim, lim), cmap='RdBu_r', vmin=-lim, vmax=lim,
                    s=6 + d[['in_n', 'out_n']].max(axis=1) / 80, edgecolor='#3d3c39', linewidth=0.3, alpha=0.9, zorder=3)
    ax.set_title(title, loc='left')
handles = [Line2D([], [], color=METRO_COLOURS[l], lw=4, label=f'{METRO_NAMES[l]} line') for l in ('orange', 'verte')]
handles.append(Line2D([], [], marker='o', ls='', mfc='white', mec='#0b0b0b', mew=1.4, ms=7, label='metro station'))
axes[0].legend(handles=handles, loc='lower left', frameon=True, framealpha=0.9, fontsize=9)
fig.colorbar(sc, ax=axes, shrink=0.7, pad=0.02, label='net trips per station, weekdays 2025 (arrivals – departures)')
plt.show()
""")
md("""
With the metro drawn on top, the pattern is easy to see. Along the **Orange line** through the Plateau and Rosemont
(Sherbrooke, Mont-Royal, Laurier, Rosemont, Beaubien, Jean-Talon), the stations right at the metro entrances are red
in the morning and blue in the evening, while the residential streets around them do the opposite. The **Green line** through
Hochelaga-Maisonneuve (Préfontaine, Joliette, Pie-IX) shows the same thing even more clearly. To check it isn't just
the eye picking out a pattern, here is every BIXI station outside Ville-Marie, grouped by distance to the nearest metro station:
""")
code("""
tree = cKDTree(np.c_[metro_st.lng * np.cos(np.radians(45.52)), metro_st.lat] * 111_320)
st = am.merge(pm[['name', 'net']], on='name', suffixes=('_am', '_pm'))
st['metro_m'], idx = tree.query(np.c_[st.lng * np.cos(np.radians(45.52)), st.lat] * 111_320)
st['metro'] = metro_st.name.values[idx]
boro = q("SELECT start_name AS name, any_value(start_borough) AS borough FROM trips WHERE year = 2025 GROUP BY 1")
st = st.merge(boro, on='name')
res = st[(st.borough != 'Ville-Marie') & (st.out_n + st.in_n > 500)].copy()
res['dist'] = pd.cut(res.metro_m, [0, 150, 300, 600, 1000, 1e6],
                     labels=['< 150 m', '150–300 m', '300–600 m', '600 m – 1 km', '> 1 km'])
g = res.groupby('dist', observed=True).agg(stations=('name', 'size'), morning=('net_am', 'mean'), evening=('net_pm', 'mean'),
                                           share_morning_inbound=('net_am', lambda s: (s > 0).mean()))

fig, ax = plt.subplots(figsize=(11, 4.8))
xs = np.arange(len(g))
ax.bar(xs - 0.2, g.morning, width=0.38, color=BLUE, label='Morning 7–10 am')
ax.bar(xs + 0.2, g.evening, width=0.38, color=CASUAL, label='Evening 4–7 pm')
for x, (m_, e_) in enumerate(zip(g.morning, g.evening)):
    ax.text(x - 0.2, m_, f'{m_:+,.0f}', ha='center', va='bottom' if m_ > 0 else 'top', fontsize=9, color=INK)
    ax.text(x + 0.2, e_, f'{e_:+,.0f}', ha='center', va='bottom' if e_ > 0 else 'top', fontsize=9, color=INK)
ax.axhline(0, color='#b8b7b1', lw=1)
ax.set_xticks(xs, [f'{d}\\n({n} stations)' for d, n in zip(g.index, g.stations)])
ax.set_xlabel('distance from the BIXI station to the nearest metro station')
ax.set_ylabel('avg net trips per station, 2025'); ax.grid(axis='x', visible=False)
ax.legend(loc='upper center', ncol=2); ax.set_ylim(-900, 560)\nax.set_title('Outside downtown, stations next to the metro flow in reverse')
plt.show()

con.register('metro_side', res.assign(at_metro=res.metro_m < 150)[['name', 'at_metro']])
feeder = q(\'\'\'SELECT CASE WHEN m.at_metro THEN 'ends at a metro-side station' ELSE 'other stations (outside Ville-Marie)' END AS trip,
                    count(*) AS trips, median(distance_km) AS median_km, median(duration_s) / 60 AS median_min
             FROM trips t JOIN metro_side m ON m.name = t.end_name
             WHERE year = 2025 AND dow < 5 AND hour BETWEEN 7 AND 9 GROUP BY 1\'\'\')
display(g.round(2))
feeder
""")
md("""
The numbers back it up.

* Outside downtown, a BIXI station **within 150 m of a metro** gains on average ~350 bikes over the year in the weekday morning and loses ~740 in the
  evening, the same direction as downtown. 70 % of them fill up in the morning, against ~20 % of stations farther away. Stations **600 m or more** from the metro do the opposite: about -800 in the morning and +370 in the evening.
  The switch happens within roughly 300 m of the metro entrance.
* Morning trips that end at those metro-side stations are short, with a median of ~1.2 km and 7 minutes against ~1.6 km and 10 minutes
  for other stations outside downtown. That's riding the first kilometre to the metro.
* The evening side is even stronger. **Métro Mont-Royal** sends out ~5,600 more bikes than it receives on weekday evenings
  as people come home on the Orange line and ride the last stretch. **Pie-IX** on the Green line is the biggest morning feeder (+3,200). The Blue line (not drawn) has
  the same effect at Parc and Université-de-Montréal.

**Not every red dot outside downtown is the metro, though.** The cluster in **Mile End** (St-Viateur at St-Dominique,
de Gaspé and Casgrain) is 400 – 600 m from any metro station, so it isn't a feeder. It's a destination. Mile End is an office
and tech hub (Ubisoft's main studio is on Saint-Laurent at St-Viateur). The other non-metro morning magnets are similar
workplaces: McGill (University / Milton), the Chabanel garment district, and the Sainte-Justine and Maisonneuve-Rosemont hospitals.
""")

md("""
### Station pressure: who runs dry and who fills up?

The trip data can't say how many bikes sit in a station at a given moment. We don't know how many it started the
day with, or what BIXI's trucks added or removed. What it *can* say exactly is how the count **changed**: every
departure is -1 and every arrival is +1. Running that sum from 4 am gives each station's net change through the day.

Compare that with the station's number of docks (from BIXI's live GBFS feed, `scripts/fetch_stations.py`):

* If a station **loses more bikes than it has docks**, it runs dry even if it started completely full, unless a truck refills it.
* If it **gains more bikes than it has docks**, it fills up even if it started empty, unless a truck empties it.
* If the day's **swing** (highest point minus lowest point) is bigger than the dock count, no starting level works without help.

The dock counts are today's (the November feed lists the winter network), which covers 804 of the 1,145 stations used in
summer 2025 and 82 % of summer trips. The analysis uses weekdays, June – September 2025.
""")
code("""
import json
gbfs = pd.DataFrame(json.load(open('../data/gbfs/station_information.json'))['data']['stations'])
summer25 = "year = 2025 AND month BETWEEN 6 AND 9 AND dow < 5"
stn = q(f"SELECT start_name AS name, avg(start_lat) AS lat, avg(start_lng) AS lng, count(*) AS trips FROM trips WHERE {summer25} GROUP BY 1")
stn = stn.merge(gbfs[['name', 'capacity']], on='name', how='left')
# names that changed slightly: fall back to the nearest GBFS station within 60 m
COSL = np.cos(np.radians(45.52))
gtree = cKDTree(np.c_[gbfs.lon * COSL, gbfs.lat] * 111_320)
dist_m, gi = gtree.query(np.c_[stn.lng * COSL, stn.lat] * 111_320)
fallback = stn.capacity.isna() & (dist_m < 60)
stn.loc[fallback, 'capacity'] = gbfs.capacity.values[gi][fallback]
stn = stn[stn.capacity > 0]
con.register('capacity', stn[['name', 'capacity']])

# net change since 4 am, per station and day (a "day" runs 4 am → 4 am)
station_days = q(f\'\'\'
WITH ev AS (SELECT start_name AS name, started_at AS ts, -1 AS d FROM trips WHERE {summer25}
            UNION ALL SELECT end_name, ended_at, 1 FROM trips WHERE {summer25}),
     cum AS (SELECT name, (ts - INTERVAL 4 HOUR)::DATE AS dt, ts,
                    sum(d) OVER (PARTITION BY name, (ts - INTERVAL 4 HOUR)::DATE ORDER BY ts ROWS UNBOUNDED PRECEDING) AS c
             FROM ev)
SELECT name, dt, greatest(max(c), 0) AS fill, -least(min(c), 0) AS drain,
       greatest(max(c), 0) - least(min(c), 0) AS swing
FROM cum GROUP BY ALL\'\'\')
pressure = (station_days.merge(stn, on='name')
            .assign(drains=lambda d: d.drain > d.capacity, fills=lambda d: d.fill > d.capacity,
                    overflows=lambda d: d.swing > d.capacity)
            .groupby(['name', 'lat', 'lng', 'capacity'], as_index=False)
            .agg(drain=('drain', 'median'), fill=('fill', 'median'), swing=('swing', 'median'),
                 p_drain=('drains', 'mean'), p_fill=('fills', 'mean'), p_overflow=('overflows', 'mean')))
print(f"{len(pressure)} stations · typical weekday swing bigger than the dock count: {(pressure.swing > pressure.capacity).mean():.0%}")
print(f"run dry (even starting full) on most weekdays: {(pressure.p_drain > 0.5).sum()} stations · "
      f"fill up (even starting empty) on most weekdays: {(pressure.p_fill > 0.5).sum()} stations")
cols = ['name', 'capacity', 'drain', 'fill', 'p_drain', 'p_fill']
display(pressure.nlargest(8, 'p_drain')[cols].rename(columns={'p_drain': 'share of days it runs dry', 'p_fill': 'share of days it fills'}))
pressure.nlargest(8, 'p_fill')[cols].rename(columns={'p_drain': 'share of days it runs dry', 'p_fill': 'share of days it fills'})
""")
code("""
DAY = '2025-06-17'   # an ordinary dry Tuesday
EXAMPLES = ['Métro Mont-Royal (Utilités publiques / Rivard)', 'Métro Laurier (Berri / St-Joseph)',
            'Laurier / St-Denis', 'Métro St-Laurent (de Maisonneuve / St-Laurent)', 'Complexe Desjardins (St-Urbain / René-Lévesque)',
            'Square Viger (Berri / Viger)']
names = ', '.join("'" + n.replace("'", "''") + "'" for n in EXAMPLES)
ex = q(f\'\'\'
WITH ev AS (SELECT start_name AS name, started_at AS ts, -1 AS d FROM trips WHERE start_name IN ({names})
            UNION ALL SELECT end_name, ended_at, 1 FROM trips WHERE end_name IN ({names}))
SELECT name, ts, sum(d) OVER (PARTITION BY name ORDER BY ts ROWS UNBOUNDED PRECEDING) AS c
FROM ev WHERE ts >= TIMESTAMP '{DAY} 04:00' AND ts < TIMESTAMP '{DAY} 04:00' + INTERVAL 1 DAY\'\'\')
caps = stn.set_index('name').capacity
fig, axes = plt.subplots(2, 3, figsize=(15, 7), sharex=True)
for ax, name in zip(axes.flat, EXAMPLES):
    g = ex[ex.name == name].sort_values('ts')
    h = (g.ts - pd.Timestamp(DAY)).dt.total_seconds() / 3600
    cap = caps[name]
    ax.axhspan(-cap, cap, color='#e8e7e3', zorder=0)
    ax.axhline(-cap, color=BLUE, lw=1, ls='--'); ax.axhline(cap, color='#c0392b', lw=1, ls='--')
    ax.step(h, g.c, where='post', color=INK, lw=1.6)
    lo, hi = min(g.c.min(), -cap) * 1.15, max(g.c.max(), cap) * 1.15
    ax.set_ylim(lo, hi)
    ax.set_title(name.split(' (')[0] + f'  ·  {cap:.0f} docks', fontsize=11)
    ax.set_xticks(range(4, 29, 4), [f'{h_ % 24}h' for h_ in range(4, 29, 4)]); ax.set_xlim(4, 28)
for ax in axes[:, 0]: ax.set_ylabel('net bikes since 4 am')
fig.suptitle(f'Net change through an ordinary weekday ({DAY}). Grey band = ± dock count. Leaving it below means the station '
             'ran dry even if it started full; above means it filled up even if it started empty.', x=0.01, ha='left', fontsize=10, color=MUTED)
plt.tight_layout(); plt.show()
""")
md("""
Each panel is one station on an ordinary Tuesday. The grey band is the station's dock count above and below zero.

* **Métro Mont-Royal** (47 docks) does both. It *gains* ~70 bikes by 9 am as riders drop off for the metro, which is already
  more than it can hold. Then it *loses* ~180 from late afternoon as people come home and ride the last stretch. The day's swing is almost four times its size.
* **Métro Laurier** (21 docks) loses more than its dock count by noon and ends the day ~55 down. **Laurier / St-Denis** drains
  steadily all day to ~150 down, four times its 37 docks.
* Downtown is the mirror image. **Complexe Desjardins** and **Square Viger** take in three to four stations' worth of
  bikes, mostly in the morning rush. **Métro St-Laurent** (24 docks), at the Quartier des Spectacles, keeps filling all day
  and into the evening, ending ~90 bikes up.

On a day like this, those stations only keep working because trucks (or BIXI's valet staff at the busiest stations) move
bikes around them. Anyone who arrives in between finds them empty or full.
""")
code("""
ZOOM_P = ZOOM_M
x0, x1, y0, y1 = ZOOM_P
pm_ = pressure[pressure.lng.between(x0, x1) & pressure.lat.between(y0, y1)].copy()
pm_['balance'] = (pm_.fill - pm_.drain) / pm_.capacity          # docks' worth gained (+) or lost (-) on a typical weekday
pm_['strain'] = pm_[['p_drain', 'p_fill']].max(axis=1)          # how often it overflows in its dominant direction
fig, ax = plt.subplots(figsize=(10, 9))
streetmap(ax, ZOOM_P, bike=False)
draw_metro(ax, lines=('orange', 'verte'), zorder=2.5, station_zorder=4, skip_labels_near=(-73.567, 45.503, 1300))
pm_ = pm_.sort_values('strain')
sc = ax.scatter(pm_.lng, pm_.lat, c=pm_.balance.clip(-3, 3), cmap='RdBu_r', vmin=-3, vmax=3,
                s=8 + 140 * pm_.strain, edgecolor='#3d3c39', linewidth=0.3, zorder=3)
fig.colorbar(sc, ax=ax, shrink=0.6, pad=0.02, label="typical weekday: docks' worth of bikes gained (red) or lost (blue)")
ax.set_title('Where the trucks are needed (summer weekdays 2025; bigger = overflows more often)', loc='left', fontsize=12)
plt.show()
""")
md("""
Blue stations are short of bikes and red ones are short of docks. Size shows how often a station goes past its
capacity. Downtown and the Old Port are a solid block of red: on most weekdays they need more docks than they
have. The Plateau and the metro stations along the Orange line are blue and need refilling.

**Back to the blue circles around Rosemont and Laurier.** The metro-side stations there are small for the job: Métro Rosemont
has 15 docks and Métro Laurier 21, but on a typical summer weekday they lose about 15 and 40 bikes, mostly in the evening rush.
Laurier goes past its dock count on 75 % of weekdays. Once the station right at the metro exit is empty, people coming
off the train walk a block and take a bike from the next station. That spreads the evening drain across the
surrounding stations, which is why they turn blue too.
""")
code("""
elev = pd.read_csv('../data/geo/station_elevation.csv')
drift = q(f\'\'\'
SELECT name, sum(d) / count(DISTINCT dt) AS net_per_day, count(*) AS events FROM (
    SELECT start_name AS name, started_at::DATE AS dt, -1 AS d FROM trips WHERE {summer25}
    UNION ALL SELECT end_name, ended_at::DATE, 1 FROM trips WHERE {summer25}) GROUP BY 1\'\'\')
drift = drift[drift.events > 2000].merge(elev, on='name')
rho = drift[['elevation_m', 'net_per_day']].corr('spearman').iloc[0, 1]
fig, ax = plt.subplots(figsize=(10, 5))
ax.scatter(drift.elevation_m, drift.net_per_day.clip(-60, 60), s=12, color=BLUE, alpha=0.5, lw=0)
b = drift.groupby(pd.cut(drift.elevation_m, [0, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 70, 80, 120]), observed=True)
ax.plot(b.elevation_m.mean(), b.net_per_day.median(), color=CASUAL, lw=2.5, marker='o', label='median')
ax.axhline(0, color='#b8b7b1', lw=1)
ax.set_xlabel('station elevation (m)'); ax.set_ylabel('net bikes gained per weekday'); ax.legend()
ax.set_title(f'Bikes roll downhill (Spearman ρ = {rho:.2f}, {len(drift)} stations)')
plt.show()
el = elev[['name', 'elevation_m']]
con.register('elev', el)
q(\'\'\'SELECT avg((e2.elevation_m - e1.elevation_m > 10)::INT) AS share_climbing_10m,
          avg((e1.elevation_m - e2.elevation_m > 10)::INT) AS share_descending_10m
   FROM trips t JOIN elev e1 ON e1.name = t.start_name JOIN elev e2 ON e2.name = t.end_name WHERE year = 2025\'\'\')
""")
md("""
Part of the imbalance is plain gravity. Montréal rises from the river (~15 m) through downtown up to the Plateau
terrace (~50 – 60 m) and Mount Royal. Stations **below 30 m gain ~8 bikes per weekday** and stations **above 50 m lose ~3**.
Across all stations the rank correlation between elevation and daily gain is -0.67. 25 % of trips drop more than 10 m and only 18 % climb
that much. People are happy to ride down to the Old Port and take the metro back up. This holds *within*
boroughs too (Côte-des-Neiges -0.81, Hochelaga -0.60), so it isn't just "downtown is low". Every day BIXI's trucks
carry the difference back uphill.

**To see actual bike counts:** BIXI's live feed (GBFS `station_status`) reports the real number of bikes and free docks
at every station every few seconds, but only *now*, with no history. Logging it every few minutes over the next
season would give the true inventory curves and show exactly when stations hit empty or full, including the truck moves this inference can't see.
""")

md("""
### A day in the life: June 11, 2025

To see the tides move, `scripts/make_day_animation.py` replays BIXI's busiest day on record (Wednesday,
June 11, 2025: 93,740 trips between stations) minute by minute, from midnight to midnight.

* **Routes:** BIXI only publishes start and end stations, so each trip follows an *estimated* route: the
  shortest bikeable path on the OpenStreetMap street network, preferring bike lanes. Bikes stay on streets and
  cross the river on real bridges. Each bike moves at a constant speed so it arrives at its real end time.
* **Colours** are relative to the **◎ downtown** marker (Peel / René-Lévesque). **Yellow (inbound)**: the trip
  ends closer to downtown than it started. **Orange (outbound)**: it ends farther away.
* Round trips (same start and end station) have no direction and are left out.
""")
code("""
from IPython.display import Video
Video('media/day_flow.mp4', width=960, html_attributes='controls loop muted autoplay')
""")
md("""
The animation shows what the static maps can't. At midnight about 400 bikes are still out from the evening,
and by 4 am only about 70 remain. From 7 am a yellow wave pours down the Plateau's north–south streets
(Saint-Denis, Saint-Urbain, the Rachel and de Maisonneuve bike paths) into the office core. Midday is a slow
churn of short hops. From 4 pm the colours flip to orange as the evening wave flows back out, peaking at ~3,500
bikes in motion around 5:30 pm, about twice the morning peak. Then comes a long tail of evening leisure trips.
""")

md("### COVID-19: the 2020 season")
code("""
YEARS = list(range(2019, cur + 1))
cv = q(f'''SELECT year, dayofyear(started_at) AS doy, count(*) AS n FROM trips
           WHERE year >= 2019 GROUP BY ALL ORDER BY doy''')
cv['n7'] = cv.groupby('year').n.transform(lambda s: s.rolling(7, center=True).mean())
others = [y for y in YEARS if y != 2020]
ramp = dict(zip(others, plt.cm.Blues(np.linspace(0.3, 1, len(others)))))
fig, ax = plt.subplots(figsize=(11, 5))
for y in YEARS:
    g = cv[cv.year == y]
    c = CASUAL if y == 2020 else ramp[y]
    ax.plot(g.doy, g.n7, color=c, lw=2.4 if y in (2020, cur) else 1.6, label=str(y))
months = pd.date_range('2021-01-01', '2021-12-01', freq='MS')
ax.set_xticks(months.day_of_year, months.strftime('%b')); ax.yaxis.set_major_formatter(thousands)
ax.set_xlim(1, 366)
ax.legend(ncol=2, loc='upper left'); ax.set_title('Daily trips (7-day average), 2019 – ' + str(cur))
plt.show()
q('''SELECT year, CASE WHEN is_member THEN 'Member' ELSE 'Casual' END AS user_type, count(*) AS n,
            median(duration_s)/60 AS median_min
     FROM trips WHERE year IN (2019, 2020, 2021) GROUP BY ALL ORDER BY ALL''')
""")
md("""
2020 started a month late (April 15, with a much smaller fleet) and ran **~40 % below 2019**
all summer. Trips that did happen were longer (median 12.6 min vs 10.8). With offices closed,
recreation replaced commuting. By late summer 2021, ridership was back above pre-pandemic levels.

The recent years stack up on top of each other. Every summer from 2022 to 2025 peaked higher than the year
before, and the winter seasons since 2023-24 show up as a thin line along the bottom. **2026** (darkest)
broke away early in April and May but then ran level with or slightly under 2025 through the summer. That is
the June dip from the section above.
""")

md("### Expansion: is growth coming from new places?")
code("""
ex = q('''SELECT year, CASE WHEN start_borough IN ('Ville-Marie', 'Le Plateau-Mont-Royal')
                       THEN 'Core (Ville-Marie + Plateau)' ELSE 'Everywhere else' END AS area,
                 count(*) AS n FROM trips WHERE year <= 2025 GROUP BY ALL ORDER BY year''')
pv = ex.pivot(index='year', columns='area', values='n')
fig, ax = plt.subplots()
ax.stackplot(pv.index, pv['Core (Ville-Marie + Plateau)'], pv['Everywhere else'],
             colors=[BLUE, '#8fb8ea'], labels=pv.columns, edgecolor='white', linewidth=2)
ax.yaxis.set_major_formatter(millions); ax.set_xticks(pv.index)
ax.legend(loc='upper left'); ax.set_title('Trips by area')
plt.show()
(pv.div(pv.sum(axis=1), axis=0) * 100).round(1)
""")
code("""
gr = q('''SELECT start_borough AS borough, count(*) FILTER (WHERE year = 2019) AS y19,
                   count(*) FILTER (WHERE year = 2025) AS y25
          FROM trips GROUP BY 1 HAVING y19 >= 5000''')
gr['x'] = gr.y25 / gr.y19
vals = {key(b): x for b, x in zip(gr.borough, gr.x)}
norm = Normalize(vmin=1, vmax=gr.x.quantile(0.9))
fig, ax = plt.subplots(figsize=(9, 8))
choropleth(ax, vals, plt.cm.Blues, norm, bounds=(-73.98, -73.47, 45.40, 45.71),
           labels={'Le Plateau-Mont-Royal': 'Plateau', 'Ville-Marie': (0.06, -0.035),
                   'Mont-Royal': ('Town of Mount Royal', (-0.11, 0.075)), 'Rosemont-La Petite-Patrie': 'Rosemont',
                   'Saint-Laurent': None, 'Ahuntsic-Cartierville': None,
                   'Mercier-Hochelaga-Maisonneuve': 'Mercier-\\nHochelaga-M.', 'Lachine': None,
                   'Verdun': None})
fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap='Blues'), ax=ax, shrink=0.55,
             label='trips 2025 ÷ trips 2019', format=mtick.FuncFormatter(lambda x, _: f'{x:g}×'))
ax.set_title('Growth by borough, 2019 → 2025 (boroughs with ≥ 5k trips in 2019)')
plt.show()
gr.sort_values('x', ascending=False).head(10)
""")
md("""
Since 2019, the core (Plateau 2.3×, Ville-Marie 2.2×) grew the **slowest** of any borough. The fastest growth is
in places BIXI barely served before: the Town of Mount Royal (6.9×), Lachine (4.9×), Saint-Laurent (4.5×) and
LaSalle (3.9×). Off the island, Longueuil grew 13× (6.6k → 86k trips). Those boroughs are still small in absolute
terms, but they're where the system is expanding.
""")
md("""
The core still adds the most trips in absolute terms, but everywhere else is growing almost twice as
fast: **6.8× since 2014 vs 3.6× for the core**. Ville-Marie + Plateau fell
from **72 % of trips in 2014 to 58 % in 2025**, as the network spread into
Rosemont, Villeray, Hochelaga, Verdun, the South Shore and Laval.
""")

exec(open(__import__('pathlib').Path(__file__).with_name('exploration_neighbourhoods.py')).read())

md("""
## Summary of Findings

* **Scale & growth:** 91M clean trips from 2014 to Aug 2026, with annual ridership up 4.5× to 14M in 2025. COVID cut 2020 by 42 % and 2022 jumped 59 %.
* **2026:** projected at ≈13.9M (14.2M by a second method), flat against 2025. Spring was strong, but summer is down 2.8 %, driven by weekends (-6.8 %), late evenings and downtown. Weekday commuting held steady.
* **Shape of a trip:** median ~11 min, ~1.5 km, ~9.5 km/h. Almost nobody rides past the 45-minute member limit.
* **Commuter system:** sharp 8h / 17h weekday peaks, but weekends stay nearly as busy as weekdays, unlike the Bay Area.
* **Members vs casuals:** members take 82 % of trips. Casuals ride ~70 % longer, slower, more on weekends, and return to their start station 3× as often.
* **Geography:** the Plateau and downtown account for ~60 % of all trips. Weekday mornings move bikes from residential boroughs to downtown, which creates a daily rebalancing problem. Since 2019 the core grew slowest (2.2 – 2.3×), and newly served areas like Mount Royal, Lachine, Saint-Laurent and Longueuil grew 4 – 13×.
* **Population:** fewer people nearby explain only about 40 % of the gap between new outer and inner stations. The outer ones (beyond 6 km) are 67 % of new locations, with 48 % of the nearby residents and 21 % of the trips. Across neighbourhoods, trips per resident follow distance from downtown (−0.93) and car commuting (−0.90) more closely than density (+0.51).
* **Weather:** rain is the biggest daily factor, from -9 % for a drizzle to -49 % for 20 mm+. Ridership *rises* with temperature, peaking at 28 – 31 °C (+8 % vs 20 – 25 °C) and only easing slightly above 31 °C. Cold days below 5 °C lose ~63 %. A very wet summer (388 mm vs 248 mm) explains the 2026 dip: weather-adjusted, 2026 is flat.
* **Winter:** since Dec 2023 BIXI runs year-round, but winter is still only ~2.5 – 3 % of annual trips.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={
    'kernelspec': {'name': 'python3', 'display_name': 'Python 3', 'language': 'python'}})
nbf.write(nb, out)
