"""Holt die Wochenangebote von Aldi Nord, Lidl, Kaufland und WEZ.

Ergebnis:
  data/angebote.json       alle Angebote in einheitlicher Form (liest die Seite)
  data/scrape_report.md    kurzer Bericht, was gefunden wurde (zum Pruefen)

Faellt ein Markt aus, bleiben dessen alte Angebote erhalten und werden als
"veraltet" markiert. So bleibt die Seite benutzbar.
"""
import hashlib
import html as htmllib
import json
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

JETZT = datetime.now(ZoneInfo("Europe/Berlin"))
HEUTE = JETZT.date()

# Weniger Angebote als das pro Markt gilt als Fehler (Seite geaendert oder blockiert)
MINDESTZAHL = 20

KOPF = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9",
}

BERICHT = []


def z(text=""):
    BERICHT.append(str(text))


# ------------------------------------------------------------ Hilfsfunktionen
def abrufen(url, extra=None, versuche=3):
    kopf = dict(KOPF)
    if extra:
        kopf.update(extra)
    letzter = None
    for nr in range(versuche):
        try:
            anfrage = urllib.request.Request(url, headers=kopf)
            with urllib.request.urlopen(anfrage, timeout=60) as antwort:
                return antwort.read().decode("utf-8", errors="replace")
        except Exception as fehler:  # bewusst breit, wir versuchen es nochmal
            letzter = fehler
            time.sleep(2 + nr * 3)
    raise letzter


def bereinigen(text):
    t = htmllib.unescape(str(text or ""))
    t = t.replace("\u2028", " ").replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


def zahl(wert):
    """Erste Zahl aus Text oder Zahl, sonst None. Komma und Punkt als Dezimalzeichen."""
    if wert is None:
        return None
    if isinstance(wert, (int, float)):
        return float(wert)
    m = re.search(r"\d+(?:[.,]\d+)?", str(wert))
    return float(m.group().replace(",", ".")) if m else None


def tokens(el):
    teile = [el.get("data-testid", "")] + list(el.get("class", []))
    return set(t.lower() for t in re.split(r"[^A-Za-z0-9]+", " ".join(teile)) if t)


def datum_ohne_jahr(tag, monat):
    """Tag.Monat ohne Jahr -> Datum in der Naehe von heute (Jahreswechsel beachtet)."""
    for jahr in (HEUTE.year, HEUTE.year + 1, HEUTE.year - 1):
        try:
            d = date(jahr, monat, tag)
        except ValueError:
            return None
        if abs((d - HEUTE).days) <= 180:
            return d
    return None


def samstag_nach(d):
    return d + timedelta(days=(5 - d.weekday()) % 7)


def iso(d):
    return d.isoformat() if d else None


def angebot(markt, name, **felder):
    name = bereinigen(name)
    basis = {
        "markt": markt,
        "name": name,
        "info": None,
        "beschr": None,
        "preis": None,
        "alt": None,
        "grund": None,
        "hinweis": None,
        "kat": None,
        "von": None,
        "bis": None,
        "bild": None,
        "link": None,
    }
    basis.update(felder)
    schluessel = f"{markt}|{name}|{basis['von']}|{basis['preis']}|{basis['info']}"
    basis["id"] = hashlib.sha1(schluessel.encode("utf-8")).hexdigest()[:10]
    return basis


def ohne_doppelte(liste):
    gesehen, ergebnis = set(), []
    for a in liste:
        if a["id"] in gesehen:
            continue
        gesehen.add(a["id"])
        ergebnis.append(a)
    return ergebnis


def html_auszug(el, n):
    return re.sub(r"\s+", " ", str(el))[:n]


# ------------------------------------------------------------ Aldi Nord
ALDI_ALT = {"old", "strike", "uvp", "regular", "before", "original", "previous", "was"}
ALDI_RABATT = {"discount", "percent", "saving", "reduction"}


