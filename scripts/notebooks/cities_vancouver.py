# Spliced into cities.py after the Oslo section: is Vancouver following Oslo?
md("""
### Is Vancouver next?

Lime launched shared e-scooters in Vancouver in September 2024 (East Vancouver, docked) and expanded them across downtown in
June 2025. Mobi's summer ridership peaked in 2023, the year before.
""")
code("""
van = duckdb.sql('''
    SELECT year, count(*) FILTER (WHERE coalesce(bike_type, 'classic') = 'classic') AS classic,
           count(*) FILTER (WHERE bike_type = 'electric') AS ebike
    FROM '../data/cities/vancouver/trips.parquet' WHERE month BETWEEN 6 AND 9 GROUP BY 1 ORDER BY 1''').df().set_index('year')
fig, ax = plt.subplots(figsize=(11, 4.4))
ax.bar(van.index, van.classic, color=HOME, width=0.75, label='classic bike')
ax.bar(van.index, van.ebike, bottom=van.classic, color=ACCENT, width=0.75, label='e-bike',
       edgecolor='white', linewidth=1.5)
ax.annotate('Lime e-scooters → East Van Sep 2024, downtown Jun 2025', (2024.9, 675e3), ha='center', fontsize=9, color=MUTED)
ax.yaxis.set_major_formatter(millions); ax.grid(axis='x', visible=False); ax.set_xticks(van.index); ax.set_ylim(0, 720e3)
ax.legend(loc='upper left'); ax.set_title('Mobi (Vancouver) trips, June – September')
plt.show()
van.assign(total=van.sum(axis=1))
""")
md("""
Partly. Summer trips are down **22 % since the 2023 peak** (655k → 513k), and the whole drop is on classic bikes
(-34 %). **E-bike trips are still growing** (+10 %). Unlike Oslo, short and long trips fell about equally (-23 % under
1 km, -19 % over 2 km), so it doesn't yet look like scooters picking off the short hops. Riders seem to be choosing
between powered options, and Mobi's e-bikes are holding their own against Lime's scooters.
""")
