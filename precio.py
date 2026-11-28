"""Log prices you have seen yourself into precios_vistos.csv (feeds the sheet's price chart). Pick the deal from a list,
so product and store are spelled exactly as in chollos.csv. Dates can go back up to 365 days.
Usage: python precio.py        (Enter on an empty choice finishes)"""
import csv, datetime as dt, subprocess, sys
import pipeline as p

LOG = p.HERE / "precios_vistos.csv"


def log_price(path, day, product, store, price):
    """Append one observed price; writes the header if the file is new or empty."""
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if f.tell() == 0:
            w.writerow(["fecha", "producto", "tienda", "precio"])
        w.writerow([day, product, store, f"{price:g}"])


def check(day_raw, price_raw, today):
    """-> (iso day, price) or ValueError with a message in Spanish."""
    day = dt.date.fromisoformat(day_raw) if day_raw else today
    if day > today or (today - day).days > 365:
        raise ValueError("la fecha tiene que estar entre hoy y hace 365 días")
    price = p.num(price_raw)
    if not price or price <= 0:
        raise ValueError("el precio tiene que ser un número mayor que 0")
    return day.isoformat(), price


def products():
    """Unique (product, store) pairs from chollos.csv, newest first."""
    with open(p.HERE / "chollos.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return list(dict.fromkeys((r["producto"].strip(), r["tienda"].strip()) for r in reversed(rows) if r.get("producto")))


def main():
    pairs, today, added = products(), dt.date.today(), 0
    for i, (prod, store) in enumerate(pairs, 1):
        print(f"{i:>2}. {prod} · {store}")
    while (choice := input("\nNúmero del producto (Enter = terminar): ").strip()):
        if not choice.isdigit() or not 1 <= int(choice) <= len(pairs):
            print("Ese número no está en la lista.")
            continue
        prod, store = pairs[int(choice) - 1]
        try:
            day, price = check(input("Fecha en que viste el precio (AAAA-MM-DD, Enter = hoy): ").strip(),
                               input("Precio que viste (kr): ").strip(), today)
        except ValueError as x:
            print(f"No se guarda: {x}")
            continue
        log_price(LOG, day, prod, store, price)
        added += 1
        print(f"Guardado: {day} · {prod} · {store} · {price:g} kr")
    if added and input(f"\n{added} precio(s) guardados. ¿Publicar ahora? (s/n): ").strip().lower() == "s":
        for cmd in (["git", "add", "precios_vistos.csv"], ["git", "commit", "-m", f"Precios vistos: {added} nuevos"], ["git", "push"]):
            subprocess.run(cmd, cwd=p.HERE, check=True)
        print("Subido. La web se actualiza sola en uno o dos minutos.")


if __name__ == "__main__":
    sys.exit(main())
