"""Testskript: ruft die Angebotsseiten der vier Maerkte ab und schreibt einen Bericht.

Es speichert die rohen Seiten unter data/raw/ und einen Bericht unter data/probe_report.md.
Damit sehen wir, was auf den Seiten wirklich drinsteht, bevor wir die eigentlichen Leser bauen.
"""
import re
import urllib.request
from pathlib import Path

SEITEN = {
    "aldi": "https://www.aldi-nord.de/angebote.html",
    "wez": "https://wez.de/angebote/",
    "lidl-uebersicht": "https://www.lidl.de/c/online-prospekte/s10005610",
    "lidl-prospekt": "https://www.lidl.de/l/prospekte/aktionsprospekt-14-12-2026-19-12-2026-9921bf/ar/0?_ab=1&lf=HHZ",
    "kaufland-uebersicht": "https://filiale.kaufland.de/prospekte.html",
    "kaufland-angebote": "https://filiale.kaufland.de/angebote/uebersicht.html",
    "kaufland-prospekt": "https://leaflets.kaufland.com/de-DE/DE_de_KDZ1_3000_D51-P/ar/3000",
}

KOPF = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9",
}

URL_MUSTER = re.compile(r"""https?://[^\s"'<>\\)]+""")
HINWEIS_WOERTER = ("json", "api", "leaflet", "prospekt", "offer", "angebot", "catalog")


def abrufen(url):
    anfrage = urllib.request.Request(url, headers=KOPF)
    with urllib.request.urlopen(anfrage, timeout=30) as antwort:
        return antwort.status, antwort.read().decode("utf-8", errors="replace")


def main():
    roh = Path("data/raw")
    roh.mkdir(parents=True, exist_ok=True)
    zeilen = ["# Testbericht", ""]

    for name, url in SEITEN.items():
        zeilen.append(f"## {name}")
        zeilen.append(f"URL: {url}")
        try:
            status, text = abrufen(url)
        except Exception as fehler:  # bewusst breit: wir wollen jeden Fehler im Bericht sehen
            zeilen.append(f"FEHLER: {fehler}")
            zeilen.append("")
            continue

        (roh / f"{name}.html").write_text(text, encoding="utf-8")
        euro = len(re.findall(r"€|&euro;", text))
        preise = len(re.findall(r"\d+[.,]\d{2}", text))
        ldjson = text.count("application/ld+json")
        nextdata = "__NEXT_DATA__" in text

        zeilen.append(f"Status: {status}, Groesse: {len(text)} Zeichen")
        zeilen.append(
            f"Euro-Zeichen: {euro}, preisaehnliche Zahlen: {preise}, "
            f"ld+json-Bloecke: {ldjson}, __NEXT_DATA__: {nextdata}"
        )

        gefunden = []
        for treffer in URL_MUSTER.findall(text):
            if any(wort in treffer.lower() for wort in HINWEIS_WOERTER) and treffer not in gefunden:
                gefunden.append(treffer)
        zeilen.append(f"Interessante Links ({min(len(gefunden), 40)} von {len(gefunden)}):")
        for treffer in gefunden[:40]:
            zeilen.append(f"- {treffer}")
        zeilen.append("")

    Path("data/probe_report.md").write_text("\n".join(zeilen), encoding="utf-8")
    print("\n".join(zeilen))


if __name__ == "__main__":
    main()
