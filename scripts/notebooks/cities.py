import sys
import nbformat as nbf

out = sys.argv[1]
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# Eleven Cities, One Billion Bike-Share Trips
## by Michael Harjani

How does BIXI compare with the other bike-share systems that publish their trips? This notebook puts
**11 systems** (~960 million trips) through the same pipeline (`scripts/cities/`) and the same analyses:
growth, seasons, daily rhythm, trip length, members and e-bikes, and weather.

Every city is converted to one common format, cleaned with the same rules as BIXI (drop ≤ 60 s, ≥ 24 h,
≥ 50 km/h, unfinished trips), and paired with daily weather from the same source (Open-Meteo's ERA5
archive), so the comparisons are like-for-like.
""")

code("""
import warnings
import duckdb
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import seaborn as sb
import statsmodels.formula.api as smf
warnings.filterwarnings('ignore', message='The design matrix is rank-deficient')
%matplotlib inline

S = '../data/cities/_summary'
yearly = duckdb.sql(f"SELECT * FROM '{S}/yearly.parquet'").df()
daily = duckdb.sql(f"SELECT * FROM '{S}/daily.parquet'").df()
hourly = duckdb.sql(f"SELECT * FROM '{S}/hourly.parquet'").df()
duration = duckdb.sql(f"SELECT * FROM '{S}/duration.parquet'").df()
daily['date'] = pd.to_datetime(daily.date)

NAMES = {'montreal': 'Montréal', 'toronto': 'Toronto', 'vancouver': 'Vancouver', 'nyc': 'New York',
         'chicago': 'Chicago', 'dc': 'Washington', 'boston': 'Boston', 'sf': 'SF Bay Area',
         'london': 'London', 'oslo': 'Oslo', 'mexico_city': 'Mexico City'}
SYSTEMS = {'montreal': 'BIXI', 'toronto': 'Bike Share Toronto', 'vancouver': 'Mobi', 'nyc': 'Citi Bike',
           'chicago': 'Divvy', 'dc': 'Capital Bikeshare', 'boston': 'Bluebikes', 'sf': 'Bay Wheels',
           'london': 'Santander Cycles', 'oslo': 'Oslo Bysykkel', 'mexico_city': 'Ecobici'}
# order by 2025 trips (largest first)
ORDER = yearly[yearly.year == 2025].sort_values('trips', ascending=False).city.tolist()
for d in (yearly, daily, hourly, duration):
    d['name'] = d.city.map(NAMES)

HOME, OTHER, ACCENT = '#2a78d6', '#a9a8a2', '#eb6834'
INK, MUTED = '#0b0b0b', '#52514e'
colour = lambda c: HOME if c == 'montreal' else OTHER
plt.rcParams.update({
    'figure.figsize': (11, 4.6), 'figure.dpi': 110, 'axes.spines.top': False, 'axes.spines.right': False,
    'axes.grid': True, 'grid.color': '#e8e7e3', 'grid.linewidth': 0.8, 'axes.axisbelow': True,
    'axes.edgecolor': '#b8b7b1', 'axes.titlesize': 13, 'axes.titleweight': 'bold', 'axes.titlelocation': 'left',
    'axes.labelcolor': MUTED, 'xtick.color': MUTED, 'ytick.color': MUTED, 'font.size': 10.5, 'legend.frameon': False,
})
millions = mtick.FuncFormatter(lambda x, _: '0' if x == 0 else f'{x/1e6:g}M' if x >= 1e6 else f'{x/1e3:g}k')
""")

md("""
## The data