def aldi_seite(html, diag):
    soup = BeautifulSoup(html, "html.parser")
    ergebnis = []
    aktion = None
    abschnitt = None
    for el in soup.select("h2, div.product-tile"):
        if el.name == "h2":
            if any("product-name" in k for k in el.get("class", [])):
                continue
            text = bereinigen(el.get_text(" "))
            m = re.match(r"Aktion\s+(?:Mo|Di|Mi|Do|Fr|Sa|So)\.?\s*(\d{1,2})\.(\d{1,2})", text)
            if m:
                aktion = datum_ohne_jahr(int(m.group(1)), int(m.group(2)))
                abschnitt = None
            elif text:
                abschnitt = text
            continue

        def txt(testid):
            e = el.select_one(f'[data-testid="{testid}"]')
            return bereinigen(e.get_text(" ")) if e else ""

        diag["testids"].update(e.get("data-testid") for e in el.select("[data-testid]"))
        name = txt("product-name")
        if not name:
            continue
        marke = txt("brand-name")
        preis = zahl(txt("tag-current-price-amount"))

        alt = None
        rabatt = None
        for e in el.select("[data-testid], [class]"):
            t = tokens(e)
            if alt is None and t & ALDI_ALT and not e.find(True):
                alt = zahl(e.get_text(" "))
            if rabatt is None and t & ALDI_RABATT and not e.find(True):
                rabatt = zahl(e.get_text(" "))
        # bekannte Felder aus dem Bericht: tag-cross-price(-strike-label), tag-promo-label
        # Streichpreis steht in tag-cross-price-label; tag-cross-price-strike-label ist oft nur das Wort "UVP"
        durchgestrichen = txt("tag-cross-price-label")
        vorsatz = txt("tag-cross-price-strike-label")
        if alt is None and durchgestrichen:
            alt = zahl(durchgestrichen)
        if alt is None and vorsatz:
            alt = zahl(vorsatz)
        if alt is not None and preis is not None and alt <= preis:
            alt = None
        if alt is None and el.select_one('[data-testid="tag-cross-price"]') and len(diag["aktions_html"]) < 6:
            ps = el.select_one('[data-testid="price-section"]')
            diag["aktions_html"].append("OHNE erkannten Altpreis: " + html_auszug(ps or el, 1200))
        aktionstexte = []
        for tid in ("tag-promo-label",) + (("tag-cross-price-label",) if alt is None else ()):
            t_ = txt(tid)
            if t_ and t_ != durchgestrichen and t_ not in aktionstexte:
                aktionstexte.append(t_)
        if alt is not None and vorsatz and zahl(vorsatz) is None:
            aktionstexte.append(vorsatz + "-Preis")  # z. B. "UVP-Preis": Streichpreis ist die Herstellerempfehlung
        if len(diag["aktions_html"]) < 2 and (aktionstexte or durchgestrichen):
            ps = el.select_one('[data-testid="price-section"]')
            diag["aktions_html"].append(html_auszug(ps or el, 1200))
        if alt is None and preis is not None and rabatt:
            diag["rabatt_ohne_alt"] += 1

        einheit = txt("tag-sales-unit")
        grund = txt("tag-base-price")
        if grund and not grund[0].isdigit():
            grund = "1 " + grund
        flaggen = [bereinigen(li.get_text(" ")) for li in el.select("ul[class*=flag] li")]
        link = el.select_one("a.product-tile__action")
        bild = el.select_one("img[src^=http]")
        bild_url = re.sub(r"wid=\d+", "wid=240", bild["src"]) if bild else None
        hinweis = ", ".join(f for f in flaggen + aktionstexte if f) or None
        if rabatt and alt is None:
            hinweis = (hinweis + ", " if hinweis else "") + f"-{rabatt:.0f} %"

        if preis is None:
            diag["ohne_preis"] += 1
            if len(diag["ohne_preis_html"]) < 3:
                ps = el.select_one('[data-testid="product-tile-content"]')
                diag["ohne_preis_html"].append(html_auszug(ps or el, 2000))
        ergebnis.append(
            angebot(
                "Aldi",
                f"{marke} {name}" if marke else name,
                info=einheit or None,
                preis=preis,
                alt=alt,
                grund=grund or None,
                hinweis=hinweis,
                kat=abschnitt,
                von=iso(aktion),
                bis=iso(samstag_nach(aktion)) if aktion else None,
                bild=bild_url,
                link=link["href"] if link and link.get("href") else None,
            )
        )
    return ergebnis


