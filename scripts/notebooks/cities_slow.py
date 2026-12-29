# Spliced into cities.py after the speed section: why are Vancouver and Mexico City slow?
md("""
### Why are Vancouver and Mexico City so slow?

A straight-line 9.6 km/h sounds close to walking pace (~5 km/h), but it isn't the speed on the street. To find the real
speed, a sample of 30,000 morning commutes per city was routed on the OpenStreetMap bike network
(`scripts/cities/route_speeds.py`, the same router as the Montréal animation). **Vancouver is the check:** Mobi publishes
the distance each bike actually covered, and the routed distances match it to within 2 % (median over 2,654 station
pairs). Station elevations (SRTM) then show which trips climb.
""")
code("""
rs = duckdb.sql(f"SELECT * FROM '{S}/route_speeds.parquet' WHERE bike_type IN ('classic', 'unknown')").df().set_index('city')
el = duckdb.sql(f'''SELECT city, CASE WHEN city = 'vancouver' THEN regexp_replace(station, '^[0-9]{{4}} ', '') ELSE station END AS station,
                           elev_m FROM '{S}/elevation.parquet' ''').df()
samp = duckdb.sql('''SELECT city, bike_type, route_kmh, route_km,
                            CASE WHEN city = 'vancouver' THEN regexp_replace(s, '^[0-9]{4} ', '') ELSE s END AS s,
                            CASE WHEN city = 'vancouver' THEN regexp_replace(e, '^[0-9]{4} ', '') ELSE e END AS e
                     FROM read_parquet('../data/cities/*/route_sample.parquet', union_by_name=true)
                     WHERE bike_type IN ('classic', 'unknown')''').df()
samp = samp.merge(el.rename(columns={'station': 's', 'elev_m': 'zs'}), on=['city', 's']) \\
           .merge(el.rename(columns={'station': 'e', 'elev_m': 'ze'}), on=['city', 'e'])
samp['grade'] = (samp.ze - samp.zs) / (samp.route_km * 1000) * 100
samp['slope'] = pd.cut(samp.grade, [-99, -1.5, -0.5, 0.5, 1.5, 99], labels=['downhill', 'down a bit', 'flat', 'up a bit', 'uphill'])
g = samp.groupby(['city', 'slope'], observed=True).route_kmh
by_slope = g.median().where(g.size() >= 200).unstack()   # hide slopes with too few trips (flat cities)
rs = rs.join(by_slope).sort_values('route_kmh')

fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.6), sharey=True)
y = np.arange(len(rs))
labels = [NAMES[c] + ('' if rs.bike_type[c] == 'classic' else '  (all bikes)') for c in rs.index]
a1.hlines(y, rs.line_kmh, rs.route_kmh, color='#d5d4cf', lw=3, zorder=1)
a1.scatter(rs.line_kmh, y, s=70, facecolor='white', edgecolor=MUTED, lw=1.5, zorder=3, label='straight line')
a1.scatter(rs.route_kmh, y, s=70, color=HOME, edgecolor='white', lw=1.5, zorder=3, label='along the street route')
for i, c in enumerate(rs.index):
    a1.text(rs.route_kmh[c] + 0.2, i, f'route ×{rs.detour[c]:.2f}', va='center', fontsize=9, color=MUTED)
a1.set_yticks(y, labels); a1.grid(axis='y', visible=False); a1.set_xlim(8.5, 17)
a1.set_xlabel('median commute speed, km/h'); a1.legend(loc='lower right')
a1.set_title('Straight-line vs street speed (classic bikes)')
for col, c, m in (('downhill', HOME, 'v'), ('flat', MUTED, 'o'), ('uphill', ACCENT, '^')):
    a2.scatter(rs[col], y, s=60, color=c, marker=m, label=f'{col} (> 1.5 % grade)' if col != 'flat' else 'flat (< 0.5 %)', zorder=3)
a2.grid(axis='y', visible=False); a2.set_xlim(8.5, 17); a2.legend(loc='lower right')
a2.set_xlabel('median street speed, km/h'); a2.set_title('By slope between the two stations')
plt.tight_layout(); plt.show()
rs.assign(hilly_share=samp.assign(h=samp.grade.abs() > 1.5).groupby('city').h.mean()).round(2)
""")
md("""
**Nobody is riding at walking pace.** On the street, morning commutes run at **11.8 – 14.9 km/h**, two and a half to
three times walking speed, and that includes unlocking, docking and every red light.

* **Vancouver isn't slow, it's bendy and hilly.** Its routes are 1.30× the straight line (New York's are 1.24×) because
  of False Creek, the bridges and the seawall. Along the actual route, Vancouver's classic bikes do **12.5 km/h, the same
  as New York's**, and on flat ground they're as quick as New York's (12.8 km/h). The difference is the hills: 13 % of
  Vancouver commutes climb or drop more than 1.5 %, and the climbs crawl at about 10 km/h.
* **Mexico City really is the slowest.** Its grid is the most direct here (routes only 1.22× the straight line) and its
  stations are flat (half lie within 14 m of each other in height), so neither detours nor hills explain it. Even at 6 am,
  on empty streets, it's slower than every city here but Vancouver. The likeliest suspects are the city itself: it sits at
  **2,240 m**, where each breath holds about a quarter less oxygen, and its wide multi-lane avenues mean long waits at
  lights. The trip data can't tell these apart.
* **Hills cut both ways.** Oslo is by far the hilliest (30 % of commutes climb or descend more than 1.5 %) and also the
  fastest, because its downhill trips fly (16.6 km/h). Morning commuters ride downhill five times as often as uphill
  (25 % vs 5 % of trips): they take the bike down and get back up some other way.
""")
