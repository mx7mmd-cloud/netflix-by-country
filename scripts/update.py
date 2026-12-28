"""Build site/catalog.json: every Netflix title TMDB lists for each country in countries.json.

Needs TMDB_API_KEY (either the short API key or the long read access token).
If anything looks wrong it stops without touching the existing catalogue.
"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "catalog.json"
BASE = os.environ.get("TMDB_BASE", "https://api.themoviedb.org/3")
KEY = os.environ.get("TMDB_API_KEY", "").strip()
NETFLIX = 8        # TMDB's provider id for Netflix
MAX_PAGES = 500    # TMDB serves no more than this per query
# Row layout, shared with site/index.html
ID, KIND, TITLE, ORIGINAL, YEAR, GENRES, LANG, RATING, POSTER, MASK = range(10)


def get(path, **params):
    headers = {"Accept": "application/json"}
    if len(KEY) > 60:
        headers["Authorization"] = "Bearer " + KEY
    else:
        params["api_key"] = KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                sys.exit("TMDB rejected the key. Check the TMDB_API_KEY secret.")
            if e.code != 429 and e.code < 500:
                sys.exit(f"TMDB returned {e.code} for {path}")
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
            pass
        time.sleep(2 ** attempt)
    sys.exit(f"TMDB did not answer for {path} after several tries")


def catalogue(kind, country, pool):
    """All Netflix titles of one kind in one country, keyed by TMDB id."""
    # Sorted by name, which stays stable while paging (popularity shifts).
    sort = "original_title.asc" if kind == "movie" else "original_name.asc"

    def page(n):
        return get(f"/discover/{kind}", with_watch_providers=NETFLIX, watch_region=country,
                   sort_by=sort, language="en-US", page=n)

    first = page(1)
    pages = first["total_pages"]
    if pages > MAX_PAGES:
        sys.exit(f"{country} {kind}: {pages} pages is over TMDB's limit, so the list would be cut short")
    found = {}
    for data in [first, *pool.map(page, range(2, pages + 1))]:
        for item in data["results"]:
            found[item["id"]] = item
    print(f"{country} {kind}: {len(found)} titles (TMDB reports {first['total_results']})")
    if len(found) < 0.95 * first["total_results"]:
        sys.exit(f"{country} {kind}: too many titles missing from the download")
    return found


def main():
    if not KEY:
        sys.exit("TMDB_API_KEY is not set. Add it under Settings > Secrets and variables > Actions.")
    countries = json.loads((ROOT / "countries.json").read_text())
    old = json.loads(OUT.read_text()) if OUT.exists() else None

    genres = {}
    for kind in ("movie", "tv"):
        for g in get(f"/genre/{kind}/list", language="en")["genres"]:
            genres[g["id"]] = g["name"]

    rows, popularity = {}, {}
    with ThreadPoolExecutor(8) as pool:
        for bit, country in enumerate(countries):
            for kind in ("movie", "tv"):
                for tid, t in catalogue(kind, country["code"], pool).items():
                    key = (kind, tid)
                    if key not in rows:
                        title = t.get("title") or t.get("name") or ""
                        original = t.get("original_title") or t.get("original_name") or ""
                        date = t.get("release_date") or t.get("first_air_date") or ""
                        rows[key] = [tid, 0 if kind == "movie" else 1, title,
                                     original if original != title else "",
                                     int(date[:4]) if date[:4].isdigit() else 0,
                                     t.get("genre_ids", []), t.get("original_language", ""),
                                     round(t.get("vote_average") or 0, 1), t.get("poster_path") or "", 0]
                        popularity[key] = t.get("popularity") or 0
                    rows[key][MASK] |= 1 << bit

    def count(titles, bit):
        return sum(1 for r in titles if r[MASK] >> bit & 1)

    # Compare with the last catalogue, only for countries present in both.
    added, removed = [], []
    if old:
        old_bit = {c["code"]: i for i, c in enumerate(old["countries"])}
        shared = [(i, old_bit[c["code"]]) for i, c in enumerate(countries) if c["code"] in old_bit]
        for new_i, old_i in shared:
            before, now = count(old["titles"], old_i), count(rows.values(), new_i)
            if now < before * 0.6:
                sys.exit(f"{countries[new_i]['name']} fell from {before} to {now} titles. "
                         "That looks like a source problem, so the old list was kept.")

        def remap(mask):
            return sum(1 << n for n, o in shared if mask >> o & 1)

        shared_mask = sum(1 << n for n, _ in shared)
        previous = {(r[ID], r[KIND]): r for r in old["titles"]}
        current = {(r[ID], r[KIND]): r for r in rows.values()}
        for k, r in current.items():
            was = remap(previous[k][MASK]) if k in previous else 0
            gained = r[MASK] & shared_mask & ~was
            if gained:
                added.append([r[ID], r[KIND], gained])
        for k, r in previous.items():
            lost = remap(r[MASK]) & ~(current[k][MASK] if k in current else 0)
            if lost:
                removed.append([*r[:MASK], lost])
    for bit, c in enumerate(countries):
        if not count(rows.values(), bit):
            sys.exit(f"No titles came back for {c['name']}. The old list was kept.")

    ordered = [rows[k] for k in sorted(rows, key=lambda k: -popularity[k])]
    out = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "previous": old["updated"] if old else None, "countries": countries,
           "genres": genres, "titles": ordered, "added": added, "removed": removed}
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(OUT)
    print(f"Saved {len(ordered)} titles, {len(added)} added, {len(removed)} removed")


if __name__ == "__main__":
    main()