def aldi():
    z("## Aldi")
    diag = {"testids": Counter(), "ohne_preis": 0, "rabatt_ohne_alt": 0, "ohne_preis_html": [], "aktions_html": []}
    alle = aldi_seite(abrufen("https://www.aldi-nord.de/angebote.html"), diag)
    z(f"Aktuelle Woche: {len(alle)} Kacheln")
    try:
        vorschau = aldi_seite(
            abrufen("https://www.aldi-nord.de/angebote-vorschau.html?icp=angebotsseite_vorschau"), diag
        )
        z(f"Vorschau naechste Woche: {len(vorschau)} Kacheln")
        alle += vorschau
    except Exception as fehler:
        z(f"Vorschau nicht lesbar: {fehler}")
    alle = ohne_doppelte(alle)
    z(f"Angebote gesamt: {len(alle)}, ohne Preis: {diag['ohne_preis']}")
    z(f"Mit Rabatt-Angabe aber ohne Alt-Preis erkannt: {diag['rabatt_ohne_alt']}")
    z(f"Mit Alt-Preis: {sum(1 for a in alle if a['alt'])}")
    z(f"Zeitraeume: {dict(Counter((a['von'], a['bis']) for a in alle))}")
    z(f"Abschnitte: {dict(Counter(a['kat'] for a in alle).most_common(15))}")
    z(f"data-testid in den Kacheln: {dict(diag['testids'].most_common(25))}")
    mit_alt = [a for a in alle if a["alt"]][:2]
    ohne = [a for a in alle if a["preis"] is None][:2]
    z("Beispiele mit Alt-Preis / ohne Preis:")
    for a in mit_alt + ohne:
        z("- " + kurz_json(a, 500))
    for auszug in diag["ohne_preis_html"]:
        z("Rohes HTML einer Kachel ohne Preis (zur Kontrolle):")
        z(auszug)
    for auszug in diag["aktions_html"]:
        z("Rohes HTML eines Preisbereichs mit Aktionstext (zur Kontrolle):")
        z(auszug)
    return alle


# ------------------------------------------------------------ Lidl
def lidl_prospekte(uebersicht_html):
    gefunden = {}
    muster = r"aktionsprospekt-(\d{2})-(\d{2})-(\d{4})-(\d{2})-(\d{2})-(\d{4})-[0-9a-zA-Z]+"
    for m in re.finditer(muster, uebersicht_html):
        von = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        bis = date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
        gefunden[m.group(0)] = (von, bis)
    liste = sorted(((v, b, k) for k, (v, b) in gefunden.items()))
    aktuell = [e for e in liste if e[0] <= HEUTE <= e[1]]
    kuenftig = [e for e in liste if e[0] > HEUTE]
    auswahl = aktuell[:1] if aktuell else kuenftig[:1]
    rest = [e for e in kuenftig if e not in auswahl][:1]
    if rest and (rest[0][0] - HEUTE).days <= 8:
        auswahl += rest
    return auswahl


def lidl_normalisieren(roh, von, bis):
    kat = (roh.get("categoryPrimary") or "").split("/")
    kategorie = kat[1] if len(kat) > 1 else (kat[0] or None)
    alt = grund = None
    for schluessel, wert in roh.items():
        s = schluessel.lower()
        if alt is None and re.search(r"old|strike|uvp|rrp|before", s) and zahl(wert):
            alt = zahl(wert)
        if grund is None and re.search(r"base|basic|unitprice|perunit", s) and wert:
            grund = bereinigen(wert)
    link = roh.get("canonicalUrl")
    return angebot(
        "Lidl",
        roh.get("title"),
        beschr=bereinigen(roh.get("description"))[:200] or None,
        preis=zahl(roh.get("price")),
        alt=alt,
        grund=grund,
        kat=kategorie,
        von=iso(von),
        bis=iso(bis),
        bild=roh.get("image"),
        link=("https://www.lidl.de" + link) if link else None,
    )


