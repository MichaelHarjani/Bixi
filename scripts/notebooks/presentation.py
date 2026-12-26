"""Build Presentation.ipynb from the charts in Exploration.ipynb. Each slide holds a short
finding with its chart directly underneath it (no sub-slides), code hidden on export."""
import sys
import nbformat as nbf

src, out = sys.argv[1], sys.argv[2]
ex = nbf.read(src, as_version=4)
codes = [c.source for c in ex.cells if c.cell_type == 'code']


def chart(key):
    s = next(c for c in codes if key in c)
    return s.split('plt.show()')[0] + 'plt.show()'


cells = []
def add(kind, cell):
    cell.metadata['slideshow'] = {'slide_type': kind}
    cells.append(cell)
md = lambda s, kind='slide': add(kind, nbf.v4.new_markdown_cell(s.strip()))
code = lambda s, kind='-': add(kind, nbf.v4.new_code_cell(s.strip()))   # '-' = same slide as the text


def slide(text, key):
    md(text)
    code(chart(key))


md("# BIXI Montréal Ridership Analysis\n\n## by Michael Harjani")
md("""
## Investigation Overview

How do Montréalers use BIXI: when, where, and who? And how has the system changed
over 13 seasons of growth, a pandemic, and the move to year-round service?

## Dataset Overview

Every BIXI trip published on [bixi.com/en/open-data](https://bixi.com/en/open-data/),
April 2014 to August 2026. The data arrives in three formats, unified into one table.
**91.3M trips** remain after cleaning. BIXI stopped publishing the member flag in 2022, so
member/casual comparisons use 2014 – 2021 (35M trips).
""")
code(codes[0].replace("CREATE VIEW", "CREATE OR REPLACE VIEW") +
     "\nimport warnings; warnings.simplefilter('ignore')\nplt.rcParams['figure.figsize'] = (11, 4.6)", 'skip')

slide("""
## 4.5× growth, and a flat 2026

3.1M trips in 2014 → **14.0M in 2025**. COVID cut 2020 by 42 %. 2026 is projected at **≈13.9M**
(dotted), essentially level with 2025.
""", "Trips per year")

slide("""
## The 2026 summer dip

April and May beat 2025, but June fell 7 % and summer overall is down 2.8 %. Commuting held, while weekends
and evenings fell. The cause is rain: summer 2026 had 388 mm vs 248 mm, and weather-adjusted it's flat (+0.8 %).
""", "by segment")

slide("""
## How weather-dependent is BIXI? Very.

Compared with an otherwise identical day (same year, month, weekday). **Rain** cuts trips in proportion to how much
falls, up to -49 %. **Temperature** works the other way from what you might expect: warmer is busier, peaking at 28 – 31 °C.
""", "Rain: trips vs. a dry day")

slide("""
## Every day, 2014 – 2026

Each dot is a day vs. normal for its year, month and weekday. Dry days (orange) rise with temperature and level off
above ~27 °C. Rainy days (blue) follow the same curve, about a quarter lower.
""", "Every regular-season day")

slide("""
## A sunny and a rainy Wednesday

July 10, 2024 (remnants of Hurricane Beryl, 79 mm) vs. the dry week after. Same morning commute, then the afternoon
and evening collapse: **-52 % trips**.
""", "A sunny and a rainy weekday")

slide("""
## From a summer system to a year-round one

Until 2023 BIXI closed mid-November to mid-April. It now runs all winter, but December – March
is only ~3 % of the year's trips.
""", "Trips by month")

slide("""
## Every year since 2021 has stacked on the last

Daily ridership (7-day average). 2020 in orange. 2026 (darkest) started early and fast but
ran level with 2025 through the summer.
""", "Daily trips (7-day average)")

slide("""
## A ~10-minute trip

Median **11 minutes**, 1.5 km as the crow flies, ~9.5 km/h. Very few trips go past the 45-minute member limit.
""", "Trip duration'")

slide("""
## A commuter system with busy weekends

Sharp 8 am and 5 pm weekday peaks. Unlike Bay Wheels, Saturdays carry ~95 % of a weekday's trips.
""", "Trips by hour")

slide("""
## Members commute, casuals explore

Members take 82 % of trips (2014 – 2021). Casual trips are ~70 % longer (16.9 vs 9.9 min), slower,
and 3× as likely to end where they started.
""", "Trip duration distribution by user type")

slide("""
## When each group rides

Members: two weekday stripes at 8 am and 5 pm. Casuals: weekend afternoons.
""", "share of trips")
slide("""
## Hourly trips per day of week

Weekdays have a morning (8 am) and a bigger evening (5 pm) commute peak; **Wednesday** is the busiest day. Weekends
have one broad afternoon hump, and own the nights: Friday and Saturday nights carry 2 – 4× the weekday traffic.
""", "Hourly trips per day of week")
slide("""
## 2 in every 100 neighbours ride BIXI each day

1.8 million people live within a 6-minute walk of a station. A summer weekday has ~69,000 trips (3.8 per 100). The morning
rush is ~10,100 trips and the evening rush ~19,000, with ~1,800 BIXIs on the street at 5 pm. The Plateau rides most:
3.0 leave per 100 residents each morning.
""", "rush_stations")

