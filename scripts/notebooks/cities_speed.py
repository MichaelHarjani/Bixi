# Spliced into cities.py after the trip-length / e-bike section: distance vs time, speeds, e-bikes.
md("""
### Distance vs time: how fast do people ride?

Plotting every trip's straight-line distance against its duration gives two kinds of trip. **Round trips**, returned
to the same station, have zero distance whatever their length, so they're left out here (2 – 8 % of trips
depending on the city). **A → B trips** form a band whose slope is the riding speed. Distances are straight lines between
stations, so the real speed on the streets is roughly 30 % higher than these numbers.
""")
code("""
dt = duckdb.sql(f"SELECT city, km10, minute, sum(trips) AS trips FROM '{S}/dist_time.parquet' GROUP BY ALL").df()
fig, axes = plt.subplots(3, 4, figsize=(15, 10), sharex=True, sharey=True)
from matplotlib.colors import LogNorm
for ax, c in zip(axes.flat, ORDER):
    g = dt[dt.city == c].pivot(index='minute', columns='km10', values='trips').reindex(index=range(40), columns=range(60)).fillna(0)
    g = g / g.values.sum()
    ax.imshow(g.values, origin='lower', extent=(0, 6, 0, 40), aspect='auto', cmap='Blues', norm=LogNorm(1e-5, 1e-2))
    for v in (10, 15, 20):
        ax.plot([0, 6], [0, 6 / v * 60], color=ACCENT, lw=0.9, ls='--')
    ax.set_title(NAMES[c], fontsize=11); ax.grid(False)
for v, y in ((10, 33), (15, 22.5), (20, 16.5)):
    axes.flat[0].annotate(f'{v} km/h', (5.9, y), ha='right', fontsize=8.5, color=ACCENT)
for ax in axes[-1]: ax.set_xlabel('straight-line km')
for ax in axes[:, 0]: ax.set_ylabel('minutes')
axes.flat[-1].axis('off')
axes.flat[-1].text(0, 0.55, 'A → B trips in 2025\\ndarker = more trips (log scale)\\ndashed = constant speed', color=MUTED,
                   fontsize=10, transform=axes.flat[-1].transAxes)
fig.suptitle('Distance vs duration of every A → B trip', x=0.01, ha='left', fontsize=14, fontweight='bold')
plt.tight_layout(); plt.show()
""")
md("""
Every city has the same shape: a dense ridge along a steady speed, and a long tail above it of people who stopped,
wandered or rode slowly. The ridge's slope is the commuting speed, so we can measure it directly. Below are
**weekday 7 – 9 am trips of 1 – 5 km**, the closest thing to "someone going to work".
""")
code("""
cm = duckdb.sql(f"SELECT * FROM '{S}/commute.parquet'").df()
cm = cm[cm.trips >= 1000].pivot(index='city', columns='bike_type', values='kmh')
cm['base'] = cm.classic.fillna(cm.unknown)
cm = cm.sort_values('base')
fig, ax = plt.subplots(figsize=(11, 4.8))
y = np.arange(len(cm))
both = cm.electric.notna()
ax.hlines(y[both], cm.base[both], cm.electric[both], color='#d5d4cf', lw=3, zorder=1)
ax.scatter(cm.classic, y, s=70, color=HOME, zorder=3, label='classic bike', edgecolor='white', lw=1.5)
ax.scatter(cm.unknown, y, s=70, facecolor='white', edgecolor=MUTED, lw=1.5, zorder=3, label='all bikes (type not published)')
ax.scatter(cm.electric, y, s=70, color=ACCENT, zorder=3, label='e-bike', edgecolor='white', lw=1.5)
for i, c in enumerate(cm.index):
    if both[c]:
        ax.text(cm.electric[c] + 0.15, i, f'+{cm.electric[c] / cm.base[c] - 1:.0%}', va='center', fontsize=9, color=MUTED)
ax.set_yticks(y, [NAMES[c] for c in cm.index]); ax.grid(axis='y', visible=False)
ax.set_xlabel('median speed, km/h (straight-line)'); ax.legend(loc='upper left')
ax.set_title('Morning commute speed (weekday 7 – 9 am, 1 – 5 km trips, 2025)')
plt.show()
cm.round(1)
""")
code("""
sb_ = duckdb.sql(f"SELECT * FROM '{S}/speed_bins.parquet' WHERE bike_type <> 'unknown' AND trips >= 300 AND km > 0.5").df()
typed = [c for c in ORDER if c in set(sb_.city)]
fig, axes = plt.subplots(2, 4, figsize=(15, 7.4), sharex=True, sharey=True)
for ax, c in zip(axes.flat, typed):
    for bt, col in (('classic', HOME), ('electric', ACCENT)):
        g = sb_[(sb_.city == c) & (sb_.bike_type == bt) & (sb_.km <= 6)].sort_values('km')
        ax.fill_between(g.km, g.p25, g.p75, color=col, alpha=0.15, lw=0)
        ax.plot(g.km, g.med, color=col, lw=2, label='classic' if bt == 'classic' else 'e-bike')
    ax.set_title(NAMES[c], fontsize=11); ax.set_xlim(0, 6); ax.set_ylim(0, 45)
for ax in axes[-1]: ax.set_xlabel('straight-line km')
for ax in axes[:, 0]: ax.set_ylabel('minutes')
axes.flat[0].legend(loc='upper left')
axes.flat[-1].axis('off')
axes.flat[-1].text(0, 0.55, 'line = median trip time\\nband = middle half of trips\\n2025, systems that publish bike type', color=MUTED,
                   fontsize=10, transform=axes.flat[-1].transAxes)
fig.suptitle('How long does a trip take, classic vs e-bike?', x=0.01, ha='left', fontsize=14, fontweight='bold')
plt.tight_layout(); plt.show()
t3 = sb_[sb_.km == 3.125].pivot(index='city', columns='bike_type', values='med')
t3.assign(saved_min=t3.classic - t3.electric).round(1)
""")
cm_text = """
**Classic bikes commute at about 10 – 11 km/h everywhere** (straight-line), from 9.6 in Vancouver and 9.7 in Mexico City to
11.8 in Oslo. **E-bikes add 2 – 4 km/h.** In the big US systems (Chicago, San Francisco, Washington, New York, Boston) the
boost is +30 – 40 %, taking commuters to 13.4 – 14.9 km/h. In **London, Toronto and Vancouver it's only +17 – 20 %**.
London's e-bikes, like all of the UK's, stop assisting at 15.5 mph (25 km/h). Toronto's and Vancouver's e-bike
fleets are smaller and newer.

**E-bikes change behaviour, not just speed.** At every distance the e-bike band sits below the classic one. A 3 km
trip is 4 – 6 minutes quicker in the US systems and about 3 minutes quicker in London, Toronto and Vancouver. E-bike commutes are also longer (median 1.8 – 2.8 km against 1.7 – 2.4 km on classic
bikes), so riders spend some of the time they save going further. That's why median trip times in New York, Chicago and
Washington *fell* as e-bikes took over.

BIXI doesn't publish bike type, but its commute speed (10.6 km/h across all bikes) sits with the classic bikes elsewhere.
"""
md(cm_text)
