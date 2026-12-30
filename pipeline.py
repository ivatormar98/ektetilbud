"""Chollos Nórdicos: affiliate product feeds -> SQLite price history -> real discounts -> one static HTML page.

Usage:  python pipeline.py [feeds_dir] [out.html]        defaults: feeds/  salida/index.html   (history in precios.db)
Feeds:  feeds/<YYYY-MM-DD>/<store>.xml  (Adtraction format)  or  <store>.csv  (Awin format). One folder per day.
Run it once a day after downloading the day's feeds; already loaded (day, store) files are skipped."""
import csv, datetime as dt, hashlib, html, json, math, re, sqlite3, statistics, sys, unicodedata, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
MIN_HISTORY = 14   # days of price history needed before we judge a discount
MIN_REAL = 10      # % below the 90-day median to count as a deal
FRESH_DAYS = 3     # a hand-picked deal stays live only this many days after someone last saw it at its price (shops we can't read)
MAX_EXTEND = 30    # a deal whose price still holds after its end date is extended day by day, at most this many days
EXPIRED_DAYS = 14  # hand-picked deals stay on the page, greyed out, this many days after their end date
TOLERANCE = 1.01   # "before" price may be 1 % above the 30-day low (rounding) before we call it fake
FORPRIS = {"power", "kjell", "xxl", "proshop"}  # shops whose advertised "before" price is the legal førpris (lowest of the 30 days before
                                     #   the sale, prisopplysningsforskriften § 9a), as their own pages say (checked 2026-12-05). Lyko's is a "without combo" price.
                                     #   Proshop (owner's decision, 2026-12-14): its pages say «Ord. pris», not «laveste pris 30 dager»; recheck with 30 days of its feed (~2027-01-10).
FORPRIS_SEEN = {"proshop"}  # owner's decision 2026-12-14: automatic Proshop deals only once we saw its price before the sale
MIN_PHOTOS = 3     # an automatic deal is only published with this many photos (fotos_auto.csv); without them it waits in fotos_pendientes.csv,
                   # except affiliate catalogue deals, which go out with the catalogue's one official photo (see score())
PRESALE_DAYS = 25  # days we must have seen in the 30 days before a sale before calling its "before" price fake (allows a few missed runs)

# shortcut: column names as documented by Adtraction (XML) and Awin (CSV); check them against your first real feed.
FIELDS = {
    "xml": {"ean": "Ean", "name": "Name", "brand": "Brand", "cat": "Category", "img": "ImageUrl", "price": "Price",
            "old": "OriginalPrice", "url": "TrackingUrl", "stock": "Instock", "currency": "Currency"},
    "csv": {"ean": "ean", "name": "product_name", "brand": "brand_name", "cat": "merchant_category", "img": "merchant_image_url",
            "price": "search_price", "old": "product_price_old", "url": "aw_deep_link", "stock": "in_stock", "currency": "currency",
            "gtin": "product_GTIN", "mpn": "mpn"},
}
# Partner-ads XML (<produkter><produkt>, field list in their feedvejledning.php): read by the same .xml reader.
# Their docs say "lagerantal", the real feeds "lagerantall"; ean is optional (Dibea has none).
PARTNERADS = {"ean": "ean", "produktnavn": "name", "brand": "brand", "kategorinavn": "cat", "billedurl": "img", "nypris": "price",
              "glpris": "old", "vareurl": "url", "lagerantall": "stock", "lagerantal": "stock", "size": "size", "color": "color"}

# Store category / product name (Norwegian) -> our category. First match wins.
CATS = [(r"iphone|ipad|galaxy tab|galaxy [saz]\d|mobiltelefon|nettbrett|lesebrett|pixel \d", "Mobil og nettbrett"),
        (r"robotstøvsuger|støvsuger|mopp|dampvasker", "Rengjøring"),
        (r"smartklokke|sportsklokke|pulsklokke|aktivitetsmåler|løpesko|sykkel|ski\b", "Sport og trening"),
        (r"hodetelefon|høyttaler|lydplanke|ørepropp", "Lyd"), (r"^tv$|\btv\b|projektor", "TV"),
        (r"pc-skjerm|skjerm|tastatur|\bmus\b|pekeenhet|skriver|router|ssd|laptop", "Data"),
        (r"playstation|nintendo|konsoll|håndkontroll|lego|spill", "Gaming og leker"),
        (r"espresso|kaffe|mikser|blender|foodprosessor|kjøkken|airfryer|frityr|platetopp|ovn", "Kjøkken"),
        (r"vaskemaskin|tørketrommel|oppvask|kjøleskap|kombiskap|fryser|luftrenser", "Hvitevarer"),
        (r"jakke|sko|bukse|genser", "Klær og sko"), (r"parfyme|tannbørste|barber|hår|hud", "Helse og skjønnhet"),
        (r"julekalender", "Jul")]


# Affiliate catalogues are whole shops (Proshop ~263 000 products), so only what could become a deal we can publish goes in:
# a real EAN (Icecat finds the 3 photos by it), in stock, at least MIN_PRICE, and in our categories. prisvakt's shops are a hand-picked list: no filter.
AFFILIATE = {f["tienda"] for f in json.loads((HERE / "fuentes.json").read_text(encoding="utf-8"))}
MIN_PRICE = 200    # kr: below this a 10 % saving is pocket change, and cheap accessories are most of a big catalogue
OUR_CATS = {c for _, c in CATS} - {"Jul"}
# shortcut: words guessed for Proshop's category names (no real feed seen yet); ingest() prints the top dropped categories to tune it.
EXTRA = re.compile(r"elektr|verktøy|drill|skru|\bsag\b|slipe|kompressor|høytrykk|gressklipp|trimmer|kamera|objektiv|drone|smart|komponent|"
                   r"grafikkort|prosessor|hovedkort|harddisk|minne|bærbar|datamaskin|\bpc\b|monitor|nettverk|lagring|gaming|headset|lading|"
                   r"powerbank|telt|sovepose|ryggsekk|friluft|outdoor|trening|sport|sminke|makeup|kosmetikk|skjønnhet|velvære")
WHOLE = set()      # affiliate stores loaded without the category filter (e.g. {"proshop"} if the user wants all of it)


def wanted(r, store):
    """(keep the row?, dropped only for its category?) for an affiliate catalogue row."""
    if r["ean"].startswith("98") or not r["stock"] or r["price"] < MIN_PRICE:  # 98...: synthetic key from the URL, no EAN
        return False, False
    ok = store in WHOLE or categorize(r["cat"], r["name"]) in OUR_CATS or bool(EXTRA.search(f"{r['cat']} {r['name']}".lower()))
    return ok, not ok


STORE_NAMES = {"elkjop": "Elkjøp", "netonnet": "NetOnNet", "xxl": "XXL", "kjell": "Kjell & Company",
               "sport1": "Sport 1", "aktivvinter": "AktivVinter"}  # feed file name -> shown name; others are capitalized


def shop(slug):
    return STORE_NAMES.get(slug, slug.capitalize())


def categorize(cat, name):
    text = f"{cat} {name}".lower()
    return next((c for rx, c in CATS if re.search(rx, text)), "Annet")


def num(v):
    try:
        x = float(str(v).replace(" ", "").replace(",", "."))
        return x if math.isfinite(x) and x > 0 else None
    except ValueError:
        return None


def clean(raw):
    """Validate one feed row (feeds are third-party input). Returns a row dict or None to skip it."""
    ean = re.sub(r"\D", "", raw.get("ean") or "")
    price, name, url = num(raw.get("price")), html.unescape(raw.get("name") or "").strip()[:300], (raw.get("url") or "").strip()
    if not ean and url.startswith("https://"):  # no EAN (shop's own products): an id from the URL, as prisvakt.py does for sizes
        ean = "98" + str(int(hashlib.sha1(url.encode()).hexdigest(), 16))[:12]
    if not (8 <= len(ean) <= 14) or not price or not name or not url.startswith("https://"):
        return None
    if (raw.get("currency") or "NOK").strip().upper() != "NOK":
        return None
    old = num(raw.get("old"))
    img = (raw.get("img") or "").strip()
    gtin = re.sub(r"\D", "", raw.get("gtin") or "")
    return {"ean": ean.zfill(13), "name": name, "brand": (raw.get("brand") or "").strip()[:80], "cat": (raw.get("cat") or "").strip()[:120],
            "img": img if img.startswith("https://") else "", "price": price, "old": old if old and old > price else None, "url": url,
            "stock": (s := str(raw.get("stock", "")).strip().lower().replace("_", " ")) in {"yes", "true", "in stock", "instock", "ja"} or (s.isdigit() and int(s) > 0),
            "gtin": gtin if 8 <= len(gtin) <= 14 else "", "mpn": (raw.get("mpn") or "").strip()[:60],
            "size": html.unescape(raw.get("size") or "").strip()[:120], "color": html.unescape(raw.get("color") or "").strip()[:60]}


