"""Weekly refresh of prisvakt.csv: find what each allowed shop is pushing right now (front page, sale and bestseller listings,
Power's own "popular right now" list) and rotate it into the watch list, so new deals can show up without anyone adding URLs.
Same manners as the prisvakt: robots.txt, our User-Agent, a pause between requests, only shops whose terms allow it.
Rotation is slow on purpose: a product needs weeks of price history before it can be a deal, so nothing is dropped before
MIN_AGE days, nothing that moved in price lately, and nothing that is a hand-picked deal; at most MAX_SWAP changes per shop a week.
Usage: python descubrir.py"""
import csv, datetime as dt, json, re, sys, time, urllib.error
import pipeline as p
import prisvakt as v

CAP = 25        # products per shop: a small selection, never the whole catalogue (EU database right)
MAX_SWAP = 5    # new products per shop and run
MIN_AGE = 30    # days a product stays before it can be dropped
QUIET = 21      # days without a price change that make a product "stale"
SOURCES = {     # listing pages read as plain HTML, and the shape of a product URL in each shop. Outnorth lists its products only via
                #   JavaScript, so it keeps its fixed list (shops without a source are left as they are).
    "power": {"api": "https://www.power.no/api/v2/recs/home?userId=ektetilbud", "base": "https://www.power.no"},  # robots.txt allows /api/
    "zalando": {"pages": ["https://www.zalando.no/salg/", "https://www.zalando.no/herresko/", "https://www.zalando.no/damesko/"],
                "pattern": r"/[a-z0-9-]+-[a-z0-9]{9}-[a-z0-9]{3}\.html"},
    "xxl": {"pages": ["https://www.xxl.no/kampanje", "https://www.xxl.no/herre/c/9100000", "https://www.xxl.no/dame/c/9200000"],
            "pattern": r"/[a-z0-9-]+/p/\d+_\d+_Style"},
    "jula": {"pages": ["https://www.jula.no/"], "pattern": r"/catalog/[a-z0-9/-]+-\d{6}/"},
    "intersport": {"pages": ["https://www.intersport.no/"], "pattern": r"/[a-z0-9]+(?:-[a-z0-9]+){4,}(?=[\"'?#])"},
    "sport1": {"pages": ["https://www.sport1.no/"], "pattern": r"/[a-z0-9]+(?:-[a-z0-9]+){3,}-\d{5,}(?=[\"'?#])"},
    "lyko": {"pages": ["https://lyko.com/no/kampanjer", "https://lyko.com/no"],
             "pattern": r"/no/(?!info/|kampanjer|merker|kategori|mine-sider|kundeservice)[a-z0-9-]+/[a-z0-9-]+(?=[\"'?#])"},
    "kjell": {"pages": ["https://www.kjell.com/no"], "pattern": r"/no/produkter/[a-z0-9./-]+-p\d{4,}"},
}


def candidates(shop, src, robots):
    """Product URLs a shop is showing right now, in page order (sale pages first)."""
    if "api" in src:
        ids = json.loads(v.fetch(src["api"])).get("productIds", [])[:40]
        if not ids:
            return []
        time.sleep(v.PAUSE)
        items = json.loads(v.fetch(f"{src['base']}/api/v2/products?ids={','.join(map(str, ids))}&allowWebStatus8=false"))
        return [src["base"] + x["url"] for x in items if x.get("url") and x.get("stockCount", 1) > 0]
    found = []
    for page in src["pages"]:
        if not robots.can_fetch(v.UA, page):
            continue
        time.sleep(v.PAUSE)
        try:
            html = v.fetch(page).replace("\\/", "/").replace("\\u002F", "/")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            print(f"  {shop}: no se puede leer {page} ({e})")
            continue
        base = re.match(r"https://[^/]+", page)[0]
        found += [base + path for path in re.findall(src["pattern"], html)]
    return list(dict.fromkeys(found))


def plan(rows, found, info, today, keep_urls):
    """Decide one shop's list. rows: current [{url, categoria, desde}]; found: candidate URLs in order;
    info: {url: (first_seen, distinct_prices_lately)}; keep_urls: hand-picked deals. Returns (kept rows, URLs to try adding)."""
    def stale(r):
        first, moves = info.get(r["url"], (None, 0))
        since = min(filter(None, [first, dt.date.fromisoformat(r["desde"]) if r.get("desde") else None]), default=today)
        return r["url"] not in keep_urls and (today - since).days >= MIN_AGE and moves <= 1
    old = [r for r in rows if stale(r)]
    drop = old[:max(len(rows) - CAP, 0) + MAX_SWAP]  # over the cap first, then a few stale ones to make room
    kept = [r for r in rows if r not in drop]
    tracked = {r["url"] for r in rows}
    room = min(CAP - len(kept), MAX_SWAP + max(len(rows) - CAP, 0))
    return kept, [u for u in found if u not in tracked][:max(room, 0) * 3]  # spares: some candidates won't have a readable price


def main():
    today = dt.date.today()
    with open(v.LIST, encoding="utf-8-sig", newline="") as f:
        rows = [dict(r) for r in csv.DictReader(f) if (r.get("url") or "").startswith("https://")]
    info = {}
    if v.DB.exists():
        db = p.connect(v.DB)  # also turns an old daily-rows copy into runs
        first = dict(db.execute("SELECT url, MIN(day) FROM offer GROUP BY url"))
        moves = dict(db.execute("SELECT url, COUNT(DISTINCT price) FROM daily WHERE day >= ? GROUP BY url",
                                ((today - dt.timedelta(days=QUIET)).isoformat(),)))
        info = {u: (dt.date.fromisoformat(d), moves.get(u, 0)) for u, d in first.items()}
    with open(p.HERE / "chollos.csv", encoding="utf-8-sig", newline="") as f:
        keep_urls = {r["enlace"] for r in csv.DictReader(f)}
    out = []
    for shop, src in SOURCES.items():
        mine = [r for r in rows if v.shop_of(r["url"]) == shop]
        robots, why = v.robots_for(src.get("api") or src["pages"][0])
        if not robots:
            print(f"{shop}: sin cambios ({why})")
            out += mine
            continue
        try:
            found = candidates(shop, src, robots)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            print(f"::warning title=Descubrir {shop}::no se pudieron leer sus listados ({e})")
            out += mine
            continue
        kept, tries = plan(mine, found, info, today, keep_urls)
        added = []
        for url in tries:
            if len(kept) + len(added) >= CAP or len(added) >= MAX_SWAP + max(len(mine) - CAP, 0):
                break
            if not robots.can_fetch(v.UA, url):
                continue
            time.sleep(v.PAUSE)
            try:
                got = v.product_from_html(v.fetch(url))
            except (urllib.error.URLError, TimeoutError, OSError):
                continue
            if got and got["name"] and got["stock"]:  # only pages the prisvakt can read, with something to buy
                added.append({"url": url, "categoria": "", "desde": today.isoformat()})
        print(f"{shop}: {len(found)} candidatos, {len(mine) - len(kept)} fuera, {len(added)} nuevos, {len(kept) + len(added)} vigilados")
        out += kept + added
    out += [r for r in rows if v.shop_of(r["url"]) not in SOURCES]  # shops without a source keep their list as it is
    with open(v.LIST, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["url", "categoria", "desde"], lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    sys.exit(main())
