"""Build web/fixtures/city-labels.json: each city's names in Indian scripts, so a spoken or typed "पुणे" finds Pune.

Source: Wikidata labels and aliases (CC0) for the Wikipedia article of each city. The article is matched the
same way as the photos (scripts/fetch_city_photos.py: by coordinates or exact title within 30 km), so a name
is never attached to the wrong town; no match = the city simply has no native-script names.

Output: {city_id: [name, ...]} with every distinct non-ASCII label/alias across the languages below.
Run:  python3 scripts/build_city_labels.py
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_city_photos as wiki  # noqa: E402  (shared matching + polite HTTP helpers)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "fixtures" / "city-labels.json"
LANGS = "hi|mr|bn|gu|ta|te|kn|ml|pa|or|ur|as|ne|sa"  # the Indian languages the speech layer knows, plus ne/sa for Devanagari variants
BATCH = 50


def qid_by_title(city):
    """Fallback when the Wikipedia article exposes no coordinates (e.g. Nagpur): take the exact-title article,
    then check the coordinates (P625) on its Wikidata item are within the same 30 km."""
    for title in (city["name"], f"{city['name']}, {city['state']}"):
        pg = wiki.api("en.wikipedia.org", action="query", titles=title, redirects=1, prop="pageprops")["query"]["pages"][0]
        props = pg.get("pageprops", {})
        qid = props.get("wikibase_item")
        if pg.get("missing") or "disambiguation" in props or not qid:
            continue
        claims = wiki.api("www.wikidata.org", action="wbgetentities", ids=qid, props="claims")["entities"][qid].get("claims", {})
        for c in claims.get("P625", []):
            v = c["mainsnak"].get("datavalue", {}).get("value", {})
            if "latitude" in v and wiki.km(city["lat"], city["lon"], v["latitude"], v["longitude"]) <= wiki.TITLE_KM:
                return qid
    return None


def qid_of(city):
    page = wiki.find_page(city) or wiki.find_page_by_title(city)
    if not page:
        return city["id"], qid_by_title(city)
    pages = wiki.api("en.wikipedia.org", action="query", pageids=page[0], prop="pageprops", ppprop="wikibase_item")["query"]["pages"]
    return city["id"], pages[0].get("pageprops", {}).get("wikibase_item")


def main():
    cities = json.loads((ROOT / "web" / "fixtures" / "city-index.json").read_text())["cities"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        qids = dict(pool.map(qid_of, cities))
    found = {cid: q for cid, q in qids.items() if q}
    print(f"{len(found)} / {len(cities)} cities matched to Wikidata", flush=True)

    names = {}
    items = list(found.items())
    for i in range(0, len(items), BATCH):
        chunk = items[i:i + BATCH]
        ents = wiki.api("www.wikidata.org", action="wbgetentities", ids="|".join(q for _, q in chunk),
                        props="labels|aliases", languages=LANGS)["entities"]
        for cid, q in chunk:
            e = ents.get(q, {})
            vals = [v["value"] for v in e.get("labels", {}).values()]
            vals += [a["value"] for lang in e.get("aliases", {}).values() for a in lang]
            # short names only: aliases such as nicknames and 'X district' would cause false matches
            uniq = sorted({v.strip() for v in vals if v.strip() and not v.isascii() and len(v.split()) <= 2})
            if uniq:
                names[cid] = uniq
    OUT.write_text(json.dumps(names, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
    print(f"{len(names)} cities with native-script names -> {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