def read_feed(path):
    fmt = path.suffix[1:].lower()
    f2k = {v: k for k, v in FIELDS[fmt].items()}
    if fmt == "csv":
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                yield {f2k[k]: v for k, v in r.items() if k in f2k}
    else:
        f2k.update(PARTNERADS)
        for _, el in ET.iterparse(path):  # streaming: real feeds can be hundreds of MB
            if el.tag in ("product", "produkt"):
                yield {f2k[c.tag]: c.text for c in el if c.tag in f2k}
                el.clear()


OFFER = """CREATE TABLE IF NOT EXISTS offer(ean TEXT, store TEXT, day TEXT, last TEXT, price REAL, old REAL, url TEXT, stock INT,
                                          PRIMARY KEY(ean, store, day))"""


def connect(path):
    """offer holds runs: seen every day from `day` to `last` at the same price, before-price and stock (url: the latest one).
    A missed day or any change starts a new run, so the days we saw a product stay known. The temp view `daily` gives one row
    per product, store and day seen, as the table had before 2026-12-08."""
    db = sqlite3.connect(path)
    db.executescript(f"""
      CREATE TABLE IF NOT EXISTS product(ean TEXT PRIMARY KEY, name TEXT, brand TEXT, cat TEXT, img TEXT);
      {OFFER};
      CREATE TABLE IF NOT EXISTS loaded(day TEXT, store TEXT, PRIMARY KEY(day, store));""")
    cols = {c[1] for c in db.execute("PRAGMA table_info(product)")}
    # gtin, mpn: 2026-12-05 for fotos_auto.py, real GTIN (also of a size variant) and maker's code; size, color: 2026-12-23 for group()
    for c in ("gtin", "mpn", "size", "color"):
        if c not in cols:
            db.execute(f"ALTER TABLE product ADD COLUMN {c} TEXT DEFAULT ''")
    if "last" not in {c[1] for c in db.execute("PRAGMA table_info(offer)")}:
        migrate(db)
    # Proshop and Carls write lagerantall=in_stock, read as out of stock (like out_of_stock) until f38d2d6 (2026-12-09):
    # those days count as in stock only if the product was in stock again by 2026-12-10, the first day read right
    if db.execute("""UPDATE offer SET stock=1 WHERE store IN ('proshop', 'carls') AND stock=0 AND last<='2026-12-09' AND EXISTS
                     (SELECT 1 FROM offer n WHERE n.ean=offer.ean AND n.store=offer.store AND n.stock=1 AND n.day>offer.last AND n.day<='2026-12-10')""").rowcount:
        db.commit()
    # shortcut: the calendar ends in 2060; extend it then.
    db.executescript("""
      CREATE TEMP TABLE IF NOT EXISTS cal(d TEXT PRIMARY KEY);
      INSERT OR IGNORE INTO cal WITH RECURSIVE c(d) AS (SELECT '2020-01-01' UNION ALL SELECT date(d, '+1 day') FROM c WHERE d < '2060-12-31') SELECT d FROM c;
      CREATE TEMP VIEW IF NOT EXISTS daily AS SELECT o.ean, o.store, c.d AS day, o.price, o.old, o.url, o.stock
        FROM offer o CROSS JOIN cal c WHERE c.d BETWEEN o.day AND o.last;""")  # CROSS JOIN: offer first, so its primary key is used
    return db


def migrate(db):
    """One row per day (until 2026-12-08) -> runs. Stops (SystemExit) without changing anything if a single day would be lost."""
    db.executescript(f"""BEGIN;
      ALTER TABLE offer RENAME TO offer_daily;
      {OFFER};
      INSERT INTO offer
        WITH g AS (SELECT *, julianday(day) - ROW_NUMBER() OVER (PARTITION BY ean, store, price, old, stock ORDER BY day) AS run FROM offer_daily),
             u AS (SELECT *, LAST_VALUE(url) OVER (PARTITION BY ean, store, price, old, stock, run ORDER BY day
                                                   ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS lurl FROM g)
        SELECT ean, store, MIN(day), MAX(day), price, old, MAX(lurl), stock FROM u GROUP BY ean, store, price, old, stock, run;""")
    before, after = db.execute("""SELECT (SELECT COUNT(*) FROM offer_daily),
                                         (SELECT COALESCE(SUM(CAST(julianday(last) - julianday(day) AS INT) + 1), 0) FROM offer)""").fetchone()
    if before != after:
        db.rollback()
        raise SystemExit(f"::error::migración de precios.db: {before} días antes y {after} después; no se cambia nada")
    db.execute("DROP TABLE offer_daily")
    db.commit()
    db.execute("VACUUM")
    print(f"precios.db pasada a intervalos: {before} filas diarias -> {db.execute('SELECT COUNT(*) FROM offer').fetchone()[0]} filas")


def put(db, ean, store, day, price, old, url, stock):
    """Record that the store sold the product at this price on this day: extends the run of the day before if nothing changed.
    A day already recorded (a repeated line in a feed) is overwritten: the last line wins, as with the old daily rows."""
    vals, key = (price, old, int(bool(stock))), (ean, store)
    q = "SELECT day, last, price, old, stock, url FROM offer WHERE ean=? AND store=? AND "
    rm = lambda d: db.execute("DELETE FROM offer WHERE ean=? AND store=? AND day=?", (*key, d))
    add = lambda a, b, v, u: db.execute("INSERT INTO offer(ean, store, day, last, price, old, stock, url) VALUES(?,?,?,?,?,?,?,?)", (*key, a, b, *v, u))
    cur = db.execute(q + "day<=? AND last>=?", (*key, day, day)).fetchone()
    if cur:
        if cur[2:5] == vals:
            db.execute("UPDATE offer SET url=? WHERE ean=? AND store=? AND day=?", (url, *key, cur[0]))
            return
        rm(cur[0])  # split the run around this day
        if cur[0] < day:
            add(cur[0], shift(day, -1), cur[2:5], cur[5])
        if cur[1] > day:
            add(shift(day, 1), cur[1], cur[2:5], cur[5])
    start, last = day, day
    prev, nxt = db.execute(q + "last=?", (*key, shift(day, -1))).fetchone(), db.execute(q + "day=?", (*key, shift(day, 1))).fetchone()
    if prev and prev[2:5] == vals:
        start = prev[0]
        rm(prev[0])
    if nxt and nxt[2:5] == vals:
        last, url = nxt[1], nxt[5]
        rm(nxt[0])
    add(start, last, vals, url)


def ingest(db, feeds):
    added = skipped = 0
    if not Path(feeds).is_dir():
        return added, skipped
    for day_dir in sorted(p for p in Path(feeds).iterdir() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)):
        for f in sorted(day_dir.glob("*")):
            store = f.stem.lower()
            # shortcut: a re-downloaded feed for an already loaded day is ignored; delete its `loaded` row to reload it.
            if f.suffix[1:].lower() not in FIELDS or db.execute("SELECT 1 FROM loaded WHERE day=? AND store=?", (day_dir.name, store)).fetchone():
                continue
            rows, out, cats = 0, 0, {}
            try:  # one broken feed (cut-off XML, bad encoding) must not stop the other stores
                for raw in read_feed(f):
                    r = clean(raw)
                    if not r:
                        skipped += 1
                        continue
                    if store in AFFILIATE:
                        keep, by_cat = wanted(r, store)
                        if not keep:
                            out += 1
                            if by_cat:
                                cats[r["cat"]] = cats.get(r["cat"], 0) + 1
                            continue
                    db.execute("""INSERT INTO product(ean, name, brand, cat, img, gtin, mpn, size, color) VALUES(:ean,:name,:brand,:cat,:img,:gtin,:mpn,:size,:color)
                                  ON CONFLICT(ean) DO UPDATE SET name=excluded.name, brand=excluded.brand, cat=excluded.cat,
                                  img=COALESCE(NULLIF(excluded.img,''), img), gtin=COALESCE(NULLIF(excluded.gtin,''), gtin),
                                  mpn=COALESCE(NULLIF(excluded.mpn,''), mpn), size=COALESCE(NULLIF(excluded.size,''), size),
                                  color=COALESCE(NULLIF(excluded.color,''), color)""", r)
                    put(db, r["ean"], store, day_dir.name, r["price"], r["old"], r["url"], r["stock"])
                    rows += 1
            except (ET.ParseError, csv.Error, UnicodeDecodeError) as e:
                db.rollback()  # drop this file's half-loaded rows; earlier files are already committed
                print(f"FALLO {day_dir.name}/{f.name}: {type(e).__name__} {e}", file=sys.stderr)
                continue
            if store in AFFILIATE:  # a notice, so the counts show on the run's page without opening the log
                top = ", ".join(f"{c or '(sin categoría)'} {n}" for c, n in sorted(cats.items(), key=lambda x: -x[1])[:8])
                print(f"::notice title=Filtro {store} {day_dir.name}::entran {rows} de {rows + out}; fuera por categoría, las que más: {top or 'ninguna'}")
            if not rows and not out:  # e.g. an HTML error page saved as .csv: don't mark the day loaded, so a fixed file can still go in
                print(f"AVISO {day_dir.name}/{f.name}: ninguna fila válida, no se marca como cargado", file=sys.stderr)
                continue
            added += rows
            db.execute("INSERT INTO loaded VALUES(?,?)", (day_dir.name, store))
            db.commit()
    return added, skipped