def lidl():
    z("## Lidl")
    uebersicht = abrufen("https://www.lidl.de/c/online-prospekte/s10005610")
    auswahl = lidl_prospekte(uebersicht)
    z(f"Prospekte gewaehlt: {[(iso(v), iso(b), k) for v, b, k in auswahl]}")
    kopf = {
        "Accept": "application/json",
        "Origin": "https://lidl.leaflets.schwarz",
        "Referer": "https://lidl.leaflets.schwarz/",
    }
    alle, felder = [], Counter()
    for von, bis, kennung in auswahl:
        url = f"https://endpoints.leaflets.schwarz/v4/flyer?flyer_identifier={kennung}"
        daten = json.loads(abrufen(url, kopf))
        produkte = (daten.get("flyer") or {}).get("products") or {}
        z(f"{kennung}: {len(produkte)} Produkte")
        for roh in produkte.values():
            felder.update(roh.keys())
            alle.append(lidl_normalisieren(roh, von, bis))
    alle = [a for a in alle if a["name"]]
    alle = ohne_doppelte(alle)
    z(f"Angebote gesamt: {len(alle)}, ohne Preis: {sum(1 for a in alle if a['preis'] is None)}")
    z(f"Felder der Produkte: {dict(felder.most_common(30))}")
    z(f"Mit Alt-Preis: {sum(1 for a in alle if a['alt'])}, mit Grundpreis: {sum(1 for a in alle if a['grund'])}")
    z(f"Kategorien: {dict(Counter(a['kat'] for a in alle).most_common(15))}")
    z("Beispiele:")
    for a in alle[:2]:
        z("- " + kurz_json(a, 500))
    return alle


# ------------------------------------------------------------ Kaufland
def kaufland_walk(knoten, kontext, ergebnis):
    if isinstance(knoten, dict):
        neu = dict(kontext)
        if "offerCategoryId" in knoten and isinstance(knoten.get("displayName"), str):
            neu["kat"] = knoten["displayName"]
        if "title" in knoten and "price" in knoten:
            ergebnis.append((neu, knoten))
            return
        for wert in knoten.values():
            kaufland_walk(wert, neu, ergebnis)
    elif isinstance(knoten, list):
        for wert in knoten:
            kaufland_walk(wert, kontext, ergebnis)


def kaufland_normalisieren(kontext, roh):
    titel = bereinigen(roh.get("title"))
    untertitel = bereinigen(roh.get("subtitle"))
    name = f"{titel} {untertitel}".strip()
    grund = bereinigen(roh.get("formattedBasePrice") or roh.get("basePrice")).strip("() ") or None
    karte = roh.get("loyaltyFormattedPrice")
    return angebot(
        "Kaufland",
        name,
        info=bereinigen(roh.get("unit")) or None,
        beschr=bereinigen(roh.get("detailDescription"))[:200] or None,
        preis=zahl(roh.get("formattedPrice")) if roh.get("formattedPrice") else zahl(roh.get("price")),
        alt=zahl(roh.get("formattedOldPrice")),
        grund=grund,
        hinweis=f"Mit Kaufland Card: {bereinigen(karte)}" if karte else None,
        kat=kontext.get("kat"),
        von=roh.get("salesFrom") or roh.get("dateFrom"),
        bis=roh.get("salesTo") or roh.get("dateTo"),
        bild=roh.get("listImage"),
        link="https://filiale.kaufland.de/angebote/uebersicht.html",
    )


def kaufland():
    z("## Kaufland")
    html = abrufen("https://filiale.kaufland.de/angebote/uebersicht.html")
    treffer = []
    for m in re.finditer(r"window\.SSR\['[^']+'\]\s*=\s*", html):
        try:
            obj, _ = json.JSONDecoder().raw_decode(html[m.end():])
        except ValueError:
            continue
        kaufland_walk(obj, {}, treffer)
    z(f"Roh gefunden: {len(treffer)}")
    uebersprungen = Counter()
    paare = []
    for kontext, roh in treffer:
        kat = kontext.get("kat") or ""
        if "Filiale" in kat:  # Angebote, die nur in einer einzelnen Filiale gelten
            uebersprungen[kat] += 1
            continue
        a = kaufland_normalisieren(kontext, roh)
        if a["name"]:
            paare.append((roh.get("offerId"), a))
    gesehen, ergebnis = set(), []
    for nr, a in paare:
        if nr in gesehen:
            continue
        gesehen.add(nr)
        ergebnis.append(a)
    ergebnis = ohne_doppelte(ergebnis)
    z(f"Uebersprungen (nur eine Filiale): {dict(uebersprungen)}")
    z(f"Angebote gesamt: {len(ergebnis)}, ohne Preis: {sum(1 for a in ergebnis if a['preis'] is None)}")
    z(f"Mit Alt-Preis: {sum(1 for a in ergebnis if a['alt'])}, mit Grundpreis: {sum(1 for a in ergebnis if a['grund'])}")
    z(f"Zeitraeume: {dict(Counter((a['von'], a['bis']) for a in ergebnis))}")
    z("Beispiele:")
    for a in ergebnis[:2]:
        z("- " + kurz_json(a, 500))
    return ergebnis


