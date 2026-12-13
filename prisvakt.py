"""Prisvakt: read today's price of every product in prisvakt.csv from its own shop page (schema.org Product data)
and save one catalog per shop in feeds/<YYYY-MM-DD>/<shop>.csv (Awin columns), so pipeline.py loads it like an affiliate feed.
Polite on purpose: obeys robots.txt, identifies itself, waits between requests, and runs each shop once a day.
Only shops that allow it go in the list; Elkjøp, NetOnNet, Biltema and Komplett block bots, and XXL blocks GitHub's servers, so never add them.
Usage: python prisvakt.py"""
import csv, datetime as dt, gzip, hashlib, json, re, sqlite3, sys, time, urllib.error, urllib.request, urllib.robotparser
from html import unescape
from pathlib import Path

HERE = Path(__file__).parent
LIST, DB = HERE / "prisvakt.csv", HERE / "precios.db"
UA = "Mozilla/5.0 (compatible; EktetilbudBot/1.0; +https://ektetilbud.no/om)"
PAUSE = 5  # seconds between requests; Zalando answered 429 after ~30 requests at 2.5 s
BLOCKED = {"elkjop", "netonnet", "biltema", "komplett", "xxl"}  # XXL: 403 to GitHub's servers since 2026-12-11
COLS = ["ean", "product_name", "brand_name", "merchant_category", "merchant_image_url", "search_price", "product_price_old",
        "aw_deep_link", "in_stock", "currency", "product_GTIN", "mpn"]  # last two: the real GTIN (even one size's) and maker's code, for fotos_auto.py


def shop_of(url):
    """https://www.clasohlson.com/no/... -> clasohlson"""
    host = re.sub(r"^www\.", "", urllib.request.urlparse(url).hostname or "")
    return host.split(".")[0]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "nb-NO,nb;q=0.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read(5_000_000)
        return (gzip.decompress(body) if r.headers.get("Content-Encoding") == "gzip" else body).decode("utf-8", "replace")


def nodes(x):
    """Every dict inside a JSON-LD value (lists, @graph, nested)."""
    if isinstance(x, list):
        for v in x:
            yield from nodes(v)
    elif isinstance(x, dict):
        yield x
        for v in x.values():
            if isinstance(v, (list, dict)):
                yield from nodes(v)


def is_type(n, t):
    v = n.get("@type")
    return t in (v if isinstance(v, list) else [v])


IN_STOCK = ("InStock", "LimitedAvailability", "OnlineOnly", "InStoreOnly")


def in_stock(availability):
    """schema.org ItemAvailability -> bool. PreOrder, BackOrder, SoldOut, Discontinued... are not in stock; no value means we assume it is."""
    a = str(availability or "")
    return not a or any(k in a for k in IN_STOCK)


def product_from_html(html):
    """-> {name, brand, ean, price, old, stock} from the page's schema.org Product, or None. Only NOK prices.
    With several variants (sizes, colours) the cheapest one in stock gives the price, the group gives the name, and the EAN is left
    empty so the caller keys the product by its URL: otherwise a different size each day would split its price history."""
    found, group = [], None
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for p in (n for n in nodes(data) if is_type(n, "Product") or is_type(n, "ProductGroup")):
            group = group or (p if is_type(p, "ProductGroup") else None)
            offers = [o for o in nodes(p.get("offers") or []) if is_type(o, "Offer") or is_type(o, "AggregateOffer")]
            for o in offers:
                specs = list(nodes(o.get("priceSpecification") or []))
                strike = [s for s in specs if "StrikethroughPrice" in str(s.get("priceType", ""))]
                price = amount(o.get("price") or o.get("lowPrice") or next((s.get("price") for s in specs if s not in strike), None))  # XXL: price only in the spec
                if not price or float(price) <= 0 or (o.get("priceCurrency") or (specs[0].get("priceCurrency") if specs else None) or "NOK").upper() != "NOK":
                    continue
                old = strike[0].get("price") if strike else None
                brand = p.get("brand")
                found.append({"name": str(p.get("name") or "").strip(), "brand": brand.get("name", "") if isinstance(brand, dict) else str(brand or ""),
                        "ean": next((str(p[k]) for k in ("gtin13", "gtin", "gtin14", "gtin12", "gtin8") if p.get(k)), ""),
                        "mpn": str(p.get("mpn") or (group or {}).get("mpn") or "").strip(),
                        "price": price, "old": amount(old), "stock": in_stock(o.get("availability"))})
    if not found:
        return embedded_offer(html)
    best = min((x for x in found if x["stock"]), key=lambda x: float(x["price"]), default=None) or min(found, key=lambda x: float(x["price"]))  # "from X kr", like price sites
    if len(found) > 1:
        brand = (group or {}).get("brand")
        best = dict(best, ean="", gtin=best["ean"], name=str((group or {}).get("name") or best["name"]).strip(),
                    brand=best["brand"] or (brand.get("name", "") if isinstance(brand, dict) else str(brand or "")))
    return best


