"""Fotos automáticas: busca en Open Icecat las fotos de los chollos que esperan en fotos_pendientes.csv.
Por cada chollo pregunta a Icecat por su GTIN (o por marca + referencia), comprueba que la marca coincide, se queda con las fotos
de producto públicas y exige al menos 3, con la primera sobre fondo blanco. Las descarga a salida/img/auto/<slug>/n.webp
(Icecat pide alojarlas uno mismo) y apunta la fila en fotos_auto.csv, de donde las toma pipeline.py.
Si Icecat no da 3 fotos y la marca tiene web oficial con fotos por referencia (Samsung, Garmin, Thomson: BRAND_SOURCES), las toma de ahí.
Si no hay fotos, apunta el motivo en fotos_icecat.csv y no vuelve a preguntar por ese chollo hasta pasados RETRY_DAYS días.
Necesita la variable ICECAT_USER (el usuario gratuito de Open Icecat, en GitHub Secrets); sin ella no hace nada.
Uso: ICECAT_USER=... python fotos_auto.py"""
import csv, datetime as dt, io, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image, ImageOps

HERE = Path(__file__).parent
PENDING, PHOTOS, TRIED = HERE / "fotos_pendientes.csv", HERE / "fotos_auto.csv", HERE / "fotos_icecat.csv"
IMG = HERE / "salida" / "img" / "auto"
API = "https://live.icecat.biz/api"
UA = "Mozilla/5.0 (compatible; EktetilbudBot/1.0; +https://ektetilbud.no/om)"
MIN_PHOTOS, MAX_PHOTOS = 3, 6  # MIN_PHOTOS as in pipeline.py: fewer and the deal is not published
SIZE, PAUSE, RETRY_DAYS = 1200, 2, 7  # px on the long side (under fotos.py's 1600, so it leaves them alone); s between requests
WHY = {400: "no está en Open Icecat", 403: "solo en Icecat de pago (403)", 404: "la marca no lo abre en Open Icecat (404)"}
BRAND_WIDE = WHY[403]  # Full-Icecat-only is a brand's choice, so it stands for all its products; a 404 may be just that product
BUDGET = 300  # s of Icecat per run; what is left waits for the next run (two a day plus every push), so a deploy never waits long


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
        return r.read(20_000_000)


def norm(s):
    """'Björn Borg' -> 'bjornborg': lower case, no accents, letters and digits only."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower())


def query(row, user):
    """-> {"shopname", "GTIN" or "Brand"+"ProductCode", ...} or None when the deal has nothing Icecat can look up."""
    q = {"lang": "NO", "shopname": user, "content": "generalinfo,gallery"}
    if row.get("ean"):
        return {**q, "GTIN": row["ean"]}
    if row.get("brand") and row.get("mpn"):
        return {**q, "Brand": row["brand"], "ProductCode": row["mpn"]}
    return None


def model_code(row, pattern):
    """The maker's code: the mpn if it looks like one, else the first match in the product name."""
    for text in (row.get("mpn"), row.get("name")):
        m = re.search(pattern, str(text or "").upper())
        if m:
            return m.group(0)
    return ""


# User's rule (6-12-2026): the brand's Norwegian site first; if it lacks the product, a European one of the same brand.
SAMSUNG_SITES = ["no", "se", "dk", "fi", "uk", "de"]
GARMIN_LOCALES = ["nb_NO", "en_GB"]


def samsung(row):
    """samsung.com's own gallery for the model code (e.g. TQ55LS03HAUXXC): Norway's site, else the first European one that has it."""
    code = model_code(row, r"\b[A-Z]{2}-?(?=[A-Z0-9]*\d)[A-Z0-9]{6,}(?:/[A-Z]{2})?\b")
    if not code:
        return [], "sin referencia de Samsung"
    for site in SAMSUNG_SITES:
        url = (f"https://searchapi.samsung.com/v6/front/b2c/product/model/list/hybris/bc?siteCode={site}&saleSkuYN=N&onlyRequestSkuYN=Y&"
               + urllib.parse.urlencode({"modelList": code}))
        products = ((json.loads(get(url)).get("response") or {}).get("resultData") or {}).get("productList") or []
        model = next((m for p in products for m in p.get("modelList") or [] if norm(m.get("modelCode")) == norm(code)), None)
        pics = ["https:" + g if g.startswith("//") else g for g in (model or {}).get("galleryImage") or [] if g]
        if len(pics) >= MIN_PHOTOS:
            break
    return pics, f"samsung.com/{site} {code}"


