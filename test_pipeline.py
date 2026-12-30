"""Self-check for pipeline.py: python test_pipeline.py  (no test framework needed)"""
import contextlib, csv, datetime as dt, io, json, tempfile, xml.etree.ElementTree as ET
from pathlib import Path
import pipeline as p

COLS = list(p.FIELDS["csv"].values())


def write_day(root, day, rows):
    d = Path(root) / day
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "tienda.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for ean, price, old in rows:  # ean, name, brand, cat, img, price, old, url, stock, currency
            w.writerow([ean, f"Producto {ean[-1]}", "Marca", "TV", "https://img/x.jpg", price, old or "", f"https://shop/{ean}", "1", "NOK"])


def test_end_to_end():
    A, B = "7000000000017", "7000000000024"
    start = dt.date(2026, 10, 1)
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(40):
            # A: 1000 kr, raised to 1250 on day 20, "discounted" back to 1000 (before 1250) on days 38-39 -> fake
            a = (1000, None) if i < 20 else (1250, None) if i < 38 else (1000, 1250)
            # B: 2000 kr for 39 days, then 1500 (before 2000) on the last day -> real 25 % deal, honest "before"
            b = (2000, None) if i < 39 else (1500, 2000)
            write_day(tmp, (start + dt.timedelta(days=i)).isoformat(), [(A, *a), (B, *b), ("12", 10, None)])
        db = p.connect(":memory:")
        added, skipped = p.ingest(db, tmp)
        assert (added, skipped) == (80, 40), (added, skipped)
        assert p.ingest(db, tmp) == (0, 0), "second run must skip loaded days"
        r = p.score(db)
        assert r["deals"] == [] and [h["name"] for h in r["held"]] == ["Producto 4"], "without 3 photos the deal waits"
        r = p.score(db, photos={f"https://shop/{B}": ["/img/a.webp", "/img/b.webp", "/img/c.webp"]})
        assert [d["name"] for d in r["deals"]] == ["Producto 4"], r["deals"]
        assert r["deals"][0]["imgs"][0] == r["deals"][0]["img"] == "/img/a.webp" and r["deals"][0]["aff"] and not r["deals"][0]["forpris"]
        assert r["deals"][0]["real"] == 25 and r["deals"][0]["claimed"] == 25
        assert r["deals"][0]["from"] == "2026-11-09", "validFrom: the first day of the shop's run at today's price"
        assert [(f["name"], f["claimed"], f["low"], f["real"]) for f in r["fakes"]] == [("Producto 7", 20, 1000, 0)], r["fakes"]
        assert list(r["sales"].values()) == [[0, 1, 1]], r["sales"]  # A's "before" price is too high, B's holds


def test_sales_counts():
    db = p.connect(":memory:")
    def add(ean, store, page, old):  # one day seen, on sale: too little history to judge
        db.execute("INSERT INTO product(ean, name, brand, cat, img) VALUES(?,?,'','TV','')", (ean, f"P{ean}"))
        p.put(db, ean, store, "2026-12-26", 900, old, f"https://{store}.no/{page}", True)
    add("1", "carls", "jakke", 1500); add("2", "carls", "jakke", 1500)  # two sizes on one page: counted once
    add("3", "power", "tv", 950)      # 5 % off: not counted
    add("4", "lyko", "krem", 1500)    # crossed-out price without Combo Deal: not a førpris
    r = p.score(db)
    assert r["sales"] == {"Carls": [1, 0, 0]}, r["sales"]
    assert "Vi kan ennå ikke si" in p.sales_section(r, []) and "<td>Carls</td><td>1</td><td>0</td><td>0</td><td>1</td><td>0</td>" in p.sales_section(r, [])
    assert "<table" not in p.sales_section({"day": "2026-12-26"}, [])


def test_always_on_sale():
    def always(first_old, days=p.MIN_HISTORY, sizes=1):
        db = p.connect(":memory:")
        for ean in map(str, range(sizes)):
            db.execute("INSERT INTO product(ean, name, brand, cat, img) VALUES(?,'P','','TV','')", (ean,))
            for i in range(days):  # the last size is the only one that starts without a before price
                p.put(db, ean, "carls", p.shift("2026-12-01", i), 900, 1500 if i or int(ean) < sizes - 1 else first_old, "https://carls.no/a", True)
        r = p.score(db)
        assert r["sales"] == {"Carls": [1, 0, 0]}, r["sales"]
        return r["always"]["Carls"]
    assert always(1500) == 1 and always(1500, sizes=2) == 1
    assert always(None) == 0, "one day at full price"
    assert always(None, sizes=2) == 0, "one size of the page was at full price"
    assert always(1500, days=p.MIN_HISTORY - 1) == 0, "seen too few days"
    assert "<td>1</td><td>7</td></tr>" in p.sales_section({"day": "2026-12-26", "sales": {"Carls": [1, 0, 0]}, "always": {"Carls": 7}}, [])


def test_fakes_wait_for_review():
    fake = lambda n, old=1500: {"name": n, "store": "Zalando", "url": f"https://www.partner-ads.com/no/klikbanner.php?bannerid=1&htmlurl=https://z.no/{n}", "old": old, "low": 950.0}
    data = {"fakes": [fake("ja"), fake("nei"), fake("ny"), fake("ja2", 1600), fake("tom")], "sales": {"Zalando": [3, 2, 5]}}
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "r.csv"
        f.write_text("url,old,low,ok,fecha\nhttps://z.no/ja,1500,950,si,\nhttps://z.no/nei,1500.0,950.0,no,\nhttps://z.no/ja2,1500,950,si,\nhttps://z.no/tom,1500,950,,\n", encoding="utf-8")
        waiting = p.review_fakes(data, f)
    assert [x["name"] for x in data["fakes"]] == ["ja"]
    assert [x["name"] for x in waiting] == ["ny", "ja2", "tom"], "ja2: approved with another before price; tom: blank ok"
    assert data["sales"] == {"Zalando": [7, 2, 1]}


def test_clean_rejects_bad_rows():
    ok = {"ean": "7000000000017", "name": "X", "price": "1 299,00", "url": "https://a", "currency": "NOK", "stock": "yes"}
    assert p.clean(ok)["price"] == 1299
    for bad in ({"ean": "12"}, {"price": "0"}, {"url": "javascript:alert(1)"}, {"currency": "SEK"}, {"name": ""}):
        assert p.clean({**ok, **bad}) is None, bad
    assert p.clean({**ok, "old": "999"})["old"] is None, "a 'before' price below the price is ignored"
    assert p.clean({**ok, "img": "http://insecure"})["img"] == ""
    assert p.clean({**ok, "stock": "in_stock"})["stock"] and not p.clean({**ok, "stock": "out_of_stock"})["stock"], "Proshop/Carls write in_stock"


def test_build_keeps_data_inside_script():
    import json
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "i.html"
        p.build({"name": "</script><script>alert(1)</script>"}, out)
        html = out.read_text(encoding="utf-8")
        assert "alert(1)</script>" not in html, "data must not be able to close the script block"
        blob = html.split('id="data">')[1].split("</script>")[0]
        assert json.loads(blob)["name"].startswith("</script>"), "data must round-trip intact"


