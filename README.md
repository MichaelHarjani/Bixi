# BIXI Montréal Ridership Exploration
## by Michael Harjani

A follow-up to my [Bay Wheels project](https://github.com/MichaelHarjani/BayWheels), this time
on Montréal's BIXI bike share: **every trip from April 2014 to August 2026, about 91 million
after cleaning** (Bay Wheels had 6.3M).

## How to view the presentation

Open `notebooks/Presentation.slides.html` in a web browser. The full analysis is in
`notebooks/Exploration.ipynb`.

## Reproducing

```bash
uv sync
uv run python scripts/download.py        # ~2.1 GB of zips -> data/raw, ~12 GB CSV -> data/extracted,
                                         # plus Montréal map layers (boroughs, streets, bike lanes, parks) -> data/geo
uv run python scripts/build_dataset.py   # -> data/processed/trips.parquet (2.4 GB, ~1 min)
uv run python scripts/fetch_weather.py   # daily weather, Environment Canada (Montréal–Trudeau) -> data/weather
uv run python scripts/fetch_stations.py  # dock counts (BIXI GBFS) + station elevations (Open-Meteo)
uv run jupyter lab notebooks/
```

To rebuild the slides (code hidden, each finding on one slide with its chart):

```bash
uv run python scripts/make_slides.py
```

To re-render the "day in the life" animation (any date works, default is the busiest day, 2025-06-11):

```bash
uv run python scripts/fetch_osm.py                                         # once: OSM roads + water (~250 MB)
uv run python scripts/make_day_animation.py 2025-06-11 notebooks/media/day_flow.mp4
```

The animation runs midnight to midnight. BIXI publishes only start and end stations, so each trip follows an
*estimated* route: the shortest bikeable path on the OpenStreetMap network, preferring bike lanes
(`scripts/bike_routing.py`). Yellow = inbound (the trip ends closer to downtown), orange = outbound.
Routing a day takes ~2.5 minutes the first time and is cached in `data/processed/routes_<date>.pkl`.

![A day of BIXI at 5:30 pm](notebooks/media/day_flow.png)

Maps use City of Montréal open data (`notebooks/mtl_map.py`): [borough boundaries](https://donnees.montreal.ca/dataset/limites-administratives-agglomeration)
clipped to the [land outline](https://donnees.montreal.ca/dataset/limites-terrestres), plus [streets](https://donnees.montreal.ca/dataset/geobase),
[bike lanes](https://donnees.montreal.ca/dataset/pistes-cyclables), STM metro lines (OpenStreetMap) and [parks](https://donnees.montreal.ca/dataset/grands-parcs-parcs-d-arrondissements-et-espaces-publics) for the zoomed maps and the animation.

## Live station logger

BIXI's live feed (GBFS `station_status`) gives the real number of bikes and free docks at every station, but only
for *now*. It's refreshed about every 10 s and keeps no history. `scripts/gbfs_logger.py` polls it every 60 s and
appends a row whenever a station's numbers change (`data/gbfs/log/YYYY-MM-DD.csv`, ~10 MB/day in summer), plus a
daily copy of the station list and dock counts.

It runs as a systemd user service:

```bash
systemctl --user status bixi-gbfs-logger      # is it running?
uv run python scripts/gbfs_log_status.py      # coverage per day + any gaps
journalctl --user -u bixi-gbfs-logger -f      # its log
systemctl --user stop bixi-gbfs-logger        # stop; `disable --now` to stop for good
```

It only logs while this computer is on and awake, so sleep or suspend leaves gaps. Bikes at a station at any
moment = its latest row before that moment:

```python
import duckdb
duckdb.sql("""
    SELECT station_id, arg_max(bikes, polled_at) AS bikes, arg_max(docks, polled_at) AS free_docks
    FROM read_csv('data/gbfs/log/*.csv', union_by_name=true)
    WHERE polled_at <= TIMESTAMP '2027-06-17 17:30'
    GROUP BY 1""")
```

## Dataset

Source: [bixi.com/en/open-data](https://bixi.com/en/open-data/). The files come in three formats, and
`scripts/build_dataset.py` unifies them:

| | 2014 – 2020 | 2021 | 2022 → |
|---|---|---|---|
| Station key | `start_station_code` + yearly stations file | `emplacement_pk_*` + stations file | name, borough and coordinates inline |
| Timestamps | local time | local time | epoch ms, UTC |
| Member flag | yes | yes | **no** |
| Borough | borrowed from the nearest 2022+ station (≤ 400 m) | same | yes |

Trips are removed if they have no end station, last ≤ 60 s or ≥ 24 h, average ≥ 50 km/h, or start
outside Montréal (≈ 1.5M of 92.8M raw rows).

### Columns (`data/processed/trips.parquet`)

started_at / ended_at - start and end time, local Montréal time

duration_s - trip length in seconds

start_name / end_name - station name

start_lat, start_lng / end_lat, end_lng - station coordinates

start_borough / end_borough - borough (arrondissement) or municipality of the station

is_member - True for members, False for casual riders (empty from 2022 on, not published)

era - `legacy` (2014 – 2021 format) or `modern` (2022+ format)

distance_km - straight-line distance from start to end station

speed_kph - average straight-line speed (empty for round trips)

year, month, hour - parts of started_at

dow - day of week, 0 = Monday … 6 = Sunday

## Summary of Findings

* **Growth:** 3.1M trips in 2014 → 14.0M in 2025 (4.5×). COVID cut 2020 by 42 % and 2022 jumped 59 %.
* **2026:** projected at ≈13.9M (Jan – Aug actual + last year's Sep – Dec scaled by this summer's -2.8 %), roughly flat. The summer dip is leisure riding (weekends -6.8 %, late evenings, downtown), not commuting (weekday 6 – 9 am +3.8 %), and is explained by rain (see Weather).
* **Weather:** controlling for year, month and weekday, rain costs from 9 % of trips (drizzle) to 49 % (20 mm+). Ridership *rises* with temperature, peaking at 28 – 31 °C (+8 % vs a 20 – 25 °C day) and easing only slightly above 31 °C, while days under 5 °C lose ~63 %. Summer 2026's dip lines up with a much wetter summer (388 mm vs 248 mm). Weather-adjusted, it's flat (+0.8 %).
* **The typical trip:** median 11 minutes, 1.5 km, 9.5 km/h. 2.6 % of trips are round trips.
* **Commuting:** sharp 8 am / 5 pm weekday peaks. Unlike Bay Wheels, weekends stay nearly as busy as weekdays.
* **Members vs casuals (2014 – 2021):** members take 82 % of trips. Casuals ride ~70 % longer and slower, mostly on weekend afternoons, and return to their start station 3× as often.
* **Geography:** Plateau-Mont-Royal + Ville-Marie account for 61 % of all trips. Every weekday morning bikes flow from residential boroughs into downtown, and every evening they flow back out (per-station morning vs evening net flow: r = -0.61). The evening wave peaks at ~3,500 bikes in motion, about twice the morning peak. Outside downtown, stations within 150 m of a metro station flow like downtown, filling in the morning and emptying in the evening. Riders bike the first and last kilometre (median 1.2 km) to the Orange and Green lines. Mile End's red stations are an exception: they're an office hub, not metro feeders. Since 2019 the core grew slowest (2.2 – 2.3×), and newly served areas like Mount Royal, Lachine, Saint-Laurent and Longueuil grew 4 – 13×.
* **Station pressure:** comparing each station's net change through the day with its dock count shows that on a typical summer weekday 23 % of stations swing by more than their capacity. Downtown and the Old Port run out of docks, the Plateau and Orange-line metro stations run out of bikes, and Métro Mont-Royal swings ~4× its 47 docks. Part of it is gravity: stations below 30 m gain ~8 bikes per weekday and stations above 50 m lose ~3 (ρ = -0.67).
* **Winter:** year-round service since Dec 2023, but December – March is only ~2.5 – 3 % of annual trips.

## Key Insights for Presentation

As with Bay Wheels, the presentation opens with the basic shape of a trip and then follows the
questions that came up: who rides and when, how the boroughs differ, the daily rebalancing problem,
COVID, and where growth is coming from.