def garmin(row):
    """garmin.com's product renders, by part number (010-02862-10): front, five views, right and left. Norwegian set, else British."""
    code = model_code(row, r"\b010-\d{5}-\d{2}\b")
    if not code:
        return [], "sin referencia de Garmin"
    for loc in GARMIN_LOCALES:
        try:
            get(f"https://res.garmin.com/{loc}/products/{code}/v/cf-lg.jpg")
            break
        except urllib.error.HTTPError:
            pass
    else:
        return [], f"garmin.com no tiene {code}"
    return [f"https://res.garmin.com/{loc}/products/{code}/v/{v}-lg.jpg" for v in ["cf", "pd-01", "pd-02", "pd-03", "rf", "lf", "pd-04"]], f"garmin.com/{loc} {code}"


def thomson(row):
    """thomson.tv, the brand's own shop: the variant whose SKU is the model code (65QG7C14), and the photos named after that model."""
    code = model_code(row, r"\b\d{2,3}Q[A-Z]\d[A-Z]\d{2}\b")
    if not code:
        return [], "sin referencia de Thomson"
    products = json.loads(get("https://www.thomson.tv/products.json?limit=250")).get("products") or []
    hit = next((p for p in products if any(norm(v.get("sku")) == norm(code) for v in p.get("variants") or [])), None)
    pics = [i["src"] for i in sorted((hit or {}).get("images") or [], key=lambda i: i.get("position", 0))
            if i.get("src", "").split("?")[0].rsplit("/", 1)[-1].upper().startswith(code)]
    return pics, f"thomson.tv {code}"


# Official brand sites accepted as a photo source (CLAUDE.md, photo rule). Turned down on 6-12-2026: Logitech (no URL by part number),
# Reolink (1 photo in the HTML, the gallery comes from /wp-json/, which its robots.txt disallows), Soundcore (eu.soundcore.com has
# the model, but Anker's terms forbid scraping and commercial reuse without written consent), Kari Traa (1 photo per product), Xiaomi and New Balance (403 to bots), Ulvang (site redirects to xxl.no),
# Gore Wear (redirects to gore-tex.com), Amadeus (no brand site). Stormberg, Tenson, Björn Borg: waiting for their reply by email.
BRAND_SOURCES = {"samsung": samsung, "garmin": garmin, "thomson": thomson}


def same_product(info, row):
    """A GTIN can be reused or point to the wrong sheet: the brand must match, and the maker's code too when both sides have it."""
    brand = norm(info.get("Brand"))
    if not brand or brand not in norm(row.get("brand")) + norm(row.get("name")):
        return False
    code, mpn = norm(info.get("BrandPartCode")), norm(row.get("mpn"))
    return not (code and mpn) or code == mpn


def product_pics(data):
    """Public product images only (no brand logos, no lifestyle shots with people), best size first."""
    return [g.get("Pic") or g.get("Pic500x500") for g in data.get("Gallery") or []
            if str(g.get("IsPrivate", "0")).lower() in ("0", "false", "") and g.get("Type", "ProductImage") == "ProductImage"
            and (g.get("Pic") or g.get("Pic500x500"))]


def to_image(raw):
    """Bytes -> RGB image at most SIZE px, transparent parts on white (a transparent cutout counts as a white background)."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, "white")
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    im = im.convert("RGB")
    im.thumbnail((SIZE, SIZE))
    return im


def white_corners(im, tol=240, share=0.98):
    """True when the whole border strip is (almost) white: the product is a cutout on white, as the card's first photo must be.
    The whole strip, not just the corners: an infographic on white (Samsung's The Frame) has white corners but text at the edges."""
    w, h = im.size
    k = max(2, min(w, h) * 3 // 100)
    gray = im.convert("L")
    strips = [gray.crop(box) for box in [(0, 0, w, k), (0, h - k, w, h), (0, k, k, h - k), (w - k, k, w, h - k)]]
    white = sum(sum(s.histogram()[tol:]) for s in strips)
    return white >= share * sum(s.width * s.height for s in strips)


def white_first(images):
    """Move the first white-background image to the front; None if there is none."""
    i = next((i for i, im in enumerate(images) if white_corners(im)), None)
    return None if i is None else [images[i]] + images[:i] + images[i + 1:]


def slug(row):
    return (norm(row.get("store"))[:12] + "-" + re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", row["name"])
            .encode("ascii", "ignore").decode().lower())).strip("-"))[:60].strip("-")