def shift(day, n):
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def presale_low(db, ean, store, day, need=PRESALE_DAYS):
    """Lowest price the store charged in the 30 days before the current sale started (the legal "førpris"), or None if we saw fewer than `need` of them."""
    start = day
    for d, old in db.execute("SELECT day, old FROM daily WHERE ean=? AND store=? AND day<=? ORDER BY day DESC", (ean, store, day)):
        if old is None:
            break
        start = d
    low, days = db.execute("SELECT MIN(price), COUNT(DISTINCT day) FROM daily WHERE ean=? AND store=? AND day>=? AND day<?",
                           (ean, store, shift(start, -30), start)).fetchone()
    return low if days >= need and days else None  # a few days of history can't stand in for the legal 30-day low


RECORD_SPAN = 30  # days of our own prices before "lowest we have seen" means something


def record_since(series, price):
    """First day of our price log if today's price is the lowest in all of it and the log spans RECORD_SPAN days, else None."""
    if not series or (dt.date.fromisoformat(series[-1][0]) - dt.date.fromisoformat(series[0][0])).days < RECORD_SPAN:
        return None
    return series[0][0] if price <= min(v for _, v in series) else None


def temp(pct, save, stores):
    return round(pct * 3 + math.log2(1 + max(save, 0) / 10) * 9 + min(stores, 30))


def first_per_url(rows):
    seen = set()
    return [r for r in rows if not (r["url"] in seen or seen.add(r["url"]))]


# Colour words that end a product name ("- Black", "(mørkeblå)"). Only used to tell variants of one model apart.
COLOR = (r"(?:\w*(?:svart|hvit|blå|grønn|grå|rød|gul|lilla|rosa|oransje|brun|beige|sølv|gull|oliven)|sort|black|white|blue|green|red|gr[ea]y|pink|purple|"
         r"orange|yellow|silver|gold|brown|navy|champagne|cream|ivory|graphite|titanium|midnight|starlight|lavender|mint|teal|turquoise|burgundy|"
         r"olive|khaki|charcoal|blush|coral|violet|bronze|copper|sand|rust|pantone)")


def variant(name, color=""):
    """(model, colour, size) from a product name: 'JBL Flip 7 (svart)' -> ('JBL Flip 7', 'Svart', ''). color: the feed's own field, if any."""
    size = ""
    if m := re.search(r"[\s,-]+(?:størrelse|str\.)\s+(\S+)$", name, re.I):
        name, size = name[:m.start()], m[1]
    m = re.search(r"^(.+)(?:,\s+|\s+-\s+|\s*\()([^,()]+?)\)?$", name)
    if not m or not (slugify(m[2]) == slugify(color) or (re.search(rf"\b{COLOR}\b", m[2], re.I) and len(m[2].split()) <= 4 and not re.search(r"\d|edition|utgave", m[2], re.I))):
        m = re.search(rf"^(.+\S)(?<!plus)\s+({COLOR}(?:/{COLOR})*)$", name, re.I)  # no separator: "Deebot T90 EU Black"; "80 Plus Gold" is no colour
    model, label = (m[1] + ")" * (m[1].count("(") - m[1].count(")")), m[2]) if m else (name, color)
    return model.strip(), label.title() if label.isupper() else label[:1].upper() + label[1:], size


def size_order(s):
    """34(XS), 36(S)... by number; S, M, XL, 3XL by letter."""
    if m := re.search(r"(?<![\dX,.])\d+(?:[.,]\d+)?(?![\dX])", s, re.I):
        return 0, float(m[0].replace(",", ".")), s
    m = re.search(r"(\d?)(X*)(S|M|L)", s, re.I)
    return (1, {"S": -1, "M": 0, "L": 1}[m[3].upper()] * (1 + int(m[1] or len(m[2]))), s) if m else (2, 0, s)


def group(deals):
    """One card per product and shop: the best-ranked colour or size leads, the others go in its "more", each still a full deal."""
    cards = {}
    for d in deals:
        model, d["color"], size = variant(d["name"], d.get("color") or "")
        d["sizes"] = d.get("sizes") or ([size] if size else [])
        lead = cards.setdefault((d["store"], bool(d.get("expired")), bool(d["color"]), slugify(model)), d)  # a deal without a colour would have no button to reach it
        if lead is not d:
            lead["model"] = model
            lead.setdefault("more", []).append(d)
    return list(cards.values())


def score(db, day=None, photos=None):
    """photos: {product url: [image urls]}; automatic deals with fewer than MIN_PHOTOS go to data["held"] instead of the page."""
    day = day or db.execute("SELECT MAX(last) FROM offer").fetchone()[0] or dt.date.today().isoformat()  # empty db: empty page
    # shortcut: loads 90 days of daily best prices into memory; fine up to ~100k products, move to SQL window functions beyond that.
    hist = {}
    for ean, d, best in db.execute("""SELECT ean, day, MIN(price) FROM daily WHERE stock=1 AND day>=? AND day<?
                                      GROUP BY ean, day ORDER BY day""", (shift(day, -90), day)):
        hist.setdefault(ean, []).append((d, best))
    today = {}
    for row in db.execute("""SELECT o.ean, o.store, o.price, o.old, o.url, p.name, p.brand, p.cat, p.img, p.gtin, p.mpn, p.size, p.color
                             FROM offer o JOIN product p USING(ean) WHERE o.day<=? AND o.last>=? AND o.stock=1 ORDER BY o.price""", (day, day)):
        today.setdefault(row[0], []).append(dict(zip(["ean", "store", "price", "old", "url", "name", "brand", "cat", "img", "gtin", "mpn", "size", "color"], row)))
    sizes = {}  # (store, product page) -> [(price, size)] in stock today
    for o in (o for offers in today.values() for o in offers):
        sizes.setdefault((o["store"], o["url"]), []).extend((o["price"], s.strip()) for s in (o["size"] or "").split("|") if slugify(s) not in {"", "onesize", "one-size"})

    deals, fakes, held, no_history = [], [], [], 0
    checks = {}  # (store, product page) -> 0 can't tell yet, 1 the advertised "before" price holds, 2 it is too high; for /januarsalg
    nonstop = {}  # same keys -> on sale every day we saw it, for at least MIN_HISTORY days (every size of the page)
    for ean, offers in today.items():
        best, past = offers[0], hist.get(ean, [])
        for o in offers:  # check every advertised "before" price against the store's own 30-day low
            if o["old"]:
                low = presale_low(db, ean, o["store"], day)
                claimed = round((o["old"] - o["price"]) / o["old"] * 100)
                if claimed >= MIN_REAL and STORE_PAGES.get(o["store"], ("", "", ""))[2] != "combo":  # Lyko's crossed-out price is no førpris
                    k = o["store"], o["url"]  # clothing catalogues list every size apart: count the page once
                    checks[k] = max(checks.get(k, 0), 0 if not low else 2 if o["old"] > low * TOLERANCE else 1)
                    days, on_sale = db.execute("SELECT COUNT(*), COUNT(old) FROM daily WHERE ean=? AND store=? AND day<=?", (ean, o["store"], day)).fetchone()
                    nonstop[k] = nonstop.get(k, True) and on_sale == days >= MIN_HISTORY
                if low and claimed >= MIN_REAL and o["old"] > low * TOLERANCE:
                    fakes.append({"name": o["name"], "img": o["img"], "cat": categorize(o["cat"], o["name"]), "store": shop(o["store"]), "price": o["price"], "old": o["old"],
                                  "claimed": claimed, "low": low, "real": round((low - o["price"]) / low * 100), "url": o["url"], "color": o["color"]})
        claimed = round((best["old"] - best["price"]) / best["old"] * 100) if best["old"] else None
        no_history += len(past) < MIN_HISTORY
        ref = statistics.median(v for _, v in past) if len(past) >= MIN_HISTORY else None
        low30 = min((v for d, v in past if d >= shift(day, -30)), default=0)  # back after a month out of stock: no 30-day low, not a deal
        forpris = False
        if not ref or round((ref - best["price"]) / ref * 100) < MIN_REAL or best["price"] > low30:
            # no history (or the sale itself fills it): trust the store's legal førpris, unless a lower price we saw before the sale contradicts it
            ok = best["store"] in FORPRIS and claimed is not None and claimed >= MIN_REAL
            seen = presale_low(db, ean, best["store"], day, need=1) if ok else None  # only when it matters: big catalogues
            # FORPRIS_SEEN: a shop we don't fully trust yet needs a pre-sale price we saw ourselves, not just its word
            trusted = best["old"] <= seen * TOLERANCE if seen is not None else best["store"] not in FORPRIS_SEEN
            if not (ok and trusted):
                continue
            ref, forpris = best["old"], True
        real = round((ref - best["price"]) / ref * 100)
        imgs = (photos or {}).get(best["url"], [])
        if len(imgs) < MIN_PHOTOS:
            held.append({"url": best["url"], "name": best["name"], "store": shop(best["store"]), "real": real, "brand": best["brand"],
                         "ean": best["gtin"] or ("" if ean.startswith("98") else ean), "mpn": best["mpn"]})  # 98...: synthetic key, not a GTIN
            if not (best["store"] in AFFILIATE and best["img"]):
                continue
            # user's decision 2026-12-11: an affiliate catalogue deal goes out with the catalogue's official photo, shown from the
            # store's own URL as Partner-ads asks (never saved or cached); it stays in `held` so fotos_auto.py can still find 3
            imgs = [best["img"]]
        deals.append({"name": best["name"], "brand": best["brand"], "cat": categorize(best["cat"], best["name"]), "img": imgs[0], "imgs": imgs,
                      "price": best["price"], "store": shop(best["store"]), "url": best["url"], "real": real, "ref": round(ref),
                      "forpris": forpris, "aff": urllib.parse.urlparse(best["url"]).hostname.removeprefix("www.").split(".")[0] != best["store"],
                      "claimed": claimed, "stores": [[shop(o["store"]), o["price"]] for o in offers], "color": best["color"],
                      "sizes": sorted({s for price, s in sizes[best["store"], best["url"]] if price <= best["price"]}, key=size_order),
                      "hist": [v for _, v in past[-60:]] + [best["price"]], "t": temp(real, ref - best["price"], len(offers)),
                      "series": [list(r) for r in db.execute("""SELECT day, MIN(price) FROM daily WHERE ean=? AND stock=1 AND day>? AND day<=?
                                                                 GROUP BY day ORDER BY day""", (ean, shift(day, -365), day))]})
        deals[-1]["since"] = record_since(deals[-1]["series"], best["price"])
        # validFrom in the JSON-LD: first day of this shop's current run at today's price (series is the min over all shops)
        deals[-1]["from"] = db.execute("""SELECT MIN(day) FROM daily WHERE ean=?1 AND store=?2 AND day<=?3 AND day>COALESCE((SELECT MAX(day) FROM daily
                                          WHERE ean=?1 AND store=?2 AND day<?3 AND (ROUND(price)<>ROUND(?4) OR stock=0)), '')""",
                                       (ean, best["store"], day, best["price"])).fetchone()[0]
    deals.sort(key=lambda x: -x["t"])
    fakes.sort(key=lambda x: x["real"] - x["claimed"])
    # clothing catalogues (AktivVinter, Carls) list every size as its own EAN on the same product page: one card per page,
    # the best-ranked one, since the lists are sorted above
    deals, fakes, held = (first_per_url(rows) for rows in (deals, fakes, held))
    stores = sorted({shop(o["store"]) for offers in today.values() for o in offers})
    sales = {}  # shop -> [can't tell yet, holds, too high]
    for (store, _), verdict in checks.items():
        sales.setdefault(shop(store), [0, 0, 0])[verdict] += 1
    always = {}  # shop -> pages on sale since we first saw them; also counted in `sales`
    for (store, _), yes in nonstop.items():
        always[shop(store)] = always.get(shop(store), 0) + yes
    return {"day": day, "deals": deals, "fakes": fakes, "held": held, "products": len(today), "stores": stores, "no_history": no_history, "sales": sales, "always": always}