def test_editor_deals():
    import datetime as dt
    rows = [
        # real deal: 20 % below normal, at the 30-day low; store claims −50 % from an inflated price -> deal + fake
        ["2026-12-01", "Robotstøvsuger X", "Elkjøp", "https://e.no/x", "800", "800", "1000", "1600", "", "", "si", "", "1000"],
        # not cheaper than the 30-day low, honest claim -> rejected
        ["2026-12-01", "Kaffemaskin Y", "Power", "https://p.no/y", "900", "850", "1000", "", "", "", "", ""],
        # only a fake claim (price equals the low, nothing to save) -> fake only
        ["2026-12-01", "Hodetelefon Z", "Komplett", "https://k.no/z", "500", "500", "", "800", "", "", "", "", "500"],
        # claimed before-price but no pre-sale low known -> deal with a warning, never called fake
        ["2026-12-01", "Nettbrett W", "Komplett", "https://k.no/w", "1890", "1890", "2570", "3790", "", "", "", ""],
        # expired
        ["2026-11-01", "Gammel", "Power", "https://p.no/g", "500", "800", "", "", "", "", "", ""],
        # bad link
        ["2026-12-01", "Uten lenke", "Power", "http://p.no", "500", "800", "", "", "", "", "", ""],
        # ended four days ago, with an inflated claim -> still listed, greyed out, and no longer flagged as fake
        ["2026-11-20", "Utløpt Q", "Power", "https://p.no/q", "800", "800", "1000", "1600", "", "", "", "2026-11-28", "1000"],
    ]
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "c.csv"
        with open(f, "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h); w.writerow(p.EDITOR_COLS); w.writerows(rows)
        deals, fakes, errors = p.editor(f, dt.date(2026, 12, 2))
    assert [d["name"] for d in deals] == ["Robotstøvsuger X", "Nettbrett W", "Utløpt Q"], deals
    assert [d["expired"] for d in deals] == [False, False, True] and deals[2]["until"] == "2026-11-23"  # never seen again after the 20th
    d = deals[0]
    assert d["real"] == 20 and d["claimed"] == 50 and d["aff"] and d["editor"] and d["cat"] == "Rengjøring"
    assert sorted(x["name"] for x in fakes) == ["Hodetelefon Z", "Robotstøvsuger X"], fakes
    assert len(errors) == 2 and "línea 3" in errors[0] and "línea 7" in errors[1], errors


def test_editor_images():
    folder = p.HERE / "salida" / "img" / "_test"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "1.webp").write_bytes(b"x")
    try:
        urls, missing = p.editor_images({"imagen": "", "imagenes": "_test/1.webp | https://cdn.example/a.jpg | _test/nope.webp | _test/../../pipeline.py | ../x.png"})
        assert urls == ["/img/_test/1.webp", "https://cdn.example/a.jpg"], urls
        assert missing == ["_test/nope.webp", "_test/../../pipeline.py", "../x.png"], missing
    finally:
        (folder / "1.webp").unlink(); folder.rmdir()


def test_price_log_series():
    import datetime as dt
    with tempfile.TemporaryDirectory() as tmp:
        c, log = Path(tmp) / "chollos.csv", Path(tmp) / "precios_vistos.csv"
        with open(c, "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h); w.writerow(p.EDITOR_COLS)
            w.writerow(["2026-12-01", "Lydplanke X", "Elkjøp", "https://e.no/x", "3490", "3490", "4990"] + [""] * 8)
        log.write_text("\n".join(["fecha,producto,tienda,precio", "2026-11-01,Lydplanke X,Elkjøp,4990", "2026-11-01,lydplanke x,elkjøp,4890",
                                  "2025-01-01,Lydplanke X,Elkjøp,5990", "2026-11-15,Lydplanke X,Power,3000", "bad,Lydplanke X,Elkjøp,1"]), encoding="utf-8")
        deals, _, errors = p.editor(c, dt.date(2026, 12, 2))
    assert not errors and deals[0]["series"] == [("2026-11-01", 4890.0), ("2026-12-01", 3490.0)], deals[0]["series"]


def test_broken_feed_does_not_stop_others():
    with tempfile.TemporaryDirectory() as tmp:
        write_day(tmp, "2026-10-01", [("7000000000017", 1000, None)])
        (Path(tmp) / "2026-10-01" / "rota.xml").write_text("<products><product><Ean>70000000000", encoding="utf-8")  # cut off
        (Path(tmp) / "2026-10-01" / "error.csv").write_text("<html>502 Bad Gateway</html>", encoding="utf-8")
        db = p.connect(":memory:")
        assert p.ingest(db, tmp)[0] == 1, "the good feed still loads"
        assert db.execute("SELECT store FROM loaded").fetchall() == [("tienda",)], "broken feeds are not marked loaded"


def test_partnerads_feed():
    xml = """<?xml version="1.0" encoding="iso-8859-1"?>
<produkter>
<produkt><forhandler>Staybeautiful</forhandler><kategorinavn>Hudpleie</kategorinavn><brand>Clinique</brand><produktnavn>Moisture Surge&amp;trade; 50 ml</produktnavn>
<produktid>1</produktid><ean>0192333101155</ean><nypris>299.00</nypris><glpris>399.00</glpris><lagerantall>in stock</lagerantall>
<billedurl>https://shop.no/a.webp</billedurl><vareurl>https://www.partner-ads.com/no/klikbanner.php?bannerid=1&amp;htmlurl=https://shop.no/a</vareurl></produkt>
<produkt><forhandler>Dibea</forhandler><produktnavn>Støvsuger</produktnavn><nypris>3000.00</nypris><glpris>3000.00</glpris><lagerantall>0</lagerantall>
<vareurl>https://www.partner-ads.com/no/klikbanner.php?bannerid=2&amp;htmlurl=https://shop.no/b</vareurl></produkt>
</produkter>"""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "2026-12-06").mkdir()
        (Path(tmp) / "2026-12-06" / "butikk.xml").write_bytes(xml.encode("iso-8859-1"))  # not in fuentes.json: no affiliate filter
        db = p.connect(":memory:")
        assert p.ingest(db, tmp) == (2, 0)
        rows = db.execute("SELECT p.ean, p.name, p.brand, o.price, o.old, o.stock, o.url FROM offer o JOIN product p USING(ean) ORDER BY o.price").fetchall()
        assert rows[0][:6] == ("0192333101155", "Moisture Surge™ 50 ml", "Clinique", 299.0, 399.0, 1), rows[0]
        assert rows[1][0].startswith("98") and len(rows[1][0]) == 14 and rows[1][1] == "Støvsuger", "no EAN: synthetic id from the URL"
        assert rows[1][4] is None and rows[1][5] == 0, "same 'before' price is no discount; lagerantall 0 is out of stock"
        assert p.shop("aktivvinter") == "AktivVinter"


def test_back_after_month_out_of_stock():
    db, ean, start = p.connect(":memory:"), "7000000000017", dt.date(2026, 9, 1)
    db.execute("INSERT INTO product(ean, name, brand, cat, img) VALUES(?,?,?,?,?)", (ean, "X", "", "TV", ""))
    for i in range(61):  # 20 days in stock at 1000, 40 days sold out, back today at 800
        p.put(db, ean, "s", (start + dt.timedelta(days=i)).isoformat(), 800 if i == 60 else 1000, None, "https://s/x", i < 20 or i == 60)
    assert p.score(db)["deals"] == [], "no 30-day low to compare with: no deal, and no crash"


def test_precio_logger():
    import precio
    today = dt.date(2026, 11, 28)
    assert precio.check("", "3 490", today) == ("2026-11-28", 3490)
    for day, price in (("2026-11-29", "100"), ("2025-11-27", "100"), ("2026-10-01", "0"), ("2026-10-01", "abc")):
        try:
            precio.check(day, price, today)
            raise AssertionError(f"should reject {day} {price}")
        except ValueError:
            pass
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "precios_vistos.csv"
        precio.log_price(log, "2026-10-01", "Sonos Beam", "Elkjøp", 3990.0)
        precio.log_price(log, "2026-11-28", "Sonos Beam", "Elkjøp", 3490.0)
        assert log.read_text(encoding="utf-8").splitlines()[0] == "fecha,producto,tienda,precio"
        assert p.seen_prices(log, today)[("sonos beam", "elkjøp")] == {"2026-10-01": 3990, "2026-11-28": 3490}


def test_rating():
    t = "Tek.no|5/6|https://t.no/a; What Hi-Fi|4,5/5|https://w.com/b"
    a, probs = p.rating({"tester": t, "omtaler": "4.7|3 832|Komplett"})
    # experts (8.33 + 9) / 2 = 8.67; buyers (3832*4.7 + 20*4.2) / 3852 * 2 = 9.39 -> 0.6*8.67 + 0.4*9.39 = 8.96
    assert a["score"] == 9.0 and a["expert"] == 8.7 and a["buyers"]["n"] == 3832 and not probs, (a, probs)
    b, _ = p.rating({"tester": "Tek.no|5/6|https://t.no/a", "omtaler": "4,6|320|Clas Ohlson|https://c.no/x"})
    assert b["score"] is None and b["tests"] == [] and b["buyers"]["stars"] == 4.6, b  # one test is not enough -> level B
    assert p.rating({"omtaler": "5|12|Jula"}) == (None, [])  # too few reviews -> level C, no number
    assert p.rating({"tester": t})[0]["score"] == 8.7  # tests alone still give a score
    _, probs = p.rating({"tester": "RTINGS|8.2|https://r.com; X|7/5|https://x.no; Y|5/6|http://y.no", "omtaler": "4.5|1.230|Power"})
    assert len(probs) == 4, probs


