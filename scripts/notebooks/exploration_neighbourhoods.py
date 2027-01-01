# Spliced into exploration.py after the expansion section: people, stations and trips by neighbourhood.
md("""
### Do the new areas get fewer trips because fewer people live there?

In the Bay Wheels project I compared San Francisco, Oakland and San José by population, density and car ownership. Here is
the same idea for Montréal's boroughs and neighbourhoods. The question behind it: BIXI's newest stations are mostly far
from downtown and carry a small share of the trips. Is that just because fewer people live around them?

**Data** (`scripts/neighbourhoods.py`): residents, commuting and jobs from the 2021 census (Statistics Canada), boundaries of the
city's 91 reference neighbourhoods (Ville de Montréal), and BIXI trips started in 2025. The census was taken in May 2021,
when many people worked from home, so the car share describes those who did travel to work.
""")
code("""
N = '../data/processed/neighbourhoods'
units, stn, new = (pd.read_parquet(f'{N}/{f}.parquet') for f in ('units', 'stations', 'new'))
units['density'] = units['pop'] / units.km2
units['stations_km2'] = units.stations / units.km2
units['trips_per_resident'] = units.trips / units['pop']
units['trips_per_station'] = units.trips / units.stations.where(units.stations > 0)
units['residents_per_station'] = units['pop'] / units.stations.where(units.stations > 0)
units['drive'] = units.car / units.workers.where(units.workers > 0)

ZONES = {'Centre': ['Le Plateau-Mont-Royal', 'Ville-Marie'],
         'Inner ring': ['Rosemont-La Petite-Patrie', 'Le Sud-Ouest', 'Villeray-Saint-Michel-Parc-Extension', 'Outremont',
                        'Mercier-Hochelaga-Maisonneuve', 'Côte-des-Neiges-Notre-Dame-de-Grâce', 'Verdun', 'Westmount'],
         'Off the island': ['Laval', 'Longueuil', 'Boucherville', 'Saint-Lambert', 'Terrebonne', 'Sainte-Julie',
                            'Deux-Montagnes', 'Saint-Eustache']}
ZONE_COLOURS = {'Centre': '#2a78d6', 'Inner ring': '#eb6834', 'Outer island': '#1baf7a', 'Off the island': '#6250d6'}
zone_of = {key(b): z for z, bs in ZONES.items() for b in bs}
units['zone'] = [zone_of.get(key(n), zone_of.get(key(b), 'Outer island')) for n, b in zip(units.name, units.borough)]

bt = units[(units.level == 'borough') & (units.stations >= 7)].sort_values('trips', ascending=False).set_index('name')
bt = bt.assign(drive=100 * bt.drive)[['zone', 'pop', 'density', 'stations', 'residents_per_station', 'trips',
                                      'trips_per_resident', 'trips_per_station', 'drive']]
bt.columns = ['area', 'residents', 'residents / km²', 'stations', 'residents per station', 'trips 2025',
              'trips per resident', 'trips per station', '% who drive to work']
bt.style.format({**{c: '{:,.0f}' for c in bt.columns[1:]}, 'trips per resident': '{:.2f}'})
""")
code("""
import shapely
from mtl_map import _patches, boroughs, setup
from matplotlib.collections import PatchCollection

hoods = units[units.level == 'quartier'].copy()
land = shapely.union_all([g for _, g in boroughs().values()])
hoods['shape'] = shapely.intersection(shapely.make_valid(shapely.from_wkb(hoods.wkb.to_numpy())), shapely.make_valid(land))
fig, axes = plt.subplots(1, 3, figsize=(15, 6.2))
for ax, col, title, norm, fmt in [
        (axes[0], 'density', 'People: residents per km²', Normalize(0, 15000), lambda x, _: f'{x:,.0f}'),
        (axes[1], 'stations_km2', 'Stations per km²', LogNorm(0.2, 30), lambda x, _: f'{x:g}'),
        (axes[2], 'trips_per_resident', 'Trips per resident, 2025', LogNorm(0.05, 60), lambda x, _: f'{x:g}')]:
    setup(ax, (-73.80, -73.47, 45.40, 45.71)); ax.set_facecolor('white')
    for v, g in zip(hoods[col], hoods['shape']):
        ax.add_collection(PatchCollection(list(_patches(g)), facecolor=plt.cm.Blues(norm(v)) if v > 0 else '#d3d2cc',
                                          edgecolor='#a9b7c9', linewidth=0.5))
    ax.set_title(title)
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap='Blues'), ax=ax, orientation='horizontal', shrink=0.8, pad=0.03)
    cb.ax.xaxis.set_major_formatter(mtick.FuncFormatter(fmt)); cb.ax.minorticks_off()
MARK = {'Milton-Parc': '1', 'Parc-Extension': '2', 'Est': '3'}
for ax in axes:
    for name, t in MARK.items():
        p = hoods.loc[hoods.name == name, 'shape'].iloc[0].representative_point()
        ax.annotate(t, (p.x, p.y), ha='center', va='center', fontsize=8.5, fontweight='bold', color=INK,
                    bbox=dict(boxstyle='circle,pad=0.2', fc='white', ec=INK, lw=0.8))
fig.text(0.13, 0.09, '1 = Milton-Parc (Plateau)   2 = Parc-Extension   3 = Montréal-Nord, east.   Grey = no station.', color=MUTED)
plt.show()
""")
md("""
The first map doesn't look like the third. People live densely in many places far from downtown: **Parc-Extension** is the
second-densest neighbourhood in the city, and **Montréal-Nord** is about as dense as Rosemont. BIXI's stations and trips fade out
with distance from downtown instead.
""")
code("""
served = hoods[hoods.stations > 0]
extra = units[units.name.isin(['Laval', 'Longueuil'])]
fig, axes = plt.subplots(1, 2, figsize=(14, 5.6), sharey=True)
for ax, col, xlabel, title in [
        (axes[0], 'density', 'residents per km²', 'Density alone is a loose guide…'),
        (axes[1], 'drive', 'share of commuters who drive', '…car commuting lines up much better')]:
    for z, c in ZONE_COLOURS.items():
        d = pd.concat([served, extra]).query('zone == @z')
        ax.scatter(d[col], d.trips_per_resident, s=46, color=c, edgecolor='white', linewidth=0.8, label=z, zorder=3)
    ax.set_yscale('log'); ax.yaxis.set_major_formatter(mtick.FuncFormatter(lambda x, _: f'{x:g}'))
    ax.set_xlabel(xlabel); ax.set_title(title)
    r = served[[col, 'trips_per_resident']].corr('spearman').iloc[0, 1]
    ax.text(0.98 if col == 'drive' else 0.02, 0.97, f'rank correlation {r:+.2f}'.replace('-', '−'), transform=ax.transAxes,
            ha='right' if col == 'drive' else 'left', va='top', color=MUTED)
LABELS = {'density': {'Milton-Parc': 'l', 'Parc-Extension': 'l', 'Est': 'r', 'Saint-Louis': 'r', 'Vieux-Montréal': 'r', 'Chameran/Montpellier': 'r', 'Laval': 'r', 'Longueuil': 'l'},
          'drive': {'Vieux-Montréal': 'r', 'Parc-Extension': 'r', 'Est': 'l', 'Laval': 'r', 'Chameran/Montpellier': 'l'}}
FULL = {'Est': 'Montréal-Nord (east)', 'Saint-Louis': 'Saint-Louis (Plateau)', 'Vieux-Montréal': 'Old Montréal', 'Chameran/Montpellier': 'Chameran (Saint-Laurent)'}
for ax, col in zip(axes, LABELS):
    for n, side in LABELS[col].items():
        d = pd.concat([served, extra]).query('name == @n').iloc[0]
        ax.annotate(FULL.get(n, n), (d[col], d.trips_per_resident), xytext=(7 if side == 'r' else -7, 0), textcoords='offset points',
                    ha='left' if side == 'r' else 'right', va='center', fontsize=9, color=INK)
axes[0].xaxis.set_major_formatter(mtick.StrMethodFormatter('{x:,.0f}'))
axes[0].set_ylabel('BIXI trips per resident, 2025 (log scale)'); axes[1].xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
axes[0].legend(loc='lower right')
plt.tight_layout(); plt.show()

served = served.assign(trips_km2=served.trips / served.km2)
cols = {'pop': 'residents', 'density': 'residents / km²', 'stations_km2': 'stations / km²', 'drive': 'share who drive', 'km_downtown': 'km from downtown'}
rho = served[list(cols) + ['trips', 'trips_km2', 'trips_per_resident']].corr('spearman').loc[list(cols), ['trips', 'trips_km2', 'trips_per_resident']]
rho.index, rho.columns = list(cols.values()), ['trips', 'trips / km²', 'trips per resident']
R = served[['density', 'trips_per_resident', 'km_downtown']].corr('spearman').to_numpy()
partial = (R[0, 1] - R[0, 2] * R[1, 2]) / np.sqrt((1 - R[0, 2] ** 2) * (1 - R[1, 2] ** 2))
print(f'Rank correlations across the {len(served)} neighbourhoods with a station')
print(f'(density against trips per resident, at equal distance from downtown: {partial:+.2f})')
rho
""")
md("""
**Density matters, but it isn't the main thing.** Across the 78 neighbourhoods with a station:

* A neighbourhood's **number of residents** says nothing about its number of trips (−0.12).
* **Density** goes with trips per km² (+0.68), partly because dense places have more people to ride. It goes less well with trips
  *per resident* (+0.51), and among neighbourhoods at the same distance from downtown that link all but disappears (+0.07).
* **Stations** and trips move together almost perfectly (+0.97 per km²). That works both ways: stations bring riders, and BIXI
  puts stations where people already ride.
* **Car commuting** and **distance from downtown** are the best guides to how much each resident rides (−0.90 and −0.93).

The clearest pair: Montréal-Nord and Rosemont – La Petite-Patrie have nearly the same density (8,100 and 8,900 per km²). Rosemont
has 9 times as many stations, and **59 times as many trips per resident**: 12.6 a year against 0.2.
""")
code("""
new['outer'] = new.km_downtown > 6
share = lambda col: new.loc[new.outer, col].sum() / new[col].sum()
bars = pd.Series({'New stations': new.outer.mean(), 'People living\\nwithin 500 m': share('residents'), 'Jobs\\nwithin 500 m': share('jobs'),
                  'Trips': share('per_day')})
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 5), gridspec_kw={'width_ratios': [1, 1.25]})
a1.barh(bars.index[::-1], bars[::-1], height=0.6, color=[ZONE_COLOURS['Centre'] if i == 0 else '#b9cfe9' for i in range(4)])
for i, v in enumerate(bars[::-1]):
    a1.text(v, i, f'  {v:.0%}', va='center', color=INK)
a1.set_xlim(0, 0.8); a1.xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); a1.grid(axis='y', visible=False)
a1.set_title('Share of the outer stations (beyond 6 km)\\namong all new locations since 2022', fontsize=12.5)

BINS, NAMES = [0, 2000, 4000, 6000, 8000, 12000], ['under 2k', '2 – 4k', '4 – 6k', '6 – 8k', '8 – 12k']
stn['bin'] = pd.cut(stn.residents, BINS, labels=NAMES)
stn['ring'] = pd.cut(stn.km_downtown, [0, 3, 6, 99], labels=['under 3 km from downtown', '3 – 6 km', 'beyond 6 km'])
g = stn.groupby(['ring', 'bin'], observed=True).per_day.agg(['median', 'size']).query('size >= 10')
for (ring, c) in zip(stn.ring.cat.categories, ['#2a78d6', '#eb6834', '#1baf7a']):
    s = g.loc[ring, 'median']; x = [NAMES.index(b) for b in s.index]
    a2.plot(x, s, color=c, lw=2, marker='o', ms=7, mec='white')
    a2.annotate(ring, (x[-1], s.iloc[-1]), xytext=(9, 0), textcoords='offset points', va='center', color=INK, fontsize=10)
    a2.annotate(f'{s.iloc[0]:.0f}', (x[0], s.iloc[0]), xytext=(0, 8), textcoords='offset points', ha='center', color=MUTED, fontsize=9)
    a2.annotate(f'{s.iloc[-1]:.0f}', (x[-1], s.iloc[-1]), xytext=(0, 8), textcoords='offset points', ha='center', color=MUTED, fontsize=9)
a2.set_xticks(range(5), NAMES); a2.set_xlim(-0.3, 6.1); a2.set_ylim(0, None)
a2.set_xlabel('people living within 500 m of the station'); a2.set_ylabel('trips per day')
a2.set_title('Same number of neighbours, very different use\\n(every station, May – October 2025, median)', fontsize=12.5)
plt.tight_layout(); plt.show()

inner, outer = new[~new.outer], new[new.outer]
o = stn[(stn.km_downtown > 6) & (stn.residents > 0)]
slope = np.polyfit(np.log(o.residents), np.log(o.per_day), 1)[0]
people, use = inner.residents.mean() / outer.residents.mean(), inner.per_day.mean() / outer.per_day.mean()
rng = np.random.default_rng(0)
def explained(t):
    i, o = t[~t.outer], t[t.outer]
    return np.log(i.residents.mean() / o.residents.mean()) / np.log(i.per_day.mean() / o.per_day.mean())
boot = [explained(new.iloc[rng.integers(0, len(new), len(new))]) for _ in range(2000)]
print(f'{len(new)} new locations, {len(outer)} of them beyond 6 km')
print(f'inner ones have {people:.1f}x the residents and {use:.1f}x the trips, so {use / people:.1f}x the trips per nearby resident')
print(f'part of the gap that population accounts for (in logs): {explained(new):.0%} (95 % range {np.percentile(boot, 2.5):.0%} to {np.percentile(boot, 97.5):.0%})')
print(f'among outer stations in 2025, twice the residents goes with {2 ** slope - 1:+.0%} trips')
new.groupby('outer')[['per_day', 'residents', 'jobs', 'neighbours', 'drive']].mean().rename(index={False: 'within 6 km', True: 'beyond 6 km'},
    columns={'per_day': 'trips per day', 'residents': 'residents ≤ 500 m', 'jobs': 'jobs ≤ 500 m', 'neighbours': 'other stations ≤ 1 km', 'drive': 'share who drive'})
""")
md("""
**So is it because fewer people live there? Partly.** Two thirds of the new locations since 2022 (67 %) are more than 6 km from
downtown. They have **48 % of the people** living within a 6-minute walk of a new station, but only **21 % of the trips**. Judged by
population, their fair share would be about half, not two thirds. They still get less than half of that.

An average inner new station has 2.2 times as many residents around it, but 7.5 times as many trips. Fewer
people account for **roughly 40 % of the gap**. The rest is that each nearby resident rides about 3.4 times less.

The right-hand chart shows the same thing for every station. With 4,000 – 6,000 people within 500 m, a station typically makes 89 trips a day
near downtown, 56 at 3 – 6 km and 13 beyond 6 km. Density does help out there: among the outer stations, twice the residents goes
with about 54 % more trips, and the 26 outer stations with 8,000 – 12,000 neighbours typically make 44 a day. Half of
those are in Villeray – Saint-Michel – Parc-Extension, next to the existing network.

What else is different around the outer stations: **3 other stations within 1 km instead of 28, a fifth of the jobs, and 75 % of
commuters driving instead of 42 %**. These come together, so this data can't say which one matters most. It shows a pattern, not
a cause.
""")
code("""
zt = pd.DataFrame([(b, zone_of.get(key(b), 'Outer island')) for b in q("SELECT DISTINCT start_borough AS b FROM trips WHERE year = 2025 AND start_borough IS NOT NULL").b],
                  columns=['borough', 'zone'])
zt = zt[zt.borough != 'Sherbrooke']                      # a handful of trips at a test station
con.register('zones', zt)
METRO = "(?i)m[ée]tro|\\\\bREM\\\\b|\\\\bgare\\\\b|terminus"
zu = q(f'''SELECT z.zone, count(*) AS trips, median(duration_s) / 60 AS minutes, median(distance_km) FILTER (WHERE start_name <> end_name) AS km,
                  100 * avg((start_name = end_name)::INT) AS round_trips, 100 * avg((e.zone = 'Centre')::INT) AS to_centre,
                  100 * avg((regexp_matches(start_name, '{METRO}') OR regexp_matches(end_name, '{METRO}'))::INT) AS metro,
                  100 * avg((dow < 5 AND hour BETWEEN 7 AND 9)::INT) AS morning, 100 * avg((dow < 5 AND hour BETWEEN 16 AND 18)::INT) AS evening
           FROM trips JOIN zones z ON z.borough = start_borough LEFT JOIN zones e ON e.borough = end_borough
           WHERE year = 2025 GROUP BY 1''').set_index('zone').loc[list(ZONE_COLOURS)]
zu.columns = ['trips 2025', 'median minutes', 'median km', '% back to the same station', '% ending in the centre', '% starting or ending at a metro or train station',
              '% weekday 7 – 10 am', '% weekday 4 – 7 pm']
zu.style.format({c: '{:,.0f}' if c.startswith('trips') else '{:.1f}' for c in zu.columns})
""")
md("""
**The outer areas also use the bikes differently**, as San José did next to San Francisco. Trips are longer (15 – 17 minutes against 10 in
the centre), 9 – 12 % end where they started (2 % in the centre), which points to leisure rides, and 29 % start or
end at a metro or train station (16 % in the centre). Only about 7 % go to the centre. In the outer boroughs BIXI is mostly a
way to get around locally or reach the metro, not to ride downtown.

**What this suggests:** comparing stations with stations is unfair to the outer areas. Comparing trips with the number of people nearby
is fairer, and on that basis the shortfall shrinks but doesn't go away. Density alone doesn't make a good BIXI area either: the dense
places that do well are also close to the rest of the network, and fewer of their residents drive. Trips aren't the only purpose of
the outer stations, which reach people BIXI didn't serve before.
""")