slide("""
## Where trips start

The Plateau and Ville-Marie (downtown) take **61 %** of all trips, and density fades out
toward both ends of the island.
""", "Where BIXI trips start")

slide("""
## Home boroughs vs. downtown

Residential boroughs send riders out at 8 am. Downtown is the mirror image, with a muted morning
and a huge 5 pm departure peak.
""", "Share of weekday departures")

slide("""
## The morning tide

Weekday 7 – 10 am, 2025. Bikes drain out of the Plateau, Rosemont and Villeray (blue) and pile up
downtown and at McGill (red). Square-Victoria alone nets +23k arrivals over the year.
""", "net flow per station")

slide("""
## Zoom: the morning tide and the evening ebb

Downtown fills up from 7 – 10 am and empties from 4 – 7 pm. Per station, morning and evening net flows have a
correlation of -0.61. One exception: the Métro Mont-Royal area sends bikes *out* in the evening as metro riders
finish their trip home by bike.
""", "net_flow(7, 10)")

slide("""
## Bike + metro: the reverse-flow stations

Outside downtown, stations right at **Orange** and **Green** line metro stops fill up in the morning and empty in the
evening, like downtown and unlike the streets around them. People ride to the metro, then take it downtown.
""", "ZOOM_M")

slide("""
## The closer to the metro, the more it flips

Within 150 m of a metro, 70 % of stations fill up in the morning (vs ~20 % farther away). Morning trips to them are
short (median 1.2 km, 7 min). Not every exception is the metro: Mile End's office hub (Ubisoft), McGill and hospitals are destinations.
""", "metro_side")

code(next(c for c in codes if "gbfs = " in c), 'skip')   # dock counts + station-day pressure (hidden)

slide("""
## Station pressure: who runs dry, who fills up

We can't see bike counts, but we can see the *net change* since 4 am. Leaving the grey band (± dock count) means the
station ran dry even if it started full, or filled up even if it started empty. Métro Mont-Royal swings ~4× its size in one day.
""", "EXAMPLES")

slide("""
## Where the trucks are needed

On a typical summer weekday, 23 % of stations swing by more than their dock count. Downtown and the Old Port run out of
**docks** (red), and the Plateau and the Orange-line metro stations run out of **bikes** (blue). Métro Laurier (21 docks) loses ~40 bikes,
so evening riders spill over to the nearby stations, which is the blue cluster around it.
""", "ZOOM_P")

slide("""
## Bikes roll downhill

Stations below 30 m gain ~8 bikes per weekday and stations above 50 m lose ~3. 25 % of trips drop more than 10 m and only 18 % climb
that much. Every day BIXI's trucks carry the difference back up the hill.
""", "drift = ")

md("""
## A day in the life: June 11, 2025

BIXI's busiest day ever: 93,740 trips, midnight to midnight, on estimated street routes.
**Yellow = inbound** (ends closer to downtown ◎), **orange = outbound** (ends farther away).
""")
code("""
from IPython.display import Video
Video('media/day_flow.mp4', width=900, html_attributes='controls loop muted autoplay')
""")

slide("""
## Growth is moving outward

Since 2019 the core grew slowest (2.2 – 2.3×). Newly served areas grew fastest: Mount Royal 6.9×,
Lachine 4.9×, Saint-Laurent 4.5×, and off-island Longueuil 13×.
""", "Growth by borough")

md("""
## Summary

* 91M trips and **4.5× growth** since 2014. 2026 is projected flat at ≈13.9M
* **Weather matters a lot**: rain costs up to half the day's trips, and warmth adds riders (no inverse effect up to 31 °C)
* The 2026 summer dip is **rain**: leisure trips fell and commuting held. Weather-adjusted, 2026 is flat
* A **commuter** system with 8 am / 5 pm peaks, and busy weekends
* **Members** ride short, fast, on weekdays. **Casuals** ride long, slow, on weekends and in loops
* Trips concentrate in the **Plateau and downtown**: a morning tide into downtown, an evening ebb back out
* **Bike + metro**: stations at metro stops flow like downtown. Riders bike the first and last kilometre to the Orange and Green lines
* **Rebalancing**: 23 % of stations can't get through a summer weekday on their own. Bikes drain from the Plateau and pile up downtown, partly because they roll downhill
* **Growth is spreading outward**: the outer boroughs grew 3 – 13× since 2019
""")

nb = nbf.v4.new_notebook(cells=cells, metadata=ex.metadata)
nbf.write(nb, out)