def test_telegram_posts():
    import telegram
    d = {"name": "Samsung Galaxy Tab A11+ WiFi 128GB (grå)", "store": "NetOnNet", "price": 1890.0, "ref": 2570, "real": 26, "claimed": 50, "t": 5}
    assert telegram.slug(d) == "samsung-galaxy-tab-a11-wifi-128gb-gra-netonnet"  # same slug as salida/app.js
    msg = telegram.message(d)
    assert "1 890 kr hos NetOnNet" in msg and "Butikken oppgir −50 %" in msg and msg.endswith("#samsung-galaxy-tab-a11-wifi-128gb-gra-netonnet")
    other = dict(d, name="Sonos Beam", store="Elkjøp", claimed=None, t=9)
    assert "oppgir" not in telegram.message(other)
    assert [x["name"] for x in telegram.pending([d, other], set())] == ["Sonos Beam", d["name"]]  # hottest first
    assert telegram.pending([d], {"samsung-galaxy-tab-a11-wifi-128gb-gra-netonnet|1890"}) == []
    assert telegram.pending([dict(d, expired=True)], set()) == []  # an ended deal is never posted
    assert telegram.pending([dict(d, price=1790.0)], {"samsung-galaxy-tab-a11-wifi-128gb-gra-netonnet|1890"})  # new price: post again


def test_prisvakt_reads_schema_org():
    import prisvakt as v
    page = """<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"WebPage"},
      {"@type":"Product","name":"Sonos Beam","brand":{"@type":"Brand","name":"Sonos"},"gtin13":"8717755777980","mpn":"BEAM2G-B",
       "offers":{"@type":"Offer","price":"4 990,00","priceCurrency":"NOK","availability":"https://schema.org/InStock",
                 "priceSpecification":[{"@type":"UnitPriceSpecification","priceType":"https://schema.org/StrikethroughPrice","price":5990}]}}]}</script>"""
    p = v.product_from_html(page)
    assert p == {"name": "Sonos Beam", "brand": "Sonos", "ean": "8717755777980", "mpn": "BEAM2G-B", "price": "4990.00", "old": "5990", "stock": True}, p
    sek = page.replace('"NOK"', '"SEK"')
    assert v.product_from_html(sek) is None  # only Norwegian prices
    agg = """<script type="application/ld+json">[{"@type":"Product","name":"Jakke","offers":{"@type":"AggregateOffer","lowPrice":837,
             "priceCurrency":"NOK","availability":"OutOfStock"}}]</script><script type="application/ld+json">{broken</script>"""
    assert v.product_from_html(agg)["price"] == "837" and v.product_from_html(agg)["stock"] is False
    assert v.product_from_html("<html>no data</html>") is None
    xxl = """<script type="application/ld+json">[{"@type":"ProductGroup","name":"Club Tee","hasVariant":[{"@type":"Product","name":"Club Tee S",
             "offers":{"@type":"Offer","availability":"InStock","priceSpecification":[{"@type":"UnitPriceSpecification","price":249,"priceCurrency":"NOK"}]}}]}]</script>"""
    assert v.product_from_html(xxl)["price"] == "249" and v.product_from_html(xxl)["name"] == "Club Tee S"  # XXL: price only in priceSpecification
    sizes = xxl.replace('"hasVariant":[', '"brand":{"name":"Nike"},"hasVariant":[{"@type":"Product","name":"Club Tee XS","gtin13":"1111111111116","offers":{"@type":"Offer","price":199,"availability":"OutOfStock"}},')
    q = v.product_from_html(sizes)
    assert q["price"] == "249" and q["name"] == "Club Tee" and q["ean"] == "" and q["brand"] == "Nike", q  # in-stock size, group name, keyed by URL
    cheap = sizes.replace('"price":199,"availability":"OutOfStock"', '"price":199,"availability":"InStock"')
    assert v.product_from_html(cheap)["price"] == "199"  # cheapest size in stock, so the daily series doesn't jump between sizes
    assert v.product_from_html(cheap)["ean"] == "" and v.product_from_html(cheap)["gtin"] == "1111111111116"  # that size's GTIN, for fotos_auto.py
    assert v.in_stock("https://schema.org/InStock") and v.in_stock("LimitedAvailability") and v.in_stock(None)
    assert not v.in_stock("https://schema.org/PreOrder") and not v.in_stock("BackOrder") and not v.in_stock("SoldOut")
    lyko = """<meta property="og:title" content="ghd Platinum+ Styler | Lyko.com"><script>window.__S={"p":{"name":"x","offers":{"priceCurrency":"NOK",
            "price":"2111.85","availability":"http://schema.org/InStock","priceSpecification":{"price":"3249","priceCurrency":"NOK"}}}}</script>"""
    assert v.product_from_html(lyko) == {"name": "ghd Platinum+ Styler", "brand": "", "ean": "", "mpn": "", "price": "2111.85", "old": "3249", "stock": True}
    assert v.product_from_html(lyko.replace('"NOK",\n', '"SEK",\n')) is None  # embedded offers in another currency are ignored
    assert v.amount("1.290,00") == "1290.00" and v.amount("1 290,-") == "1290" and v.amount(None) is None
    assert v.shop_of("https://www.clasohlson.com/no/x") == "clasohlson" and v.shop_of("https://lyko.com/no/a/b") == "lyko"
    e = v.synthetic_ean("https://www.power.no/x/p-1/")
    assert len(e) == 14 and e == v.synthetic_ean("https://www.power.no/x/p-1/") and p_clean_ok(e)


def p_clean_ok(ean):
    return p.clean({"ean": ean, "name": "x", "price": "10", "url": "https://a.no"}) is not None


def test_in_stock_fix_before_f38d2d6():
    with tempfile.TemporaryDirectory() as tmp:
        db = p.connect(str(Path(tmp) / "t.db"))
        for ean, store, day, stock in [("1", "proshop", "2026-12-07", False), ("1", "proshop", "2026-12-10", True),  # in stock again: fixed
                                       ("1", "carls", "2026-12-09", False), ("1", "carls", "2026-12-10", True),
                                       ("1", "power", "2026-12-07", False), ("1", "power", "2026-12-10", True),        # not a misread shop
                                       ("2", "proshop", "2026-12-07", False), ("2", "proshop", "2026-12-12", True)]:   # back only later: left as is
            p.put(db, ean, store, day, 100, None, "u", stock)
        db.commit(); db.close()
        db = p.connect(str(Path(tmp) / "t.db"))
        got = sorted(db.execute("SELECT ean, store, day, stock FROM offer WHERE day<'2026-12-10'")); db.close()
        assert got == [("1", "carls", "2026-12-09", 1), ("1", "power", "2026-12-07", 0), ("1", "proshop", "2026-12-07", 1), ("2", "proshop", "2026-12-07", 0)], got


def test_presale_low_needs_history():
    db = p.connect(":memory:")
    add = lambda day, price, old: p.put(db, "1", "power", day, price, old, "https://p.no", True)
    add("2026-11-29", 2199, None); add("2026-11-30", 2199, 3999)  # one day seen before the "sale": not enough to call it fake
    assert p.presale_low(db, "1", "power", "2026-11-30") is None
    for i in range(30):
        add(p.shift("2026-11-29", -30 + i), 2199, None)  # now the whole 30-day window before the sale is known
    assert p.presale_low(db, "1", "power", "2026-11-30") == 2199


