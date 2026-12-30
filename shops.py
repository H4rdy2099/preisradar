"""Angebotsseiten großer Shops: Alternate, Caseking, Logitech G und JBL.

Gelesen werden nur normale Übersichtsseiten und nur, wenn die robots.txt des Shops es erlaubt.
Lehnt ein Shop den Abruf ab, wird das als Fehler angezeigt und nicht umgangen.
"""
import gzip
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import preisbot as bot
from razer import erlaubt

EURO = r"(\d{1,3}(?:\.\d{3})*,\d\d)"


def hole(shop, url):
    anfrage = urllib.request.Request(url, headers={
        "User-Agent": "Preisradar/3 (privat)", "Accept-Encoding": "gzip", "Accept-Language": "de-DE,de"})
    try:
        with urllib.request.urlopen(anfrage, timeout=40) as a:
            roh = a.read()
            if a.headers.get("Content-Encoding") == "gzip":
                roh = gzip.decompress(roh)
            return roh.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise bot.QuellenFehler(f"{shop} antwortet mit Fehler {e.code}") from None
    except OSError:
        raise bot.QuellenFehler(f"{shop} ist nicht erreichbar") from None


def text(stueck):
    stueck = re.sub(r"<!--.*?-->|<(script|style)\b.*?</\1>", "", stueck, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(html.unescape(re.sub(r"<[^>]*>", " ", stueck)))).strip()


def suche(muster, stueck, sonst=""):
    m = re.search(muster, stueck, re.S)
    return m.group(1) if m else sonst


def deal(shop, basis, nr, titel, neu, alt, link, bild, typ="", belegt=False):
    if not titel or not neu or not alt or not 10 <= neu < alt:
        return None
    return {"id": f"shop:{shop}:{nr}", "quelle": shop, "haendler": shop + " Shop", "titel": titel[:160], "typ": typ,
            "preis": neu, "vorher": alt, "prozent": bot.rabatt(neu, alt), "marke": "",
            "link": urllib.parse.urljoin(basis, html.unescape(link)),
            "bild": urllib.parse.urljoin(basis, html.unescape(bild)) if bild else "",
            "preisfehler": False, "alarm": False, "live": True, "unsicher": not belegt,
            "vorher_name": "Bestpreis der letzten 30 Tage" if belegt else "Früherer Preis laut Shop"}


def alternate(seite, basis, typ):
    for k in re.split(r'(?=<a [^>]*class="card productBox)', seite)[1:]:
        if 'data-sold-out="true"' in k or 'data-reserved="true"' in k:
            continue
        link = suche(r'<a [^>]*?href="([^"]+)"', k)
        name = suche(r'class="product-name[^"]*"[^>]*>(.*?)</div>', k)
        sub = text(suche(r'class="product-name-sub"[^>]*>(.*?)</span>', k))
        neu = bot.preis(text(suche(r'class="price\s*"[^>]*>(.*?)</span>', k)))
        alt = bot.preis(text(suche(r'class="\s*line-through\s*"[^>]*>(.*?)</span>', k)))
        yield deal("Alternate", basis, suche(r"/product/(\d+)", link), (text(name) + (", " + sub if sub else "")),
                   neu, alt, link, suche(r'<img src="(/p/[^"]+)"', k),
                   belegt="Bestpreis der letzten 30 Tage" in k)


def caseking(seite, basis, typ):
    for k in seite.split('data-tracking-product-tile="')[1:]:
        try:
            d = json.loads(html.unescape(k[:k.index('"')]))
        except ValueError:
            continue
        preise = re.search(r"reduziert von " + EURO + r" € bis " + EURO + " €", text("<div " + k))
        if d.get("stock_status") != "in_stock" or not preise or re.search(r"b-ware", text(k[:4000]), re.I):
            continue
        yield deal("Caseking", basis, d["item_id"], html.unescape(d["item_name"]), bot.preis(preise.group(2)),
                   bot.preis(preise.group(1)), suche(r'<a href="([^"]+)"', k), suche(r'<img src="([^"]+)"', k),
                   html.unescape(d.get("item_category2") or ""))


