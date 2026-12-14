"""Daily check of the hand-picked deals in chollos.csv: today's price and stock, read from the deal's own page with the
prisvakt's rules (only shops that allow it, robots.txt, our User-Agent, a pause between requests, once a day).
Writes seguimiento.csv (fecha,producto,tienda,precio,stock) and adds today's price to precios_vistos.csv for the sheet's chart.
pipeline.editor() then ends a deal early if its price went up or it sold out, and extends it while the price holds.
Shops with an affiliate feed (feeds/<today>/<shop>.*) are read from the feed instead: Proshop's pages sit behind Cloudflare.
Elkjøp, NetOnNet and the other blocked shops are never read: their deals still end on their `hasta` date.
Usage: python seguimiento.py"""
import csv, datetime as dt, sys, time, urllib.error, urllib.parse
from pathlib import Path
import pipeline as p
import prisvakt as v
from precio import LOG, log_price

TRACK = p.HERE / "seguimiento.csv"


def shop_url(link):
    """The shop's own page behind a Partner-ads deep link (never open our own affiliate link: it would count as a click)."""
    return urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("htmlurl", [link])[0]


def from_feed(folder, shop, need):
    """Rows for the URLs in `need` from the shop's affiliate feed in `folder` (feeds/<day>/<shop>.*), keyed by the shop's own URL:
    how we follow a shop whose pages sit behind a bot wall (Proshop's Cloudflare). None if the shop has no feed today or it is broken."""
    out, files = {}, list(Path(folder).glob(f"{shop}.*"))
    for f in files:
        try:
            for raw in p.read_feed(f):
                if (r := p.clean(raw)) and shop_url(r["url"]) in need:
                    out[shop_url(r["url"])] = r
        except (p.ET.ParseError, csv.Error, UnicodeDecodeError, KeyError) as e:
            print(f"::warning title=Seguimiento::catálogo {f.name} ilegible: {e}")
            return None
    return out if files else None


def due(rows, today, checked):
    """Deals to look at today: started, not past their end date plus the longest possible extension, not checked yet today."""
    out = []
    for r in rows:
        try:
            day = dt.date.fromisoformat(r["fecha"])
            until = dt.date.fromisoformat(r["hasta"]) if r.get("hasta") else day + dt.timedelta(days=2)
        except (ValueError, KeyError):
            continue
        key = (r["producto"].strip(), r["tienda"].strip())
        if day <= today <= until + dt.timedelta(days=p.MAX_EXTEND) and key not in checked and (r.get("enlace") or "").startswith("https://"):
            out.append(r)
    return out


def main():
    today = dt.date.today()
    with open(p.HERE / "chollos.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    checked = set()
    if TRACK.exists():
        with open(TRACK, encoding="utf-8-sig", newline="") as f:
            checked = {(r["producto"], r["tienda"]) for r in csv.DictReader(f) if r["fecha"] == today.isoformat()}
    robots, feeds = {}, {}
    todo = due(rows, today, checked)
    need = {shop_url(r["enlace"]) for r in todo}
    new = TRACK.exists() is False
    with open(TRACK, "a", encoding="utf-8", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        if new:
            w.writerow(["fecha", "producto", "tienda", "precio", "stock"])
        for r in todo:
            url = shop_url(r["enlace"])
            shop = v.shop_of(url)
            if shop not in feeds:
                feeds[shop] = from_feed(p.HERE / "feeds" / today.isoformat(), shop, need)
            got = feeds[shop].get(url) if feeds[shop] is not None else None
            if feeds[shop] is not None and not got:  # gone from today's feed: no longer sold, the deal ends
                got = {"price": r["precio"], "stock": False}
            if not got and shop in v.BLOCKED:
                print(f"sin comprobar (la tienda bloquea bots): {r['producto'][:50]}")
                continue
            if not got:
                if shop not in robots:
                    robots[shop] = v.robots_for(url)
                parser, why = robots[shop]
                if not parser or not parser.can_fetch(v.UA, url):
                    print(f"sin comprobar ({why or 'robots.txt no lo permite'}): {r['producto'][:50]}")
                    continue
                time.sleep(v.PAUSE)
                try:
                    got = v.product_from_html(v.fetch(url))
                except (urllib.error.URLError, TimeoutError, OSError) as e:
                    print(f"::warning title=Seguimiento::{r['producto'][:50]}: {e}")
                    continue
            if not got:
                print(f"::warning title=Seguimiento::{r['producto'][:50]}: la página no da un precio legible")
                continue
            price = float(got["price"])
            w.writerow([today.isoformat(), r["producto"].strip(), r["tienda"].strip(), f"{price:g}", "yes" if got["stock"] else "no"])
            if got["stock"]:
                log_price(LOG, today.isoformat(), r["producto"].strip(), r["tienda"].strip(), price)
            print(f"{r['producto'][:50]}: {price:g} kr ({'på lager' if got['stock'] else 'utsolgt'}), chollo a {r['precio']} kr")


if __name__ == "__main__":
    sys.exit(main())
