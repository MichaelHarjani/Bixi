# Spliced into cities.py after the growth section: what happened in Oslo?
md("""
### What happened in Oslo?

Oslo is the only system that's genuinely shrinking, from 2.8M trips in 2018 to 1.1M a year since 2023. Oslo
closes or thins out in winter, so the comparison below uses May – September only.
""")
code("""
osl = duckdb.sql('''
    SELECT year, count(*) AS trips, count(DISTINCT start_station) AS stations,
           count(*) FILTER (WHERE start_station <> end_station AND distance_km < 1) AS "under 1 km",
           count(*) FILTER (WHERE start_station <> end_station AND distance_km >= 1 AND distance_km < 2) AS "1 – 2 km",
           count(*) FILTER (WHERE start_station <> end_station AND distance_km >= 2) AS "over 2 km",
           avg((hour >= 22 OR hour < 5)::INT) AS night_share
    FROM '../data/cities/oslo/trips.parquet' WHERE month BETWEEN 5 AND 9 GROUP BY 1 ORDER BY 1''').df().set_index('year')
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.6), gridspec_kw={'width_ratios': [1.25, 1]})
a1.bar(osl.index, osl.trips, color=OTHER, width=0.75)
a1.bar([2019], osl.trips[2019], color=ACCENT, width=0.75)
for x, label, y in [(2019.95, 'e-scooters\\narrive (Apr 2019)', 1.72e6), (2020, 'COVID', 1.3e6), (2021.6, 'scooter cap\\n(Sep 2021)', 1.05e6)]:
    a1.annotate(label, (x, y), ha='center', fontsize=9, color=MUTED)
a1.yaxis.set_major_formatter(millions); a1.grid(axis='x', visible=False); a1.set_xticks(osl.index)
a1.tick_params(axis='x', labelsize=8.5)
a1.set_title('Oslo Bysykkel trips, May – September')
bands = osl.loc[2019:, ['under 1 km', '1 – 2 km', 'over 2 km']]
idx = bands / bands.loc[2019]
for col, c, lw in zip(idx.columns, [ACCENT, '#7d7c77', HOME], [2.4, 1.6, 2.4]):
    a2.plot(idx.index, idx[col], color=c, lw=lw, marker='o', ms=4)
    a2.annotate(f'{col}  {idx[col].loc[2025] - 1:+.0%}', (2025, idx[col].loc[2025]), xytext=(8, 0),
                textcoords='offset points', va='center', fontsize=9.5, color=INK)
a2.set_xlim(2018.7, 2027.2); a2.set_ylim(0, 1.1); a2.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
a2.set_title('By trip distance, indexed to 2019 (2025 vs 2019 labelled)')
plt.tight_layout(); plt.show()
osl.assign(night_share=osl.night_share.round(3))
""")
md("""
Three things stand out:

* **The fall began in 2019**, the year shared e-scooters flooded Oslo. Summer trips fell 21 % that year, and Statens
  vegvesen (the roads authority) blames the scooters. COVID took another 26 % in 2020, and **ridership never came
  back**, even after Oslo capped scooters at 8,000 in September 2021.
* **Short trips collapsed the most.** Between 2019 and 2025, trips under 1 km fell 68 %, 1 – 2 km trips fell 56 %
  and trips over 2 km fell 30 %. A 600 m hop is exactly the trip an e-scooter parked on every corner does better
  than a docked bike, while longer rides held up much better.
* **It isn't a smaller network.** Oslo has about as many stations as in 2019 (270), so each station now sees well under
  half the summer traffic it used to.

Oslo Bysykkel has no e-bikes, which is the other big difference from the systems that grew. 2026 is the first summer
since 2018 with *more* trips (+10 %). Much of that is late-night riding in June and July: 12 % of summer trips
started between 10 pm and 5 am, against about 7 % in earlier years.
""")