def icecat(row, user):
    """-> (image URLs, source note, reason why they are not enough)."""
    q = query(row, user)
    if not q:
        return [], "", "sin GTIN ni marca + referencia"
    try:
        data = json.loads(get(f"{API}?{urllib.parse.urlencode(q)}")).get("data") or {}
    except urllib.error.HTTPError as e:
        return [], "", WHY.get(e.code, f"Icecat responde {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return [], "", f"fallo al consultar Icecat ({type(e).__name__})"
    info = data.get("GeneralInfo") or {}
    if not same_product(info, row):
        return [], "", f"Icecat da otro producto ({info.get('Brand')} {info.get('BrandPartCode')})"
    pics = product_pics(data)
    return pics, f"Open Icecat {info.get('IcecatId', '')}", "" if len(pics) >= MIN_PHOTOS else f"solo {len(pics)} fotos de producto en Icecat"


def find(row, user, today):
    """-> (image paths under salida/img/, source note) or (None, reason). Icecat first, then the brand's own site."""
    pics, note, why = icecat(row, user)
    source = BRAND_SOURCES.get(norm(row.get("brand")))
    if why and source:
        try:
            pics, note = source(row)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            pics, note = [], f"fallo al consultar la web de la marca ({type(e).__name__})"
        if len(pics) < MIN_PHOTOS:
            return None, f"{why}; {note}" + ("" if note.startswith(("sin ", "fallo")) else f": {len(pics)} fotos")
    elif why:
        return None, why
    images = []
    for url in pics[:MAX_PHOTOS + 2]:  # a couple extra in case one fails to download or decode
        time.sleep(PAUSE / 2)
        try:
            images.append(to_image(get(url)))
        except (urllib.error.URLError, TimeoutError, OSError, Image.DecompressionBombError) as e:
            print(f"  foto descartada {url}: {type(e).__name__}", file=sys.stderr)
    images = white_first(images) if len(images) >= MIN_PHOTOS else images
    if images is None:
        return None, f"ninguna foto sobre fondo blanco ({note})"
    if len(images) < MIN_PHOTOS:
        return None, f"solo {len(images)} fotos descargadas ({note})"
    folder = IMG / slug(row)
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for n, im in enumerate(images[:MAX_PHOTOS], 1):
        im.save(folder / f"{n}.webp", "WEBP", quality=80, method=6)
        paths.append(f"auto/{folder.name}/{n}.webp")
    return paths, f"{note} {today}"


def read(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    user = os.environ.get("ICECAT_USER", "").strip()
    if not user:
        print("fotos_auto: falta ICECAT_USER (usuario de Open Icecat en GitHub Secrets); no busco fotos")
        return
    today = dt.date.today()
    photos = read(PHOTOS)
    have = {r["url"] for r in photos}
    tried = {r["url"]: r for r in read(TRIED)}
    found = asked = 0
    closed = {norm(r["brand"]) for r in tried.values() if r["brand"] and r["motivo"].startswith(BRAND_WIDE)
              and (today - dt.date.fromisoformat(r["fecha"])).days < RETRY_DAYS}
    start = time.monotonic()
    for row in read(PENDING):
        if time.monotonic() - start > BUDGET:
            print(f"fotos_auto: {BUDGET} s agotados; el resto espera al siguiente run")
            break
        last = tried.get(row["url"])
        if last and last["motivo"].startswith("sin GTIN") and query(row, user):
            last = None  # it failed for lack of a code and prisvakt has found one since: ask now, not in 7 days
        if row["url"] in have or (last and (today - dt.date.fromisoformat(last["fecha"])).days < RETRY_DAYS):
            continue
        if norm(row.get("brand")) in closed and norm(row.get("brand")) not in BRAND_SOURCES:
            continue  # its brand is closed in Open Icecat this week and has no other source: asking again only costs time
        asked += 1
        paths, note = find(row, user, today.isoformat())
        if paths:
            found += 1
            photos.append({"url": row["url"], "imagenes": "|".join(paths), "fuente": note})
            tried.pop(row["url"], None)
            print(f"  {row['store']}: {row['name']} -> {len(paths)} fotos")
        else:
            tried[row["url"]] = {"url": row["url"], "fecha": today.isoformat(), "motivo": note, "name": row["name"], "brand": row.get("brand", "")}
            if note.startswith(BRAND_WIDE) and row.get("brand"):
                closed.add(norm(row["brand"]))
            print(f"  sin fotos {row['store']}: {row['name']} ({note})")
        time.sleep(PAUSE)
    # shortcut: photos of deals that ended stay in the repo (~100 KB each); prune salida/img/auto by hand if it ever grows large.
    write(PHOTOS, ["url", "imagenes", "fuente"], photos)
    write(TRIED, ["url", "fecha", "motivo", "name", "brand"], sorted(tried.values(), key=lambda r: (r["brand"], r["name"])))
    print(f"fotos_auto: {found} con fotos de {asked} consultados en Icecat")


if __name__ == "__main__":
    main()