# ------------------------------------------------------------ WEZ
def wez_preise(item):
    """Alle Preise im Angebot in der Reihenfolge der Seite."""
    preise = []
    for euro in item.select(".euro"):
        cent = euro.find_next_sibling(class_="cent") or euro.parent.select_one(".cent")
        if not cent:
            continue
        try:
            wert = float(f"{euro.get_text(strip=True)}.{cent.get_text(strip=True)}")
        except ValueError:
            continue
        klassen = " ".join(euro.parent.get("class", []))
        preise.append((wert, klassen))
    return preise


def wez_parsen(html):
    soup = BeautifulSoup(html, "html.parser")
    kopf = re.search(
        r"G.ltig von \w+, den (\d{2})\.(\d{2})\.(\d{4}) bis \w+, den (\d{2})\.(\d{2})\.(\d{4})",
        soup.get_text(" ", strip=True),
    )
    kopf_von = kopf_bis = None
    if kopf:
        g = [int(x) for x in kopf.groups()]
        kopf_von, kopf_bis = date(g[2], g[1], g[0]), date(g[5], g[4], g[3])

    ergebnis, zwei_preise = [], 0
    for item in soup.select("div.angebot__item"):
        eltern = item.find_parent(attrs={"data-wg": True})
        absatz = item.select_one(".angebot__item-description p")
        if not absatz:
            continue
        gilt_muster = r"(Nur g|G)ültig"
        fett_alle = [b.get_text(" ", strip=True) for b in absatz.find_all("b")]
        zeilen_roh = [t for t in absatz.get_text("\n", strip=True).split("\n") if t]
        fett = [t for t in fett_alle if not re.match(gilt_muster, t)]
        rest = [t for t in zeilen_roh if t not in fett_alle]
        grund = next((t for t in rest if re.match(r"1\s*(kg|Ltr\.?|l)\s*=", t)), None)
        app = next((t for t in rest if t.startswith("Mit App")), None)
        gilt = next((t for t in fett_alle + zeilen_roh if re.match(gilt_muster, t)), None)
        details = [t for t in rest if t not in (grund, app, gilt) and not t.startswith("Ø")]
        regal = next((t for t in rest if t.startswith("Ø")), None)

        von, bis = kopf_von, kopf_bis
        if gilt:
            # "Gültig von Donnerstag 17.12. bis Samstag 19.12.2026"
            m = re.search(r"von \w+ (\d{1,2})\.(\d{1,2})\. bis \w+ (\d{1,2})\.(\d{1,2})\.(\d{4})", gilt)
            # "Nur gültig am Samstag 19.12.2026"
            n = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", gilt)
            try:
                if m:
                    jahr = int(m.group(5))
                    von = date(jahr, int(m.group(2)), int(m.group(1)))
                    bis = date(jahr, int(m.group(4)), int(m.group(3)))
                elif n:
                    von = bis = date(int(n.group(3)), int(n.group(2)), int(n.group(1)))
            except ValueError:
                pass

        preise = wez_preise(item)
        preis = preise[0][0] if preise else None
        hinweis = None
        ae = item.select_one(".apppreis-euro")
        ac = item.select_one(".apppreis-cent")
        if ae and ac and ae.get_text(strip=True).isdigit() and ac.get_text(strip=True).isdigit():
            zwei_preise += 1
            hinweis = f"App-Preis: {int(ae.get_text(strip=True))},{ac.get_text(strip=True)} €"
            if app:
                hinweis += f" ({app})"
        elif app:
            hinweis = app
        pb = item.select_one(".pbpunkte")
        if pb and preis is None:
            euro_pb = item.select(".pbtexteuro")
            hinweis = ((hinweis + " | ") if hinweis else "") + f"{pb.get_text(strip=True)} Extra°Punkte" + (
                f" {euro_pb[-1].get_text(strip=True)}" if euro_pb else "")
        if regal:
            hinweis = (hinweis + " | " if hinweis else "") + regal

        bild = item.select_one("img")
        name = " ".join(fett)
        if not name:
            continue
        ergebnis.append(
            angebot(
                "WEZ",
                name,
                info=" | ".join(details) or None,
                preis=preis,
                grund=grund,
                hinweis=hinweis,
                kat=eltern.get("data-wg") if eltern else None,
                von=iso(von),
                bis=iso(bis),
                bild=bild.get("src") if bild else None,
                link="https://wez.de/angebote/",
            )
        )
    return ergebnis, zwei_preise, soup


