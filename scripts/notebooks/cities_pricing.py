# Spliced into cities.py before the weather section: what does a ride cost?
md("""
## What does it cost?

Prices collected in November 2026 (`scripts/cities/pricing.py`, sources and caveats in `data/cities/_summary/pricing.csv`),
converted to Canadian dollars at that day's ECB rates. Taxes are included in the US, UK, Mexican and Norwegian
prices, and are added on top in the three Canadian cities. A **guest ride** is what a non-member pays for one 15-minute trip,
the typical trip length everywhere.
""")
code("""
pr = pd.read_csv(f'{S}/pricing.csv').set_index('city')
fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.8), gridspec_kw={'width_ratios': [1, 1.15]})
m = pr.member_year_cad.sort_values()
a1.barh([NAMES[c] for c in m.index], m, color=[colour(c) for c in m.index], height=0.7)
for i, (c, v) in enumerate(m.items()):
    note = '  (season)' if c == 'montreal' else ('  ?' if pr.confidence[c] == 'unverified' else '')
    a1.text(v, i, f' ${v:.0f}{note}', va='center', fontsize=9, color=MUTED)
a1.set_xlim(0, 400); a1.grid(axis='y', visible=False); a1.set_title('Membership for a year, CAD')
g = pr.sort_values('guest_15min_classic_cad')
y = np.arange(len(g))
both = g.guest_15min_ebike_cad.notna()
a2.hlines(y[both], g.guest_15min_classic_cad[both], g.guest_15min_ebike_cad[both], color='#d5d4cf', lw=3, zorder=1)
a2.scatter(g.guest_15min_classic_cad, y, s=70, color=HOME, edgecolor='white', lw=1.5, zorder=3, label='classic bike')
a2.scatter(g.guest_15min_ebike_cad, y, s=70, color=ACCENT, edgecolor='white', lw=1.5, zorder=3, label='e-bike')
for i, c in enumerate(g.index):
    if c == 'mexico_city':
        a2.text(g.guest_15min_classic_cad[c] + 0.3, i, 'day pass only', va='center', fontsize=8.5, color=MUTED)
a2.set_yticks(y, [NAMES[c] for c in g.index]); a2.grid(axis='y', visible=False); a2.set_xlim(0, 17)
a2.xaxis.set_major_formatter(mtick.StrMethodFormatter('${x:.0f}')); a2.legend(loc='lower right')
a2.set_title('One 15-minute ride as a guest, CAD')
plt.tight_layout(); plt.show()
pr['rides_to_pay_off'] = (pr.member_year_cad / pr.guest_15min_classic_cad).round(0)
pr[['system', 'currency', 'member_year', 'member_minutes', 'day_pass', 'guest_15min_classic', 'guest_15min_ebike',
    'member_year_cad', 'guest_15min_classic_cad', 'guest_15min_ebike_cad', 'rides_to_pay_off', 'confidence']].loc[ORDER]
""")
md("""
* **Membership ranges eightfold.** Mexico City's Ecobici is the cheapest at about $44 a year, and Oslo's season pass about $87.
  **New York is the most expensive at about $342** (US$239, after five straight years of increases), then London ($226)
  and the Bay Area ($215). **BIXI's $115 season pass** sits with Toronto ($105 + HST) at the cheap end of the North
  American systems.
* **Guests pay far more per ride, especially on e-bikes.** A 15-minute classic ride costs about $3 – 7 almost everywhere.
  On an e-bike it's $4 – 16, because guest e-bike minutes cost up to 2.6× classic ones. New York's $15.93 is
  the extreme (US$4.99 unlock + 41¢ a minute). Toronto is the cheapest guest ride in North America ($2.80 classic, $4.00
  e-bike), and **BIXI is mid-pack ($4.75 / $7.00)**.
* **Membership pays off quickly.** A BIXI season pass costs the same as about 24 guest rides, so commuting both ways
  covers it in under three weeks. In New York it takes about 48 rides. Mexico City sells no single rides at all: guests buy
  a day pass ($10), and four or five of those cost as much as a year's membership.
* **Pricing doesn't explain ridership.** New York is the most expensive and the busiest, with the highest share of trips
  by members (83 %). Oslo is cheap and shrinking.

Prices change often and operators' own pages disagree. Oslo's prices are travel-site figures, Boston's guest classic
price is a floor, and every conflict is listed in `pricing.csv`.
""")
