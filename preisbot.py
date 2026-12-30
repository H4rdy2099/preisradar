#!/usr/bin/env python3
"""
Preisbot: meldet mögliche Preisfehler bei Amazon.de per Telegram.

Quellen:
  A) mydealz-RSS-Feeds (kostenlos)
  B) Keepa-API (kostenpflichtig, läuft nur mit eingetragenem Schlüssel)

Start:          python preisbot.py
Testnachricht:  python preisbot.py --test
Ein Durchlauf:  python preisbot.py --einmal
Neu einrichten: python preisbot.py --einrichten

Braucht nur Python 3.9 oder neuer, keine Zusatzpakete.
Der Bot kauft nichts. Er schickt nur Hinweise.
"""
import configparser
import html
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

# Später dazugekommen. Bestehende Einstellungen werden einmalig ergänzt.
NEUE_MARKEN = ("Beats, soundcore, Skullcandy, JLab, Technics, JVC, HIFIMAN, Audio-Technica, AKG, Shure, RØDE, Rode, "
               "DJI, Fifine, Maono, Behringer, OBSBOT, EarFun, SoundPEATS, Edifier, Moondrop, Bang & Olufsen, "
               "Teufel, Sonos, CMF, Zowie, Endgame Gear, Pulsar, SkyPAD, Wallhack, Artisan, Lamzu, Akko")
ORDNER = Path(__file__).resolve().parent
CONFIG = ORDNER / "config.ini"
GESEHEN = ORDNER / "gesehen.json"

STANDARD = {
    "telegram": {"token": "", "chat_id": ""},
    "keepa": {"api_key": "", "intervall_minuten": "3"},
    "ebay": {"client_id": "", "client_secret": ""},
    "anzeige": {"stunden": "24"},
    "mydealz": {
        "feeds": "https://www.mydealz.de/rss/gruppe/elektronik, "
                 "https://www.mydealz.de/rss/gruppe/gaming, "
                 "https://www.mydealz.de/rss/gruppe/preisfehler",
        "intervall_minuten": "5",
    },
    "filter": {
        "min_rabatt_prozent": "50",
        "min_preis_vorher_euro": "20",
        "max_alter_stunden": "6",
        "marken": "Logitech, Razer, Samsung, LG, ASUS, MSI, Dell, Alienware, BenQ, AOC, "
                  "Acer, Gigabyte, Philips, iiyama, Corsair, SteelSeries, HyperX, Roccat, "
                  "Cherry, Sony, Bose, JBL, Sennheiser, Jabra, beyerdynamic, Apple, Lenovo, "
                  "HP, Microsoft, Crucial, SanDisk, Western Digital, WD, WD_BLACK, Seagate, "
                  "Kingston, Anker, TP-Link, AVM, FRITZ!Box, Google, Xiaomi, Nintendo, "
                  "Intel, AMD, Panasonic, TCL, Hisense, Canon, Nikon, GoPro, Garmin, "
                  "Denon, Marshall, Motorola, Oppo, Poco, OnePlus, Nothing, Ubiquiti, be quiet!, Noctua, "
                  "NZXT, Arctic, Sharkoon, Lian Li, Fractal Design, Cooler Master, Thermaltake, "
                  "Seasonic, Phanteks, DeepCool, Endorfy, Thermalright, ASRock, Sapphire, "
                  "PowerColor, XFX, Zotac, Gainward, Palit, INNO3D, PNY, NVIDIA, GeForce, Radeon, "
                  "Ryzen, G.Skill, TeamGroup, Patriot, Lexar, ADATA, Verbatim, Solidigm, KIOXIA, "
                  "Glorious, Keychron, Turtle Beach, Elgato, EIZO, ViewSonic, Medion, Minisforum, "
                  "Synology, QNAP, UGREEN, KOORUI, Titan Army, iBuyPower, Captiva, x-kom, " + NEUE_MARKEN,
        "marken_stand": "2",
    },
}

