# Spliced into cities.py after the coverage section: usage per 100 residents, morning and evening rush.
md("""
### Of every 100 people living near a station, how many ride?

For an average summer weekday (Monday – Friday, May – October 2025), trips are divided by the number of residents within
500 m of a station (each resident counted once, at their nearest station; `scripts/cities/rush.py`). **Morning rush** =
trips starting 7 – 10 am, **evening rush** = 4 – 7 pm. The data has no rider id, so these are trips: someone riding
to work and back makes two. Visitors and people who work near stations ride too, so treat the per-resident figures as
upper bounds.
""")
code("""
ru = pd.read_parquet(f'{S}/rush_city.parquet').set_index('city')
rh = pd.read_parquet(f'{S}/rush_hourly.parquet')
k = ru.sort_values('trips_per_100')
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.9), gridspec_kw={'width_ratios': [1.1, 1]})
y = np.arange(len(k))
a1.hlines(y, 0, k.trips_per_100, color='#e8e7e3', lw=6, zorder=1)
a1.scatter(k.trips_per_100, y, s=60, color=INK, zorder=3, label='all day')
a1.scatter(k.am_per_100, y, s=60, color=HOME, zorder=3, label='morning rush (7 – 10 am)', edgecolor='white', lw=1.2)
a1.scatter(k.pm_per_100, y, s=60, color=ACCENT, zorder=3, label='evening rush (4 – 7 pm)', edgecolor='white', lw=1.2)
for i, c in enumerate(k.index):
    a1.text(k.trips_per_100[c] + 0.12, i, f'{k.trips_per_100[c]:.1f}', va='center', fontsize=9, color=INK)
a1.set_yticks(y, [NAMES[c] for c in k.index]); a1.grid(axis='y', visible=False); a1.set_xlim(0, 7)
a1.legend(loc='lower right'); a1.set_xlabel('trips per summer weekday, per 100 residents within 500 m of a station')
a1.set_title('How much do the neighbours ride?')
for c in ORDER:
    g = rh[rh.city == c].sort_values('hour')
    v = g.in_motion / ru.residents_near[c] * 1000
    hi = c in ('montreal', 'nyc', 'mexico_city')
    a2.plot(g.hour, v, color=HOME if c == 'montreal' else (MUTED if hi else OTHER), lw=2.4 if hi else 1, zorder=3 if hi else 2)
    if hi:
        pk = g.hour.values[np.argmax(v.values)]
        a2.annotate(NAMES[c], (pk, v.max()), xytext=(6, 4), textcoords='offset points', fontsize=9, color=INK)
a2.set_xticks(range(0, 24, 3), ['Midnight', '3am', '6am', '9am', 'Noon', '3pm', '6pm', '9pm']); a2.set_xlim(0, 23)
a2.set_ylabel('bikes in motion per 1,000 residents'); a2.set_title('Bikes on the street through a summer weekday')
plt.tight_layout(); plt.show()
ru[['residents_near', 'weekday_trips', 'trips_per_100', 'am_trips', 'am_per_100', 'pm_trips', 'pm_per_100',
    'am_peak_in_motion', 'pm_peak_in_motion']].loc[ORDER].round(1)
""")
md("""
**Montréal is the most-used system per neighbour in North America.** On a summer weekday BIXI makes **3.8 trips for every
100 people who live within walking distance of a station**. If everyone rode there and back, that's about **2 in every 100**
locals on a BIXI each day. New York is close (3.5), and the rest of North America is at 0.9 – 2.0. Mexico City's 6.3 is
the highest, but much of it is office workers riding around the business districts rather than residents.

**The rush-hour populations:**

* **Montréal:** about **10,100 trips start in the morning rush and 19,000 in the evening rush**, about 1 in every 180
  nearby residents in the morning and 1 in 95 in the evening. At the 5 pm peak about **1,800 BIXIs** are on the street at
  once on an average summer weekday (around 3,500 on a busy dry day, as the animation showed).
* **New York:** 28,300 morning and 42,600 evening rush trips, with about 3,500 Citi Bikes moving at the 5 pm peak. That's
  more bikes, but fewer per resident than Montréal (0.8 vs 1.0 per 1,000 nearby residents).
* **Everywhere, the evening rush is bigger than the morning one** (1.1 – 2.2× as many trips). People ride home and run
  errands. In the morning, when they can't be late or arrive sweaty, they probably take transit or walk instead. Mexico City, London and Oslo,
  the most commute-driven systems, have the most even mornings and evenings.
""")
