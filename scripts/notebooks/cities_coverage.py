# Spliced into cities.py after the same-scale maps: how much of each city is covered, and trips per resident.
md("""
## How much of the city does it cover?

New York has by far the most trips, but it also has 8.5 million people. To compare fairly, each city's residents were
mapped on a ~90 m population grid (GHSL 2025 estimate, EU Joint Research Centre) inside its official city limits
(OpenStreetMap), and counted as **covered** if they live within **500 m of a station** (about a 6-minute walk). Stations
used at least once a week in 2025 count (`scripts/cities/coverage.py`).
""")
code("""
from shapely import wkt
from matplotlib.patches import Patch
cov = pd.read_parquet(f'{S}/coverage.parquet').set_index('city')
def rgba(hex_, a):
    h = hex_.lstrip('#'); return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)] + [a]
fig, axes = plt.subplots(3, 4, figsize=(15, 12))
for ax, c in zip(axes.flat, ORDER):
    z = np.load(f'{S}/coverage_grid_{c}.npz', allow_pickle=True)
    pop, near, inside, lon, lat = z['pop'], z['near'], z['inside'], z['lon'], z['lat']
    a = np.clip(np.log10(1 + pop) / np.log10(1 + 3000), 0, 1) * (pop > 5)
    img = np.zeros(pop.shape + (4,))
    img[inside & near] = rgba(HOME, 1); img[inside & ~near] = rgba(ACCENT, 1); img[~inside & near] = rgba(HOME, 1)
    img[..., 3] = a * np.where(inside, 0.95, np.where(near, 0.3, 0))
    ax.imshow(img, extent=(lon[0], lon[-1], lat[-1], lat[0]), interpolation='nearest')
    b = wkt.loads(str(z['boundary']))
    for g in getattr(b, 'geoms', [b]):
        ax.plot(*g.exterior.xy, color=INK, lw=0.7)
    m = (inside & (pop > 50)) | (near & (pop > 50))
    rows, cols = np.where(m)
    pad = 0.01
    x0, x1, y0, y1 = lon[cols].min() - pad, lon[cols].max() + pad, lat[rows].min() - pad, lat[rows].max() + pad
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect(1 / np.cos(np.radians((y0 + y1) / 2)))
    ax.set_xticks([]); ax.set_yticks([]); ax.grid(False)
    for s in ax.spines.values(): s.set_visible(False)
    km = 1 / (111.32 * np.cos(np.radians((y0 + y1) / 2)))
    ax.plot([x0 + 0.03 * (x1 - x0), x0 + 0.03 * (x1 - x0) + 5 * km], [y0 + 0.03 * (y1 - y0)] * 2, color=INK, lw=2)
    ax.text(x0 + 0.03 * (x1 - x0) + 2.5 * km, y0 + 0.05 * (y1 - y0), '5 km', ha='center', fontsize=8)
    ax.set_title(f"{'San Francisco' if c == 'sf' else NAMES[c]}  ·  {cov.coverage[c]:.0%} of residents covered", fontsize=10.5)
ax = axes.flat[-1]; ax.axis('off')
ax.legend(handles=[Patch(color=HOME, label='lives ≤ 500 m from a station'),
                   Patch(color=ACCENT, label='lives farther away'),
                   Patch(facecolor='white', edgecolor=INK, label='city limits')], loc='center left', fontsize=10)
ax.text(0, 0.18, 'darker = more people per cell\\nfaint blue = served, outside city limits', transform=ax.transAxes,
        color=MUTED, fontsize=9.5)
fig.suptitle('Who lives near a station? (each map scaled for latitude, own extent)', x=0.01, ha='left', fontsize=14, fontweight='bold')
plt.tight_layout(); plt.show()
""")
code("""
cov['per_resident'] = cov.trips_2025 / cov.city_pop
cov['per_served'] = cov.trips_2025 / cov.served_pop
k = cov.loc[ORDER].sort_values('per_served')
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.8), sharey=True, gridspec_kw={'width_ratios': [1, 1.4]})
y = np.arange(len(k))
a1.barh(y, k.coverage, color=[colour(c) for c in k.index], height=0.7)
for i, v in enumerate(k.coverage):
    a1.text(v, i, f' {v:.0%}', va='center', fontsize=9, color=MUTED)
a1.set_yticks(y, [NAMES[c] for c in k.index]); a1.set_xlim(0, 1.05); a1.grid(axis='y', visible=False)
a1.xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0)); a1.set_title('Residents within 500 m of a station')
a2.hlines(y, k.per_resident, k.per_served, color='#d5d4cf', lw=3, zorder=1)
a2.scatter(k.per_resident, y, s=70, facecolor='white', edgecolor=MUTED, lw=1.5, zorder=3, label='per city resident')
a2.scatter(k.per_served, y, s=70, color=HOME, edgecolor='white', lw=1.5, zorder=3, label='per resident living near a station')
for i, c in enumerate(k.index):
    a2.text(k.per_served[c] + 0.4, i, f'{k.per_served[c]:.1f}', va='center', fontsize=9, color=INK)
a2.grid(axis='y', visible=False); a2.legend(loc='lower right'); a2.set_xlim(0, 23)
a2.set_title('Trips per resident per year (2025)')
plt.tight_layout(); plt.show()
k[['boundary', 'city_pop', 'coverage', 'served_pop', 'stations', 'trips_2025', 'per_resident', 'per_served']].round(2)
""")
md("""
**Is New York big because New York is big? Mostly, yes.** Per resident of the city, Citi Bike makes **5.4 trips a year**,
less than Montréal (7.4), Boston (7.1) or Washington (9.2), whose systems also serve commuters from the suburbs around a small core.
Coverage is part of the story: Citi Bike covers just over half of New Yorkers (54 %). Staten Island, most of Queens and
the north-east Bronx have no stations. **Counting only the people who live near a station, New York is among the most
intensely used systems (9.9 trips per resident a year), behind only Mexico City**, and Montréal is close behind (7.8).
Mexico City's 20.8 is inflated by commuters: Ecobici covers only the central business districts, where the daytime
population is far larger than the resident one.

**Vancouver: you're right, it's only half a city.** 47 % of Vancouverites live within 500 m of a station. Mobi stops
around 33rd – 37th Avenue in the south (the southernmost stations are at about 49.24°N) and around Nanaimo Street in
the east, so most of the south and east of the city (Kerrisdale, Oakridge, Sunset, Killarney, Renfrew), plus Dunbar and
Point Grey in the west, has no service.
Even near stations it's used lightly: 3.1 trips per covered resident a year, the second-lowest of the 11.

**Chicago and New York look full, but for different reasons.** Divvy has put stations in every neighbourhood since its
2021 expansion, so **81 % of Chicagoans** live near one, the most complete coverage of the big cities here. Only the smaller Boston
(88 %), Washington (86 %) and San Francisco (83 %) cover more. But the outer stations are sparse and lightly used (2.3 trips per covered resident, the lowest).
New York is the reverse: dense, heavily used coverage of only half the city. Montréal sits in between, covering three in four
residents (75 %) with intensive use.

London (17 %) and Mexico City (12 %) are the starkest "central-only" systems: they cover the core of very large cities.
""")