def logitech(seite, basis, typ):
    teile = re.split(r'<h2 class="[^"]*product-title', seite)
    for vorher, k in zip(teile, teile[1:]):
        k = re.sub(r"<!--.*?-->", "", k, flags=re.S)
        # Bei Preisspannen ("229,99 € - 329,99 €") ist unklar, welche Ausführung gemeint ist.
        preise = re.search(r"<span>\s*" + EURO + r"\s*€\s*</span>\s*<span class=\"line-through[^\"]*\">\s*" + EURO
                           + r"\s*€\s*</span>", html.unescape(k))
        if not preise or "Nicht auf Lager" in k[:preise.end() + 1500]:
            continue
        name, dazu = text("<h2 " + k[:k.index("</h2>")]), text(suche(r"<p [^>]*>(.*?)</p>", k))
        link = re.findall(r'href="(/de-de/shop/p/[^"]+)"', vorher)
        bild = re.findall(r'<img src="(https://resource\.logitechg\.com/[^"]+)"', vorher)
        if link:
            yield deal("Logitech G", basis, link[-1].split("/")[-1], f"Logitech G {name}, {dazu}".strip(", "),
                       bot.preis(preise.group(1)), bot.preis(preise.group(2)), link[-1], bild[-1] if bild else "")


def jbl(seite, basis, typ):
    for k in seite.split('class="product-tile')[1:]:
        try:
            d = json.loads(html.unescape(suche(r'data-product-details="([^"]*)"', k)))
        except ValueError:
            continue
        neu, alt = suche(r'class="sales[^"]*".*?content="([\d.]+)"', k), suche(r'class="strike-through list.*?content="([\d.]+)"', k)
        if not neu or not alt or re.search(r"ausverkauft|nicht verfügbar|generalüberholt", text(k), re.I):
            continue
        name = html.unescape(d["name"])
        yield deal("JBL", basis, d["id"], f"{'' if 'JBL' in name else 'JBL '}{name} ({typ})", float(neu), float(alt),
                   suche(r'<a href="([^"]+)"', k), suche(r'<img [^>]*?src="([^"]+)"', k))


SHOPS = {
    "Alternate": ("https://www.alternate.de", alternate, [("/TagesDeals", "")]),
    "Caseking": ("https://www.caseking.de", caseking, [("/sale/sale-" + s, "") for s in (
        "grafikkarten", "cpu", "mainboard", "ram", "laufwerke", "netzteile", "pc-gehaeuse", "luftkuehlung",
        "wasserkuehlung", "monitore", "peripherie", "gaming-pc")]),
    "Logitech G": ("https://www.logitechg.com", logitech, [("/de-de/shop/gaming-deals", "")]),
    "JBL": ("https://de.jbl.com", jbl, [
        ("/over-ear-kopfh%C3%B6rer/", "Over-Ear-Kopfhörer"), ("/on-ear-kopfh%C3%B6rer/", "On-Ear-Kopfhörer"),
        ("/in-ear-kopfhorer/", "In-Ear-Kopfhörer"), ("/gaming-headsets/", "Gaming-Headset"),
        ("/gaming-microphones/", "Mikrofon")]),
}


def lade(shop, marken, pause=1.5):
    basis, lies, seiten = SHOPS[shop]
    robots, treffer, da = hole(shop, basis + "/robots.txt"), [], set()
    for pfad, typ in seiten:
        if not erlaubt(robots, pfad):
            continue
        time.sleep(pause)
        for t in lies(hole(shop, basis + pfad), basis, typ):
            if not t or t["id"] in da:
                continue
            da.add(t["id"])
            t["marke"] = bot.finde_marke(t["titel"], marken)
            if t["marke"]:
                t["zeit"] = time.time()
                treffer.append(t)
    return treffer