| City | System | Trip data | Notes |
|---|---|---|---|
| Montréal | BIXI | 2014 – Aug 2026 | Seasonal until Dec 2023; no member flag after 2021 |
| New York | Citi Bike | 2013 – Oct 2026 | 2013 & 2018 yearly zips repeat every month (de-duplicated) |
| Chicago | Divvy | 2013 – Oct 2026 | No coordinates before 2020 (borrowed from later station names); Sep 2024 also lists scooters (left out) |
| Washington | Capital Bikeshare | 2010 – Oct 2026 | The oldest dataset here |
| Boston | Bluebikes | 2015 – Oct 2026 | Jan 2021 – Aug 2022 files are in UTC (converted) |
| SF Bay Area | Bay Wheels | 2017 – Oct 2026 | Your old BayWheels project; 70–80 % e-bike since 2020 |
| Toronto | Bike Share Toronto | Jul 2016 – Sep 2026 | 2016 & H1 2017 in UTC; 2022–23 member labels unusable; Nov 2022 missing |
| Vancouver | Mobi | 2017 – Oct 2026 | Times rounded to the hour; May–Jun 2025 files are in UTC (converted) |
| London | Santander Cycles | 2012 – May 2026 | Some autumn 2017 files name their columns differently; drop from 2023 coincides with a format change |
| Oslo | Oslo Bysykkel | 2016 – Nov 2026 | Closed in winter; 2016–18 without coordinates |
| Mexico City | Ecobici | 2010 – Oct 2026 | New system from late 2022, Oct 2022 partly missing at the source; no member flag |

Every city's weekday commute peaks were checked to land at ~8 am and ~5 pm local time in every year (several
sources had silently switched to UTC for stretches; those are corrected).
""")
code("""
latest = yearly[yearly.year == 2025].set_index('city').loc[ORDER]
tbl = pd.DataFrame({
    'System': latest.index.map(SYSTEMS),
    'Trips 2025': ((latest.trips / 1e6).round(1).astype(str) + 'M').values,
    'Stations': latest.stations.values,
    'Median trip (min)': latest.median_min.round(1).values,
    'Median distance (km)': latest.median_km.round(2).values,
    'Members': latest.member_share.map(lambda v: '–' if pd.isna(v) else f'{v:.0%}').values,
    'E-bikes': latest.ebike_share.map(lambda v: '–' if pd.isna(v) or v == 0 else f'{v:.0%}').values,
}, index=latest.index.map(NAMES))
tbl.index.name = None
tbl
""")

# ---------------------------------------------------------------- scale & growth
md("## Scale and growth")
code("""
fig, ax = plt.subplots(figsize=(11, 4.4))
ax.barh([NAMES[c] for c in ORDER][::-1], latest.trips[::-1], color=[colour(c) for c in ORDER][::-1], height=0.7)
for y, v in enumerate(latest.trips[::-1]):
    ax.text(v, y, f'  {v/1e6:.1f}M', va='center', fontsize=9.5, color=MUTED)
ax.xaxis.set_major_formatter(millions); ax.grid(axis='y', visible=False)
ax.set_title('Trips in 2025')
plt.show()
""")
md("""
Citi Bike is in a league of its own at 46M trips a year, three times anyone else. **BIXI is third (14.0M)**,
behind New York and Mexico City and just ahead of London. Montréal has under a tenth of New York's population, so per
resident BIXI is one of the most-used systems in this group.
""")
code("""
full = yearly[(yearly.months >= 11) | ((yearly.city == 'montreal') & (yearly.year < 2024) & (yearly.months >= 7))
              | ((yearly.city == 'oslo') & (yearly.months >= 7))].copy()
fig, axes = plt.subplots(3, 4, figsize=(15, 9), sharex=True)
for ax, c in zip(axes.flat, ORDER):
    g = full[full.city == c].sort_values('year')
    ax.bar(g.year, g.trips, color=colour(c), width=0.8)
    ax.axvspan(2019.5, 2020.5, color='#f3d9cc', zorder=0, lw=0)
    ax.set_title(NAMES[c], fontsize=11); ax.yaxis.set_major_formatter(millions)
    ax.set_xlim(2009.5, 2025.5); ax.grid(axis='x', visible=False)
