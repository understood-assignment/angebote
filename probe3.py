"""Dritter Lauf.

1. WEZ:      liest die Angebote richtig aus  -> data/wez.json
2. Kaufland: liest die Angebote richtig aus  -> data/kaufland.json
3. Aldi:     untersucht den Datenblock der Seite (nur Bericht)
4. Lidl:     sucht die Daten-Schnittstelle des Prospekt-Viewers (nur Bericht)

Der Bericht liegt danach in data/probe3_report.md
"""
import json
import re
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup

KOPF = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9",
}

zeilen = []


def z(text=""):
    zeilen.append(str(text))


def kurz(text, n):
    return re.sub(r"\s+", " ", str(text))[:n]


def abrufen(url, extra=None):
    kopf = dict(KOPF)
    if extra:
        kopf.update(extra)
    anfrage = urllib.request.Request(url, headers=kopf)
    with urllib.request.urlopen(anfrage, timeout=60) as antwort:
        return antwort.read().decode("utf-8", errors="replace")


def speichern(name, daten):
    Path("data").mkdir(exist_ok=True)
    Path(f"data/{name}").write_text(
        json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def umgebung(text, suche, vorher, nachher, nr=0):
    pos = -1
    for _ in range(nr + 1):
        pos = text.find(suche, pos + 1)
        if pos == -1:
            return None
    return text[max(0, pos - vorher): pos + nachher]


def form(x, tiefe=0, max_tiefe=5):
    """Kurze Beschreibung, wie ein JSON-Baum aufgebaut ist."""
    if isinstance(x, dict):
        if tiefe >= max_tiefe:
            return "{...}"
        teile = [f"{k}: {form(v, tiefe + 1, max_tiefe)}" for k, v in list(x.items())[:25]]
        return "{" + ", ".join(teile) + "}"
    if isinstance(x, list):
        if not x:
            return "[]"
        return f"[{len(x)}x {form(x[0], tiefe + 1, max_tiefe)}]"
    if isinstance(x, str):
        return repr(x[:30])
    return type(x).__name__ + "=" + str(x)[:12]


# ---------------------------------------------------------------- WEZ
def preis_aus(block):
    euro = block.select_one(".euro")
    cent = block.select_one(".cent")
    if not euro or not cent:
        return None
    try:
        return float(f"{euro.get_text(strip=True)}.{cent.get_text(strip=True)}")
    except ValueError:
        return None


def wez_parsen(html):
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    gueltig = re.search(
        r"G.ltig von \w+, den (\d{2}\.\d{2}\.\d{4}) bis \w+, den (\d{2}\.\d{2}\.\d{4})", text
    )
    ergebnis = []
    for item in soup.select("div.angebot__item"):
        eltern = item.find_parent(attrs={"data-wg": True})
        preise = []
        for feld in item.select(".angebot__item-price__container [class*=price]"):
            p = preis_aus(feld)
            if p is not None:
                preise.append({"klasse": " ".join(feld.get("class", [])), "preis": p})
        if not preise:
            for feld in item.select(".angebot__item-price__container div"):
                p = preis_aus(feld)
                if p is not None:
                    preise.append({"klasse": " ".join(feld.get("class", [])), "preis": p})

        absatz = item.select_one(".angebot__item-description p")
        fett_alle = [b.get_text(" ", strip=True) for b in absatz.find_all("b")] if absatz else []
        zeilen_roh = absatz.get_text("\n", strip=True).split("\n") if absatz else []
        gilt_muster = r"(Nur g|G)ültig"
        fett = [t for t in fett_alle if not re.match(gilt_muster, t)]
        rest = [t for t in zeilen_roh if t and t not in fett_alle]

        grund = next((t for t in rest if re.match(r"1\s*(kg|Ltr\.?|l)\s*=", t)), None)
        app = next((t for t in rest if t.startswith("Mit App")), None)
        gilt = next((t for t in fett_alle + rest if re.match(gilt_muster, t)), None)
        bild = item.select_one("img")

        ergebnis.append(
            {
                "markt": "WEZ",
                "id": eltern.get("id") if eltern else None,
                "kategorie": eltern.get("data-wg") if eltern else None,
                "name": " ".join(fett),
                "details": [t for t in rest if t not in (grund, app, gilt)],
                "preis": preise[0]["preis"] if preise else None,
                "preise_roh": preise,
                "grundpreis": grund,
                "app_grundpreis": app,
                "gueltig_hinweis": gilt,
                "bild": bild.get("src") if bild else None,
            }
        )
    return {
        "gueltig_von": gueltig.group(1) if gueltig else None,
        "gueltig_bis": gueltig.group(2) if gueltig else None,
        "angebote": ergebnis,
    }


def wez():
    z("## WEZ")
    html = abrufen("https://wez.de/angebote/")
    daten = wez_parsen(html)
    liste = daten["angebote"]
    z(f"Gueltig: {daten['gueltig_von']} bis {daten['gueltig_bis']}")
    z(f"Angebote gefunden: {len(liste)}")
    z(f"davon ohne Preis: {sum(1 for a in liste if a['preis'] is None)}")
    z(f"davon mit zwei Preisen: {sum(1 for a in liste if len(a['preise_roh']) > 1)}")
    z(f"Kategorien: {dict(Counter(a['kategorie'] for a in liste))}")
    z("Beispiele (die ersten 3 und zwei mit zwei Preisen):")
    beispiele = liste[:3] + [a for a in liste if len(a["preise_roh"]) > 1][:2]
    for a in beispiele:
        z("- " + kurz(json.dumps(a, ensure_ascii=False), 700))
    speichern("wez.json", daten)
    z()


# ---------------------------------------------------------------- Kaufland
def ssr_bloecke(html):
    for treffer in re.finditer(r"window\.SSR\['[^']+'\]\s*=\s*", html):
        try:
            obj, _ = json.JSONDecoder().raw_decode(html[treffer.end():])
        except ValueError:
            continue
        yield obj


def kaufland_sammeln(knoten, kontext, ergebnis):
    if isinstance(knoten, dict):
        neu = dict(kontext)
        for schluessel in ("dateFrom", "dateTo", "salesFrom", "salesTo"):
            if isinstance(knoten.get(schluessel), str):
                neu[schluessel] = knoten[schluessel]
        if "offerCategoryId" in knoten and isinstance(knoten.get("displayName"), str):
            neu["kategorie"] = knoten["displayName"]
        if "title" in knoten and "price" in knoten:
            eintrag = {"kontext": neu}
            eintrag["roh"] = knoten
            ergebnis.append(eintrag)
            return
        for wert in knoten.values():
            kaufland_sammeln(wert, neu, ergebnis)
    elif isinstance(knoten, list):
        for wert in knoten:
            kaufland_sammeln(wert, kontext, ergebnis)


def kaufland():
    z("## Kaufland")
    html = abrufen("https://filiale.kaufland.de/angebote/uebersicht.html")
    ergebnis = []
    komponenten = []
    for obj in ssr_bloecke(html):
        komponenten.append(obj.get("component") if isinstance(obj, dict) else type(obj).__name__)
        kaufland_sammeln(obj, {}, ergebnis)
    z(f"SSR-Bloecke: {komponenten}")
    z(f"Angebote gefunden: {len(ergebnis)}")
    if not ergebnis:
        z("Nichts gefunden.")
        z()
        return
    schluessel = Counter()
    for e in ergebnis:
        schluessel.update(e["roh"].keys())
    z(f"Felder pro Angebot (Name: Anzahl): {dict(schluessel.most_common(40))}")
    kategorien = Counter(e["kontext"].get("kategorie") for e in ergebnis)
    z(f"Kategorien: {dict(kategorien)}")
    zeitraeume = Counter(
        (e["kontext"].get("dateFrom"), e["kontext"].get("dateTo")) for e in ergebnis
    )
    z(f"Zeitraeume (von, bis): {dict(zeitraeume)}")
    z("Beispiele (3 vollstaendige Angebote):")
    for e in ergebnis[:: max(1, len(ergebnis) // 3)][:3]:
        z("- " + kurz(json.dumps(e, ensure_ascii=False), 1400))
    speichern("kaufland.json", ergebnis)
    z()


# ---------------------------------------------------------------- Aldi
def finde(knoten, pfad, test, treffer, limit=3):
    if len(treffer) >= limit:
        return
    if isinstance(knoten, dict):
        if test(knoten):
            treffer.append((pfad, knoten))
            return
        for k, v in knoten.items():
            finde(v, pfad + [k], test, treffer, limit)
    elif isinstance(knoten, list):
        for i, v in enumerate(knoten):
            finde(v, pfad + [i], test, treffer, limit)


def aldi():
    z("## Aldi")
    html = abrufen("https://www.aldi-nord.de/angebote.html")
    z(f"Groesse: {len(html)}")
    m = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            daten = json.loads(m.group(1))
            z(f"__NEXT_DATA__ gefunden, {len(m.group(1))} Zeichen. Oberste Schluessel: {list(daten)[:10]}")
            z("Form: " + kurz(form(daten, 0, 4), 1500))

            def hat_chicoree(d):
                return any(isinstance(v, str) and re.search("chicor", v, re.I) for v in d.values())

            treffer = []
            finde(daten, [], hat_chicoree, treffer, 2)
            for pfad, knoten in treffer:
                z(f"Chicoree-Fund unter Pfad {pfad}:")
                z(kurz(json.dumps(knoten, ensure_ascii=False), 1500))

            def sieht_aus_wie_angebot(d):
                namen = [k for k in d if re.search(r"name|title|bezeich", k, re.I)]
                preise = [k for k in d if re.search(r"price|preis", k, re.I)]
                return bool(namen and preise)

            treffer = []
            finde(daten, [], sieht_aus_wie_angebot, treffer, 3)
            z(f"Angebotsaehnliche Eintraege (erste {len(treffer)}):")
            for pfad, knoten in treffer:
                z(f"- Pfad {pfad}: " + kurz(json.dumps(knoten, ensure_ascii=False), 900))
        except ValueError as fehler:
            z(f"__NEXT_DATA__ nicht lesbar: {fehler}")
    else:
        z("Kein __NEXT_DATA__-Block mit Skript-Kennung gefunden.")

    ausschnitt = umgebung(html, "produkt/chicoree", 1800, 600)
    z("HTML rund um den ersten Chicoree-Link:")
    z(ausschnitt or "nicht gefunden")
    alt = umgebung(html, "Ab-Mi-13-5", 300, 700)
    z("HTML rund um den alten Mai-Anker:")
    z(alt or "nicht gefunden")
    z()


# ---------------------------------------------------------------- Lidl
def lidl():
    z("## Lidl")
    js = abrufen("https://lidl.leaflets.schwarz/assets/index-db1e7dc5.js")
    z(f"Viewer-Code: {len(js)} Zeichen")
    for suche in ("flyer_identifier", "region_id", "flyerIdentifier", "/flyer", "getFlyer"):
        stellen = [m.start() for m in re.finditer(re.escape(suche), js)]
        z(f"Suche '{suche}': {len(stellen)} Stellen")
        for pos in stellen[:2]:
            z("  ..." + kurz(js[max(0, pos - 250): pos + 250], 520) + "...")

    kopf = {
        "Accept": "application/json",
        "Origin": "https://lidl.leaflets.schwarz",
        "Referer": "https://lidl.leaflets.schwarz/",
    }
    basis = "https://endpoints.leaflets.schwarz/v4/flyer"
    lidl_id = "aktionsprospekt-14-12-2026-19-12-2026-9921bf"
    kaufland_id = "DE_de_KDZ1_3000_D51-P"
    versuche = {
        "lidl_mit_region": f"{basis}?flyer_identifier={lidl_id}&region_id=0&region_code=0",
        "lidl_ohne_region": f"{basis}?flyer_identifier={lidl_id}",
        "kaufland_mit_region": f"{basis}?flyer_identifier={kaufland_id}&region_id=0&region_code=0",
    }
    for name, url in versuche.items():
        z(f"### Versuch {name}")
        z(f"URL: {url}")
        try:
            text = abrufen(url, kopf)
        except urllib.error.HTTPError as fehler:
            z(f"HTTP-Fehler {fehler.code}: {kurz(fehler.read().decode('utf-8', 'replace'), 300)}")
            continue
        except Exception as fehler:
            z(f"FEHLER: {fehler}")
            continue
        z(f"Antwort: {len(text)} Zeichen. Anfang: {kurz(text, 300)}")
        try:
            daten = json.loads(text)
        except ValueError:
            z("Keine gueltige JSON-Antwort.")
            continue
        Path("data/raw").mkdir(parents=True, exist_ok=True)
        Path(f"data/raw/flyer_{name}.json").write_text(text, encoding="utf-8")
        z("Form: " + kurz(form(daten, 0, 6), 2500))

        def hat_preis(d):
            return any(re.search(r"price|preis", k, re.I) for k in d) and any(
                re.search(r"title|name", k, re.I) for k in d
            )

        treffer = []
        finde(daten, [], hat_preis, treffer, 3)
        z(f"Eintraege mit Preis und Name (erste {len(treffer)}):")
        for pfad, knoten in treffer:
            z(f"- Pfad {pfad}: " + kurz(json.dumps(knoten, ensure_ascii=False), 900))
    z()


def main():
    z("# Dritter Testbericht")
    z()
    for funktion in (wez, kaufland, aldi, lidl):
        try:
            funktion()
        except Exception as fehler:
            z(f"FEHLER in {funktion.__name__}: {type(fehler).__name__}: {fehler}")
            z()
    Path("data").mkdir(exist_ok=True)
    Path("data/probe3_report.md").write_text("\n".join(zeilen), encoding="utf-8")
    print("\n".join(zeilen))


if __name__ == "__main__":
    main()
