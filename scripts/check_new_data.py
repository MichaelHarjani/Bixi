"""Check every trip-data source for files that weren't there last time. Downloads nothing.

Lists each source exactly the way its build script does (scripts/download.py, scripts/cities/*.py) and
compares with the previous listing in data/source_manifest.json. S3 sources also compare ETags, so a file
re-uploaded under the same name counts as changed. New/changed files are appended to
data/source_updates.log and announced with a desktop notification.

The first run only records the baseline. A source that fails (site down, page redesigned) is reported
and keeps its previous listing.

Usage:  python3 scripts/check_new_data.py          (run daily by bixi-data-check.timer)
"""
import json
import re
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "data" / "source_manifest.json"
LOG = ROOT / "data" / "source_updates.log"
UA = {"User-Agent": "Mozilla/5.0"}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read().decode()


def s3(bucket_url, prefix="", keep=lambda k: True):
    """{key: etag} for every object in a public S3 bucket (V1 listing with markers works on all of them)."""
    out, marker = {}, ""
    while True:
        q = "?" + urllib.parse.urlencode({k: v for k, v in (("prefix", prefix), ("marker", marker)) if v})
        x = get(bucket_url + (q if q != "?" else ""))
        items = re.findall(r"<Key>([^<]+)</Key>.*?<ETag>([^<]+)</ETag>", x, re.S)
        out.update({k: e.replace("&quot;", "").strip('"') for k, e in items if keep(k)})
        if "<IsTruncated>true" not in x or not items:
            return out
        marker = items[-1][0]


def page_links(url, pattern):
    return {u: "" for u in sorted(set(re.findall(pattern, get(url))))}


def toronto():
    pkg = json.loads(get("https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show"
                         "?id=bike-share-toronto-ridership-data"))["result"]
    return {r["url"].rsplit("/", 1)[1]: r.get("last_modified") or "" for r in pkg["resources"]}


def vancouver():
    page = get("https://www.mobibikes.ca/en/system-data")
    links = re.findall(r'<a[^>]+href="(https://(?:drive|docs)\.google\.com/[^"]+)"[^>]*>(.*?)</a>', page, re.S)
    out = {}
    for url, text in links:
        label = re.sub(r"<[^>]+>|&nbsp;", "", text).strip()
        if label:
            out[label] = url
    return out


SOURCES = {
    "montreal":    lambda: page_links("https://bixi.com/en/open-data/", r"https://cdn\.bixi\.com/[^\"' ]+\.zip"),
    "toronto":     toronto,
    "sf":          lambda: s3("https://s3.amazonaws.com/baywheels-data", keep=lambda k: k.endswith(".zip")),
    "nyc":         lambda: s3("https://s3.amazonaws.com/tripdata", keep=lambda k: k.endswith(".zip") and not k.startswith("JC")),
    "chicago":     lambda: s3("https://s3.amazonaws.com/divvy-tripdata", keep=lambda k: k.endswith(".zip")),
    "dc":          lambda: s3("https://s3.amazonaws.com/capitalbikeshare-data", keep=lambda k: k.endswith(".zip")),
    "boston":      lambda: s3("https://s3.amazonaws.com/hubway-data", keep=lambda k: k.endswith(".zip")),
    "london":      lambda: s3("https://s3-eu-west-1.amazonaws.com/cycling.data.tfl.gov.uk/", prefix="usage-stats/",
                              keep=lambda k: k.lower().endswith((".csv", ".zip", ".xlsx"))),
    "oslo":        lambda: page_links("https://oslobysykkel.no/en/open-data/historical",
                                      r"https://data\.urbansharing\.com/oslobysykkel\.no/trips/v1/\d{4}/\d{2}\.csv"),
    "vancouver":   vancouver,
    "mexico_city": lambda: page_links("https://ecobici.cdmx.gob.mx/datos-abiertos/", r'href="([^"]+\.csv)"'),
}


def main():
    old = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    new, report, errors = dict(old), [], []
    for city, fn in SOURCES.items():
        try:
            cur = fn()
        except Exception as e:                      # keep the old listing; try again tomorrow
            errors.append(f"{city}: {type(e).__name__}: {e}")
            continue
        if not cur:
            errors.append(f"{city}: listing came back empty (page changed?)")
            continue
        new[city] = cur
        if city not in old:
            report.append(f"{city}: baseline recorded ({len(cur)} files)")
            continue
        added = sorted(set(cur) - set(old[city]))
        changed = sorted(k for k in cur if k in old[city] and cur[k] != old[city][k])
        removed = sorted(set(old[city]) - set(cur))
        for label, keys in (("NEW", added), ("UPDATED", changed), ("removed", removed)):
            report += [f"{city}: {label} {k}" for k in keys]

    MANIFEST.write_text(json.dumps(new, indent=1, sort_keys=True))
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = report + [f"ERROR {e}" for e in errors]
    with LOG.open("a") as f:
        f.write(f"== {stamp}\n" + ("\n".join(lines) if lines else "no changes") + "\n")
    print("\n".join(lines) or "no changes")

    news = [l for l in report if " NEW " in l or " UPDATED " in l]
    if news or errors:
        cities = sorted({l.split(":")[0] for l in news})
        title = f"Bike data: new files for {', '.join(cities)}" if news else "Bike data check: errors"
        body = "\n".join((news + [f"ERROR {e}" for e in errors])[:12]) + f"\n\nFull list: {LOG}"
        subprocess.run(["notify-send", "-a", "Bixi", title, body], check=False)


if __name__ == "__main__":
    main()