axes.flat[-1].axis('off')
axes.flat[-1].text(0, 0.6, 'Full calendar years only (Toronto 2022: Nov missing)\\n(seasonal systems: full seasons)\\nShaded: 2020', color=MUTED,
                   fontsize=10, transform=axes.flat[-1].transAxes)
fig.suptitle('Trips per year', x=0.01, ha='left', fontsize=14, fontweight='bold')
plt.tight_layout(); plt.show()
""")
code("""
g = full.pivot(index='city', columns='year', values='trips')
growth = pd.DataFrame({'2019': g[2019], '2020': g[2020], '2025': g[2025]})
growth['covid_2020_vs_2019'] = growth['2020'] / growth['2019'] - 1
growth['2025_vs_2019'] = growth['2025'] / growth['2019'] - 1
growth = growth.loc[[c for c in ORDER if c in growth.index]]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.6), sharey=True)
names = [NAMES[c] for c in growth.index][::-1]
for ax, col, title in [(a1, 'covid_2020_vs_2019', '2020 vs 2019 (COVID)'), (a2, '2025_vs_2019', '2025 vs 2019')]:
    v = growth[col][::-1]
    ax.barh(names, v, color=[HOME if c == 'montreal' else (ACCENT if x < 0 else OTHER) for c, x in zip(growth.index[::-1], v)], height=0.7)
    ax.axvline(0, color='#b8b7b1', lw=1)
    for y, x in enumerate(v):
        ax.text(x, y, f' {x:+.0%} ', va='center', ha='left' if x >= 0 else 'right', fontsize=9, color=MUTED)
    ax.xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); ax.grid(axis='y', visible=False)
    ax.set_title(title)
a1.set_xlim(-0.75, 0.45); a2.set_xlim(-0.9, 2.3)
plt.tight_layout(); plt.show()
growth.round(2)
""")
md("""
**COVID hit unevenly.** Mexico City (-52 %), Montréal (-42 %) and Washington (-36 %) lost the most in 2020. New York (-5 %),
Chicago (-9 %) and London (flat) barely dipped, because riders used bikes to avoid the subway and Tube. **Toronto actually grew
20 % in 2020**, the only system that did. It was in the middle of a large expansion.

**Since 2019 the paths split even more.** Toronto has more than tripled (+223 %). Montréal (+151 %), Mexico City (+139 %,
mostly its 2022 relaunch) and New York (+122 %) have all more than doubled. Oslo is the one system that shrank, to half its
2019 size. Its decline started in 2019, the year shared e-scooters arrived there in large numbers. London is down 12 %,
but its 2023 step down coincides with a change in TfL's export format, so treat that with care.
""")

exec(open(__import__('pathlib').Path(__file__).with_name('cities_oslo.py')).read())
exec(open(__import__('pathlib').Path(__file__).with_name('cities_vancouver.py')).read())
# ---------------------------------------------------------------- seasons
md("## Seasons")
code("""
recent = daily[daily.date.dt.year.between(2023, 2025)].copy()
recent['month'] = recent.date.dt.month
m = recent.groupby(['city', 'month']).trips.sum().unstack()
share = m.div(m.sum(axis=1), axis=0).fillna(0)
share = share.loc[ORDER].rename(index=NAMES)
fig, ax = plt.subplots(figsize=(11, 5.2))
ax.grid(False)
sb.heatmap(share, cmap='Blues', annot=share.map(lambda v: f'{v:.0%}' if v >= 0.005 else ''), fmt='', linewidths=2,
           linecolor='white', cbar=False, ax=ax, annot_kws={'fontsize': 8.5})
