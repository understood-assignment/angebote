"""Zweiter Test: schaut genauer in die vier Maerkte hinein.

Ergebnis: data/probe2_report.md
"""
import io
import json
import re
import urllib.request
from collections import Counter
from pathlib import Path

KOPF = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9",
}

zeilen = []


def z(text=""):
    zeilen.append(text)


def kurz(text, n):
    return re.sub(r"\s+", " ", text)[:n]


def abrufen(url, binaer=False):
    anfrage = urllib.request.Request(url, headers=KOPF)
    with urllib.request.urlopen(anfrage, timeout=60) as antwort:
        daten = antwort.read()
    return daten if binaer else daten.decode("utf-8", errors="replace")


def umgebung(text, suche, vorher, nachher, nr=0):
    pos = -1
    for _ in range(nr + 1):
        pos = text.find(suche, pos + 1)
        if pos == -1:
            return None
    return text[max(0, pos - vorher): pos + nachher]


def aldi():
    z("## Aldi")
    html = abrufen("https://www.aldi-nord.de/angebote.html")
    bloecke = re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S
    )
    z(f"ld+json-Bloecke: {len(bloecke)}")
    typen = Counter()
    for block in bloecke:
        try:
            daten = json.loads(block)
        except Exception:
            typen["unlesbar"] += 1
            continue
        typen[str(daten.get("@type")) if isinstance(daten, dict) else "liste"] += 1
    z(f"Typen: {dict(typen)}")
    produkte = [b for b in bloecke if '"Product"' in b]
    z(f"Bloecke mit Product: {len(produkte)}")
    for block in produkte[:5]:
        z("Beispiel: " + kurz(block, 600))
    anker = sorted(set(re.findall(r"#(Ab-[A-Za-z0-9\-]+)", html)))
    z("Anker (zeigen die Aktionswochen): " + ", ".join(anker[:40]))
    daten = sorted(set(re.findall(r"20\d\d-\d\d-\d\d", html)))
    z("Datumsangaben JJJJ-MM-TT: " + ", ".join(daten[:30]))
    z()


def wez():
    z("## WEZ")
    html = abrufen("https://wez.de/angebote/")
    for treffer in re.findall(r"G.ltig von[^<]{0,80}", html)[:5]:
        z("Gueltigkeit: " + kurz(treffer, 120))
    ausschnitt = None
    for suche in ("Fleischsalat", "Bauerngut", "<h2"):
        ausschnitt = umgebung(html, suche, 1500, 1800)
        if ausschnitt:
            z(f"HTML-Ausschnitt um '{suche}':")
            z(ausschnitt)
            break
    z()


def kaufland_seite():
    z("## Kaufland Angebotsseite")
    html = abrufen("https://filiale.kaufland.de/angebote/uebersicht.html")
    z(f"Groesse: {len(html)}, '\"price\"': {html.count(chr(34) + 'price' + chr(34))}, "
      f"'\"title\"': {html.count(chr(34) + 'title' + chr(34))}")
    skripte = re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S)
    lang = sorted(skripte, key=lambda s: len(s[1]), reverse=True)[:12]
    for attribute, inhalt in lang:
        z(f"Script ({len(inhalt)} Zeichen) Attribute: {kurz(attribute, 100)} | Anfang: {kurz(inhalt, 150)}")
    for suche in ('"price"', "&euro;", "€"):
        ausschnitt = umgebung(html, suche, 600, 900)
        if ausschnitt:
            z(f"Ausschnitt um {suche}:")
            z(ausschnitt)
            break
    z()


def kaufland_pdf():
    z("## Kaufland PDF")
    from pypdf import PdfReader

    url = (
        "https://assets.leaflets.schwarz/leaflets/pdfs/"
        "01a26057-eb3c-75eb-8f2f-d85f5c7de771/Kaufland-13-12-2026-19-12-2026-00.pdf"
    )
    daten = abrufen(url, binaer=True)
    leser = PdfReader(io.BytesIO(daten))
    z(f"Seiten: {len(leser.pages)}, Dateigroesse: {len(daten)} Bytes")
    for nummer in (1, 2, 5):
        if nummer < len(leser.pages):
            text = leser.pages[nummer].extract_text() or ""
            z(f"Seite {nummer + 1}, {len(text)} Zeichen Text. Anfang:")
            z(text[:1200])
    z()


def lidl_skript():
    z("## Lidl Viewer-Programmcode")
    js = abrufen("https://lidl.leaflets.schwarz/assets/index-db1e7dc5.js")
    z(f"Groesse: {len(js)} Zeichen")
    urls = sorted(set(re.findall(r"https?://[^\s\"'`\\)]+", js)))[:40]
    z("Adressen im Code:")
    for eintrag in urls:
        z(f"- {eintrag}")
    pfade = sorted(
        set(
            re.findall(
                r"[\"'`](/[A-Za-z0-9_\-/{}$.]*(?:api|v1|v2|v3|leaflet|flyer|page|product|offer)"
                r"[A-Za-z0-9_\-/{}$.?=&]*)[\"'`]",
                js,
            )
        )
    )[:60]
    z("Moegliche Pfade:")
    for eintrag in pfade:
        z(f"- {eintrag}")
    ausschnitt = umgebung(js, "endpoints", 300, 600)
    if ausschnitt:
        z("Ausschnitt um 'endpoints':")
        z(ausschnitt)
    z()


def main():
    z("# Zweiter Testbericht")
    z()
    for funktion in (aldi, wez, kaufland_seite, kaufland_pdf, lidl_skript):
        try:
            funktion()
        except Exception as fehler:
            z(f"FEHLER in {funktion.__name__}: {fehler}")
            z()
    Path("data").mkdir(exist_ok=True)
    Path("data/probe2_report.md").write_text("\n".join(zeilen), encoding="utf-8")
    print("\n".join(zeilen))


if __name__ == "__main__":
    main()