PEPPER = "{http://www.pepper.com/rss}"
PRODUKTWOERTER = re.compile(
    r"monitor|maus\b|mouse|tastatur|keyboard|headset|kopfhörer|earbuds|ssd|festplatte|"
    r"grafikkarte|geforce|radeon|laptop|notebook|macbook|tablet|ipad|fernseher|\btv\b|"
    r"soundbar|lautsprecher|webcam|router|smartphone|galaxy|iphone|pixel|konsole|"
    r"playstation|xbox|controller|kamera|smartwatch|speicherkarte|usb|mainboard|prozessor|"
    r"netzteil|arbeitsspeicher|\bram\b|powerbank|drucker|beamer|gaming", re.I)
VOR_FREMDMARKE = re.compile(
    r"(für|fuer|for|kompatibel mit|compatible with|passend zu|geeignet für)\W+(\w+\W+){0,2}$",
    re.I)
ZAHL = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
# UVP zählt absichtlich nicht als Vergleichspreis.
VERGLEICH = re.compile(
    r"(?:pvg|vgp|vergleichspreis\w*|preisvergleich|idealo|geizhals|bestpreis|nächster preis)"
    r"[^\d€<]{0,40}?" + ZAHL + r"(?:\s*(?:€|euro|eur)|(?<=,\d\d)(?!\d))", re.I)


class QuellenFehler(Exception):
    """Fehler, dessen Text keine Schlüssel enthält."""


def log(text):
    print(time.strftime("[%d.%m. %H:%M:%S] ") + text, flush=True)


# ---------------------------------------------------------------- Netzwerk