ax.set_xticklabels(['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']); ax.set_xlabel(''); ax.set_ylabel('')
plt.yticks(rotation=0)
ax.set_title("Share of each year's trips by month, 2023 – 2025")
plt.show()
winter = (share[[12, 1, 2]].sum(axis=1)).sort_values()
winter.map('{:.1%}'.format).to_frame('Dec–Feb share of the year')
""")
md("""
The colder the city, the more seasonal, but Montréal stands out even among cold cities. **Only 1.4 % of BIXI's
year happens December – February**, against 9 % in Toronto and Chicago and 12 % in Boston, which run year-round with
similar winters. Montréal's winter service only began in December 2023, on a much smaller winter network, and riders
haven't caught up yet. Even Oslo, which closes for the deepest winter, does more (4.7 %, from its early-spring reopening).
Mexico City is almost flat all year (23 % in those three months).
""")

# ---------------------------------------------------------------- daily rhythm
md("## Daily rhythm")
code("""
h = hourly[hourly.year.between(2023, 2025) & ~hourly.weekend].groupby(['city', 'hour']).trips.sum().unstack()
h = h.div(h.sum(axis=1), axis=0).loc[ORDER].rename(index=NAMES)
fig, ax = plt.subplots(figsize=(12, 5))
ax.grid(False)
sb.heatmap(h, cmap='Blues', cbar=False, linewidths=1, linecolor='white', ax=ax)
ax.set_xticks(np.arange(0, 24, 3) + 0.5, range(0, 24, 3), rotation=0); ax.set_xlabel('hour (weekdays)'); ax.set_ylabel('')
plt.yticks(rotation=0)
ax.set_title('Share of weekday trips by hour, 2023 – 2025 (darker = busier)')
plt.show()
""")
code("""
wk = hourly[hourly.year.between(2023, 2025)].groupby(['city', 'weekend']).trips.sum().unstack()
ratio = ((wk[True] / 2) / (wk[False] / 5)).loc[ORDER]
peaks = h.apply(lambda r: pd.Series({'am_peak': r.iloc[6:11].max(), 'pm_peak': r.iloc[15:20].max()}), axis=1)
rhythm = pd.DataFrame({'weekend day vs weekday': ratio.values,
                       'evening peak ÷ morning peak': (peaks.pm_peak / peaks.am_peak).values}, index=[NAMES[c] for c in ORDER])
fig, ax = plt.subplots(figsize=(11, 4.4))
r = rhythm['weekend day vs weekday'].sort_values()
ax.barh(r.index, r, color=[HOME if n == 'Montréal' else OTHER for n in r.index], height=0.7)
ax.axvline(1, color='#b8b7b1', lw=1)
for y, v in enumerate(r):
    ax.text(v, y, f'  {v:.0%}', va='center', fontsize=9, color=MUTED)
ax.xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); ax.grid(axis='y', visible=False)
ax.set_title('Trips on an average weekend day, as a share of an average weekday (2023 – 2025)')
plt.show()
rhythm.round(2)
""")
md("""
Every system has the same two commuter peaks, at 8 am and 5 pm (4 pm in Oslo, where the working day ends
earlier). The evening peak is bigger everywhere except London, because the ride home picks up errands and leisure
trips. Vancouver and Chicago have the biggest evening-over-morning gap (1.7 – 1.8×).

The weekend balance differs a lot, though. **Mexico City (62 %), Oslo (64 %) and London (78 %)** are commute systems:
weekends are much quieter than weekdays. In **Chicago and Washington a weekend day is as busy as a weekday**, and
Vancouver, Toronto and Montréal are close behind (91 – 96 %).
""")

# ---------------------------------------------------------------- trips, members, e-bikes
md("## Trip length, members and e-bikes")
code("""
dur = duration[duration.year == 2025].groupby(['city', 'minute']).trips.sum().unstack().fillna(0)
dur = dur.div(dur.sum(axis=1), axis=0).loc[ORDER]
fig, axes = plt.subplots(1, 2, figsize=(14, 4.6), gridspec_kw={'width_ratios': [1.5, 1]})
ax = axes[0]
for c in ORDER[::-1]:
    keep = dur.columns < 60   # the 60 bucket holds every trip of an hour or more
    ax.plot(dur.columns[keep], dur.loc[c].values[keep], color=colour(c), lw=2.6 if c == 'montreal' else 1,
            alpha=1 if c == 'montreal' else 0.7, zorder=3 if c == 'montreal' else 2)
