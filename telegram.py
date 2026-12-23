"""Post new deals from the published page to the Telegram channel. Runs in CI after the deploy.
Needs the secrets TELEGRAM_TOKEN (from @BotFather) and TELEGRAM_CHAT (e.g. @ektetilbud; the bot must be a channel admin).
Without them it only prints what it would send. A deal is posted again only if its price changes.
Usage: python telegram.py"""
import json, os, re, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PAGE, POSTED = HERE / "salida" / "index.html", HERE / "telegram_publicados.txt"
PER_RUN = 3  # a few posts per run so the channel isn't flooded; the rest go out on the next run


def slug(d):
    """Same as slug() in salida/app.js, so the link opens the deal's sheet."""
    s = f"{d['name']}-{d['store']}".lower().replace("æ", "ae").replace("ø", "o").replace("å", "a")
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", s)).strip("-")[:90]


def kr(n):
    return f"{round(n):,}".replace(",", " ") + " kr"


def message(d):
    lines = [d["name"], f"{kr(d['price'])} hos {d['store']}. Vanligvis {kr(d['ref'])}, nå {d['real']} % billigere "
                        "og den laveste prisen i butikken de siste 30 dagene."]
    if d.get("claimed") and d["claimed"] > d["real"]:
        lines.append(f"Butikken oppgir −{d['claimed']} %.")
    return "\n".join(lines + [f"https://ektetilbud.no/#{slug(d)}"])


def pending(deals, posted):
    """Live deals not yet posted at this price, hottest first (same order as the page)."""
    # any colour of the product counts as posted: which one leads the card can change from day to day
    return [d for d in sorted(deals, key=lambda x: -x["t"]) if not d.get("expired")
            and not any(f"{slug(v)}|{v['price']:g}" in posted for v in [d, *d.get("more", [])])]


def main():
    data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', PAGE.read_text(encoding="utf-8"), re.S)[1])
    posted = set(POSTED.read_text(encoding="utf-8").split("\n")) if POSTED.exists() else set()
    todo, token, chat = pending(data["deals"], posted)[:PER_RUN], os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT")
    for d in todo:
        text = message(d)
        if not (token and chat):
            print(f"(sin TELEGRAM_TOKEN/TELEGRAM_CHAT, no se envía)\n{text}\n")
            continue
        body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=20) as r:
            if not json.load(r).get("ok"):
                sys.exit(f"Telegram rechazó el mensaje de {d['name']}")
        with open(POSTED, "a", encoding="utf-8", newline="\n") as f:  # saved after each send, so a failure never reposts
            f.write(f"{slug(d)}|{d['price']:g}\n")
        print(f"Publicado: {d['name']}")
        time.sleep(3)


if __name__ == "__main__":
    main()