def hole(url, daten=None, wer="Server"):
    kopf = {"User-Agent": "Preisbot/1.0 (privat)"}
    body = None
    if daten is not None:
        body = json.dumps(daten).encode()
        kopf["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(
                urllib.request.Request(url, body, kopf), timeout=30) as antwort:
            return antwort.read()
    except urllib.error.HTTPError as e:
        # Die Adresse nie ausgeben: Sie kann Schlüssel enthalten.
        raise QuellenFehler(f"{wer} antwortet mit Fehler {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        if isinstance(getattr(e, "reason", e), ssl.SSLError):
            raise QuellenFehler(
                f"{wer}: Zertifikatsproblem. Auf dem Mac im Python-Ordner einmal "
                "'Install Certificates.command' ausführen.") from None
        raise QuellenFehler(f"{wer} ist nicht erreichbar") from None


def hole_json(url, daten=None, wer="Server"):
    try:
        return json.loads(hole(url, daten, wer))
    except ValueError:
        raise QuellenFehler(f"{wer}: unerwartete Antwort") from None


# ---------------------------------------------------------------- Helfer

def preis(text):
    """'1.052,19€' -> 1052.19, ohne Zahl -> None"""
    m = re.search(ZAHL, text or "")
    if not m:
        return None
    z = m.group(1)
    if "," in z:
        z = z.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", z):
        z = z.replace(".", "")
    return float(z)


def euro(wert):
    return f"{wert:,.2f} €".replace(",", "#").replace(".", ",").replace("#", ".")


def finde_marke(titel, marken, nur_anfang=False):
    """Marke im Titel; 'Hülle für Samsung' zählt nicht."""
    bereich = " ".join(titel.split()[:4]) if nur_anfang else titel
    for marke in marken:
        for m in re.finditer(r"(?<!\w)" + re.escape(marke) + r"(?!\w)", bereich, re.I):
            if not VOR_FREMDMARKE.search(bereich[:m.start()]):
                return marke
    return None


def rabatt(jetzt, vorher):
    return round((1 - jetzt / vorher) * 100) if vorher else 0


# ---------------------------------------------------------------- mydealz

def werte_mydealz_aus(xml, f, jetzt=None, fehlergruppe=False, alle=False):
    """alle=True liefert jeden passenden Deal, sonst nur Alarme."""
    jetzt = jetzt or time.time()
    try:
        wurzel = ET.fromstring(xml)
    except ET.ParseError:
        raise QuellenFehler("mydealz: Feed ist nicht lesbar") from None
    treffer = []
    for item in wurzel.iter("item"):
        haendler, preistext, bild = "", "", ""
        for kind in item:
            if kind.tag.endswith("}thumbnail") or (kind.tag.endswith("}content") and not bild):
                bild = kind.get("url") or bild
            if kind.tag == PEPPER + "merchant" or kind.tag.endswith("}merchant"):
                haendler, preistext = kind.get("name", ""), kind.get("price", "")
        if not alle and not haendler.lower().startswith("amazon"):
            continue
        titel = html.unescape(item.findtext("title") or "").strip()
        text = re.sub(r"<[^>]+>", " ", html.unescape(item.findtext("description") or ""))
        text = re.sub(r"\s+", " ", text)
        try:
            alter = jetzt - parsedate_to_datetime(item.findtext("pubDate")).timestamp()
        except (TypeError, ValueError):
            continue
        if alter > f["max_alter"] * 3600:
            continue
        kategorie = (item.findtext("category") or "").lower()
        if not alle and "elektronik" not in kategorie and not PRODUKTWOERTER.search(titel):
            continue
        marke = finde_marke(titel, f["marken"])
        if not marke:
            continue

        alles = titel + " " + text
        # Einträge aus der mydealz-Gruppe "Preisfehler" zählen immer als Preisfehler.
        fehler = (fehlergruppe or "preisfehler" in alles.lower()) and not re.search(
            r"(kein|keinen|nicht)\s+(\w+\s+)?preisfehler", alles, re.I)
        p = preis(preistext)
        m = VERGLEICH.search(alles)
        vorher = preis(m.group(1)) if m else None
        prozent = rabatt(p, vorher) if p is not None and vorher else None
        stark = (prozent is not None and prozent >= f["min_rabatt"]
                 and vorher >= f["min_vorher"])
        if not (fehler or stark or alle):
            continue
        link = (item.findtext("guid") or item.findtext("link") or "").strip()
        treffer.append({
            "id": "mydealz:" + link, "quelle": "mydealz", "titel": titel, "preis": p,
            "vorher": vorher, "prozent": prozent, "link": link, "preisfehler": fehler,
            "vorher_name": "Vergleichspreis", "marke": marke, "bild": bild,
            "zeit": jetzt - alter, "alarm": fehler or stark,
            "haendler": haendler or "Shop im Deal"})
    return treffer


def pruefe_mydealz(cfg, f):
    treffer, fehler, feeds = {}, [], [
        u.strip() for u in cfg["mydealz"]["feeds"].split(",") if u.strip()]
    for url in feeds:
        try:
            for t in werte_mydealz_aus(
                    hole(url, wer="mydealz"), f,
                    fehlergruppe=url.rstrip("/").endswith("/preisfehler")):
                if t["preisfehler"] or t["id"] not in treffer:
                    treffer[t["id"]] = t
        except QuellenFehler as e:
            fehler.append(f"{e} ({url.rsplit('/', 1)[-1]})")
    for e in fehler:
        log("Hinweis: " + e)
    return list(treffer.values())


# ---------------------------------------------------------------- Keepa

KEEPA = "https://api.keepa.com/"
KEEPA_DE = 3
PREISART_AMAZON = 0  # nur Verkauf durch Amazon: hält Fake-Shops vom Marktplatz fern
_kategorien = []


def keepa_kategorien(key):
    """Holt die Hauptkategorien einmal pro Start und merkt sie sich."""
    if not _kategorien:
        url = KEEPA + "category?" + urllib.parse.urlencode(
            {"key": key, "domain": KEEPA_DE, "category": 0, "parents": 0})
        alle = hole_json(url, wer="Keepa").get("categories") or {}
        _kategorien.extend(
            int(nr) for nr, k in alle.items()
            if re.match(r"(elektronik|computer)", k.get("name", ""), re.I))
        if not _kategorien:
            raise QuellenFehler("Keepa: Elektronik-Kategorien nicht gefunden")
    return _kategorien


def werte_keepa_aus(antwort, f, jetzt=None):
    jetzt = jetzt or time.time()
    treffer = []
    for d in (antwort.get("deals") or {}).get("dr") or []:
        titel = html.unescape(d.get("title") or "").strip()
        try:
            cent = d["current"][PREISART_AMAZON]
            schnitte = [d["avg"][z][PREISART_AMAZON] for z in (2, 3)]  # 31 / 90 Tage
        except (KeyError, IndexError, TypeError):
            continue
        schnitte = [s for s in schnitte if s and s > 0]
        if not cent or cent <= 0 or not schnitte:
            continue
        zeit = (d.get("creationDate", -1) + 21564000) * 60
        if jetzt - zeit > f["max_alter"] * 3600:
            continue
        # Der kleinere Durchschnitt ist der strengere Maßstab.
        p, vorher = cent / 100, min(schnitte) / 100
        prozent = rabatt(p, vorher)
        if prozent < f["min_rabatt"] or vorher < f["min_vorher"]:
            continue
        marke = finde_marke(titel, f["marken"], nur_anfang=True)
        if not marke:
            continue
        treffer.append({
            "id": f"keepa:{d['asin']}:{cent}", "quelle": "Keepa", "titel": titel,
            "preis": p, "vorher": vorher, "prozent": prozent, "preisfehler": False,
            "link": "https://www.amazon.de/dp/" + d["asin"],
            "vorher_name": "Üblicher Preis", "marke": marke, "bild": "",
            "zeit": zeit, "alarm": True, "haendler": "Amazon"})
    return treffer


def pruefe_keepa(cfg, f):
    key = cfg["keepa"]["api_key"].strip()
    anfrage = {
        "page": 0, "domainId": KEEPA_DE, "priceTypes": [PREISART_AMAZON],
        "dateRange": 3, "includeCategories": keepa_kategorien(key),
        "deltaPercentRange": [max(10, int(f["min_rabatt"])), 100],
        "isRangeEnabled": True, "isFilterEnabled": True, "filterErotic": True,
        "sortType": 1}
    return werte_keepa_aus(
        hole_json(KEEPA + "deal?" + urllib.parse.urlencode({"key": key}),
                  anfrage, wer="Keepa"), f)


# ---------------------------------------------------------------- Telegram

def telegram(token, methode, **daten):
    antwort = hole_json(f"https://api.telegram.org/bot{token}/{methode}", daten, "Telegram")
    if not antwort.get("ok"):
        raise QuellenFehler("Telegram hat die Anfrage abgelehnt")
    return antwort["result"]


def nachricht(t):
    kopf = "🚨 Möglicher Preisfehler" if (
        t["preisfehler"] or (t["prozent"] or 0) >= 70) else "🔥 Starker Preissturz"
    zeilen = [f"<b>{kopf}</b>", html.escape(t["titel"][:300]), ""]
    if t["preis"] is not None:
        zeilen.append(f"Preis: <b>{euro(t['preis'])}</b>")
    if t["vorher"]:
        zeilen.append(f"{t['vorher_name']}: {euro(t['vorher'])} (−{t['prozent']} %)")
    zeilen += [f"Quelle: {t['quelle']}", html.escape(t["link"])]
    return "\n".join(zeilen)


def melde(cfg, text):
    token, chat = cfg["telegram"]["token"].strip(), cfg["telegram"]["chat_id"].strip()
    if token and chat:
        telegram(token, "sendMessage", chat_id=chat, text=text, parse_mode="HTML")
    else:
        print("\n" + html.unescape(re.sub(r"</?b>", "", text)) + "\n", flush=True)


# ---------------------------------------------------------------- Speicher, Ablauf

def lade_gesehen():
    try:
        return json.loads(GESEHEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def verarbeite(cfg, treffer, gesehen):
    neu = 0
    for t in treffer:
        if t["id"] in gesehen:
            continue
        try:
            melde(cfg, nachricht(t))
        except QuellenFehler as e:
            log(f"Nicht gesendet, neuer Versuch beim nächsten Mal: {e}")
            continue
        gesehen[t["id"]] = time.time()
        neu += 1
    grenze = time.time() - 30 * 86400
    for alt in [k for k, z in gesehen.items() if z < grenze]:
        del gesehen[alt]
    temp = GESEHEN.with_suffix(".tmp")
    temp.write_text(json.dumps(gesehen), encoding="utf-8")
    temp.replace(GESEHEN)
    return neu


def lade_config():
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_dict(STANDARD)
    cfg.read(CONFIG, encoding="utf-8")
    datei = configparser.ConfigParser(interpolation=None)
    datei.read(CONFIG, encoding="utf-8")
    if datei.has_option("filter", "marken") and not datei.has_option("filter", "marken_stand"):
        alt = [m.strip() for m in datei["filter"]["marken"].split(",") if m.strip()]
        da = {m.lower() for m in alt}
        cfg["filter"]["marken"] = ", ".join(alt + [m for m in NEUE_MARKEN.split(", ") if m.lower() not in da])
    return cfg


def speichere_config(cfg):
    with CONFIG.open("w", encoding="utf-8") as datei:
        cfg.write(datei)


def filterwerte(cfg):
    a = cfg["filter"]
    return {
        "min_rabatt": a.getfloat("min_rabatt_prozent"),
        "min_vorher": a.getfloat("min_preis_vorher_euro"),
        "max_alter": a.getfloat("max_alter_stunden"),
        "marken": [m.strip() for m in a["marken"].split(",") if m.strip()]}


def einrichten(cfg):
    print("\n=== Preisbot einrichten ===\n"
          "1. In Telegram @BotFather öffnen, /newbot senden, Namen vergeben.\n"
          "2. Den Token hier einfügen (leer lassen = Treffer nur in diesem Fenster).\n")
    token = input("Telegram-Token: ").strip()
    cfg["telegram"]["token"], cfg["telegram"]["chat_id"] = "", ""
    if token:
        name = telegram(token, "getMe")["username"]
        while True:
            input(f"\n3. Schreib deinem Bot @{name} in Telegram 'Hallo', dann hier Enter: ")
            chats = [u["message"]["chat"] for u in telegram(token, "getUpdates")
                     if u.get("message", {}).get("chat", {}).get("type") == "private"]
            if not chats:
                print("Noch keine Nachricht gefunden.")
                continue
            wer = chats[-1].get("first_name", "?")
            if input(f"Nachrichten an '{wer}' senden? (j/n): ").strip().lower() == "j":
                cfg["telegram"]["token"] = token
                cfg["telegram"]["chat_id"] = str(chats[-1]["id"])
                break
    cfg["keepa"]["api_key"] = input(
        "\n4. Keepa-API-Schlüssel (leer lassen = nur mydealz): ").strip()
    speichere_config(cfg)
    print("\nGespeichert in config.ini. Gib diese Datei nicht weiter, "
          "sie enthält deine Schlüssel.\n")


def main():
    args = set(sys.argv[1:])
    cfg = lade_config()
    if "--einrichten" in args or not CONFIG.exists():
        einrichten(cfg)
    f = filterwerte(cfg)
    if "--test" in args:
        melde(cfg, "✅ <b>Preisbot funktioniert</b>")
        log("Testnachricht gesendet.")
        return

    quellen = [["mydealz", pruefe_mydealz,
                max(2, cfg["mydealz"].getfloat("intervall_minuten")) * 60, 0]]
    if cfg["keepa"]["api_key"].strip():
        quellen.append(["Keepa", pruefe_keepa,
                        max(1, cfg["keepa"].getfloat("intervall_minuten")) * 60, 0])
    gesehen = lade_gesehen()
    log("Preisbot läuft mit " + " und ".join(q[0] for q in quellen) + ". Beenden: Strg+C")
    while True:
        for q in quellen:
            if time.time() < q[3]:
                continue
            q[3] = time.time() + q[2]
            try:
                n = verarbeite(cfg, q[1](cfg, f), gesehen)
                log(f"{q[0]} geprüft, {n} neue Treffer")
            except QuellenFehler as e:
                log(f"Hinweis: {e}. Ich versuche es später wieder.")
        if "--einmal" in args:
            return
        time.sleep(5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nPreisbot beendet.")
    except Exception as fehler:  # Fenster beim Doppelklick offen halten
        print(f"\nFehler: {fehler}")
        if sys.stdin and sys.stdin.isatty():
            input("Enter zum Schließen ")
        sys.exit(1)