def test_follow_deal_checks():
    import datetime as dt
    D = dt.date.fromisoformat
    e = {"day": D("2026-11-28"), "until": D("2026-11-30"), "price": 1000.0}
    assert p.follow(e, None, D("2026-11-29")) == D("2026-11-30")  # never checked: its own end date
    assert p.follow(e, (D("2026-11-29"), 1290.0, True), D("2026-11-29")) == D("2026-11-28")  # price went up on the 29th: ended the 28th
    assert p.follow(e, (D("2026-11-29"), 1000.0, False), D("2026-11-29")) == D("2026-11-28")  # sold out
    assert p.follow(e, (D("2026-11-29"), 1000.0, True), D("2026-11-29")) == D("2026-11-30")  # holds, end date not reached yet
    assert p.follow(e, (D("2026-12-03"), 1005.0, True), D("2026-12-03")) == D("2026-12-04")  # holds after its end date: extended a day
    assert p.follow(e, (D("2027-01-20"), 1000.0, True), D("2027-01-20")) == D("2026-12-30")  # never more than MAX_EXTEND days
    assert p.follow(e, (D("2026-12-03"), 1000.0, True), D("2026-12-10")) == D("2026-11-30")  # an old check doesn't extend
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "seguimiento.csv"
        f.write_text("fecha,producto,tienda,precio,stock\n2026-11-29,Sonos Beam,Power,3490,yes\n2026-11-30,Sonos Beam,Power,4990,yes\n", encoding="utf-8")
        assert p.latest_checks(f) == {("sonos beam", "power"): (D("2026-11-30"), 4990.0, True)}
    import seguimiento
    rows = [{"fecha": "2026-11-28", "hasta": "2026-11-30", "producto": "A", "tienda": "Power", "enlace": "https://power.no/a"},
            {"fecha": "2026-11-28", "hasta": "2026-11-30", "producto": "B", "tienda": "Power", "enlace": "https://power.no/b"},
            {"fecha": "2026-10-01", "hasta": "2026-10-03", "producto": "C", "tienda": "Power", "enlace": "https://power.no/c"}]
    assert [r["producto"] for r in seguimiento.due(rows, D("2026-12-01"), {("B", "Power")})] == ["A"]  # B done today, C long over
    link = "https://www.partner-ads.com/no/klikbanner.php?partnerid=58272&bannerid=68769&htmlurl=https://www.proshop.no/Skjerm/x/1"
    assert seguimiento.shop_url(link) == "https://www.proshop.no/Skjerm/x/1" and seguimiento.shop_url("https://power.no/a") == "https://power.no/a"
    feed = """<?xml version="1.0" encoding="iso-8859-1"?><produkter>
<produkt><produktnavn>Skjerm</produktnavn><ean>8806099163648</ean><nypris>6690.00</nypris><glpris>10990.00</glpris><lagerantall>in_stock</lagerantall>
<vareurl>https://www.partner-ads.com/no/klikbanner.php?bannerid=68769&amp;partnerid=58272&amp;htmlurl=https://www.proshop.no/Skjerm/x/1</vareurl></produkt>
<produkt><produktnavn>Annen</produktnavn><ean>8806099163655</ean><nypris>100.00</nypris><glpris>100.00</glpris><lagerantall>in_stock</lagerantall>
<vareurl>https://www.partner-ads.com/no/klikbanner.php?bannerid=68769&amp;htmlurl=https://www.proshop.no/Skjerm/x/2</vareurl></produkt></produkter>"""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "proshop.xml").write_bytes(feed.encode("iso-8859-1"))
        (Path(tmp) / "carls.xml").write_text("<produkter><produkt>", encoding="utf-8")  # cut-off feed: a warning, not a crash
        got = seguimiento.from_feed(tmp, "proshop", {"https://www.proshop.no/Skjerm/x/1"})
        assert list(got) == ["https://www.proshop.no/Skjerm/x/1"] and got["https://www.proshop.no/Skjerm/x/1"]["price"] == 6690 and got["https://www.proshop.no/Skjerm/x/1"]["stock"]
        with contextlib.redirect_stdout(io.StringIO()) as out:  # keep the ::warning:: out of the real run's annotations
            assert seguimiento.from_feed(tmp, "carls", {"x"}) is None and "ilegible" in out.getvalue()
        assert seguimiento.from_feed(tmp, "power", {"x"}) is None  # broken / no feed
        assert seguimiento.from_feed(tmp, "proshop", {"https://www.proshop.no/gone"}) == {}  # feed read, product gone: the deal ends


def test_fresh_until():
    import datetime as dt
    D = dt.date.fromisoformat
    e = {"day": D("2026-11-28"), "until": D("2026-12-02"), "price": 990.0}
    assert p.fresh_until(e, {}) == D("2026-12-01")  # only seen the day it was added: live for FRESH_DAYS more
    assert p.fresh_until(e, {"2026-11-30": 990}) == D("2026-12-02")  # seen again: back to its own end date
    assert p.fresh_until(e, {"2026-11-29": 1290}) == D("2026-12-01")  # seen at a higher price: that doesn't count
    assert p.fresh_until(dict(e, until=D("2027-01-05")), {"2026-12-10": 990}) == D("2026-12-13")


def test_descubrir_plan():
    import datetime as dt, descubrir as d
    today = dt.date(2027, 1, 10)
    old = lambda i: {"url": f"https://s.no/{i}", "categoria": "", "desde": "2026-11-29"}
    rows = [old(i) for i in range(25)]
    info = {r["url"]: (dt.date(2026, 11, 29), 1) for r in rows}  # all quiet for weeks
    info["https://s.no/0"] = (dt.date(2026, 11, 29), 3)           # this one moved in price: stays
    kept, tries = d.plan(rows, [f"https://s.no/new{i}" for i in range(20)] + ["https://s.no/3"], info, today, {"https://s.no/1"})
    assert len(kept) == 20 and {"https://s.no/0", "https://s.no/1"} <= {r["url"] for r in kept}  # moved and hand-picked are kept
    assert len(tries) == 15 and "https://s.no/3" not in tries  # room for 5, three candidates per free slot, nothing already tracked
    young = [dict(r, desde="2027-01-01") for r in rows]
    assert len(d.plan(young, ["https://s.no/x"], {}, today, set())[0]) == 25  # under MIN_AGE days: nothing dropped
    small = rows[:13]
    assert len(d.plan([dict(r, desde="2027-01-01") for r in small], [f"https://s.no/n{i}" for i in range(9)], {}, today, set())[1]) == 9  # grows by at most 5 a week


def test_forpris_deals():
    db = p.connect(":memory:")
    three = ["/img/1.webp", "/img/2.webp", "/img/3.webp"]
    def add(ean, store, day, price, old):
        db.execute("INSERT OR REPLACE INTO product(ean, name, brand, cat, img) VALUES(?,?,'','TV','')", (ean, f"P{ean}"))
        p.put(db, ean, store, day, price, old, f"https://www.{store}.no/{ean}", True)
    add("1", "power", "2026-12-04", 9990, 14990); add("1", "power", "2026-12-05", 9990, 14990)  # two days of history, sale all along
    add("2", "lyko", "2026-12-05", 34, 49)            # Lyko's strikethrough isn't a førpris
    add("3", "xxl", "2026-12-04", 900, None); add("3", "xxl", "2026-12-05", 950, 1290)  # we saw 900 before the "sale": contradicted
    add("4", "kjell", "2026-12-05", 950, 1000)        # only 5 % off
    add("5", "proshop", "2026-12-04", 990, 1490); add("5", "proshop", "2026-12-05", 990, 1490)  # Proshop: sale all along, never saw its pre-sale price
    photos = {f"https://www.{s}.no/{e}": three for e, s in [("1", "power"), ("2", "lyko"), ("3", "xxl"), ("4", "kjell"), ("5", "proshop")]}
    r = p.score(db, photos=photos)
    assert [(d["name"], d["ref"], d["real"], d["forpris"], d["aff"]) for d in r["deals"]] == [("P1", 14990, 33, True, False)], r["deals"]
    assert p.score(db)["held"][0]["url"] == "https://www.power.no/1", "same deal without photos waits"
    add("6", "proshop", "2026-12-04", 1490, None); add("6", "proshop", "2026-12-05", 990, 1490)  # Proshop with its pre-sale price seen: passes
    photos["https://www.proshop.no/6"] = three
    assert sorted(d["name"] for d in p.score(db, photos=photos)["deals"]) == ["P1", "P6"], "P5 waits: Proshop needs a pre-sale price we saw"


