# Spliced into cities.py before the weather section: station maps on a true-distance scale.
md("""
## The networks, drawn to scale

A degree of latitude is always ~111 km, but a degree of longitude shrinks with the cosine of the latitude, from
105 km in Mexico City to just 56 km in Oslo. Plotting raw longitude and latitude stretches every city east – west,
more the further it is from the equator. (This is the same correction as the Chicago crime map, where it was 34 %.)
""")
code("""
stations = duckdb.sql(f"SELECT * FROM '{S}/stations.parquet'").df()
def wmedian(v, w):
    o = np.argsort(v.values); cw = np.cumsum(w.values[o]); return v.values[o][np.searchsorted(cw, cw[-1] / 2)]
centre = {c: (wmedian(g.lat, g.trips), wmedian(g.lng, g.trips)) for c, g in stations.groupby('city')}
lat_of = pd.Series({c: centre[c][0] for c in ORDER})
fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), gridspec_kw={'width_ratios': [1, 1, 1.25]})
o = stations[stations.city == 'oslo']; lat0, lng0 = centre['oslo']
o = o[(abs(o.lat - lat0) < 0.06) & (abs(o.lng - lng0) < 0.12)]
for ax, corr, title in ((axes[0], False, 'Oslo, raw degrees (stretched)'), (axes[1], True, 'Oslo, scaled by cos(59.9°)')):
    ax.scatter(o.lng, o.lat, s=np.sqrt(o.trips) / 6, color=HOME, alpha=0.6, lw=0)
    ax.set_aspect(1 / np.cos(np.radians(lat0)) if corr else 1)
    ax.set_title(title, fontsize=11); ax.tick_params(labelsize=8)
ax = axes[2]
kmdeg = 111.32 * np.cos(np.radians(lat_of.sort_values()))
ax.barh([NAMES[c] for c in kmdeg.index], kmdeg, color=[colour(c) for c in kmdeg.index], height=0.7)
ax.axvline(111.0, color=MUTED, lw=1, ls='--'); ax.text(112, len(kmdeg) - 0.6, '1° of latitude (111 km)', fontsize=8.5, color=MUTED)
for i, (c, v) in enumerate(kmdeg.items()):
    ax.text(v, i, f' {v:.0f} km  ({lat_of[c]:.1f}°N)', va='center', fontsize=8.5, color=MUTED)
ax.set_xlim(0, 165); ax.grid(axis='y', visible=False); ax.set_title('Length of 1° of longitude')
plt.tight_layout(); plt.show()
""")
code("""
HALF = 14   # km either side of the busiest point
fig, axes = plt.subplots(3, 4, figsize=(14, 11))
for ax, c in zip(axes.flat, ORDER):
    lat0, lng0 = centre[c]
    g = stations[stations.city == c].copy()
    g['x'] = (g.lng - lng0) * 111.32 * np.cos(np.radians(lat0)); g['y'] = (g.lat - lat0) * 110.57
    g = g[(g.x.abs() < HALF) & (g.y.abs() < HALF)]
    ax.scatter(g.x, g.y, s=np.sqrt(g.trips) / 8, color=HOME if c == 'montreal' else '#3d3c39', alpha=0.55, lw=0)
    ax.set_xlim(-HALF, HALF); ax.set_ylim(-HALF, HALF); ax.set_aspect('equal')
    ax.set_xticks([]); ax.set_yticks([]); ax.grid(False)
    for s in ax.spines.values(): s.set_visible(True); s.set_color('#d5d4cf')
    ax.set_title(f'{NAMES[c]}  ·  {len(g)} stations', fontsize=10.5)
ax = axes.flat[-1]; ax.axis('off'); ax.set_xlim(-HALF, HALF); ax.set_ylim(-HALF, HALF); ax.set_aspect('equal')
ax.plot([-10, 0], [0, 0], color=INK, lw=2); ax.text(-5, 1, '10 km', ha='center', fontsize=10)
ax.text(-12, -6, 'Every panel is the same\\n28 × 28 km, north up,\\ndots sized by 2025 trips', color=MUTED, fontsize=10)
fig.suptitle('Every network at the same scale', x=0.01, ha='left', fontsize=14, fontweight='bold')
plt.tight_layout(); plt.show()
""")
md("""
At a true common scale the networks look very different. **New York, Chicago and Montréal** are the big dense grids.
New York's runs ~25 km from the Bronx to south Brooklyn, and Montréal's reaches from the West Island fringe to Longueuil.
**Mexico City, London and Oslo** are compact, central-only systems, Oslo's only about 9 km across, which fits their commuter
profile. **Toronto, Washington and Boston** reach well into the suburbs along a few corridors, and the Bay Area panel shows only San Francisco and the East Bay
(San José's stations are ~60 km away, off the map).
""")
