"""Add a hand-picked deal to chollos.csv: asks for the data, shows the verdict with the site's rules, saves it and can publish it.
Usage: python nuevo_chollo.py        (Enter on an optional field leaves it empty)"""
import csv, datetime as dt, subprocess, sys
from pathlib import Path
import pipeline as p
import prisvakt as v
from precio import LOG, log_price

CSV = p.HERE / "chollos.csv"
ASK = [("fecha", "Fecha (AAAA-MM-DD, Enter = hoy)"), ("producto", "Producto"), ("tienda", "Tienda (p. ej. Elkjøp)"),
       ("enlace", "Enlace al producto (https://...)"), ("precio", "Precio de hoy (kr)"),
       ("minimo_30d", "Precio más bajo en esa tienda los últimos 30 días (kr)"),
       ("precio_normal", "Precio normal, el más habitual los últimos meses (kr, Enter = el mínimo de 30 días)"),
       ("precio_antes", "Precio anterior que anuncia la tienda, si anuncia rebaja (kr, opcional)"),
       ("categoria", "Categoría (Enter = automática)"), ("imagen", "URL de la imagen (opcional)"),
       ("afiliado", "¿Es un enlace de afiliado? (si/no)"), ("hasta", "Visible hasta (AAAA-MM-DD, Enter = 2 días)"),
       ("minimo_antes_oferta", "Precio más bajo en esa tienda en los 30 días ANTES de empezar la oferta (kr, opcional; solo si lo has visto)"),
       ("imagenes", "Fotos para el carrusel, separadas por | (archivos en salida/img/, p. ej. sonos-beam/1.webp, o URLs https; opcional)"),
       ("nota", "Nota de la redacción, una frase en noruego; aquí va también lo que dice la gente en foros (opcional)"),
       ("tester", "Tests con nota numérica: medio|nota/máximo|https://..., separados por ; (p. ej. Tek.no|5/6|https://...; solo medios que permitan citar; hacen falta 2; opcional)"),
       ("omtaler", "Opiniones de compradores en la tienda: estrellas|número|tienda|https://... (p. ej. 4,6|320|Komplett; cuentan desde 50; opcional)")]


def main():
    row = {k: input(f"{q}: ").strip() for k, q in ASK}
    row["fecha"] = row["fecha"] or dt.date.today().isoformat()
    if v.shop_of(row["enlace"]) in v.BLOCKED:  # seguimiento.py can't read the shop, so nobody would notice when the offer ends
        sys.exit("\nNo se guarda: esta tienda bloquea bots y la web no puede comprobar sola si la oferta sigue o se agota. "
                 "Solo se publican chollos de tiendas que se comprueban solas (las de prisvakt.py), hasta tener su catálogo de afiliado o la API de Prisjakt.")
    try:
        e = p.editor_entry(row)
    except ValueError as x:
        sys.exit(f"\nNo se guarda: {x}")
    print(f"\nRebaja real: −{e['real']} % (de {e['ref']} kr a {e['price']:g} kr). Mínimo de 30 días: {e['low']:g} kr.")
    if e["claimed"] is not None:
        print(f"La tienda anuncia −{e['claimed']} % desde {e['old']:g} kr" + (" → DESCUENTO FALSO: ese precio anterior es más alto que el mínimo de los 30 días antes de la oferta." if e["fake"] else "."))
    print("Saldrá como chollo." if e["deal"] else "Saldrá solo en la tabla de descuentos falsos.")
    r = e["rating"]
    print(f"Ektetilbud-score: {r['score']}/10." if r and r["score"] is not None else
          f"Solo estrellas de compradores: {r['buyers']['stars']}/5." if r else "Sin nota (faltan tests o opiniones suficientes).")
    for x in e["rating_problems"]:
        print(f"Ojo: {x}")
    if e["missing"]:
        print(f"Ojo: no encuentro estas fotos en salida/img/: {', '.join(e['missing'])}")
    if input("\n¿Guardar? (s/n): ").strip().lower() != "s":
        return
    new = not CSV.exists() or CSV.stat().st_size == 0
    with open(CSV, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=p.EDITOR_COLS)
        if new:
            w.writeheader()
        w.writerow(row)
    log_price(LOG, row["fecha"], row["producto"], row["tienda"], e["price"])  # every observed price feeds the sheet's price chart
    print("Guardado en chollos.csv.")
    if input("¿Publicar ahora? (s/n): ").strip().lower() == "s":
        for cmd in (["git", "add", "chollos.csv", "precios_vistos.csv"], ["git", "commit", "-m", f"Chollo: {e['name'][:60]}"], ["git", "push"]):
            subprocess.run(cmd, cwd=p.HERE, check=True)
        print("Subido. La web se actualiza sola en uno o dos minutos.")


if __name__ == "__main__":
    main()
