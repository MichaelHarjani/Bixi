"""Bike-share prices for the 11 systems → data/cities/_summary/pricing.csv (local currency + CAD).

Collected 2026-11-19 from operator pages, city documents and news coverage (URLs in SOURCES). Several systems
change prices every year and their own pages disagree with each other; every conflict is noted in `note`, and
`confidence` is 'confirmed' (official 2026 source), 'likely' (consistent but undated / third-party) or 'unverified'.

"Guest 15 min" = what a non-member pays for one 15-minute ride (the typical trip length in every city): unlock fee +
15 × per-minute rate, or the flat single-ride / day-pass price where there is no per-minute fare.

Usage:  uv run python scripts/cities/pricing.py
"""
import json
import sys
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import CITIES  # noqa: E402

P = [
    dict(city="montreal", system="BIXI", currency="CAD", annual=None, seasonal=115, monthly=24, member_minutes=45,
         member_ebike_per_min=0.19, day_pass=None, guest_unlock=1.60, guest_classic_per_min=0.21, guest_ebike_unlock=1.60,
         guest_ebike_per_min=0.36, taxes="excluded", confidence="confirmed",
         note="No annual plan: seasonal pass (on sale Apr 15 – May 31) or monthly ($24, rolling). Guest prices from the "
              "first minute."),
    dict(city="nyc", system="Citi Bike", currency="USD", annual=239, monthly=None, member_minutes=45, member_ebike_per_min=0.27,
         day_pass=25, guest_single=4.99, guest_ebike_unlock=4.99, guest_ebike_per_min=0.41, taxes="included",
         confidence="confirmed",
         note="Prices rose Jan 2026 (5th year in a row). Single ride = one 30-min classic ride. E-bike rides capped at "
              "$5.40 for ≤45-min trips into/out of Manhattan."),
    dict(city="mexico_city", system="Ecobici", currency="MXN", annual=588, monthly=None, member_minutes=45,
         member_ebike_per_min=None, day_pass=134, three_day=263, seven_day=441, guest_single=134, taxes="included",
         confidence="likely",
         note="No single-ride fare: guests buy a 1-, 3- or 7-day pass. Ecobici+ annual (90-min weekend rides) 970 MXN. "
              "Overtime: 26 MXN for 46–60 min, then 52 MXN/hour."),
    dict(city="london", system="Santander Cycles", currency="GBP", annual=120, monthly=20, member_minutes=60,
         member_ebike_per_ride=1.00, day_pass=3.50, guest_single=1.65, guest_ebike_single=3.00, taxes="included",
         confidence="likely",
         note="Members: unlimited 60-min rides, e-bikes £1 a ride. Single classic ride £1.65 per 30 min (undated). "
              "Single e-bike ride: TfL cut it from £3.30 to £3 in 2025, some 2026 guides still say £3.30. Day pass "
              "(60-min rides) £3.50."),
    dict(city="toronto", system="Bike Share Toronto", currency="CAD", annual=105, monthly=None, member_minutes=30,
         member_ebike_per_min=None, day_pass=15, guest_unlock=1.00, guest_classic_per_min=0.12, guest_ebike_unlock=1.00,
         guest_ebike_per_min=0.20, taxes="excluded", confidence="confirmed",
         note="Annual 30 $105, Annual 45 $120 (+HST). Member e-bike rate: city fee schedule says $0.10/min, the "
              "current pricing page $0.20. Day pass ($15, 90-min rides) excludes e-bikes."),
    dict(city="dc", system="Capital Bikeshare", currency="USD", annual=120, monthly=None, member_minutes=45,
         member_ebike_per_min=0.15, day_pass=None, guest_unlock=1.00, guest_classic_per_min=0.15, guest_ebike_unlock=1.00,
         guest_ebike_per_min=0.35, taxes="included", confidence="likely",
         note="Prices last changed Aug 2025 (annual $95 → $120, guest e-bike $0.15 → $0.35/min). One page lists member "
              "e-bikes at $0.10/min."),
    dict(city="chicago", system="Divvy", currency="USD", annual=99, monthly=None, member_minutes=45, member_ebike_per_min=0.20,
         day_pass=19.90, guest_unlock=1.00, guest_classic_per_min=0.20, guest_ebike_unlock=1.00, guest_ebike_per_min=0.44,
         taxes="included", confidence="likely",
         note="$99 for new and lapsed members; existing members frozen at $143.90. Day pass (3-hour rides) $19.90 since "
              "Mar 2026. Guest classic $0.20/min is from a third-party guide."),
    dict(city="boston", system="Bluebikes", currency="USD", annual=133.50, monthly=None, member_minutes=45,
         member_ebike_per_min=0.10, day_pass=11.99, guest_single=3.00, guest_ebike_unlock=3.00, guest_ebike_per_min=0.33,
         taxes="included", confidence="likely",
         note="2026 contract raised guest prices: $3 unlock, $11.99 day pass, $0.33/min e-bike. Classic per-minute "
              "charge for guests not found; $3 is a floor."),
    dict(city="sf", system="Bay Wheels", currency="USD", annual=150, monthly=None, member_minutes=45, member_ebike_per_min=0.15,
         day_pass=None, guest_unlock=1.00, guest_classic_per_min=0.19, guest_ebike_unlock=1.00, guest_ebike_per_min=0.49,
         taxes="included", confidence="likely",
         note="Unlock fee cut 75 % ($3.99 → $1) on Jan 20, 2026. Member e-bike rate from an older help page."),
    dict(city="oslo", system="Oslo Bysykkel", currency="NOK", annual=589, monthly=169, member_minutes=60,
         member_ebike_per_min=None, day_pass=None, three_day=119, guest_single=25, taxes="included",
         confidence="unverified",
         note="No current official list found. 365-day 589, 30-day 169 – 179, 3-day 119, single 1-hour ride 25 NOK "
              "(travel-site figures, possibly older)."),
    dict(city="vancouver", system="Mobi", currency="CAD", annual=169, monthly=49, member_minutes=60, member_ebike_per_min=0.19,
         day_pass=None, guest_unlock=1.25, guest_classic_per_min=0.29, guest_ebike_unlock=2.00, guest_ebike_per_min=0.39,
         taxes="excluded", confidence="likely",
         note="Mobi's undated pricing page; the City of Vancouver still quotes $159 for the 365 Day Pass Plus. 24-hour "
              "pass exists (price not found)."),
]