def test_affiliate_deal_with_catalogue_photo():
    db = p.connect(":memory:")
    for ean, store, img in [("1", "proshop", "https://www.proshop.no/Images/1.jpg"), ("2", "power", "https://www.power.no/2.jpg")]:
        db.execute("INSERT INTO product(ean, name, brand, cat, img) VALUES(?,?,'','TV',?)", (ean, f"P{ean}", img))
        for i in range(16):  # 15 days at 2000, then 1500 today: a 25 % deal in both shops
            p.put(db, ean, store, (dt.date(2026, 12, 1) + dt.timedelta(days=i)).isoformat(), 2000 if i < 15 else 1500, None, f"https://www.{store}.no/{ean}", True)
    r = p.score(db)
    assert [(d["name"], d["imgs"], d["img"]) for d in r["deals"]] == [("P1", ["https://www.proshop.no/Images/1.jpg"], "https://www.proshop.no/Images/1.jpg")], r["deals"]
    assert sorted(h["name"] for h in r["held"]) == ["P1", "P2"], "the affiliate deal still asks fotos_auto.py for 3 photos; the other one waits"


def test_fotos_auto():
    import fotos_auto as fa
    from PIL import Image, ImageDraw
    def pic(bg, mode="RGB"):
        im = Image.new(mode, (200, 120), bg)
        ImageDraw.Draw(im).rectangle((60, 30, 140, 90), fill=(20, 20, 20, 255) if mode == "RGBA" else (20, 20, 20))
        return im
    white, grey = pic((255, 255, 255)), pic((200, 200, 200))
    assert fa.white_corners(white) and not fa.white_corners(grey)
    assert fa.white_first([grey, white, grey]) == [white, grey, grey], "the cutout on white goes first"
    assert fa.white_first([grey, grey, grey]) is None, "no white background: the deal keeps waiting"
    import io
    buf = io.BytesIO(); pic((0, 0, 0, 0), "RGBA").save(buf, "PNG")
    assert fa.white_corners(fa.to_image(buf.getvalue())), "a transparent cutout counts as white"
    gallery = {"Gallery": [{"Type": "ProductImage", "IsPrivate": "0", "Pic": "https://i/1.jpg"}, {"Type": "BrandLogo", "Pic": "https://i/logo.jpg"},
                           {"Type": "ProductImage", "IsPrivate": "1", "Pic": "https://i/2.jpg"}, {"Type": "LifestyleImage", "Pic": "https://i/3.jpg"},
                           {"Type": "ProductImage", "IsPrivate": "0", "Pic500x500": "https://i/4.jpg"}]}
    assert fa.product_pics(gallery) == ["https://i/1.jpg", "https://i/4.jpg"], "only public product images"
    row = {"name": "Samsung Odyssey G5 32\"", "brand": "Samsung", "ean": "8806095337265", "mpn": ""}
    assert fa.same_product({"Brand": "Samsung", "BrandPartCode": "LS32CG554EUXEN"}, row)
    assert not fa.same_product({"Brand": "LG", "BrandPartCode": "X"}, row), "a GTIN pointing to another brand is rejected"
    assert not fa.same_product({"Brand": "Samsung", "BrandPartCode": "A1"}, dict(row, mpn="B2")), "maker's codes must match when both exist"
    assert fa.query(row, "u")["GTIN"] == "8806095337265" and fa.query(dict(row, ean="", mpn="A1"), "u")["ProductCode"] == "A1"
    assert fa.query({"name": "Jakke", "ean": "", "brand": "Stormberg", "mpn": ""}, "u") is None
    assert fa.slug({"store": "XXL", "name": "Cup, sneaker – herre"}) == "xxl-cup-sneaker-herre"
    frame = {"name": 'Samsung The Frame 55" 4K QLED TV 2026 TQ55LS03HAUXXC', "brand": "Samsung", "mpn": ""}
    assert fa.samsung.__name__ in str(fa.BRAND_SOURCES) and fa.model_code(frame, r"\b[A-Z]{2}-?(?=[A-Z0-9]*\d)[A-Z0-9]{6,}(?:/[A-Z]{2})?\b") == "TQ55LS03HAUXXC"
    assert fa.garmin({"name": "Garmin Venu 3", "mpn": ""}) == ([], "sin referencia de Garmin"), "no part number, no guess"
    import urllib.error

    def fake_get(missing, gallery):  # missing: URL parts that answer 404; gallery: Samsung siteCode -> its images
        def get(url):
            if any(m in url for m in missing):
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            site = url.split("siteCode=")[1].split("&")[0] if "siteCode=" in url else ""
            return json.dumps({"response": {"resultData": {"productList": [{"modelList": [
                {"modelCode": "TQ55LS03HAUXXC", "galleryImage": gallery.get(site, [])}]}]}}}).encode()
        return get
    get = fa.get
    try:
        venu = {"name": "Garmin Venu 3", "mpn": "010-02784-01"}
        fa.get = fake_get([], {})
        assert fa.garmin(venu)[0][0] == "https://res.garmin.com/nb_NO/products/010-02784-01/v/cf-lg.jpg", "Norwegian set first"
        fa.get = fake_get(["/nb_NO/"], {})
        pics, note = fa.garmin(venu)  # rule: no Norwegian page -> a European one of the same brand
        assert pics[0] == "https://res.garmin.com/en_GB/products/010-02784-01/v/cf-lg.jpg" and note == "garmin.com/en_GB 010-02784-01"
        fa.get = fake_get(["/nb_NO/", "/en_GB/"], {})
        assert fa.garmin(venu) == ([], "garmin.com no tiene 010-02784-01")
        fa.get = fake_get([], {"no": ["//img/a.jpg"], "dk": ["//img/1.jpg", "//img/2.jpg", "//img/3.jpg"]})
        pics, note = fa.samsung(frame)  # Norway has 1 photo, Sweden none, Denmark 3: Denmark's
        assert pics[0] == "https://img/1.jpg" and len(pics) == 3 and note == "samsung.com/dk TQ55LS03HAUXXC"
        fa.get = fake_get([], {"no": ["//img/1.jpg", "//img/2.jpg", "//img/3.jpg"], "dk": ["//img/x.jpg"] * 5})
        assert fa.samsung(frame)[1] == "samsung.com/no TQ55LS03HAUXXC", "Norway is enough: no other site asked"
    finally:
        fa.get = get
    shop = {"products": [{"variants": [{"sku": "55QG7C14"}, {"sku": "65QG7C14"}], "images": [
        {"position": 3, "src": "https://cdn.shopify.com/s/files/65QG7C14_04.jpg?v=1"}, {"position": 2, "src": "https://cdn.shopify.com/s/files/55QG7C14_02.jpg?v=1"},
        {"position": 1, "src": "https://cdn.shopify.com/s/files/65QG7C14_01_seal.jpg?v=1"}, {"position": 4, "src": "https://cdn.shopify.com/s/files/dolby_atmos_15.jpg?v=1"}]}]}
    get, fa.get = fa.get, lambda url: json.dumps(shop).encode()
    try:
        thomson = {"name": 'Thomson 65" 4K QLED Pro Google TV 65QG7C14', "mpn": ""}
        pics, note = fa.thomson(thomson)  # model code from the name; only that model's photos, in the shop's order, no shared banners
        assert [p.rsplit("/", 1)[1] for p in pics] == ["65QG7C14_01_seal.jpg?v=1", "65QG7C14_04.jpg?v=1"] and note == "thomson.tv 65QG7C14"
        assert fa.thomson(dict(thomson, name="Thomson 75QG7C14"))[0] == [], "a model the shop does not list gives no photos"
        assert fa.thomson({"name": "Thomson TV", "mpn": ""}) == ([], "sin referencia de Thomson")
    finally:
        fa.get = get
    assert fa.BRAND_SOURCES["thomson"] is fa.thomson
    fa.icecat, real = (lambda row, user: (["a", "b"], "Open Icecat 1", "solo 2 fotos de producto en Icecat")), fa.icecat
    try:  # Icecat short of photos + brand without a code: the reason names both, and nothing is downloaded
        assert fa.find({"name": "Garmin Venu 3", "brand": "Garmin", "mpn": "", "store": "Power"}, "u", "2026-12-05") == (
            None, "solo 2 fotos de producto en Icecat; sin referencia de Garmin")
    finally:
        fa.icecat = real
    db = p.connect(":memory:")  # fotos_pendientes.csv gets the real GTIN, never the synthetic 98... key
    for ean, gtin in [("98123456789012", "7310000000001"), ("98123456789013", ""), ("8806095337265", "8806095337265")]:
        db.execute("INSERT INTO product(ean, name, brand, cat, img, gtin, mpn) VALUES(?,?,'Samsung','TV','',?,'M1')", (ean, f"P{ean}", gtin))
        p.put(db, ean, "power", "2026-12-05", 900, 1290, f"https://www.power.no/{ean}", True)
    held = {h["url"][-14:].lstrip("/"): (h["ean"], h["brand"], h["mpn"]) for h in p.score(db)["held"]}
    assert held == {"98123456789012": ("7310000000001", "Samsung", "M1"), "98123456789013": ("", "Samsung", "M1"),
                    "8806095337265": ("8806095337265", "Samsung", "M1")}, held


