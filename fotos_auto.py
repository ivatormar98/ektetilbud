"""Fotos automáticas: busca en Open Icecat las fotos de los chollos que esperan en fotos_pendientes.csv.
Por cada chollo pregunta a Icecat por su GTIN (o por marca + referencia), comprueba que la marca coincide, se queda con las fotos
de producto públicas y exige al menos 3, con la primera sobre fondo blanco. Las descarga a salida/img/auto/<slug>/n.webp
(Icecat pide alojarlas uno mismo) y apunta la fila en fotos_auto.csv, de donde las toma pipeline.py.
Si no hay fotos, apunta el motivo en fotos_icecat.csv y no vuelve a preguntar por ese chollo hasta pasados RETRY_DAYS días.
Necesita la variable ICECAT_USER (el usuario gratuito de Open Icecat, en GitHub Secrets); sin ella no hace nada.
Uso: ICECAT_USER=... python fotos_auto.py"""
import csv, datetime as dt, io, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image, ImageOps, ImageStat

HERE = Path(__file__).parent
PENDING, PHOTOS, TRIED = HERE / "fotos_pendientes.csv", HERE / "fotos_auto.csv", HERE / "fotos_icecat.csv"
IMG = HERE / "salida" / "img" / "auto"
API = "https://live.icecat.biz/api"
UA = "Mozilla/5.0 (compatible; EktetilbudBot/1.0; +https://ektetilbud.no/om)"
MIN_PHOTOS, MAX_PHOTOS = 3, 6  # MIN_PHOTOS as in pipeline.py: fewer and the deal is not published
SIZE, PAUSE, RETRY_DAYS = 1200, 2, 7  # px on the long side (under fotos.py's 1600, so it leaves them alone); s between requests
WHY = {400: "no está en Open Icecat", 403: "solo en Icecat de pago (403)", 404: "la marca no lo abre en Open Icecat (404)"}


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


def white_corners(im, tol=245):
    """True when the four corners are (almost) white: the product is a cutout on white, as the card's first photo must be."""
    w, h = im.size
    k = max(2, min(w, h) // 40)
    gray = im.convert("L")
    return all(ImageStat.Stat(gray.crop(box)).mean[0] >= tol
               for box in [(0, 0, k, k), (w - k, 0, w, k), (0, h - k, k, h), (w - k, h - k, w, h)])


def white_first(images):
    """Move the first white-background image to the front; None if there is none."""
    i = next((i for i, im in enumerate(images) if white_corners(im)), None)
    return None if i is None else [images[i]] + images[:i] + images[i + 1:]


def slug(row):
    return (norm(row.get("store"))[:12] + "-" + re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", row["name"])
            .encode("ascii", "ignore").decode().lower())).strip("-"))[:60].strip("-")


def find(row, user, today):
    """-> (image paths under salida/img/, source note) or (None, reason)."""
    q = query(row, user)
    if not q:
        return None, "sin GTIN ni marca + referencia"
    try:
        data = json.loads(get(f"{API}?{urllib.parse.urlencode(q)}")).get("data") or {}
    except urllib.error.HTTPError as e:
        return None, WHY.get(e.code, f"Icecat responde {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return None, f"fallo al consultar Icecat ({type(e).__name__})"
    info = data.get("GeneralInfo") or {}
    if not same_product(info, row):
        return None, f"Icecat da otro producto ({info.get('Brand')} {info.get('BrandPartCode')})"
    pics = product_pics(data)
    if len(pics) < MIN_PHOTOS:
        return None, f"solo {len(pics)} fotos de producto en Icecat"
    images = []
    for url in pics[:MAX_PHOTOS + 2]:  # a couple extra in case one fails to download or decode
        time.sleep(PAUSE / 2)
        try:
            images.append(to_image(get(url)))
        except (urllib.error.URLError, TimeoutError, OSError, Image.DecompressionBombError) as e:
            print(f"  foto descartada {url}: {type(e).__name__}", file=sys.stderr)
    images = white_first(images) if len(images) >= MIN_PHOTOS else images
    if images is None:
        return None, "ninguna foto sobre fondo blanco"
    if len(images) < MIN_PHOTOS:
        return None, f"solo {len(images)} fotos descargadas"
    folder = IMG / slug(row)
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for n, im in enumerate(images[:MAX_PHOTOS], 1):
        im.save(folder / f"{n}.webp", "WEBP", quality=80, method=6)
        paths.append(f"auto/{folder.name}/{n}.webp")
    return paths, f"Open Icecat {info.get('IcecatId', '')} {today}"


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
    for row in read(PENDING):
        last = tried.get(row["url"])
        if row["url"] in have or (last and (today - dt.date.fromisoformat(last["fecha"])).days < RETRY_DAYS):
            continue
        asked += 1
        paths, note = find(row, user, today.isoformat())
        if paths:
            found += 1
            photos.append({"url": row["url"], "imagenes": "|".join(paths), "fuente": note})
            tried.pop(row["url"], None)
            print(f"  {row['store']}: {row['name']} -> {len(paths)} fotos")
        else:
            tried[row["url"]] = {"url": row["url"], "fecha": today.isoformat(), "motivo": note, "name": row["name"], "brand": row.get("brand", "")}
            print(f"  sin fotos {row['store']}: {row['name']} ({note})")
        time.sleep(PAUSE)
    # shortcut: photos of deals that ended stay in the repo (~100 KB each); prune salida/img/auto by hand if it ever grows large.
    write(PHOTOS, ["url", "imagenes", "fuente"], photos)
    write(TRIED, ["url", "fecha", "motivo", "name", "brand"], sorted(tried.values(), key=lambda r: (r["brand"], r["name"])))
    print(f"fotos_auto: {found} con fotos de {asked} consultados en Icecat")


if __name__ == "__main__":
    main()