EDITOR_COLS = ["fecha", "producto", "tienda", "enlace", "precio", "minimo_30d", "precio_normal", "precio_antes",
               "categoria", "imagen", "afiliado", "hasta", "minimo_antes_oferta", "imagenes", "nota", "tester", "omtaler"]
MIN_TESTS, MIN_REVIEWS = 2, 50   # below this the score would say more than the data does
PRIOR_STARS, PRIOR_WEIGHT = 4.2, 20  # few reviews pull the stars towards a typical product instead of inflating them


def rating(raw):
    """Ektetilbud-score from chollos.csv's tester ("Tek.no|5/6|https://...;...") and omtaler ("4.6|1230|Komplett|https://...").
    Level A: >=2 numeric tests (60 %) + buyers (40 %) if there are enough reviews; B: buyers only; C: None. Returns (rating, problems)."""
    tests, problems = [], []
    for item in filter(None, (x.strip() for x in (raw.get("tester") or "").split(";"))):
        parts = [x.strip() for x in item.split("|")]
        m = re.fullmatch(r"(\d+(?:[.,]\d+)?)/(\d+(?:[.,]\d+)?)", parts[1]) if len(parts) == 3 else None
        s, top = (num(m[1]), num(m[2])) if m else (None, None)
        if not (m and parts[0] and top and s is not None and 0 <= s <= top and parts[2].startswith("https://")):
            problems.append(f"test no válido (medio|nota/máximo|https://...): {item}")
            continue
        tests.append({"src": parts[0][:40], "score": f"{s:g}/{top:g}", "url": parts[2], "ten": s / top * 10})
    buyers, b = None, [x.strip() for x in (raw.get("omtaler") or "").split("|")]
    if b != [""]:
        stars, n = num(b[0]), num(b[1]) if len(b) > 1 else None
        url = b[3] if len(b) > 3 else ""
        if not (stars is not None and 0 <= stars <= 5 and n and n == int(n) and len(b) > 2 and b[2] and (not url or url.startswith("https://"))):
            problems.append(f"omtaler no válido (estrellas|número|tienda|https://... opcional): {raw.get('omtaler')}")
        elif n >= MIN_REVIEWS:
            buyers = {"stars": stars, "n": int(n), "src": b[2][:40], "url": url,
                      "ten": (n * stars + PRIOR_WEIGHT * PRIOR_STARS) / (n + PRIOR_WEIGHT) * 2}
    if len(tests) < MIN_TESTS:
        tests = []
    if not tests and not buyers:
        return None, problems
    expert = sum(t["ten"] for t in tests) / len(tests) if tests else None
    score = (0.6 * expert + 0.4 * buyers["ten"] if buyers else expert) if tests else None  # level B shows only the stars, no score
    return {"score": round(score, 1) if score is not None else None, "expert": round(expert, 1) if expert is not None else None,
            "tests": [[t["src"], t["score"], t["url"]] for t in tests],
            "buyers": buyers and {k: buyers[k] for k in ("stars", "n", "src", "url")}}, problems


def editor_images(raw):
    """Photos for the sheet's carousel: https URLs, or files under salida/img/ (e.g. sonos-beam/1.webp). Returns (urls, missing)."""
    urls, missing = [], []
    items = [raw.get("imagen") or ""] + (raw.get("imagenes") or "").split("|")
    for item in filter(None, (x.strip() for x in items)):
        if item.startswith("https://"):
            urls.append(item)
        elif ".." not in item and re.fullmatch(r"[\w-]+(/[\w.-]+)*\.(webp|jpe?g|png|avif)", item, re.I) and (HERE / "salida" / "img" / item).is_file():
            urls.append("/img/" + item)
        else:
            missing.append(item)
    return urls, missing


def editor_entry(raw):
    """Judge one hand-picked deal from chollos.csv with the feed engine's rules. Raises ValueError with the reason if unusable."""
    g = lambda k: (raw.get(k) or "").strip()
    try:
        day = dt.date.fromisoformat(g("fecha"))
        until = dt.date.fromisoformat(g("hasta")) if g("hasta") else day + dt.timedelta(days=2)
    except ValueError:
        raise ValueError("fecha y hasta tienen que ser AAAA-MM-DD")
    name, store, url = g("producto")[:300], g("tienda")[:60], g("enlace")
    price, low = num(g("precio")), num(g("minimo_30d"))
    if not (name and store and url.startswith("https://") and price and low):
        raise ValueError("faltan producto, tienda, enlace https://, precio o minimo_30d")
    normal = num(g("precio_normal")) or low
    old = num(g("precio_antes"))
    old = old if old and old > price else None
    presale = num(g("minimo_antes_oferta"))  # the legal førpris: lowest price in the 30 days before the sale started
    cats = {c for _, c in CATS} | {"Annet"}
    real = round((normal - price) / normal * 100)
    claimed = round((old - price) / old * 100) if old else None
    e = {"day": day, "until": until, "name": name, "store": store, "url": url, "price": price, "low": low, "ref": round(normal),
         "old": old, "real": real, "claimed": claimed, "cat": g("categoria") if g("categoria") in cats else categorize("", name),
         "aff": g("afiliado").lower() in {"si", "sí", "ja", "yes", "1"}, "note": g("nota")[:280],
         "deal": price <= low and real >= MIN_REAL,
         "presale": presale, "fake": bool(old and presale and claimed >= MIN_REAL and old > presale * TOLERANCE)}
    e["imgs"], e["missing"] = editor_images(raw)
    e["rating"], e["rating_problems"] = rating(raw)
    e["img"] = e["imgs"][0] if e["imgs"] else ""
    first = next((u for u in e["imgs"] if u.startswith("/img/")), "")
    if not (e["deal"] or e["fake"]):
        raise ValueError(f"no es un chollo: {price:g} kr frente a un mínimo de 30 días de {low:g} kr y un precio normal de {normal:g} kr "
                         f"(rebaja real {real} %, hace falta {MIN_REAL} %), y el precio anterior que anuncia la tienda no es falso")
    return e


def seen_prices(path, today):
    """Our own price log (precios_vistos.csv: fecha,producto,tienda,precio) -> {(product, store): {day: lowest price}}, last 365 days."""
    log = {}
    if not Path(path).exists():
        return log
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            price, day = num(r.get("precio")), (r.get("fecha") or "").strip()
            try:
                ok = price and dt.date.fromisoformat(day) <= today and (today - dt.date.fromisoformat(day)).days <= 365
            except ValueError:
                continue
            if ok:
                points = log.setdefault(((r.get("producto") or "").strip().lower(), (r.get("tienda") or "").strip().lower()), {})
                points[day] = min(price, points.get(day, price))
    return log