def embedded_offer(html):
    """Fallback for pages without JSON-LD that still embed a schema.org-style "offers" object in their app state (Lyko does).
    Name from og:title or <title>; a priceSpecification above the price is the store's advertised "before" price."""
    dec = json.JSONDecoder()
    for m in re.finditer(r'"offers"\s*:\s*(?=\{)', html):
        try:
            o, _ = dec.raw_decode(html, m.end())
        except ValueError:
            continue
        price = amount(o.get("price") or o.get("lowPrice")) if isinstance(o, dict) else None
        if not price or float(price) <= 0 or str(o.get("priceCurrency") or "").upper() != "NOK":
            continue
        spec = next((amount(x.get("price")) for x in nodes(o.get("priceSpecification") or [])), None)
        name = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html) or re.search(r"<title>([^<]+)</title>", html)
        return {"name": unescape(name[1]).split(" | ")[0].strip() if name else "", "brand": "", "ean": "", "mpn": "", "price": price,
                "old": spec if spec and float(spec) > float(price) else None, "stock": in_stock(o.get("availability"))}
    return None


def amount(v):
    """'1 290,-' / '1.290,00' / 1290.0 -> '1290.00' style string, or None."""
    s = re.sub(r"[^\d.,]", "", str(v or "")).strip(".,")
    if "," in s and "." in s:  # the last separator is the decimal one
        s = s.replace(".", "") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    return s.replace(",", ".") or None


def robots_for(url):
    """robots.txt of the URL's host, read with our own User-Agent (RobotFileParser.read() sends "Python-urllib", which some shops
    answer with 403 = "disallow all"). No robots.txt (404) allows everything. Returns (parser, None) or (None, reason to stay away)."""
    robots = urllib.robotparser.RobotFileParser()
    try:
        robots.parse(fetch(f"https://{urllib.request.urlparse(url).hostname}/robots.txt").splitlines())
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return None, f"robots.txt responde {e.code}"
        robots.parse([])
    except Exception as e:
        return None, f"no se puede leer robots.txt ({type(e).__name__})"
    return robots, None


def synthetic_ean(url):
    # shortcut: pages without a GTIN get a stable 14-digit id from the URL, so the same product can't be matched across shops; fine until feeds bring real EANs.
    return "98" + str(int(hashlib.sha1(url.encode()).hexdigest(), 16))[:12]


def main():
    today = dt.date.today().isoformat()
    with open(LIST, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("url") or "").startswith("https://")]
    done = set()
    if DB.exists():
        done = {s for (s,) in sqlite3.connect(DB).execute("SELECT store FROM loaded WHERE day=?", (today,))}
    by_shop = {}
    for r in rows:
        by_shop.setdefault(shop_of(r["url"]), []).append(r)
    out = HERE / "feeds" / today
    for shop, items in sorted(by_shop.items()):
        dest = out / f"{shop}.csv"
        if shop in BLOCKED or shop in done or dest.exists():
            print(f"saltado {shop}: {'bloquea bots' if shop in BLOCKED else 'ya leído hoy'}")
            continue
        robots, why = robots_for(items[0]["url"])
        if not robots:
            print(f"saltado {shop}: {why}")
            continue
        found = []
        for r in items:
            if not robots.can_fetch(UA, r["url"]):
                print(f"  robots.txt no deja leer {r['url']}")
                continue
            time.sleep(PAUSE)
            try:
                p = product_from_html(fetch(r["url"]))
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                print(f"  fallo {r['url']}: {e}", file=sys.stderr)
                if getattr(e, "code", None) in (403, 429):
                    print(f"::warning title=Prisvakt {shop}::la tienda responde {e.code}; paro esta tienda")
                    break
                continue
            if not p or not p["name"]:
                print(f"  sin precio legible: {r['url']}")
                continue
            found.append([re.sub(r"\D", "", p["ean"]) or synthetic_ean(r["url"]), p["name"], p["brand"], r.get("categoria", ""), "",
                          p["price"], p["old"] or "", r["url"], "yes" if p["stock"] else "no", "NOK",
                          re.sub(r"\D", "", p.get("gtin", p["ean"])), p["mpn"]])
        if found:
            out.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(COLS)
                w.writerows(found)
        print(f"{shop}: {len(found)} de {len(items)} precios leídos")
        if len(found) < len(items) / 2:  # shows up as a warning on the workflow run, like PriceBuddy's scrape-fail notice
            print(f"::warning title=Prisvakt {shop}::solo {len(found)} de {len(items)} precios; la tienda puede haber cambiado su web o bloquearnos")


if __name__ == "__main__":
    main()
