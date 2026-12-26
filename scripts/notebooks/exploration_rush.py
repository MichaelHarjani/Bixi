# Spliced into exploration.py before "Do the boroughs ride differently?": how many locals ride, rush-hour populations.
md("""
### How many locals ride, and who rides in the rush hours?

Residents come from the GHSL 2025 population grid (~90 m cells). Everyone within 500 m of a station (a ~6-minute walk) is
counted once, at their nearest station (`scripts/cities/rush.py`). Usage is an average summer weekday (Mon – Fri,
May – Oct 2025). Morning rush = trips starting 7 – 10 am, evening rush = 4 – 7 pm.
""")
code("""
rs = pd.read_parquet('../data/cities/_summary/rush_stations.parquet').query("city == 'montreal'")
rc = pd.read_parquet('../data/cities/_summary/rush_city.parquet').query("city == 'montreal'").iloc[0]
sbor = q("SELECT start_name AS station, mode(start_borough) AS borough FROM trips WHERE year = 2025 GROUP BY 1")
bor = rs.merge(sbor, on='station').groupby('borough')[['residents', 'am_departures', 'pm_arrivals']].sum()
bor = bor[bor.residents >= 5000]
bor['am_per_100'] = 100 * bor.am_departures / bor.residents
bor['pm_per_100'] = 100 * bor.pm_arrivals / bor.residents
norm = Normalize(0, 3)
fig, axes = plt.subplots(1, 2, figsize=(14, 6.4))
for ax, col, title in [(axes[0], 'am_per_100', 'Morning rush (7 – 10 am): trips leaving'),
                       (axes[1], 'pm_per_100', 'Evening rush (4 – 7 pm): trips arriving')]:
    choropleth(ax, {key(b): v for b, v in bor[col].items()}, plt.cm.Blues, norm, bounds=(-73.98, -73.47, 45.40, 45.71),
               labels={'Le Plateau-Mont-Royal': 'Plateau', 'Rosemont-La Petite-Patrie': 'Rosemont',
                       'Ville-Marie': (0.06, -0.035), 'Ahuntsic-Cartierville': None, 'Verdun': None})
    ax.set_title(title)
fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap='Blues'), ax=axes, shrink=0.6,
             label='trips per 100 residents within 500 m, average summer weekday')
plt.show()
print(f"Residents within 500 m of a station: {rc.residents_near:,.0f}; weekday trips: {rc.weekday_trips:,.0f} "
      f"({rc.trips_per_100:.1f} per 100); morning rush {rc.am_trips:,.0f}, evening rush {rc.pm_trips:,.0f}; "
      f"peak bikes in motion {rc.peak_in_motion:,.0f} at {rc.peak_hour}h")
bor.sort_values('am_per_100', ascending=False).round(2)
""")
md("""
About **1.8 million people live within a 6-minute walk of a BIXI station**. On an average summer weekday BIXI makes about
**69,000 trips, 3.8 for every 100 of them**. Since most people ride there and back, that's roughly **2 in every 100
neighbours on a BIXI each day**, the highest rate of any North American system in the cities comparison.

**The morning rush** (7 – 10 am) is about **10,100 trips**, one for every 180 nearby residents. **The evening rush**
(4 – 7 pm) is almost twice as big, about **19,000 trips** (one in 95), with about 1,800 BIXIs on the street at once at
5 pm. The evening trip home picks up errands, dinners and people who took transit in the morning.

The maps show where the riders live. **The Plateau is BIXI's home base**: in the morning rush, 3.0 trips leave for every
100 residents, and in the evening 4.8 arrive, four to five times the average for everyone near a station. Sud-Ouest,
Rosemont and Outremont follow at about 1 per 100. **Ville-Marie works the other way round**: twice as many morning trips
arrive there (4.2 per 100 residents) as leave (2.1), because it is where people work. Further out, residents have
stations nearby but barely use them: Ahuntsic 0.16 per 100, Saint-Laurent and Longueuil 0.05, Laval 0.03. That's
20 to 100 times less than the Plateau.
""")