def latest_checks(path):
    """seguimiento.csv (fecha,producto,tienda,precio,stock) -> {(product, store): (day, price, in stock)}, the latest check of each deal."""
    out = {}
    if not Path(path).exists():
        return out
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            try:
                day, price = dt.date.fromisoformat(r["fecha"]), num(r["precio"])
            except (ValueError, KeyError):
                continue
            key = ((r.get("producto") or "").strip().lower(), (r.get("tienda") or "").strip().lower())
            if price and (key not in out or day >= out[key][0]):
                out[key] = (day, price, (r.get("stock") or "").strip().lower() == "yes")
    return out


def follow(e, check, today):
    """Move a hand-picked deal's end date with its latest daily check: end it the day before its price went up or it sold out,
    and extend it a day at a time while the price holds (at most MAX_EXTEND days past `hasta`)."""
    if not check or check[0] < e["day"]:
        return e["until"]
    day, price, stock = check
    if not stock or price > e["price"] * TOLERANCE:
        return min(e["until"], day - dt.timedelta(days=1))
    if day >= e["until"] and (today - day).days <= 2:  # a fresh check: a check from a week ago says nothing about today
        return min(day + dt.timedelta(days=1), e["until"] + dt.timedelta(days=MAX_EXTEND))
    return e["until"]


def fresh_until(e, seen):
    """A deal is only as good as its last sighting: end it FRESH_DAYS after the last day its price was seen (the day it was added,
    seguimiento.py's daily check, or a price logged with precio.py). Elkjøp and NetOnNet block bots, so there only precio.py keeps a deal alive."""
    days = [e["day"]] + [d for d, v in ((dt.date.fromisoformat(k), v) for k, v in seen.items()) if d >= e["day"] and v <= e["price"] * TOLERANCE]
    return min(e["until"], max(days) + dt.timedelta(days=FRESH_DAYS))


def editor(path, today, log_path=None):
    """Hand-picked deals from chollos.csv that are live today or ended in the last EXPIRED_DAYS (flagged "expired"), live fake discounts, and rejected lines."""
    deals, fakes, errors = [], [], []
    if not Path(path).exists():
        return deals, fakes, errors
    log = seen_prices(log_path or Path(path).with_name("precios_vistos.csv"), today)
    checks = latest_checks(Path(path).with_name("seguimiento.csv"))
    with open(path, encoding="utf-8-sig", newline="") as f:
        for n, raw in enumerate(csv.DictReader(f), start=2):
            try:
                e = editor_entry(raw)
            except ValueError as x:
                errors.append(f"línea {n}: {x}")
                continue
            if e["missing"]:
                errors.append(f"línea {n}: imagen no encontrada en salida/img/: {', '.join(e['missing'])}")
            errors += [f"línea {n}: {x}" for x in e["rating_problems"]]
            key = (e["name"].lower(), e["store"].lower())
            planned = e["until"]
            e["until"] = fresh_until(dict(e, until=follow(e, checks.get(key), today)), log.get(key, {}))
            # last day someone (seguimiento.py, precio.py or the editor) saw it at its price: shown as "sjekket ..."
            checked = max([e["day"]] + [d for d in map(dt.date.fromisoformat, log.get(key, {})) if d <= today and log[key][d.isoformat()] <= e["price"] * TOLERANCE])
            if e["day"] > today or today > e["until"] + dt.timedelta(days=EXPIRED_DAYS):
                continue
            expired = today > e["until"]  # shown greyed out for a while, so visitors see the site's track record instead of an empty page
            if e["deal"]:
                deals.append({k: e[k] for k in ("name", "cat", "img", "imgs", "note", "price", "store", "url", "real", "ref", "claimed", "low", "aff", "rating")}
                             | {"brand": "", "editor": True, "stores": [[e["store"], e["price"]]], "hist": [], "expired": expired, "until": e["until"].isoformat(),
                                "planned": planned.isoformat(), "checked": checked.isoformat(), "from": e["day"].isoformat(),
                                "series": sorted({**log.get((e["name"].lower(), e["store"].lower()), {}), e["day"].isoformat(): e["price"]}.items()),
                                "t": temp(e["real"], e["ref"] - e["price"], 1)})
                deals[-1]["since"] = record_since(deals[-1]["series"], e["price"])
            if e["fake"] and not expired:
                fakes.append({"name": e["name"], "img": e["img"], "cat": e["cat"], "store": e["store"], "price": e["price"], "old": e["old"],
                              "claimed": e["claimed"], "low": e["presale"], "real": round((e["presale"] - e["price"]) / e["presale"] * 100), "url": e["url"]})
    return deals, fakes, errors


SITE = "https://ektetilbud.no"
PAGES = ["/", "/falske-tilbud", "/januarsalg", "/black-friday", "/om", "/personvern"]  # the hand-written pages, for the sitemap


def slugify(text):
    s = text.lower().replace("æ", "ae").replace("ø", "o").replace("å", "a")
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", s)).strip("-")


def slug(d):
    """Same slug as app.js: the deal page /tilbud/<slug> and the sheet's #<slug>."""
    return slugify(f"{d['name']}-{d['store']}")[:90]


# The shops prisvakt reads (XXL left 2026-12-13: it answers 403 to GitHub's servers, even for robots.txt): page slug -> (shown name, host in prisvakt.csv, how its crossed-out price works).
# "forpris": checked on its own product pages to be the legal førpris (FORPRIS); "combo": Lyko's is the price without Combo Deal.
STORE_PAGES = {"power": ("Power", "power.no", "forpris"), "kjell": ("Kjell & Company", "kjell.com", "forpris"),
               "zalando": ("Zalando", "zalando.no", ""), "intersport": ("Intersport", "intersport.no", ""), "sport-1": ("Sport 1", "sport1.no", ""),
               "jula": ("Jula", "jula.no", ""), "outnorth": ("Outnorth", "outnorth.com", ""), "lyko": ("Lyko", "lyko.com", "combo")}
STORE_RULE = {
    "forpris": "Den overstrøkne prisen på produktsidene er butikkens førpris: den laveste prisen de siste 30 dagene før salget, slik loven krever. "
               "Vi bruker den direkte. En vare som er minst 10 % under førprisen, kan bli et ekte tilbud fra første dag, med mindre vi har sett en lavere pris før kampanjen.",
    "combo": "Den overstrøkne prisen hos Lyko er ofte prisen uten «Combo Deal», ikke førprisen. Vi regner derfor bare ut fra prisene vi har sett selv.",
    "": "Vi har ennå ikke sett nok nedsatte varer her til å vite sikkert hvordan butikken viser førprisen. Inntil da regner vi bare ut fra prisene vi har sett selv."}
NAV = ('<div class="links"><a href="/#tilbud">Dagens tilbud</a><a href="/januarsalg">Januarsalg</a><a href="/falske-tilbud">Rabattguide</a>'
       '<a href="/om">Om tjenesten</a></div>')
FOOT = '<nav aria-label="Bunnmeny"><a href="/butikker">Butikker</a><a href="/falske-tilbud">Rabattguide</a><a href="/om">Om tjenesten</a><a href="/personvern">Personvern</a></nav>'


def side_page(path, title, desc, kicker, h1, lead, body, index=True):
    """A plain generated page in the look of the hand-written ones (side.css); title, desc, kicker, h1 and lead are escaped here."""
    e = html.escape
    return f"""<!doctype html>
<html lang="nb">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<script src="/tema.js"></script>
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'self' https://ivatormar.goatcounter.com; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' https: data:; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>{e(title)} – Ektetilbud</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}{path}">
{'' if index else '<meta name="robots" content="noindex">'}
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Ektetilbud">
<meta property="og:locale" content="nb_NO">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{SITE}{path}">
<meta property="og:image" content="{SITE}/og.png">
<link rel="stylesheet" href="/fonts.css">
<script data-goatcounter="https://ivatormar.goatcounter.com/count" async src="/count.js"></script>
<link rel="stylesheet" href="/side.css">
</head>
<body>
<header class="hero">
  <div class="wrap">
    <nav aria-label="Hovedmeny">
      <a class="logo" href="/"><span class="mini" aria-hidden="true"></span>Ektetilbud</a>
      {NAV}
    </nav>
    <div class="intro">
      <p class="kicker">{e(kicker)}</p>
      <h1>{e(h1)}</h1>
      <p class="lead">{e(lead)}</p>
    </div>
  </div>
</header>
<main class="wrap">
<article class="deal">
{body}
</article>
</main>
<footer>
  <div class="wrap">
    <p>Ektetilbud viser bare tilbud som faktisk er billigere enn vanlig.</p>
    {FOOT}
  </div>
</footer>
</body>
</html>
"""


