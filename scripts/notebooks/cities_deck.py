"""Cities deck: each slide = finding + chart from Cities.ipynb (hidden code)."""
import sys
import nbformat as nbf
src, out = sys.argv[1], sys.argv[2]
ex = nbf.read(src, as_version=4)
codes = [c.source for c in ex.cells if c.cell_type == 'code']
chart = lambda key: (lambda s: s.split('plt.show()')[0] + 'plt.show()')(next(c for c in codes if key in c))
cells = []
def add(kind, cell):
    cell.metadata['slideshow'] = {'slide_type': kind}; cells.append(cell)
md = lambda s, kind='slide': add(kind, nbf.v4.new_markdown_cell(s.strip()))
code = lambda s, kind='-': add(kind, nbf.v4.new_code_cell(s.strip()))
def slide(text, key):
    md(text); code(chart(key))
md("# Eleven Cities, One Billion Bike-Share Trips\n\n## by Michael Harjani")
md("""
## Overview

BIXI compared with 10 other bike-share systems that publish every trip: New York, Mexico City, London, Toronto,
Washington, Chicago, Boston, the SF Bay Area, Oslo and Vancouver. **~950 million trips**, one common format, the same
cleaning rules, and the same weather source for every city.
""")
code(codes[0], 'skip')
code(next(c for c in codes if 'latest = yearly' in c), 'skip')
code(next(c for c in codes if 'fx = []' in c), 'skip')
slide("""
## BIXI is the third-busiest system here

14.0M trips in 2025, behind only New York (45.6M) and Mexico City (19.3M), and ahead of London.
""", "Trips in 2025")
slide("""
## Different paths since 2019

Toronto more than tripled and Montréal grew 151 %. Oslo halved after e-scooters arrived in 2019.
""", "Trips per year")
slide("""
## Why is Oslo shrinking?

Summer trips fell 21 % in 2019, when e-scooters flooded the city, and never came back after COVID, not even after the 2021
scooter cap. **Short hops took the hit:** trips under 1 km are down 68 % since 2019, trips over 2 km only 30 %. There are
as many stations as before, and still no e-bikes.
""", "Oslo Bysykkel trips, May")
slide("""
## Vancouver: scooters arrive, classic bikes fade

Lime's e-scooters launched in 2024 and reached downtown in June 2025. Mobi's summer trips are down 22 % since 2023,
all of it on classic bikes (-34 %). Mobi e-bike trips are still growing (+10 %).
""", "Mobi (Vancouver) trips")
slide("""
## COVID and the recovery

New York, Chicago and London barely dipped in 2020 as riders avoided transit, and Toronto grew. Montréal lost 42 %,
then came back to 2.5× its 2019 size.
""", "COVID")
slide("""
## Montréal is the most seasonal year-round system

Only 1.4 % of BIXI's trips happen December – February, against 9 – 12 % in Toronto, Chicago and Boston.
Mexico City is flat all year.
""", "Share of each year's trips by month")
slide("""
## The same commute everywhere

Peaks at 8 am and 5 pm in every city (4 pm in Oslo).
""", "Share of weekday trips by hour")
slide("""
## Commute systems vs everyday systems

In Mexico City, Oslo and London weekends are much quieter. In Chicago and Washington a weekend day is as busy as a
weekday, and Montréal is close behind (91 %).
""", "average weekend day")
slide("""
## A 10-minute trip, everywhere

Median trips are 9 – 13 minutes in every city, and getting shorter where e-bikes have taken over.
""", "Median trip (minutes)")
slide("""
## E-bikes are taking over

~80 % of Bay Area trips and ~70 % in New York, Chicago and Washington. BIXI doesn't publish bike type.
""", "Share of trips on e-bikes")
slide("""
## Distance vs time: the slope is the speed

Every A → B trip of 2025 (round trips have zero distance and are left out). Each city forms a ridge along a steady
speed, with a tail of slower, wandering rides above it.
""", "Distance vs duration of every")
slide("""
## E-bikes add 2 – 4 km/h to the commute

Classic bikes commute at ~10 – 11 km/h straight-line everywhere (BIXI 10.6). E-bikes are +30 – 40 % faster in the US
systems, but only +17 – 20 % in London, Toronto and Vancouver.
""", "Morning commute speed")
slide("""
## E-bikes save time, then riders go further

A 3 km trip is 4 – 6 minutes quicker on an e-bike in the US systems. E-bike commutes are also longer, so riders spend
part of the time they save going further.
""", "classic vs e-bike?")
slide("""
## Vancouver isn't slow, it's bendy and hilly

Routed on the street network (checked against Mobi's measured distances, within 2 %), Vancouver's classic bikes do
12.5 km/h, the same as New York's. Mexico City has the most direct, flattest routes and is still the slowest, at
2,240 m altitude.
""", "Straight-line vs street speed")
slide("""
## Scaling maps for latitude

A degree of longitude is 105 km in Mexico City but only 56 km in Oslo, so raw lon/lat maps stretch cities east – west,
more the further from the equator. Every map here is scaled by cos(latitude).
""", "Length of 1° of longitude")
slide("""
## Every network at the same scale

New York, Chicago and Montréal are big dense grids. Mexico City, London and Oslo are compact central systems.
""", "Every network at the same scale")
slide("""
## Who lives near a station?

Residents within 500 m of a station (blue) vs farther away (orange), inside each city's limits. Chicago covers 81 % and
Montréal 75 %, but **Vancouver only 47 %**: Mobi stops around 33rd Avenue and Nanaimo Street. New York covers 54 %.
""", "Who lives near a station?")
slide("""
## Is New York big because New York is big? Mostly.

Per city resident, Citi Bike makes 5.4 trips a year, fewer than Montréal (7.4). Counting only people who live near a station,
New York (9.9) and Montréal (7.8) are among the most intensely used. Chicago's citywide coverage is used lightly (2.3).
""", "Trips per resident per year")
slide("""
## Of every 100 neighbours, how many ride?

Trips per summer weekday per 100 residents within 500 m of a station. **Montréal 3.8 is the highest in North America**
(about 2 in 100 riding, there and back). The evening rush is bigger than the morning one everywhere.
""", "How much do the neighbours ride?")
slide("""
## What does a ride cost?

A year of membership runs from ~$44 in Mexico City to ~$342 in New York (CAD). **BIXI's season pass ($115)** is at the
cheap end of North America. Guests pay $3 – 7 for a 15-minute classic ride, but up to $16 on an e-bike.
""", "Membership for a year, CAD")
slide("""
## Weather: rain costs a third, warmth helps everywhere

A 10 – 20 mm day costs most cities about a third of their trips (Montréal -34 %). Mexico City barely notices. Every city
rides more as it gets warmer, up to ~30 °C.
""", "A rainy day (10–20 mm)")
md([c.source for c in ex.cells if c.cell_type == 'markdown' and c.source.startswith('## Summary')][0])
nbf.write(nbf.v4.new_notebook(cells=cells, metadata=ex.metadata), out)