SOURCES = {
    "montreal": ["https://support.bixi.com/hc/fr/articles/7857481661331-Comment-suis-je-factur%C3%A9-mes-frais-d-utilisation",
                 "https://bixi.com/en/?p=6836", "https://www.ledevoir.com/actualites/transports-urbanisme/976631/comment-utiliser-votre-abonnement-bixi-plus-efficacement-possible"],
    "nyc": ["https://citibikenyc.com/pricechange2026", "https://www.6sqft.com/?p=229844", "https://abc7ny.com/18332829/"],
    "mexico_city": ["https://politica.expansion.mx/cdmx/2026/08/28/ecobici-estas-tarifas-vigentes-en-2026"],
    "london": ["https://tfl.gov.uk/modes/cycling/santander-cycles/using-our-e-bikes",
               "https://londonist.com/london/transport/free-santander-cycles-sundays-july-tfl",
               "https://www.visitlondon.com/traveller-information/getting-around-london/london-cycle-hire-scheme"],
    "toronto": ["https://www.tangerine.ca/en/thejuice/orange-news/kick-your-bike-share-game-into-high-gear",
                "https://www.toronto.ca/legdocs/mmis/2026/pa/bgrd/backgroundfile-285022.pdf"],
    "dc": ["https://capitalbikeshare.com/blog/2025priceupdate", "https://capitalbikeshare.com/pricing/annual"],
    "chicago": ["https://divvybikes.com/blog/divvy-updates-2026", "https://divvybikes.com/pricing/ebikes",
                "https://www.chicago.gov/city/en/depts/mayor/press_room/press_releases/2026/march/divvy-bike-expansion.html"],
    "boston": ["https://www.cambridgema.gov/Departments/transportation/News/2026/04/bluebikescontract",
               "https://www.boston.gov/sites/default/files/file/2026/08/Boston%20Bikes%20Pass%20-%20FAQ.pdf"],
    "sf": ["https://www.lyft.com/bikes/bay-wheels/blog/price-change-2026", "https://help.baywheels.com/hc/en-us/articles/360048955492-Ebike-Pricing"],
    "oslo": ["https://www.visitnorway.nl/listings/city-bikes:-oslo-bysykkel/550/", "https://www.routesnorth.com/norway/oslo/the-oslo-pass-is-it-worth-buying/"],
    "vancouver": ["https://www.mobibikes.ca/en/offers-subscription", "https://vancouver.ca/streets-transportation/public-bike-share-system.aspx"],
}

df = pd.DataFrame(P)
df["sources"] = df.city.map(lambda c: " ".join(SOURCES[c]))


def guest(row, ebike):
    if ebike:
        if pd.notna(row.get("guest_ebike_single")):
            return row.guest_ebike_single
        if pd.notna(row.get("guest_ebike_per_min")):
            return row.guest_ebike_unlock + 15 * row.guest_ebike_per_min
        return None
    if pd.notna(row.get("guest_single")):
        return row.guest_single
    return row.guest_unlock + 15 * row.guest_classic_per_min


df["guest_15min_classic"] = df.apply(guest, axis=1, ebike=False)
df["guest_15min_ebike"] = df.apply(guest, axis=1, ebike=True)
df["member_year"] = df.annual.fillna(df.seasonal)   # BIXI: seasonal pass is the year

# exchange rates (ECB reference rates via frankfurter.app)
r = json.loads(urllib.request.urlopen("https://api.frankfurter.app/latest?from=CAD&to=USD,GBP,MXN,NOK", timeout=30).read())
to_cad = {k: 1 / v for k, v in r["rates"].items()} | {"CAD": 1.0}
df["fx_to_cad"] = df.currency.map(to_cad)
df["fx_date"] = r["date"]
for col in ["member_year", "monthly", "day_pass", "guest_15min_classic", "guest_15min_ebike"]:
    df[f"{col}_cad"] = (df[col] * df.fx_to_cad).round(2)
out = CITIES / "_summary" / "pricing.csv"
df.to_csv(out, index=False)
print(df[["city", "currency", "member_year", "member_year_cad", "day_pass_cad", "guest_15min_classic_cad",
          "guest_15min_ebike_cad", "confidence"]].to_string())
print("wrote", out, "rates", r["date"], to_cad)