def followed(path):
    """prisvakt.csv -> {store page slug: number of product URLs we read there}."""
    out = {}
    if Path(path).exists():
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                host = (urllib.parse.urlparse(r.get("url") or "").hostname or "").removeprefix("www.")
                k = next((k for k, v in STORE_PAGES.items() if v[1] == host), None)
                if k:
                    out[k] = out.get(k, 0) + 1
    return out


def deal_li(o):
    return f'<li><a href="/tilbud/{slug(o)}">{html.escape(o["name"])}</a> – {kr(o["price"])} hos {html.escape(o["store"])} (−{o["real"]} %)</li>'


def fake_li(f, where=""):
    return (f"<li>{html.escape(f['name'])}{where}: butikken sier −{f['claimed']} % fra {kr(f['old'])}, men den laveste prisen de 30 dagene før salget var {kr(f['low'])}. "
            f"Ekte rabatt: {f['real']} %.</li>")


def sales_section(data, live):
    """Today's part of /januarsalg: per shop, how many advertised discounts we can check and how many "before" prices hold.
    Counts, not percentages: we follow a few products per shop, not all of them."""
    e, sales, always = html.escape, data.get("sales") or {}, data.get("always") or {}
    unknown, holds, high = (sum(c[i] for c in sales.values()) for i in range(3))
    total, judged = unknown + holds + high, holds + high
    n = lambda x: f"{x:,}".replace(",", "\u00a0")
    if not total:
        intro = f"I dag er ingen av varene vi følger satt ned med minst {MIN_REAL} %."
    else:
        intro = f"I dag er <strong>{n(total)}</strong> av varene vi følger satt ned med minst {MIN_REAL} %. "
        intro += (f"Vi har nok prishistorikk til å kontrollere <strong>{n(judged)}</strong> av dem: førprisen stemmer på {n(holds)} og er for høy på {n(high)}." if judged else
                  "Vi kan ennå ikke si om førprisen stemmer på dem. Tallene fylles ut etter hvert som nye salg starter.")
    body = f'<section class="deal" id="i-dag">\n<h2>Stemmer førprisene i dag?</h2>\n<p>{intro}</p>\n'
    if total:
        rows = "".join(f"<tr><td>{e(s)}</td><td>{n(sum(c))}</td><td>{n(c[1])}</td><td>{n(c[2])}</td><td>{n(c[0])}</td><td>{n(always.get(s, 0))}</td></tr>"
                       for s, c in sorted(sales.items(), key=lambda x: (-sum(x[1]), x[0])))
        body += ('<table class="hist sales"><thead><tr><th scope="col">Butikk</th><th scope="col">Satt ned</th><th scope="col">Stemmer</th>'
                 f'<th scope="col">For høy</th><th scope="col">Vet ikke ennå</th><th scope="col">Alltid satt ned</th></tr></thead><tbody>{rows}</tbody></table>\n')
    if fakes := [f for f in data.get("fakes") or [] if f["store"] != STORE_PAGES["lyko"][0]][:5]:
        body += f"""<h3>Førpriser som er for høye</h3>\n<ul class="more">{"".join(fake_li(f, f" hos {e(f['store'])}") for f in fakes)}</ul>\n"""
    if live:
        body += f'<h3>Ekte tilbud akkurat nå</h3>\n<ul class="more">{"".join(deal_li(d) for d in live[:5])}</ul>\n<p><a href="/#tilbud">Se alle dagens tilbud</a></p>\n'
    return body + (f'<p class="small">Oppdatert {dt.date.fromisoformat(data["day"]):%d.%m.%Y}. «Stemmer» betyr at den overstrøkne prisen ikke er høyere enn den laveste prisen vi så hos '
                   f'butikken de 30 dagene før salget. «Vet ikke ennå» betyr at vi har sett prisen færre enn {PRESALE_DAYS} av de 30 dagene, eller at et menneske ikke har kontrollert funnet ennå. '
                   f'«Alltid satt ned» er varer butikken har vist som nedsatt hver dag vi har sett dem, i minst {MIN_HISTORY} dager. De er også med i de andre tallene, og det betyr ikke i seg selv at førprisen er feil. '
                   'Tallene gjelder bare varene vi følger, ikke hele utvalget. Lyko er ikke med, fordi den overstrøkne prisen der ofte er prisen uten «Combo Deal». '
                   '<a href="/om">Slik regner vi</a>.</p>\n</section>')


def store_page(key, deals, fakes, n):
    """/butikk/<key>: how the shop shows discounts, its live deals and fake discounts. Indexed only when it has any, so no thin pages."""
    e, (name, host, rule) = html.escape, STORE_PAGES[key]
    body = f"<h2>Slik viser {e(name)} rabatter</h2>\n<p>{e(STORE_RULE[rule])}</p>\n"
    body += f"<h2>Ekte tilbud hos {e(name)} nå</h2>\n" + (f'<ul class="more">{"".join(deal_li(o) for o in deals)}</ul>\n' if deals else
             f'<p>Ingen akkurat nå. Prisene hos {e(name)} er ikke lavere enn vanlig på de varene vi følger. <a href="/#tilbud">Se alle dagens tilbud</a>.</p>\n')
    if fakes:
        body += (f'<h2>Rabatter som ikke er ekte hos {e(name)}</h2>\n<ul class="more">'
                 + "".join(fake_li(f) for f in fakes)
                 + '</ul>\n<p class="small">Tallene er prisene vi har registrert selv. <a href="/falske-tilbud">Slik avslører du falske tilbud</a>.</p>\n')
    body += (f"<h2>Hva vi følger hos {e(name)}</h2>\n<p>Vi leser prisen på {n or 'noen'} utvalgte produkter på {e(host)} én gang om dagen, fra butikkens egne produktsider. "
             f'Vi følger reglene i robots.txt og henter ikke bilder eller beskrivelser. <a href="/om">Slik regner vi</a> · <a href="/butikker">Alle butikker</a>.</p>')
    lead = f"Vi sjekker prisene hos {name} hver dag og viser bare tilbud som faktisk er billigere enn vanlig."
    return side_page(f"/butikk/{key}", f"{name} tilbud: ekte rabatter i dag", f"Ekte tilbud hos {name} i dag, sjekket mot prishistorikken og førprisen. "
                     f"Slik viser {name} rabatter, og hvilke rabatter som ikke er ekte.", "Butikk", f"Tilbud hos {name}", lead, body, index=bool(deals or fakes))


def stores_page(live, fakes, counts):
    """/butikker: the shops we follow, with today's counts."""
    e, rows = html.escape, []
    for k, (name, host, rule) in STORE_PAGES.items():
        nd, nf = sum(d["store"] == name for d in live), sum(f["store"] == name for f in fakes)
        rows.append(f'<tr><td><a href="/butikk/{k}">{e(name)}</a></td><td>{nd}</td><td>{nf}</td><td>{"Førpris" if rule == "forpris" else "Egne priser"}</td></tr>')
    body = ('<p>Dette er butikkene der vi leser prisene selv hver dag. «Førpris» betyr at vi har sjekket at den overstrøkne prisen er den lovpålagte førprisen; '
            'ellers regner vi bare ut fra prisene vi har registrert.</p>\n<table class="hist"><thead><tr><th scope="col">Butikk</th><th scope="col">Ekte tilbud</th>'
            '<th scope="col">Falske rabatter</th><th scope="col">Vi regner fra</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table>\n'
            '<p class="small">Falske rabatter teller bare funn vi har kontrollert for hånd. Elkjøp, NetOnNet, Biltema, Komplett og XXL stenger ute automatiske besøk. Tilbud derfra sjekker vi for hånd.</p>')
    return side_page("/butikker", "Butikkene vi sjekker", "Norske nettbutikker der Ektetilbud sjekker prisene hver dag: ekte tilbud og falske rabatter per butikk.",
                     "Butikker", "Butikkene vi sjekker hver dag", "Hvor mange ekte tilbud og bekreftede falske rabatter vi har hos hver butikk i dag.", body)


def rss(title, link, live, now):
    e = html.escape
    items = "".join(f"""  <item><title>{e(f"{d['name']} – {kr(d['price'])} hos {d['store']} (−{d['real']} %)")}</title><link>{SITE}/tilbud/{slug(d)}</link>
    <guid isPermaLink="false">{slug(d)}-{round(d['price'])}</guid><description>{e(f"{ref_text(d)}. Nå {d['real']} % billigere.")}</description><pubDate>{now}</pubDate></item>\n""" for d in live)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>{e(title)}</title><link>{link}</link><description>Bare tilbud som faktisk er billigere</description><language>nb</language>
{items}</channel></rss>
"""


def kr(n):
    return f"{round(n):,}".replace(",", "\u00a0") + " kr"


def ref_text(d):
    return ("Vanlig pris" if d.get("editor") else "Førpris" if d.get("forpris") else "Median 90 d.") + " " + kr(d["ref"])


def price_rows(series, n=10):
    """The last n price changes, newest first: [(day, price)] from the deal's daily series."""
    rows = [(day, price) for i, (day, price) in enumerate(series) if i == 0 or round(price) != round(series[i - 1][1])]
    return rows[::-1][:n]