ax.set_xlabel('trip duration (minutes)'); ax.set_yticks([]); ax.set_xlim(1, 60)
ax.set_title('Trip duration, 2025 (blue = Montréal)')
ax = axes[1]
md_ = latest.median_min.sort_values()
ax.barh(md_.index.map(NAMES), md_, color=[colour(c) for c in md_.index], height=0.7)
for y, v in enumerate(md_):
    ax.text(v, y, f' {v:.1f}', va='center', fontsize=9, color=MUTED)
ax.set_title('Median trip (minutes)'); ax.grid(axis='y', visible=False)
plt.tight_layout(); plt.show()
""")
code("""
eb = yearly[(yearly.year >= 2019) & (yearly.ebike_share > 0)].pivot(index='year', columns='city', values='ebike_share')
fig, ax = plt.subplots(figsize=(11, 4.6))
for c in eb.columns:
    s = eb[c].dropna()
    ax.plot(s.index, s, color=OTHER if c != 'sf' else ACCENT, lw=1.6, marker='o', ms=4)
    ax.annotate(NAMES[c], (s.index[-1], s.iloc[-1]), xytext=(6, 0), textcoords='offset points', va='center', fontsize=9, color=MUTED)
ax.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); ax.set_xlim(2019.5, 2026.9)
ax.set_title('Share of trips on e-bikes (only systems that publish it)')
plt.show()
""")
md("""
Trips everywhere are short: the median is **9 – 13 minutes** in every city, about 1.4 – 2.1 km. That's the same
"ride to the next neighbourhood" use the world over. London rides longest (13 minutes, 2.1 km). Since 2019 New York
(10.2 → 8.8 min), Chicago (11.8 → 9.7) and Washington (11.3 → 9.4) have got *shorter* as e-bikes took over, because
the same trip is quicker on an e-bike.

**E-bikes are taking over** wherever the data shows it. The Bay Area reached ~80 % in 2026, and New York, Chicago and
Washington went from 63 – 70 % in 2025 to around 70 % this year. Toronto, London, Boston and Vancouver are further behind,
at 18 – 36 %. BIXI doesn't publish bike type.
""")

exec(open(__import__('pathlib').Path(__file__).with_name('cities_speed.py')).read())
exec(open(__import__('pathlib').Path(__file__).with_name('cities_slow.py')).read())
exec(open(__import__('pathlib').Path(__file__).with_name('cities_maps.py')).read())
exec(open(__import__('pathlib').Path(__file__).with_name('cities_coverage.py')).read())
exec(open(__import__('pathlib').Path(__file__).with_name('cities_rush.py')).read())
exec(open(__import__('pathlib').Path(__file__).with_name('cities_pricing.py')).read())
# ---------------------------------------------------------------- weather
md("""
## Weather sensitivity