def test_site_files_pages_sitemap_feed():
    root = Path(tempfile.mkdtemp())
    live = {"name": "Kaffe </script> Æble", "store": "Power", "cat": "Kjøkken", "price": 900, "ref": 1000, "real": 10, "url": "https://power.no/x",
            "img": "/img/k/1.webp", "imgs": ["/img/k/1.webp"], "editor": True, "aff": False, "until": "2026-12-10", "checked": "2026-12-05", "planned": "2026-12-10"}
    gone = dict(live, name="Gammel", expired=True)
    live["series"] = [["2026-11-01", 1000], ["2026-11-02", 1000], ["2026-12-01", 900]]
    other = dict(live, name="Annen", cat="Lyd", series=[])
    log = root / "sider.csv"; log.write_text("slug,name\nborte,Borte & vekk\n", encoding="utf-8")
    p.site_files({"day": "2026-12-05", "deals": [live, gone, other]}, root, log)
    assert "kaffe-script-aeble-power,Kaffe" in log.read_text(encoding="utf-8") and "borte,Borte & vekk" in log.read_text(encoding="utf-8")
    assert p.slug(live) == "kaffe-script-aeble-power"
    left = (root / "tilbud" / "borte.html").read_text(encoding="utf-8")  # a deal that left: no 404, a noindex "over" page
    assert "noindex" in left and "<h1>Borte &amp; vekk</h1>" in left and "/tilbud/kaffe-script-aeble-power" in left
    assert p.price_rows(live["series"]) == [("2026-12-01", 900), ("2026-11-01", 1000)]
    page = (root / "tilbud" / "kaffe-script-aeble-power.html").read_text(encoding="utf-8")
    assert "</script> Æ" not in page and '"price": 900' in page and "noindex" not in page
    assert "Prishistorikk" in page and "01.12.2026" in page and '"priceValidUntil": "2026-12-10"' in page and "InStock" in page  # live hand-picked deals end when sold out
    assert '<a href="/tilbud/annen-power">' in page and 'href="/tilbud/kaffe-script-aeble-power' not in page  # links others, not itself
    assert "<lastmod>2026-12-05</lastmod>" in (root / "sitemap.xml").read_text()
    assert "noindex" in (root / "tilbud" / "gammel-power.html").read_text(encoding="utf-8")
    assert "gammel" not in (root / "sitemap.xml").read_text() and "kaffe-script-aeble-power" in (root / "sitemap.xml").read_text()
    ET.fromstring((root / "feed.xml").read_text(encoding="utf-8"))  # valid XML
    assert "Gammel" not in (root / "feed.xml").read_text(encoding="utf-8")
    # store pages: Power has live deals and Zalando a fake discount -> indexed and in the sitemap; Kjell has neither -> noindex and left out
    fake = {"name": "Falsk < TV", "store": "Zalando", "price": 900, "old": 1500, "claimed": 40, "low": 950, "real": 5, "url": "https://zalando.no/y"}
    pv = root / "pv.csv"; pv.write_text("url,categoria,desde\nhttps://www.power.no/a,,\nhttps://www.power.no/b,,\n", encoding="utf-8")
    p.site_files({"day": "2026-12-05", "deals": [live, other], "fakes": [fake]}, root, None, pv)
    power, zal, kjell = ((root / "butikk" / f"{k}.html").read_text(encoding="utf-8") for k in ("power", "zalando", "kjell"))
    assert "noindex" not in power and "/tilbud/annen-power" in power and "på 2 utvalgte produkter" in power and "førpris" in power
    assert "noindex" not in zal and "Falsk &lt; TV" in zal and "Ekte rabatt: 5 %" in zal  # a fake discount is reason enough to index
    assert "noindex" in kjell and "Ingen akkurat nå" in kjell
    sm = (root / "sitemap.xml").read_text()
    assert "/butikk/power<" in sm and "/butikk/zalando<" in sm and "/butikk/xxl<" not in sm and "/butikk/kjell<" not in sm and "/butikker<" in sm
    assert '<a href="/butikk/power">Power</a></td><td>2</td><td>0</td>' in (root / "butikker.html").read_text(encoding="utf-8")
    assert "/butikk/power" in (root / "tilbud" / "annen-power.html").read_text(encoding="utf-8")
    sale = (root / "januarsalg.html").read_text(encoding="utf-8")
    assert "{{" not in sale and "Falsk &lt; TV hos Zalando" in sale and "/tilbud/annen-power" in sale and '"dateModified":"2026-12-05"' in sale
    assert "/januarsalg</loc><lastmod>2026-12-05" in sm
    kitchen = (root / "feed" / "kjokken.xml").read_text(encoding="utf-8"); ET.fromstring(kitchen)
    assert "Kaffe" in kitchen and "Annen" not in kitchen and "<item>" not in (root / "feed" / "tv.xml").read_text(encoding="utf-8")


def test_record_since_and_store_table():
    s = [["2026-10-01", 1200], ["2026-11-01", 999], ["2026-12-06", 999]]
    assert p.record_since(s, 999) == "2026-10-01"
    assert p.record_since(s, 1000) is None            # not the lowest we have seen
    assert p.record_since(s[1:2] + s[2:], 999) == "2026-11-01"
    assert p.record_since([["2026-12-01", 999], ["2026-12-06", 999]], 999) is None  # under 30 days of log says too little
    d = {"name": "Kaffe", "store": "Power", "cat": "Kjøkken", "price": 999, "ref": 1299, "real": 23, "url": "https://power.no/x",
         "hist": [1299, 999], "series": s, "since": "2026-10-01", "stores": [["XXL", 1090], ["Power", 999]]}
    html_ = p.deal_page(d, "2026-12-06")
    assert "Laveste pris vi har sett siden 01.10.2026" in html_ and "Pris i andre butikker" in html_
    assert html_.index("<td>Power</td>") < html_.index("<td>XXL</td>")  # cheapest first
    assert "Pris i andre butikker" not in p.deal_page(dict(d, stores=[["Power", 999]]), "2026-12-06")
    ld = lambda page: json.loads(page.split('<script type="application/ld+json">')[1].split("</script>")[0])
    o = ld(p.deal_page(dict(d, **{"from": "2026-11-01"}), "2026-12-06"))["offers"]
    assert o["availability"] == "https://schema.org/InStock" and o["validFrom"] == "2026-11-01"
    assert "validFrom" not in ld(html_)["offers"]  # no start date known: none made up from other shops' prices
    assert ld(html_)["description"].startswith("Kaffe: 999 kr hos Power, 23 % under")
    assert ld(p.deal_page(dict(d, editor=True, **{"from": "2026-12-04"}), "2026-12-06"))["offers"]["validFrom"] == "2026-12-04"
    gone = ld(p.deal_page(dict(d, expired=True, until="2026-12-05"), "2026-12-06"))
    assert "offers" not in gone and "description" not in gone  # no stale price or guessed stock on an ended deal
    assert not {"review", "aggregateRating"} & gone.keys() and not {"shippingDetails", "hasMerchantReturnPolicy"} & o.keys()