def deal_page(d, day, others=()):
    """One static page per deal: something Google, AI answers and a Reddit link preview can read (the sheet lives behind a #hash).
    others: live deals to link to (same category first), so no deal page is a dead end."""
    e, url, img = html.escape, f"{SITE}/tilbud/{slug(d)}", d.get("img") or ""
    img = SITE + img if img.startswith("/") else img
    ad = d.get("aff") if d.get("editor") else d.get("aff") is not False
    until = dt.date.fromisoformat(d["until"]).strftime("%d.%m.%Y") if d.get("until") else ""
    if d.get("expired"):
        title, status = f"{d['name']} – tilbudet er over", f"Tilbudet gikk ut {until}. Da kostet det {kr(d['price'])} hos {d['store']}. Prisen kan ha endret seg siden."
    else:
        title = f"{d['name']} – {kr(d['price'])} hos {d['store']} (−{d['real']} %)"
        status = f"{kr(d['price'])} hos {d['store']}, {d['real']} % under {ref_text(d)[0].lower() + ref_text(d)[1:]}. Sjekket {dt.date.fromisoformat(d.get('checked') or day).strftime('%d.%m.%Y')}."
    desc = status if len(status) <= 160 else status[:157] + "…"
    ld = {"@context": "https://schema.org", "@type": "Product", "name": d["name"], "image": [SITE + i if i.startswith("/") else i for i in d.get("imgs") or [d.get("img")] if i]}
    if d.get("brand"):
        ld["brand"] = {"@type": "Brand", "name": d["brand"]}
    # no shippingDetails, return policy, review or rating: we don't sell anything and have none of those facts.
    # An expired page (noindex) gets no offer at all: we don't know today's price or stock, so OutOfStock would be a guess.
    if not d.get("expired"):
        ld["description"] = f"{d['name']}: {status}"
        # live deals are in stock: prisvakt reads in-stock offers only, and a hand-picked deal ends when seguimiento.py sees it sold out
        ld["offers"] = {"@type": "Offer", "price": round(d["price"]), "priceCurrency": "NOK", "url": d["url"], "availability": "https://schema.org/InStock",
                        "seller": {"@type": "Organization", "name": d["store"]}}
        if d.get("from"):  # hand-picked: the day it was added; automatic: the day this shop's price fell to today's
            ld["offers"]["validFrom"] = d["from"]
        if d.get("until"):
            ld["offers"]["priceValidUntil"] = d["until"]
    ld = json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c")
    go = "" if d.get("expired") else (f'<p><a class="btn" href="{e(d["url"])}" rel="{"sponsored noopener" if ad else "noopener"}">Gå til {e(d["store"])}</a></p>'
                                      + ('<p class="ad">Reklamelenke</p>' if ad else ""))
    note = f'<p><b>Redaksjonen:</b> {e(d["note"])}</p>' if d.get("note") and not d.get("expired") and d.get("planned", "9") >= day else ""
    low = d.get("low") if d.get("editor") else min((d.get("hist") or [d["price"]])[-31:])
    facts = [("Pris nå" if not d.get("expired") else "Pris da", kr(d["price"])), (ref_text(d).rsplit(" ", 2)[0], kr(d["ref"]))]
    if low:
        facts.append(("Laveste pris 30 dager", kr(low)))
    score = (d.get("rating") or {}).get("score")
    if score is not None:
        facts.append(("Ektetilbud-score", f"{score:.1f}".replace(".", ",") + "/10"))
    if d.get("since") and not d.get("expired"):
        facts.append(("Prisnivå", f"Laveste pris vi har sett siden {dt.date.fromisoformat(d['since']).strftime('%d.%m.%Y')}"))
    facts = '<dl class="facts">' + "".join(f"<dt>{e(k)}</dt><dd>{v}</dd>" for k, v in facts) + "</dl>"
    others_at = sorted(d.get("stores") or [], key=lambda x: x[1])
    stores = ('<h2>Pris i andre butikker</h2><table class="hist"><thead><tr><th scope="col">Butikk</th><th scope="col">Pris i dag</th></tr></thead><tbody>'
              + "".join(f"<tr><td>{e(s)}</td><td>{kr(pp)}</td></tr>" for s, pp in others_at)
              + '</tbody></table><p class="small">Samme vare (samme strekkode) i butikkene vi følger.</p>') if len(others_at) > 1 and not d.get("expired") else ""
    sk = next((k for k, v in STORE_PAGES.items() if v[0] == d["store"]), None)
    shop_link = f' · <a href="/butikk/{sk}">Flere tilbud hos {e(d["store"])}</a>' if sk else ""
    rows = price_rows(d.get("series") or [])
    hist = (f'<h2>Prishistorikk hos {e(d["store"])}</h2><table class="hist"><thead><tr><th scope="col">Dato</th><th scope="col">Pris</th></tr></thead><tbody>'
            + "".join(f"<tr><td>{dt.date.fromisoformat(dd).strftime('%d.%m.%Y')}</td><td>{kr(pp)}</td></tr>" for dd, pp in rows)
            + '</tbody></table><p class="small">Prisendringer vi har sett selv, nyeste først.</p>') if len(rows) > 1 else ""
    more = sorted((o for o in others if slug(o) != slug(d)), key=lambda o: o["cat"] != d["cat"])[:3]
    more = ('<h2>Flere ekte tilbud</h2><ul class="more">' + "".join(f'<li><a href="/tilbud/{slug(o)}">{e(o["name"])}</a> – {kr(o["price"])} hos {e(o["store"])} (−{o["real"]} %)</li>' for o in more)
            + "</ul>") if more else ""
    return f"""<!doctype html>
<html lang="nb">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<script src="/tema.js"></script>
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'self' https://ivatormar.goatcounter.com; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' https: data:; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>{e(title)} | Ektetilbud</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="Ektetilbud" href="/feed.xml">
<meta property="og:type" content="product">
<meta property="og:site_name" content="Ektetilbud">
<meta property="og:locale" content="nb_NO">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{e(img or SITE + '/og.png')}">
<meta name="twitter:card" content="summary_large_image">
{'<meta name="robots" content="noindex">' if d.get("expired") else ""}
<script type="application/ld+json">{ld}</script>
<link rel="stylesheet" href="/fonts.css">
<script data-goatcounter="https://ivatormar.goatcounter.com/count" async src="/count.js"></script>
<link rel="stylesheet" href="/side.css">
</head>
<body>
<header class="hero">
  <div class="wrap">
    <nav aria-label="Hovedmeny">
      <a class="logo" href="/"><span class="mini" aria-hidden="true"></span>Ektetilbud</a>
      <div class="links"><a href="/#tilbud">Dagens tilbud</a><a href="/januarsalg">Januarsalg</a><a href="/falske-tilbud">Rabattguide</a><a href="/om">Om tjenesten</a></div>
    </nav>
    <div class="intro">
      <p class="kicker">{e(d["cat"])}</p>
      <h1>{e(d["name"])}</h1>
      <p class="lead">{e(status)}</p>
    </div>
  </div>
</header>
<main class="wrap">
<article class="deal">
  {f'<img class="deal-img" src="{e(d["img"])}" alt="{e(d["name"])}" width="560" height="420">' if d.get("img") else ""}
  {facts}
  {note}
  <p>{"Valgt for hånd og sjekket hver dag" if d.get("editor") else "Funnet i de daglige prisene"}: minst 10 % under {"vanlig pris" if d.get("editor") else "førprisen" if d.get("forpris") else "medianen de siste 90 dagene"}, og ikke dyrere enn den laveste prisen de siste 30 dagene. <a href="/om">Slik regner vi</a>.</p>
  {go}
  {stores}
  {hist}
  <p><a href="/#{slug(d)}">Se prisgrafen på forsiden</a>{shop_link}</p>
  {more}
</article>
</main>
<footer>
  <div class="wrap">
    <p>Ektetilbud viser bare tilbud som faktisk er billigere enn vanlig.</p>
    <nav aria-label="Bunnmeny"><a href="/butikker">Butikker</a><a href="/falske-tilbud">Rabattguide</a><a href="/om">Om tjenesten</a><a href="/personvern">Personvern</a></nav>
  </div>
</footer>
</body>
</html>
"""


def gone_page(name, live):
    """What /tilbud/<slug> shows once the deal has left the site: name is the old page's <h1>, already escaped."""
    e = html.escape
    more = "".join(f'<li><a href="/tilbud/{slug(o)}">{e(o["name"])}</a> – {kr(o["price"])} hos {e(o["store"])} (−{o["real"]} %)</li>' for o in live[:5])
    return f"""<!doctype html>
<html lang="nb">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<script src="/tema.js"></script>
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'self' https://ivatormar.goatcounter.com; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' https: data:; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>{name} – tilbudet er over | Ektetilbud</title>
<meta name="robots" content="noindex">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/fonts.css">
<script data-goatcounter="https://ivatormar.goatcounter.com/count" async src="/count.js"></script>
<link rel="stylesheet" href="/side.css">
</head>
<body>
<header class="hero">
  <div class="wrap">
    <nav aria-label="Hovedmeny">
      <a class="logo" href="/"><span class="mini" aria-hidden="true"></span>Ektetilbud</a>
      <div class="links"><a href="/#tilbud">Dagens tilbud</a><a href="/januarsalg">Januarsalg</a><a href="/falske-tilbud">Rabattguide</a><a href="/om">Om tjenesten</a></div>
    </nav>
    <div class="intro">
      <p class="kicker">Tilbudet er over</p>
      <h1>{name}</h1>
      <p class="lead">Dette tilbudet er ikke lenger på Ektetilbud. Prisen har gått opp, varen er utsolgt eller kampanjen er slutt.</p>
    </div>
  </div>
</header>
<main class="wrap">
<article class="deal">
  {f'<h2>Ekte tilbud nå</h2><ul class="more">{more}</ul>' if more else ""}
  <p><a class="btn" href="/#tilbud">Se dagens tilbud</a></p>
</article>
</main>
<footer>
  <div class="wrap">
    <p>Ektetilbud viser bare tilbud som faktisk er billigere enn vanlig.</p>
    <nav aria-label="Bunnmeny"><a href="/butikker">Butikker</a><a href="/falske-tilbud">Rabattguide</a><a href="/om">Om tjenesten</a><a href="/personvern">Personvern</a></nav>
  </div>
</footer>
</body>
</html>
"""