The same model as the BIXI weather section, fitted separately for each city: log(daily trips) explained by
year × month, weekday, a rainfall bucket and a temperature bucket, so each effect is "trips compared with an
otherwise identical day". All cities use the same weather source (ERA5 reanalysis via Open-Meteo, city centre),
so the effects are comparable. Rain buckets use precipitation of any kind (mm/day). Buckets with fewer than 20 days are left out.
""")
code("""
RAIN_BINS, RAIN_LABELS = [-0.1, 1, 5, 10, 20, 500], ['< 1 mm', '1–5', '5–10', '10–20', '20+']
TEMP_BINS = [-40, 0, 5, 10, 15, 20, 25, 28, 31, 50]
TEMP_LABELS = ['< 0', '0–5', '5–10', '10–15', '15–20', '20–25', '25–28', '28–31', '31+']
fx = []
for c in ORDER:
    d = daily[(daily.city == c) & daily.date.dt.year.between(2014, 2025)].dropna(subset=['tmax', 'precip_mm']).copy()
    d = d[d.trips > 50 * 1e-0]
    d['year'], d['month'], d['dow'] = d.date.dt.year, d.date.dt.month, d.date.dt.day_of_week
    # skip each year's first and last week of service (season openings/closings)
    first, last = d.groupby('year').date.transform('min'), d.groupby('year').date.transform('max')
    d = d[(d.date >= first + pd.Timedelta(days=7)) & (d.date <= last - pd.Timedelta(days=7))]
    d['rain'] = pd.cut(d.precip_mm, RAIN_BINS, labels=RAIN_LABELS)
    d['temp'] = pd.cut(d.tmax, TEMP_BINS, labels=TEMP_LABELS)
    counts_r, counts_t = d.rain.value_counts(), d.temp.value_counts()
    keep_t = [t for t in TEMP_LABELS if counts_t.get(t, 0) >= 20]
    d = d[d.temp.isin(keep_t) & d.rain.isin([r for r in RAIN_LABELS if counts_r.get(r, 0) >= 20])]
    d['temp'] = d.temp.cat.remove_unused_categories()
    m = smf.ols("np.log(trips) ~ C(year):C(month) + C(dow) + C(rain, Treatment('< 1 mm')) + C(temp, Treatment('20–25'))",
                data=d).fit()
    for k, v in m.params.items():
        mt = __import__('re').search(r"C\\((rain|temp).*\\[T\\.(.+)\\]$", k)
        if mt:
            fx.append((c, mt.group(1), mt.group(2), np.exp(v) - 1))
    fx += [(c, 'rain', '< 1 mm', 0.0), (c, 'temp', '20–25', 0.0)]
    fx.append((c, 'r2', 'r2', m.rsquared))
fx = pd.DataFrame(fx, columns=['city', 'kind', 'bucket', 'effect'])
r2 = fx[fx.kind == 'r2'].set_index('city').effect
rain = fx[fx.kind == 'rain'].pivot(index='city', columns='bucket', values='effect')[RAIN_LABELS].loc[ORDER]
temp = fx[fx.kind == 'temp'].pivot(index='city', columns='bucket', values='effect').reindex(columns=TEMP_LABELS).loc[ORDER]
print('model R² by city:', ', '.join(f'{NAMES[c]} {v:.2f}' for c, v in r2.loc[ORDER].items()))
""")
code("""
fig, (a1, a2) = plt.subplots(1, 2, figsize=(15, 5.2))
heavy = rain['10–20'].sort_values()
a1.barh(heavy.index.map(NAMES), heavy, color=[colour(c) for c in heavy.index], height=0.7)
for y, v in enumerate(heavy):
    a1.text(v, y, f'{v:+.0%}  ', va='center', ha='right', fontsize=9, color=MUTED)
a1.set_xlim(-0.55, 0)
a1.xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); a1.grid(axis='y', visible=False)
a1.set_title('A rainy day (10–20 mm) vs a dry one')
for c in ORDER[::-1]:
    t = temp.loc[c].dropna()
    xs = [TEMP_LABELS.index(b) for b in t.index]
    a2.plot(xs, t.values, color=colour(c), lw=2.8 if c == 'montreal' else 1.1, alpha=1 if c == 'montreal' else 0.75,
            marker='o' if c == 'montreal' else None, zorder=3 if c == 'montreal' else 2)
    if c in ('montreal', 'vancouver', 'oslo', 'london', 'sf', 'mexico_city'):   # label the outliers only
        a2.annotate(NAMES[c], (xs[0], t.values[0]), xytext=(-5, 0), textcoords='offset points', ha='right',
                    va='center', fontsize=8.5, color=HOME if c == 'montreal' else MUTED,
                    fontweight='bold' if c == 'montreal' else 'normal')
