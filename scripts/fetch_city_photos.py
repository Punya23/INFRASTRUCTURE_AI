"""Fetch a freely licensed lead photo per city from Wikipedia / Wikimedia Commons.

For each city in web/fixtures/city-index.json (without a photo yet):
  1. Wikipedia geosearch around the city's lat/lon, keep the article whose title is the city's name; else the
     article with that exact title if its coordinates are within 30 km (so "Aurangabad" or "Bilaspur" cannot
     pull the wrong town; no match = no photo, never a guess).
  2. That article's lead image, only if Wikipedia flags it free (pilicense=free) and it is a JPEG photo
     (maps, flags, seals, logos and SVGs are skipped by file name).
  3. Commons licence metadata: only CC BY, CC BY-SA, CC0 and public domain are kept (no NC / ND).
  4. Download an 800 px JPEG to web/img/cities/<id>.jpg and record author + licence + page in credits.json.

Idempotent: a city that already has a file and a credits entry is skipped. Re-run to fill gaps.
Cities left without a photo get the generated tile on the site (ADR-0012: licences before data).
Run:  python3 scripts/fetch_city_photos.py
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "web" / "img" / "cities"
CREDITS = IMG / "credits.json"
UA = "INFRA-AI-city-photos/1.0 (https://github.com/Punya23/INFRASTRUCTURE_AI; civic data project)"
WIDTH = 800
RADIUS_M = 10000
TITLE_KM = 30  # max distance between a title-matched article and the city centre
SKIP_NAME = re.compile(r"map|locator|flag|seal|logo|emblem|coat|location|district|diagram|chart|symbol|icon", re.I)
OK_LICENSE = re.compile(r"^(CC BY(-SA)? [\d.]+|CC0.*|Public domain.*|PDM.*)", re.I)

# The four cities that shipped with hand-picked photos (credited before this script existed).
SEED = {
    "pune": ("Shaniwar Wada fort gateway in Pune", "Samrudhi shelagaonkar", "CC BY-SA 4.0", "https://commons.wikimedia.org/wiki/File:Shaniwar_wada_(pune).jpg"),
    "bengaluru": ("Vidhana Soudha, the state legislature building in Bengaluru", "Quantumtunneling", "CC BY-SA 4.0", "https://commons.wikimedia.org/wiki/File:Vidhana_Soudha,_Bengaluru_3.jpg"),
    "lucknow": ("Rumi Darwaza gateway in Lucknow", "Sapna2020", "CC BY-SA 4.0", "https://commons.wikimedia.org/wiki/File:Rumi_Darwaza,_Lucknow.jpg"),
    "ahmedabad": ("Sabarmati riverfront and Atal Pedestrian Bridge in Ahmedabad", "Pravega", "CC0", "https://commons.wikimedia.org/wiki/File:Sabarmati_riverfront_and_Atal_Pedestrian_Bridge_01.jpg"),
}


def api(host, **params):
    url = f"https://{host}/w/api.php?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    return json.loads(get(url))


def get(url, tries=5):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or n == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if n == tries - 1:
                raise
        time.sleep(2 ** n)  # polite backoff


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def find_page(city):
    """Wikipedia article for the city: a geosearch hit whose title is the city name (or 'Name, State')."""
    hits = api("en.wikipedia.org", action="query", list="geosearch", gscoord=f"{city['lat']}|{city['lon']}",
               gsradius=RADIUS_M, gslimit=30)["query"]["geosearch"]
    want = norm(city["name"])
    for h in hits:
        t = norm(h["title"].split(",")[0])
        if t == want:
            return h["pageid"], h["title"]
    return None


def km(lat1, lon1, lat2, lon2):
    from math import asin, cos, radians, sin, sqrt
    a = sin(radians(lat2 - lat1) / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    return 12742 * asin(sqrt(a))


def find_page_by_title(city):
    """Fallback for big cities whose own article is crowded out of the geosearch: look the title up directly,
    and accept it only if it is not a disambiguation page and its coordinates are within TITLE_KM of the city."""
    for title in (city["name"], f"{city['name']}, {city['state']}"):
        pages = api("en.wikipedia.org", action="query", titles=title, redirects=1, prop="coordinates|pageprops",
                    ppprop="disambiguation", colimit=1)["query"]["pages"]
        pg = pages[0]
        if pg.get("missing") or "pageprops" in pg or not pg.get("coordinates"):
            continue
        co = pg["coordinates"][0]
        if km(city["lat"], city["lon"], co["lat"], co["lon"]) <= TITLE_KM:
            return pg["pageid"], pg["title"]
    return None


def lead_image(pageid):
    pages = api("en.wikipedia.org", action="query", pageids=pageid, prop="pageimages", piprop="name", pilicense="free")["query"]["pages"]
    return pages[0].get("pageimage")


def commons_info(filename):
    pages = api("commons.wikimedia.org", action="query", titles=f"File:{filename}", prop="imageinfo",
                iiprop="extmetadata|url|mime", iiurlwidth=WIDTH)["query"]["pages"]
    ii = (pages[0].get("imageinfo") or [None])[0]
    return ii


def clean(s, limit=120):
    s = html.unescape(re.sub(r"<[^>]+>", "", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def fetch(city):
    """Returns (credit dict | None, reason)."""
    page = find_page(city) or find_page_by_title(city)
    if not page:
        return None, "no matching article"
    pageid, title = page
    name = lead_image(pageid)
    if not name:
        return None, "no free lead image"
    if SKIP_NAME.search(name) or not name.lower().endswith((".jpg", ".jpeg")):
        return None, f"not a photo ({name})"
    ii = commons_info(name)
    if not ii or ii.get("mime") != "image/jpeg":
        return None, "no jpeg on Commons"
    meta = ii.get("extmetadata", {})
    lic = clean(meta.get("LicenseShortName", {}).get("value"), 40)
    if not OK_LICENSE.match(lic) or re.search(r"\b(NC|ND)\b", lic):
        return None, f"licence not accepted ({lic or 'unknown'})"
    author = clean(meta.get("Artist", {}).get("value"))
    if not author:
        return None, "no author on record"
    data = get(ii["thumburl"])
    if len(data) < 8000 or data[:2] != b"\xff\xd8":
        return None, "download is not a JPEG"
    (IMG / f"{city['id']}.jpg").write_bytes(data)
    return {"alt": f"{title.split(',')[0]}: {clean(name.rsplit('.', 1)[0].replace('_', ' '), 80)}",
            "author": author, "license": lic, "page": ii["descriptionurl"]}, "ok"


def main():
    IMG.mkdir(parents=True, exist_ok=True)
    cities = json.loads((ROOT / "web" / "fixtures" / "city-index.json").read_text())["cities"]
    credits = json.loads(CREDITS.read_text()) if CREDITS.exists() else {}
    for cid, (alt, author, lic, page) in SEED.items():
        credits.setdefault(cid, {"alt": alt, "author": author, "license": lic, "page": page})
    todo = [c for c in cities if not ((IMG / f"{c['id']}.jpg").exists() and c["id"] in credits)]
    print(f"{len(todo)} cities to try, {len(credits)} already done", flush=True)
    misses = {}

    def work(c):
        try:
            return c, *fetch(c)
        except Exception as e:  # one bad city must not stop the run; it is reported below
            return c, None, f"error: {e}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        for i, (c, credit, why) in enumerate(pool.map(work, todo), 1):
            if credit:
                credits[c["id"]] = credit
            else:
                misses[c["id"]] = why
            if i % 25 == 0:
                CREDITS.write_text(json.dumps(credits, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
                print(f"  {i}/{len(todo)}  photos: {len(credits)}", flush=True)
    CREDITS.write_text(json.dumps(credits, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"photos: {len(credits)} / {len(cities)}; without: {len(misses)}")
    for why in sorted(set(misses.values())):
        n = sum(1 for w in misses.values() if w == why)
        print(f"  {n:4d}  {why}" if not why.startswith("not a photo") and not why.startswith("error") else f"  {n:4d}  {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