def site_files(data, root, log=None, prisvakt=None):
    """salida/tilbud/<slug>.html for every deal on the page, sitemap.xml (live deals only) and feed.xml (RSS of live deals).
    log: CSV (slug,name) of every deal page ever made, kept in git because CI starts with an empty salida/tilbud;
    deals that left get a gone_page there, so shared links don't end in a 404."""
    root, day = Path(root), data["day"]
    pages = root / "tilbud"
    pages.mkdir(exist_ok=True)
    live = [d for d in data["deals"] if not d.get("expired")]
    known = {}
    if log and Path(log).exists():
        with open(log, encoding="utf-8", newline="") as f:
            known = {r["slug"]: r["name"] for r in csv.DictReader(f)}
    every = [v for d in data["deals"] for v in [d, *d.get("more", [])]]  # each colour keeps its own page; the lists show one per product
    known |= {slug(d): d["name"] for d in every}
    for s, name in known.items():
        if s not in {slug(d) for d in every}:
            (pages / f"{s}.html").write_text(gone_page(html.escape(name), live), encoding="utf-8")
    if log:
        with open(log, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["slug", "name"])
            w.writerows(sorted(known.items()))
    for d in every:
        (pages / f"{slug(d)}.html").write_text(deal_page(d, day, live), encoding="utf-8")
    fakes = data.get("fakes") or []
    counts = followed(prisvakt or HERE / "prisvakt.csv")
    (root / "butikk").mkdir(exist_ok=True)
    indexed = []
    for k, (name, _, _) in STORE_PAGES.items():
        sd, sf = [d for d in live if d["store"] == name], [f for f in fakes if f["store"] == name]
        (root / "butikk" / f"{k}.html").write_text(store_page(k, sd, sf, counts.get(k)), encoding="utf-8")
        if sd or sf:
            indexed.append(k)
    (root / "butikker.html").write_text(stores_page(live, fakes, counts), encoding="utf-8")
    sale = (HERE / "januarsalg.html").read_text(encoding="utf-8")
    (root / "januarsalg.html").write_text(sale.replace("{{DAG}}", day).replace("{{SALG}}", sales_section(data, live)), encoding="utf-8")
    urls = ([(SITE + p, day if p in {"/", "/januarsalg"} else None) for p in PAGES] + [(f"{SITE}/butikker", day)] + [(f"{SITE}/butikk/{k}", day) for k in indexed]
            + [(f"{SITE}/tilbud/{slug(d)}", d.get("checked") or day) for d in every if not d.get("expired")])
    (root / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "".join(f"  <url><loc>{u}</loc>{f'<lastmod>{m}</lastmod>' if m else ''}</url>\n" for u, m in urls) + "</urlset>\n", encoding="utf-8")
    now = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(6)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    (root / "feed.xml").write_text(rss("Ektetilbud", f"{SITE}/", live, now), encoding="utf-8")
    (root / "feed").mkdir(exist_ok=True)
    for c in [c for _, c in CATS] + ["Annet"]:  # one feed per category, empty ones too, so a subscribed URL never 404s
        (root / "feed" / f"{slugify(c)}.xml").write_text(rss(f"Ektetilbud – {c}", f"{SITE}/", [d for d in live if d["cat"] == c], now), encoding="utf-8")


# Shops whose deals link straight to the product, without "Reklamelenke", while Partner-ads' click links are down
# (Proshop, 2026-12-19 to 2026-12-24: klikbanner.php answered an empty page). Empty when all is well.
DIRECT = set()


def shop_page(url):
    """The shop's own product URL behind a Partner-ads click link (same page whatever the order of its parameters)."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query) if "partner-ads.com" in url else {}
    return q["htmlurl"][0] if q.get("htmlurl") else url


def direct(d):
    """Swap a Partner-ads click link of a DIRECT store for the shop's own product URL (used only in what the site shows)."""
    if d.get("store") in DIRECT and shop_page(d["url"]) != d["url"]:
        d["url"], d["aff"] = shop_page(d["url"]), False


def review_fakes(data, reviewed):
    """Owner's decision 2026-12-29: an automatic fake discount names a shop in public, so it waits until a person has checked it.
    Keeps in data["fakes"] the ones with ok=si in `reviewed` (falsos_revisados.csv: url,old,low,ok,fecha) and returns those nobody has looked at yet.
    The verdict covers one claim: another "before" price or another low is checked again. ok=no: checked and wrong, never shown."""
    key = lambda f: (shop_page(f["url"]), num(f["old"]), num(f["low"]))
    with open(reviewed, encoding="utf-8-sig", newline="") as f:
        verdict = {key(r): (r["ok"] or "").strip().lower() for r in csv.DictReader(f)}
    shown = [f for f in data["fakes"] if verdict.get(key(f)) in {"si", "sí"}]
    for f in data["fakes"]:
        count = data["sales"].get(f["store"])
        if f not in shown and count and count[2]:  # /januarsalg must not count it as "too high" either
            count[2] -= 1
            count[0] += 1
    waiting = [f for f in data["fakes"] if verdict.get(key(f)) not in {"si", "sí", "no"}]  # a blank or mistyped ok keeps waiting
    data["fakes"] = shown
    return waiting


def build(data, out):
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")  # nothing in the data can close the <script> block
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    v = hashlib.sha256((HERE / "salida" / "app.js").read_bytes()).hexdigest()[:8]  # new app.js -> new URL, so no stale cached copy
    page = (HERE / "plantilla.html").read_text(encoding="utf-8").replace('src="/app.js"', f'src="/app.js?v={v}"')
    out.write_text(page.replace("/*DATA*/null", blob), encoding="utf-8")


def main():
    feeds = sys.argv[1] if len(sys.argv) > 1 else HERE / "feeds"
    out = sys.argv[2] if len(sys.argv) > 2 else HERE / "salida" / "index.html"
    db = connect(HERE / "precios.db")
    added, skipped = ingest(db, feeds)
    with open(HERE / "fotos_auto.csv", encoding="utf-8-sig", newline="") as f:
        photos = {r["url"]: editor_images({"imagenes": r["imagenes"]})[0] for r in csv.DictReader(f)}
    data = score(db, photos=photos)
    picked, picked_fakes, errors = editor(HERE / "chollos.csv", dt.date.today())
    # a product that is also a live hand-picked deal shows up once, as the hand-picked one; an expired one hides nothing
    hand = {shop_page(d["url"]) for d in picked if not d.get("expired")}
    data["deals"], data["held"] = ([d for d in data[k] if shop_page(d["url"]) not in hand] for k in ("deals", "held"))
    with open(HERE / "fotos_pendientes.csv", "w", encoding="utf-8", newline="") as f:  # deals that wait for photos: what to look for next
        w = csv.DictWriter(f, fieldnames=["url", "name", "store", "real", "ean", "brand", "mpn"], lineterminator="\n")
        w.writeheader()
        w.writerows(data["held"])
    waiting = review_fakes(data, HERE / "falsos_revisados.csv")
    with open(HERE / "falsos_pendientes.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["store", "name", "price", "old", "low", "claimed", "real", "url"], extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(dict(x, url=shop_page(x["url"])) for x in waiting)
    data["deals"] = sorted(picked + data["deals"], key=lambda x: -x["t"])
    data["fakes"] = picked_fakes + data["fakes"]
    for d in data["deals"] + data["fakes"]:
        direct(d)
    data["deals"], data["fakes"] = group(data["deals"]), group(data["fakes"])
    for e in errors:
        print(f"chollos.csv {e}")
    build(data, out)
    site_files(data, Path(out).parent, HERE / "tilbud_sider.csv")
    print(f"cargadas {added} filas nuevas ({skipped} descartadas por inválidas) | día {data['day']}: {data['products']} productos en "
          f"{len(data['stores'])} tiendas -> {len(data['deals'])} chollos reales, {len(data['fakes'])} descuentos falsos, "
          f"{data['no_history']} sin historial suficiente, {len(data['held'])} sin 3 fotos, {len(waiting)} falsos por revisar | a mano: {len(picked)} chollos, {len(picked_fakes)} falsos | {out}")


if __name__ == "__main__":
    main()