a2.axhline(0, color='#b8b7b1', lw=1)
a2.set_xticks(range(len(TEMP_LABELS)), TEMP_LABELS); a2.set_xlabel('daily high (°C)'); a2.set_xlim(-1.6, len(TEMP_LABELS) - 0.5)
a2.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
a2.set_title('Temperature vs a 20–25 °C day (same month)')
plt.tight_layout(); plt.show()
pd.concat([rain.rename(columns=lambda b: f'rain {b}'), temp.rename(columns=lambda b: f'temp {b}')], axis=1).rename(index=NAMES).round(2)
""")
md("""
**Rain matters almost everywhere, and Montréal is right in the middle.** A 10 – 20 mm day costs BIXI about a third
of its trips (-34 %), the same as London and Washington. **Vancouver (-46 %) and Toronto (-42 %)** are the most
rain-sensitive. **Mexico City barely notices (-8 %)**: its rain mostly comes as short late-afternoon storms in the
rainy season, so a "rainy day" there still has dry riding hours.

**Temperature works the same way in every city:** colder means fewer trips, with near-identical curves from New York
to Oslo. A 10 – 15 °C day loses about a quarter of its trips compared with a 20 – 25 °C day in the same month. The
curves flatten out in the high 20s, and only the hottest days (31 °C+) bring a small dip of 2 – 6 % in Boston, New York
and Montréal. Nowhere does heat drive riders away the way cold does.
""")

md("""
## Summary

* **Scale:** ~960M trips across 11 systems. Citi Bike is the giant (46M in 2025), and **BIXI is third (14.0M)**,
  ahead of London and far ahead of its Canadian peers Toronto (7.8M) and Vancouver (1.1M).
* **Growth since 2019:** Toronto +223 %, Montréal +151 %, Mexico City +139 %, New York +122 %. Oslo is the only system
  that shrank, halving after e-scooters arrived in 2019.
* **COVID:** Mexico City, Montréal and Washington lost 35 – 50 % in 2020, while New York, Chicago and London barely
  dipped as riders avoided transit. Toronto grew.
* **Seasons:** Montréal is by far the most seasonal year-round system. Only 1.4 % of its trips happen in December –
  February, against 9 – 12 % in Toronto, Chicago and Boston.
* **Rhythm:** every city shares the 8 am / 5 pm commute. Mexico City, Oslo and London are commute systems.
  Chicago and Washington are as busy on weekends as on weekdays.
* **Trips:** the median trip is 9 – 13 minutes everywhere. E-bikes now carry most trips in the big US systems.
* **Speed:** classic bikes commute at ~10 – 11 km/h (straight-line) in every city. E-bikes add 30 – 40 % in the US
  systems and 17 – 20 % in London, Toronto and Vancouver, and e-bike riders use the time saved to ride further.
* **Oslo** is the one system in decline: summer trips are down 65 % since 2018, led by short hops (-68 % since 2019)
  after e-scooters arrived. There are just as many stations, and no e-bikes.
* **Scale:** at a true common scale (longitude scaled by cos(latitude)), Oslo, London and Mexico City are compact
  central systems, while New York, Chicago and Montréal cover far more ground.
* **Coverage:** New York's lead is mostly population. Per city resident it makes 5.4 trips a year, fewer than Montréal (7.4).
  Counting only people within 500 m of a station, New York (9.9) and Montréal (7.8) are among the most intensely used.
  Vancouver covers 47 % of its residents, Chicago 81 %.
* **Price:** a year of membership ranges from ~$44 (Mexico City) to ~$342 (New York); BIXI's season pass is $115. A
  15-minute guest ride costs $3 – 7 on a classic bike and up to $16 on an e-bike.
* **Weather:** a rainy day costs about a third of trips in most cities (Montréal -34 %), except Mexico City. Every
  city rides more as it gets warmer, up to about 30 °C, with only a small dip on the hottest days.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={'kernelspec': {'name': 'python3', 'display_name': 'Python 3', 'language': 'python'}})
nbf.write(nb, out)