def wez():
    z("## WEZ")
    html = abrufen("https://wez.de/angebote/")
    liste, zwei, soup = wez_parsen(html)
    liste = ohne_doppelte(liste)
    z(f"Angebote gesamt: {len(liste)}, ohne Preis: {sum(1 for a in liste if a['preis'] is None)}")
    z(f"Mit zweitem Preis: {zwei}")
    z(f"Zeitraeume: {dict(Counter((a['von'], a['bis']) for a in liste))}")
    z("Beispiele:")
    for a in liste[:2]:
        z("- " + kurz_json(a, 500))
    z("Rohes HTML eines Angebots mit 'Mit App' (zur Kontrolle):")
    for item in soup.select("div.angebot__item"):
        if "Mit App" in item.get_text() or len(item.select(".euro")) > 1:
            z(html_auszug(item, 1800))
            break
    z("Rohes HTML eines Angebots ohne Preis (zur Kontrolle):")
    for item in soup.select("div.angebot__item"):
        if not item.select(".euro"):
            z(html_auszug(item, 1200))
            break
    return liste


# ------------------------------------------------------------ Hauptteil
def kurz_json(objekt, n):
    return re.sub(r"\s+", " ", json.dumps(objekt, ensure_ascii=False))[:n]


def alte_daten():
    pfad = Path("data/angebote.json")
    if pfad.exists():
        try:
            return json.loads(pfad.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def main():
    alt = alte_daten()
    alte_angebote = alt.get("angebote", [])
    alter_status = alt.get("maerkte", {})
    alle, status = [], {}
    z(f"# Bericht vom {JETZT:%d.%m.%Y %H:%M}")
    z()
    for markt, funktion in (("Aldi", aldi), ("Lidl", lidl), ("Kaufland", kaufland), ("WEZ", wez)):
        try:
            liste = funktion()
            if len(liste) < MINDESTZAHL:
                raise RuntimeError(f"nur {len(liste)} Angebote gefunden")
            alle += liste
            status[markt] = {"status": "ok", "anzahl": len(liste), "stand": JETZT.isoformat(timespec="minutes")}
        except Exception as fehler:
            meldung = f"{type(fehler).__name__}: {fehler}"
            z(f"FEHLER bei {markt}: {meldung}")
            behalten = [a for a in alte_angebote if a.get("markt") == markt]
            alle += behalten
            status[markt] = {
                "status": "veraltet",
                "anzahl": len(behalten),
                "stand": alter_status.get(markt, {}).get("stand"),
                "meldung": meldung[:200],
            }
        z()

    Path("data").mkdir(exist_ok=True)
    ausgabe = {"erstellt": JETZT.isoformat(timespec="minutes"), "maerkte": status, "angebote": alle}
    Path("data/angebote.json").write_text(
        json.dumps(ausgabe, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    z("## Zusammenfassung")
    for markt, s in status.items():
        z(f"- {markt}: {s['status']}, {s['anzahl']} Angebote")
    Path("data/scrape_report.md").write_text("\n".join(BERICHT), encoding="utf-8")
    print("\n".join(BERICHT))


if __name__ == "__main__":
    main()