def test_affiliate_filter():
    item = lambda ean, name, cat, price, stock: (f"<produkt><kategorinavn>{cat}</kategorinavn><produktnavn>{name}</produktnavn>{f'<ean>{ean}</ean>' if ean else ''}"
                                                 f"<nypris>{price}</nypris><lagerantall>{stock}</lagerantall><vareurl>https://shop.no/{name}</vareurl></produkt>")
    xml = "<produkter>" + "".join([item("7000000000017", "Sony WH-1000XM6", "Hodetelefoner", 3490, 5),
                                   item("", "UtenEAN", "Hodetelefoner", 3490, 5),            # no EAN: Icecat can't find its photos
                                   item("7000000000024", "Utsolgt", "Hodetelefoner", 3490, 0),
                                   item("7000000000031", "Kabel", "Hodetelefoner", 99, 5),   # under MIN_PRICE
                                   item("7000000000048", "Hagebord", "Hagemøbler", 2990, 5),  # not our category
                                   item("7000000000055", "Bosch drill", "Verktøy", 1290, 5)]) + "</produkter>"
    assert "proshop" in p.AFFILIATE
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "2026-12-08").mkdir()
        (Path(tmp) / "2026-12-08" / "proshop.xml").write_text(xml, encoding="utf-8")
        db = p.connect(":memory:")
        with contextlib.redirect_stdout(io.StringIO()) as log:  # its ::notice lines would show on the CI run's page
            assert p.ingest(db, tmp) == (2, 0)
        assert "entran 2 de 6" in log.getvalue() and "Hagemøbler 1" in log.getvalue()
        assert [n for (n,) in db.execute("SELECT name FROM product ORDER BY name")] == ["Bosch drill", "Sony WH-1000XM6"]
        p.WHOLE.add("proshop")
        try:
            db.execute("DELETE FROM loaded")
            with contextlib.redirect_stdout(io.StringIO()):
                assert p.ingest(db, tmp) == (3, 0), "a store in WHOLE skips only the category filter"
        finally:
            p.WHOLE.discard("proshop")
        (Path(tmp) / "2026-12-09").mkdir()  # every row filtered out: still loaded, so it isn't downloaded again
        (Path(tmp) / "2026-12-09" / "proshop.xml").write_text("<produkter>" + item("", "UtenEAN", "TV", 3490, 5) + "</produkter>", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            assert p.ingest(db, tmp) == (0, 0)
        assert db.execute("SELECT 1 FROM loaded WHERE day='2026-12-09'").fetchone()


def test_runs_store_only_changes():
    db, D = p.connect(":memory:"), lambda i: p.shift("2026-11-01", i)
    put = lambda i, price, old=None, stock=True, url="https://s/1": p.put(db, "1", "s", D(i), price, old, url, stock)
    runs = lambda: db.execute("SELECT day, last, price, old, stock, url FROM offer ORDER BY day").fetchall()
    for i in range(5):
        put(i, 100, url=f"https://s/{i}")
    assert runs() == [(D(0), D(4), 100, None, 1, "https://s/4")], "same price five days: one row, latest url"
    put(5, 90); put(6, 90, 120); put(7, 90, 120, False)  # price, before-price and stock each start a run
    put(9, 90, 120, False)                                   # day 8 not in the catalogue: a gap, a new run
    assert [r[:2] for r in runs()] == [(D(0), D(4)), (D(5), D(5)), (D(6), D(6)), (D(7), D(7)), (D(9), D(9))]
    put(8, 90, 120, False)                                   # a late day fills the gap: runs merge
    assert runs()[-1][:2] == (D(7), D(9)) and len(runs()) == 4
    put(2, 80)                                               # a repeated line for a day already seen: the last one wins, the run splits
    assert [r[:3] for r in runs()[:3]] == [(D(0), D(1), 100), (D(2), D(2), 80), (D(3), D(4), 100)]
    put(2, 100)
    assert runs()[0][:2] == (D(0), D(4)), "and joins again"
    days = [d for (d,) in db.execute("SELECT day FROM daily ORDER BY day")]
    assert days == [D(i) for i in range(10)] and db.execute("SELECT stock FROM daily WHERE day=?", (D(8),)).fetchone() == (0,)


def test_migration_from_daily_rows():
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "precios.db"
        import sqlite3
        old = sqlite3.connect(f)
        old.executescript("""CREATE TABLE product(ean TEXT PRIMARY KEY, name TEXT, brand TEXT, cat TEXT, img TEXT);
          CREATE TABLE offer(ean TEXT, store TEXT, day TEXT, price REAL, old REAL, url TEXT, stock INT, PRIMARY KEY(ean, store, day));
          CREATE TABLE loaded(day TEXT, store TEXT, PRIMARY KEY(day, store));""")
        rows = []
        for i in range(40):  # 100 kr, a gap on day 10, 80 kr with a before-price days 20-24, back to 100, sold out on day 30
            if i != 10:
                rows.append(("1", "s", p.shift("2026-10-01", i), 80 if 20 <= i < 25 else 100, 120 if 20 <= i < 25 else None, f"https://s/{i}", int(i != 30)))
        rows.append(("2", "t", "2026-10-05", 50, None, "https://t/2", 1))
        old.executemany("INSERT INTO offer VALUES(?,?,?,?,?,?,?)", rows)
        old.commit(); old.close()
        db = p.connect(f)
        assert db.execute("SELECT COUNT(*) FROM offer").fetchone()[0] == 7  # 0-9, 11-19, 20-24, 25-29, 30, 31-39, and product 2
        assert sorted(db.execute("SELECT ean, store, day, price, old, url, stock FROM daily")) == sorted(
            r[:5] + (db.execute("SELECT url FROM offer WHERE ean=? AND store=? AND day<=? AND last>=?", (r[0], r[1], r[2], r[2])).fetchone()[0], r[6]) for r in rows)
        assert db.execute("SELECT url FROM offer WHERE day='2026-10-01'").fetchone() == ("https://s/9",), "a run keeps its latest url"
        db.close()
        again = p.connect(f)  # idempotent: nothing to migrate the second time
        assert again.execute("SELECT COUNT(*) FROM daily").fetchone()[0] == len(rows)
        again.close()


def test_presale_days_with_gaps():
    db, sale = p.connect(":memory:"), "2026-12-01"
    for i in range(1, 31):  # the 30 days before the sale, 6 of them missing from the catalogue
        if i % 5:
            p.put(db, "1", "power", p.shift(sale, -i), 1000, None, "https://p.no", True)
    p.put(db, "1", "power", sale, 900, 1500, "https://p.no", True)
    assert db.execute("SELECT COUNT(*) FROM offer").fetchone()[0] > 2
    assert p.presale_low(db, "1", "power", sale) is None, "24 of 30 days seen: too few, never fake"
    p.put(db, "1", "power", p.shift(sale, -5), 1000, None, "https://p.no", True)
    assert p.presale_low(db, "1", "power", sale) == 1000, "25 of 30: enough"


def test_direct_proshop_link():
    d = {"store": "Proshop", "aff": True, "url": "https://www.partner-ads.com/no/klikbanner.php?partnerid=58272&bannerid=68769&htmlurl=https://www.proshop.no/Skjerm/x/3479544"}
    before = dict(d)
    p.direct(d)
    assert d == before, "Partner-ads links work: Proshop keeps its affiliate link"
    p.DIRECT.add("Proshop")
    p.direct(d)
    assert d == {"store": "Proshop", "aff": False, "url": "https://www.proshop.no/Skjerm/x/3479544"}
    other = {"store": "Carls", "aff": True, "url": "https://www.partner-ads.com/no/klikbanner.php?htmlurl=https://www.carls.nu/a"}
    p.direct(other)
    p.DIRECT.clear()
    assert other["aff"] and "partner-ads" in other["url"]
    a = "https://www.partner-ads.com/no/klikbanner.php?partnerid=1&bannerid=2&htmlurl=https://www.proshop.no/x/9"
    b = "https://www.partner-ads.com/no/klikbanner.php?bannerid=2&partnerid=1&htmlurl=https://www.proshop.no/x/9"
    assert p.shop_page(a) == p.shop_page(b) == "https://www.proshop.no/x/9", "hand-picked vs catalogue link: same page"
    assert p.shop_page("https://www.power.no/x") == "https://www.power.no/x"


def test_one_card_per_product_page():
    rows = [{"url": "a", "t": 9}, {"url": "b", "t": 8}, {"url": "a", "t": 7}, {"url": "a", "t": 5}]
    assert p.first_per_url(rows) == [{"url": "a", "t": 9}, {"url": "b", "t": 8}], "every size of a jacket: one card, the best one"


def test_fotos_auto_skips_closed_brands():
    import fotos_auto as fa, os
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        old = fa.PENDING, fa.PHOTOS, fa.TRIED, fa.find
        fa.PENDING, fa.PHOTOS, fa.TRIED = tmp / "p.csv", tmp / "a.csv", tmp / "t.csv"
        fa.write(fa.PENDING, ["url", "name", "store", "ean", "brand", "mpn"],
                 [{"url": f"u{i}", "name": f"P{i}", "store": "Proshop", "ean": "1", "brand": b, "mpn": ""}
                  for i, b in enumerate(["Sony", "Sony", "Samsung", "Samsung", "HP"])])
        asked = []
        fa.find = lambda row, user, today: (asked.append(row["url"]) or (None, fa.WHY[403] if row["brand"] != "HP" else "solo 1 fotos de producto en Icecat"))
        os.environ["ICECAT_USER"], pause, fa.PAUSE = "u", fa.PAUSE, 0
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                fa.main()
        finally:
            fa.PENDING, fa.PHOTOS, fa.TRIED, fa.find = old
            fa.PAUSE = pause
            del os.environ["ICECAT_USER"]
        assert asked == ["u0", "u2", "u3", "u4"], "a brand closed in Open Icecat is asked once; Samsung still has its own site"


def test_variants_grouped_in_one_card():
    for name, color, want in [("JBL Flip 7 Bluetooth-høyttaler (svart)", "", ("JBL Flip 7 Bluetooth-høyttaler", "Svart", "")),
                              ("Sony ULT Wear (WH-ULT900N, svart)", "", ("Sony ULT Wear (WH-ULT900N)", "Svart", "")),
                              ("Melitta Caffeo Solo - Silver/Black", "", ("Melitta Caffeo Solo", "Silver/Black", "")),
                              ("Ecovacs Deebot T90 Pro Omni EU White", "", ("Ecovacs Deebot T90 Pro Omni EU", "White", "")),
                              ("Didriksons Anneli, Fleecejakke, Dame, DARK NIGHT BLUE", "Dark Night Blue", ("Didriksons Anneli, Fleecejakke, Dame", "Dark Night Blue", "")),
                              ("CMP Skibukser, Dame, Nero", "Nero", ("CMP Skibukser, Dame", "Nero", "")),
                              ("AIRTOX vernesko FL44 - Størrelse 43", "", ("AIRTOX vernesko FL44", "", "43")),
                              ("Gerber Center-Drive, multiverktøy", "Black", ("Gerber Center-Drive, multiverktøy", "Black", "")),
                              ("Spill - Gold Edition", "", ("Spill - Gold Edition", "", "")), ("Strømforsyning 80 Plus Gold", "", ("Strømforsyning 80 Plus Gold", "", "")),
                              ("TP-Link Tapo L630 (2-Pack)", "", ("TP-Link Tapo L630 (2-Pack)", "", "")),
                              ("Battlefield 6 - Sony PlayStation 5 - Action", "", ("Battlefield 6 - Sony PlayStation 5 - Action", "", ""))]:
        assert p.variant(name, color) == want, (p.variant(name, color), want)
    assert sorted(["XL", "S", "3XL", "M", "XS", "L"], key=p.size_order) == ["XS", "S", "M", "L", "XL", "3XL"]
    assert sorted(["3XL(58)", "M(50)", "46(3XL)", "7,5"], key=p.size_order) == ["7,5", "46(3XL)", "M(50)", "3XL(58)"]
    deal = lambda name, store="Proshop", **k: {"name": name, "store": store, "url": name, **k}
    cards = p.group([deal("JBL Live Beam 4 - Blue"), deal("JBL LIVE Beam 4 - Black"), deal("JBL Live Beam 4 - Blue", url="copy"), deal("JBL Live Buds 4 - Blue"),
                     deal("JBL Live Beam 4 (svart)", "Power"), deal("JBL Live Beam 4 - Green", expired=True), deal("Sko - Størrelse 43"), deal("Sko - Størrelse 45"), deal("Sko - Black")])
    assert [(c["name"], [m["name"] for m in c.get("more", [])]) for c in cards] == [
        ("JBL Live Beam 4 - Blue", ["JBL LIVE Beam 4 - Black", "JBL Live Beam 4 - Blue"]), ("JBL Live Buds 4 - Blue", []), ("JBL Live Beam 4 (svart)", []),
        ("JBL Live Beam 4 - Green", []), ("Sko - Størrelse 43", ["Sko - Størrelse 45"]), ("Sko - Black", [])], "one card per model and shop; an ended colour never joins a live card"


def test_sizes_from_feed():
    with tempfile.TemporaryDirectory() as tmp:
        day = dt.date(2026, 10, 1)
        for n in range(21):
            d = Path(tmp) / (day + dt.timedelta(days=n)).isoformat()
            d.mkdir()
            row = lambda ean, size, price: (f"<produkt><produktnavn>Jakke, Dame, Navy</produktnavn><ean>{ean}</ean><nypris>{price}</nypris><lagerantall>in stock</lagerantall>"
                f"<kategorinavn>Jakker</kategorinavn><billedurl>https://i/1.jpg</billedurl><vareurl>https://aktivvinter.no/j</vareurl><size>{size}</size><color>Navy</color></produkt>")
            sale = n == 20
            (d / "aktivvinter.xml").write_text("<produkter>" + row("7333371078136", "38(M)", 500 if sale else 900) + row("7333371078143", "36(S)", 500 if sale else 900)
                                               + row("7333371078150", "40(L)", 900) + "</produkter>", encoding="utf-8")
        db = p.connect(":memory:")
        with contextlib.redirect_stdout(io.StringIO()):
            p.ingest(db, tmp)
        deals = p.score(db)["deals"]
        db.close()
        assert len(deals) == 1 and deals[0]["sizes"] == ["36(S)", "38(M)"] and deals[0]["color"] == "Navy", "only the sizes sold at the deal's price"


if __name__ == "__main__":
    test_rating()
    test_broken_feed_does_not_stop_others()
    test_back_after_month_out_of_stock()
    test_price_log_series()
    test_editor_images()
    test_editor_deals()
    test_build_keeps_data_inside_script()
    test_sales_counts()
    test_always_on_sale()
    test_fakes_wait_for_review()
    test_clean_rejects_bad_rows()
    test_end_to_end()
    test_precio_logger()
    test_telegram_posts()
    test_prisvakt_reads_schema_org()
    test_in_stock_fix_before_f38d2d6()
    test_presale_low_needs_history()
    test_follow_deal_checks()
    test_fresh_until()
    test_descubrir_plan()
    test_forpris_deals()
    test_affiliate_deal_with_catalogue_photo()
    test_fotos_auto()
    test_site_files_pages_sitemap_feed()
    test_record_since_and_store_table()
    test_affiliate_filter()
    test_runs_store_only_changes()
    test_migration_from_daily_rows()
    test_presale_days_with_gaps()
    test_direct_proshop_link()
    test_one_card_per_product_page()
    test_fotos_auto_skips_closed_brands()
    test_variants_grouped_in_one_card()
    test_sizes_from_feed()
    print("ok")
