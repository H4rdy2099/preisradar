"""Zusätzliche Quellen und der Hardware-Filter für den Preisradar."""
import base64
import gzip
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import preisbot as bot

# (Name, Adresse, Art). Alle sind öffentliche RSS-Feeds.
FEEDS = [
    ("mydealz Hardware", "https://www.mydealz.de/rss/gruppe/hardware", "pepper"),
    ("mydealz SSD", "https://www.mydealz.de/rss/gruppe/ssd", "pepper"),
    ("mydealz Monitore", "https://www.mydealz.de/rss/gruppe/monitor", "pepper"),
    ("mydealz Grafikkarten", "https://www.mydealz.de/rss/gruppe/grafikkarten", "pepper"),
    ("mydealz RTX 5070", "https://www.mydealz.de/rss/gruppe/rtx-5070", "pepper"),
    ("mydealz RTX 5080", "https://www.mydealz.de/rss/gruppe/rtx-5080", "pepper"),
    ("mydealz RX 9070 XT", "https://www.mydealz.de/rss/gruppe/rx-9070-xt", "pepper"),
    ("mydealz Prozessoren", "https://www.mydealz.de/rss/gruppe/prozessoren", "pepper"),
    ("mydealz AMD Ryzen", "https://www.mydealz.de/rss/gruppe/amd-ryzen", "pepper"),
    ("mydealz RAM", "https://www.mydealz.de/rss/gruppe/arbeitsspeicher", "pepper"),
    ("mydealz Mainboards", "https://www.mydealz.de/rss/gruppe/mainboards", "pepper"),
    ("mydealz Netzteile", "https://www.mydealz.de/rss/gruppe/netzteile", "pepper"),
    ("mydealz Gaming-PCs", "https://www.mydealz.de/rss/gruppe/gaming-pc", "pepper"),
    ("mydealz Laptops", "https://www.mydealz.de/rss/gruppe/laptop", "pepper"),
    ("mydealz Elektronik", "https://www.mydealz.de/rss/gruppe/elektronik", "pepper"),
    ("mydealz Gaming", "https://www.mydealz.de/rss/gruppe/gaming", "pepper"),
    ("mydealz Preisfehler", "https://www.mydealz.de/rss/gruppe/preisfehler", "pepper"),
    ("mydealz Kopfhörer", "https://www.mydealz.de/rss/gruppe/kopfhoerer", "pepper"),
    ("mydealz In-Ear", "https://www.mydealz.de/rss/gruppe/in-ear-kopfhoerer", "pepper"),
    ("mydealz Over-Ear", "https://www.mydealz.de/rss/gruppe/over-ear-kopfhoerer", "pepper"),
    ("mydealz Mikrofone", "https://www.mydealz.de/rss/gruppe/mikrofone", "pepper"),
    ("mydealz Gaming-Headsets", "https://www.mydealz.de/rss/gruppe/gaming-headset", "pepper"),
    ("mydealz Gaming-Mäuse", "https://www.mydealz.de/rss/gruppe/gaming-maus", "pepper"),
    ("mydealz PC-Zubehör", "https://www.mydealz.de/rss/gruppe/pc-zubehoer", "pepper"),
    ("Preisjäger (AT)", "https://www.preisjaeger.at/rss/gruppe/elektronik", "pepper"),
    ("Preisjäger Grafikkarten", "https://www.preisjaeger.at/rss/gruppe/grafikkarten", "pepper"),
    ("Preisjäger Monitore", "https://www.preisjaeger.at/rss/gruppe/monitor", "pepper"),
    ("Preisjäger SSD", "https://www.preisjaeger.at/rss/gruppe/ssd", "pepper"),
    ("Preisjäger Prozessoren", "https://www.preisjaeger.at/rss/gruppe/prozessoren", "pepper"),
    ("Preisjäger Computer", "https://www.preisjaeger.at/rss/gruppe/computer", "pepper"),
    ("Preisjäger Kopfhörer", "https://www.preisjaeger.at/rss/gruppe/kopfhoerer", "pepper"),
    ("Preisjäger Gaming", "https://www.preisjaeger.at/rss/gruppe/gaming", "pepper"),
    ("Sparhamster (AT)", "https://www.sparhamster.at/feed/", "blog"),
    ("Preispirat (CH)", "https://www.preispirat.ch/feed/", "schweiz"),
    ("MonsterDealz", "https://www.monsterdealz.de/elektronik-computer/feed", "blog"),
    ("DealDoktor", "https://www.dealdoktor.de/feed/", "blog"),
    ("Mein-Deal", "https://www.mein-deal.com/feed/", "blog"),
    ("Sparbote", "https://www.sparbote.de/feed", "blog"),
    ("Preis-King", "https://www.preis-king.com/feed", "blog"),
]

# (Shop, Marke, Adresse). Diese Shops veröffentlichen ihre Produktliste als JSON.
HERSTELLER = [
    ("HyperX", "HyperX", "https://de.hyperx.com"),
    ("Keychron", "Keychron", "https://www.keychron.de"),
    ("Minisforum", "Minisforum", "https://minisforumpc.eu"),
    ("UGREEN", "UGREEN", "https://de.ugreen.com"),
    ("Akko", "Akko", "https://akkogear.de"),
    ("ACEMAGIC", "ACEMAGIC", "https://acemagic.de"),
    ("GMKtec", "GMKtec", "https://de.gmktec.com"),
    ("Pulsar", "Pulsar", "https://eu.pulsar.gg"),
    ("Baseus", "Baseus", "https://eu.baseus.com"),
    ("Skullcandy", "Skullcandy", "https://www.skullcandy.eu"),
    ("Sennheiser", "Sennheiser", "https://eu.sennheiser-hearing.com"),
]

# ---------------------------------------------------------------- Nur Hardware

# Reihenfolge zählt: Eine "Gaming-Tastatur für PC" ist eine Tastatur.
KATEGORIEN = [
    ("Zubehör", r"^[^(,]*(?:docking ?station|enclosure|\bkvm\b)|(?:laptop|notebook|monitor)[- ]?(?:stand|ständer|halter|arm)|"
                r"\b(?:ssd|nvme|m\.2)\b.{0,12}geh(?:ä|ae)use|^[^|+]*webcam"),
    ("Laptops", r"laptop|notebook(?!sbilliger)|macbook|thinkpad|chromebook|probook|elitebook|omnibook|latitude|ideapad|vivobook|zenbook|msi (?:cyborg|katana|vector|raider)|omen 1[4-8]"),
    ("PCs", r"gaming[- ]pc|mini[- ]?pc|desktop[- ]pc|komplett[- ]?pc|barebone|optiplex"),
    ("Mauspads", r"^(?!.*(?:\b(?:gaming-?|funk)?maus\b|tastatur|keyboard)).*(?:mauspad|mouse ?pad|mausmatte|mouse ?mat\b|desk ?mat\b|glass pad)"),
    ("Mikrofone", r"^(?!.*(?:headset|kopfh|ohrh|earbuds|headphone|webcam|\bcloud\b|partybox|karaoke|\bin-?ear)).*"
                  r"(?:mikrofon(?!arm|ständer|stativ|prozessor)|microphone|\bmic\b|\bsm ?(?:7b|57|58)\b|podmic|\bseiren\b|quadcast|procast)"),
    ("Monitore", r"^(?!.*(?:kopfh|over-?ear|headphone|marshall)).*(?:monitor(?!halter|arm)|ultrawide|odyssey|ultragear)"),
    ("Netzteile", r"pc-netzteil|\bnetzteil(?!.*(?:usb|gan|laptop))|\bpsu\b|\b80 ?plus|\b\d{3,4} ?w\b.*\batx 3"),
    ("Gehäuse", r"pc[- ]gehäuse|midi[- ]?tower|tower[- ]gehäuse|\bgehäuse\b"),
    ("Kühlung", r"wasserkühl|cpu[- ]?kühler|luftkühler|\baio\b|gehäuselüfter|pwm[- ]?lüfter|"
                r"kraken(?!.*(?:headset|kopfh))|coreliquid|liquid freezer|uni fan|wärmeleitpaste|\blüfter"),
    ("Mainboards", r"mainboard|motherboard|\b[abxzh]\d{3}[em]?\b(?=.*(?:wifi|gaming|plus|aorus|strix|tuf|\bice\b|\bax\b|\bam[45]\b|\blga))"),
    ("Grafikkarten", r"grafikkarte|geforce|radeon|\brtx ?\d{4}|\brx ?\d{4}|\barc [ab]\d{3}"),
    ("Prozessoren", r"prozessor|\bcpu\b|\bryzen\b|core ultra|core i[3579]|threadripper"),
    ("RAM", r"arbeitsspeicher|\bddr[45]\b|\bram[- ]?kit|sodimm|so-dimm"),
    ("SSDs", r"\bssd\b|\bnvme\b"),
    ("Tastaturen", r"tastatur|keyboard|keypad"),
    ("Mäuse", r"\bmaus\b|\bmouse\b|gaming-?maus|funkmaus|mauspad"),
    ("Headsets", r"headset(?!-funktion)|gaming-kopfhörer|\b[ps]lyr\b|^(?=.*hyperx).*\bcloud\b"),
    ("Kopfhörer", r"^(?!.*(?:ladegerät|ladestation|transmitter|flugzeug-adapter|hülle|soft ?case|(?<!charging )\bcase\b|\bbag\b)).*"
                  r"(?:kopfhörer|ohrhörer|\bin-?ears?\b|\bover-?ear|\bon-?ear|earbuds?\b|earphones?|headphones?|airpods|\bbuds\b|linkbuds|"
                  r"nothing ear|\bw[hfi]-[a-z]*\d{3,4}|quietcomfort|momentum (?:\d|true)|accentum|sonos (?:ultra )?ace)"),
    ("Netzwerk", r"router|fritz!?box|repeater|access ?point|netzwerkkarte|\bnas\b|diskstation|"
                 r"netzwerk[- ]?switch|\d+[- ]port[- ]switch"),
    ("Zubehör", r"webcam|docking ?station|usb-?c?[- ]hub|capture ?card|stream ?deck|"
                r"monitor(?:halter|arm)|ssd-gehäuse"),
]
# Seagate BarraCuda ist eine HDD, Razer Barracuda ein Headset.
HDD = re.compile(
    r"\bhdds?\b|\bexos\b|ironwolf|seagate barracuda|skyhawk|canvio|my passport|my book|"
    r"wd elements|seagate (?:expansion|backup|one touch)|"
    r"\bwd (?:red|blue|purple|gold)\b(?!.*(?:ssd|nvme|sn\d{3}))|\b(?:5400|5\.400|7200|7\.200) ?u", re.I)
AUSSCHLUSS = re.compile(
    r"geforce now|/\s?monat|\bmtl\b|monatlich|\bvertrag|\btarif|refurb|generalüberholt|gebraucht|b-ware|"
    r"renewed|bis zu \d+ ?[%€]|gewinnspiel|smartphone|iphone|\btablet\b|\bipad\b|fernseher|"
    r"\btv\b|nintendo|playstation|\bps[45]\b|\bxbox\b(?!.*(?:headset|\bpc\b))|"
    r"versicherung|allnet|\bflat\b|\bpixel \d|trade.?in|renoviert|open box|sammeldeal|fly more|"
    r"tasche|rucksack|schreibtisch|laptoptisch|mystery|arcade|"
    # Tastaturen mit fremdem Layout und doppelte Shop-Seiten in anderen Sprachen
    r"\biso[- ](?:uk|fr|it|es|nordic)\b|\bansi\b|russisch|\bcaja\b|\ben 1\b", re.I)


def ist_hdd(titel):
    return bool(HDD.search(titel) or (
        re.search(r"festplatte", titel, re.I) and not re.search(r"\bssd\b|nvme", titel, re.I)))


def aktuelle_grafikkarte(titel):
    """Ab RTX 4070, bei AMD vergleichbar schnelle Karten."""
    if re.search(r"glacier|water ?block|wasserblock|wasserkühler|backplate|kühler für|kabel\b", titel, re.I):
        return False  # Zubehör für eine Karte
    for reihe, nr in re.findall(r"\b(rtx|rx)[ -]?(\d{4})(?!\d)", titel, re.I):
        nr = int(nr)
        if reihe.lower() == "rtx" and nr >= 4070 and nr % 100 >= 70:
            return True
        if reihe.lower() == "rx" and (7800 <= nr < 8000 or nr >= 9070):
            return True
    return False


def aktueller_prozessor(titel):
    """Aktuelle Generationen: Ryzen 9000 und Core Ultra 200 oder neuer."""
    return bool(re.search(r"(?:ryzen|threadripper)\b.{0,14}?\b9\d{3}[a-z0-9]*\b|\b9\d{3}x3d|"
                          r"core ultra (?:x?\d )?[2-9]\d\d", titel, re.I))


def hardware(titel, typ=""):
    """Kategorie oder None, wenn es keine gewünschte Hardware ist."""
    if ist_hdd(titel) or AUSSCHLUSS.search(titel):
        return None
    for text in (titel, typ):
        for name, muster in KATEGORIEN:
            if re.search(muster, text, re.I):
                if name == "Grafikkarten" and not aktuelle_grafikkarte(titel):
                    return None
                if name == "Prozessoren" and not aktueller_prozessor(titel):
                    return None
                return name
    return None


def stichworte(titel, kategorie, typ=""):
    """Damit die Suche nach In-Ear auch AirPods findet und die nach Glasmauspad englische Titel."""
    if kategorie == "Mauspads":
        return "Glasmauspad" if re.search(r"glas|glass|\batlas\b|moonstone|\bsp-00\d", titel, re.I) else ""
    if kategorie != "Kopfhörer":
        return ""
    t = titel + " " + typ
    if re.search(r"open-?ear|clip ?buds|accentum (?:clip|open)|\bopen$", t.strip(), re.I) or re.search(r"\bpush\b.*\bopen\b", titel, re.I):
        art = "Open-Ear"
    elif re.search(r"over-?ear|on-?ear|airpods max|\bwh-|sonos (?:ultra )?ace|quietcomfort (?!.*buds)|momentum \d|\bhd ?\d{2,3}|\bhdb|accentum (?!true)|\bcrusher|\bhesh|\baviator", t, re.I):
        art = "Over-Ear"
    elif re.search(r"\bin-?ear|earbud|\bbuds\b|linkbuds|airpods|ohrhörer|true wireless|\bwf-|nothing ear|earphone|\bie ?\d{2,3}\b", t, re.I):
        art = "In-Ear"
    else:
        art = ""
    anc = re.search(r"\banc\b|\ba\.n\.c|noise[- ]?cancell?|geräuschunterdrück|\bw[hf]-1000|airpods pro|\dnc\b", t, re.I)
    return (art + (" ANC Noise Cancelling" if anc else "")).strip()


# ---------------------------------------------------------------- MonsterDealz, DealDoktor

SHOPS = ["Digitec", "Brack", "Interdiscount", "nettoshop", "Microspot", "Fust", "DayDeal", "Fnac", "Steg",
         "0815", "Cyberport", "e-tec", "Electronic4you", "Amazon", "eBay", "Otto", "CHECK24", "MediaMarkt", "Saturn", "Alternate", "Mindfactory",
         "notebooksbilliger", "Caseking", "Cyberport", "Galaxus", "Proshop", "Coolblue",
         "Computeruniverse", "Playox", "Digitec", "Kaufland", "Voelkner", "Technikdirekt", "Bürobedarf Thüringen", "Crucial", "Corsair", "Razer", "ASUS", "MSI", "Acer", "LG", "Hofer", "notebook.de", "Gravis", "cw-mobile", "Quelle", "BAUR", "iBOOD", "Tchibo", "NBB", "Netto", "Lidl", "ALDI", "Euronics", "expert", "ALZA",
         "Joybuy", "AliExpress", "Geekbuying", "tink", "Dell", "Lenovo", "HP", "Samsung",
         "Logitech", "Medion", "ARLT", "Jacob", "Conrad", "Reichelt", "office-partner"]
INHALT = "{http://purl.org/rss/1.0/modules/content/}encoded"
BETRAG = re.compile(bot.ZAHL + r"\s*(?:€|euro\b)", re.I)
STATT = re.compile(r"\(?\s*\bstatt\s+(?:ca\. ?)?" + bot.ZAHL + r"\s*€", re.I)


def finde_shop(kategorien, titel, text):
    for s in SHOPS:
        if any(k.lower() == s.lower() for k in kategorien):
            return s
    for s in SHOPS:
        if re.search(r"(?:bei|@|\[)\s*" + re.escape(s) + r"\b", titel + " " + text[:600], re.I):
            return s
    return "Shop im Deal"


def werte_blog_aus(xml, f, name, jetzt=None):
    jetzt = jetzt or time.time()
    try:
        wurzel = ET.fromstring(xml.strip())
    except ET.ParseError:
        raise bot.QuellenFehler(f"{name}: Feed ist nicht lesbar") from None
    treffer = []
    for item in wurzel.iter("item"):
        titel = html.unescape(item.findtext("title") or "").strip()
        marke = bot.finde_marke(titel, f["marken"])
        if not marke:
            continue
        try:
            zeit = min(jetzt, parsedate_to_datetime(item.findtext("pubDate")).timestamp())
        except (TypeError, ValueError):
            continue
        if jetzt - zeit > f["max_alter"] * 3600:
            continue
        inhalt = item.findtext(INHALT) or ""
        text = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
        text = re.sub(r"\s+", " ", html.unescape(text))
        statt = STATT.search(titel)
        ohne = STATT.sub(" ", titel)
        preise = [bot.preis(m.group(1)) for m in BETRAG.finditer(ohne)]
        p = preise[0] if preise else None
        m = statt or bot.VERGLEICH.search(text)
        # Mehrere Preise im Titel: Der Vergleichspreis lässt sich nicht sicher zuordnen.
        vorher = bot.preis(m.group(1)) if m and len(preise) == 1 else None
        prozent = bot.rabatt(p, vorher) if p is not None and vorher else None
        fehler = "preisfehler" in titel.lower() and not re.search(r"kein\w* preisfehler", titel, re.I)
        bild = re.search(r'<img[^>]+src="(https://[^"]+\.(?:jpe?g|png|webp)[^"]*)"', inhalt, re.I)
        link = (item.findtext("link") or "").strip()
        treffer.append({
            "id": "blog:" + link, "quelle": name, "titel": titel, "preis": p, "vorher": vorher,
            "prozent": prozent, "link": link, "preisfehler": fehler,
            "vorher_name": "Vergleichspreis", "marke": marke,
            "bild": html.unescape(bild.group(1)) if bild else "", "zeit": zeit, "alarm": False,
            "haendler": finde_shop([k.text or "" for k in item.findall("category")], titel, text)})
    return treffer


# ---------------------------------------------------------------- Schweiz, umgerechnet in Euro

EZB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
FRANKEN = r"(\d{1,3}(?:['’]\d{3})+|\d+)(?:\.(\d{2}|[-–]))?"
CH_PREIS = re.compile(r"(?<!Zweitbester )\bPreis:\s*CHF\s*" + FRANKEN, re.I)
CH_PREIS_TEXT = re.compile(r"(?:Preis von|für)\s*(?:CHF\s*)?" + FRANKEN + r"\s*(?:Franken|CHF)", re.I)
CH_VERGLEICH = re.compile(r"Zweitbester Preis:\s*CHF\s*" + FRANKEN, re.I)
_kurs = {"wert": 0.0, "bis": 0.0}


def franken(m):
    if not m:
        return None
    rappen = m.group(2) if m.group(2) and m.group(2).isdigit() else "00"
    return float(re.sub(r"['’]", "", m.group(1)) + "." + rappen)


def lese_kurs(xml):
    """Franken je Euro laut Europäischer Zentralbank."""
    m = re.search(r"currency=['\"]CHF['\"]\s+rate=['\"]([\d.]+)", xml)
    if not m or not 0.5 < float(m.group(1)) < 2:
        raise bot.QuellenFehler("Wechselkurs ist nicht lesbar")
    return float(m.group(1))


def kurs_chf():
    if time.time() > _kurs["bis"]:
        _kurs.update(wert=lese_kurs(bot.hole(EZB, wer="Wechselkurs").decode()),
                     bis=time.time() + 6 * 3600)
    return _kurs["wert"]


def werte_schweiz_aus(xml, f, kurs, jetzt=None):
    jetzt = jetzt or time.time()
    try:
        wurzel = ET.fromstring(xml.strip())
    except ET.ParseError:
        raise bot.QuellenFehler("Preispirat: Feed ist nicht lesbar") from None
    treffer = []
    for item in wurzel.iter("item"):
        titel = html.unescape(item.findtext("title") or "").strip()
        marke = bot.finde_marke(titel, f["marken"])
        try:
            zeit = min(jetzt, parsedate_to_datetime(item.findtext("pubDate")).timestamp())
        except (TypeError, ValueError):
            continue
        if not marke or jetzt - zeit > f["max_alter"] * 3600:
            continue
        text = (item.findtext("description") or "") + " " + (item.findtext(INHALT) or "")
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))
        p = franken(CH_PREIS.search(text) or CH_PREIS_TEXT.search(text))
        if not p:
            continue
        vorher = franken(CH_VERGLEICH.search(text))
        p, vorher = round(p / kurs, 2), round(vorher / kurs, 2) if vorher else None
        bild = next((k.get("url") for k in item.iter()
                     if k.tag == "enclosure" or k.tag.endswith("}thumbnail")), "") or ""
        shop = re.search(r"\bbei ([^()]{2,40})$", titel)
        link = (item.findtext("link") or "").strip()
        treffer.append({
            "id": "blog:" + link, "quelle": "Preispirat", "titel": titel, "preis": p,
            "vorher": vorher, "prozent": bot.rabatt(p, vorher) if vorher else None, "link": link,
            "preisfehler": "preisfehler" in titel.lower(), "vorher_name": "Zweitbester Preis",
            "marke": marke, "bild": bild if bild.startswith("https://") else "", "zeit": zeit,
            "alarm": False, "umgerechnet": True, "land": "Schweiz",
            "haendler": shop.group(1).strip() if shop else finde_shop([], titel, text)})
    return treffer


def feed(name, url, art, f):
    if art == "schweiz":
        return werte_schweiz_aus(bot.hole(url, wer=name), f, kurs_chf())
    xml = bot.hole(url, wer=name)
    if art == "blog":
        treffer = werte_blog_aus(xml, f, name.split(" (")[0])
        for t in treffer:
            t["land"] = "Österreich" if "(AT)" in name else "Deutschland"
        return treffer
    treffer = bot.werte_mydealz_aus(xml, f, alle=True, fehlergruppe=url.endswith("/preisfehler"))
    for t in treffer:
        t["bild"] = t["bild"].replace("/re/150x150/", "/re/300x300/")
        if url.endswith("/monitor"):
            t["typ"] = "Monitor"
        t["quelle"] = "Preisjäger" if "preisjaeger" in url else "mydealz"
        if "preisjaeger" in url:
            t["id"] = t["id"].replace("mydealz:", "preisjaeger:", 1)
            t["land"] = "Österreich"
    return treffer


# ---------------------------------------------------------------- Abgelaufene Deals

def pruefbar(link):
    return bool(re.match(r"https://www\.(mydealz\.de|preisjaeger\.at|monsterdealz\.de)/", link))


def pruefe_deal(link):
    """(abgelaufen, Vergleichspreis). None steht für: keine klare Auskunft."""
    anfrage = urllib.request.Request(link, headers={
        "User-Agent": "Preisradar/3 (privat)", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(anfrage, timeout=20) as a:
            roh = a.read()
            if a.headers.get("Content-Encoding") == "gzip":
                roh = gzip.decompress(roh)
    except urllib.error.HTTPError as e:
        return (True if e.code in (404, 410) else None), None
    except OSError:
        return None, None
    seite = roh.decode("utf-8", "replace")
    return lese_status(link, seite), lese_vergleich(seite)


def lese_vergleich(seite):
    """Nächstbester Preis laut mydealz oder Preisjäger."""
    start = seite.find("threadDetail")  # davor stehen nur ähnliche Deals
    m = re.search(r'"nextBestPrice":(\d+(?:\.\d+)?)', seite[start:]) if start >= 0 else None
    return float(m.group(1)) or None if m else None


def lese_status(link, seite):
    if "monsterdealz" in link:
        nummer = re.search(r"/(\d+)/?$", link)
        klassen = nummer and re.search(rf'post-{nummer.group(1)}\b[^"]*', seite)
        return "status-expired" in klassen.group(0) if klassen else None
    treffer = re.search(r'"isExpired":(true|false)', seite)
    return treffer.group(1) == "true" if treffer else None


# ---------------------------------------------------------------- Hersteller-Shops

def werte_shop_aus(daten, shop, marke, basis, jetzt=None):
    jetzt = jetzt or time.time()
    treffer, titel_gesehen = [], set()
    for produkt in daten.get("products") or []:
        bestes = None
        for v in produkt.get("variants") or []:
            try:
                p, alt = float(v["price"]), float(v.get("compare_at_price") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            if v.get("available") and p >= 10 and alt > p:
                if bestes is None or bot.rabatt(p, alt) > bot.rabatt(*bestes):
                    bestes = (p, alt)
        if not bestes or bot.rabatt(*bestes) < 10:
            continue
        if produkt["title"].lower() in titel_gesehen:
            continue
        titel_gesehen.add(produkt["title"].lower())
        bild = (produkt.get("images") or [{}])[0].get("src", "")
        if "cdn.shopify.com" in bild:
            bild += ("&" if "?" in bild else "?") + "width=480"  # kleine Fassung, lädt schneller
        treffer.append({
            "id": f"shop:{shop}:{produkt['handle']}", "quelle": shop, "haendler": shop + " Shop",
            "titel": produkt["title"], "typ": produkt.get("product_type") or "", "marke": marke,
            "preis": bestes[0], "vorher": bestes[1], "prozent": bot.rabatt(*bestes),
            "link": f"{basis}/products/{urllib.parse.quote(produkt['handle'])}",
            "bild": bild, "preisfehler": False, "alarm": False,
            "unsicher": True, "live": True, "zeit": jetzt,
            "vorher_name": "Früherer Preis laut Shop"})
    return treffer


def hersteller(shop, marke, basis):
    anfrage = urllib.request.Request(
        basis + "/products.json?limit=250&country=DE",
        headers={"User-Agent": "Preisradar/3 (privat)", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(anfrage, timeout=60) as a:
            roh = a.read()
            if a.headers.get("Content-Encoding") == "gzip":
                roh = gzip.decompress(roh)
        return werte_shop_aus(json.loads(roh), shop, marke, basis)
    except urllib.error.HTTPError as e:
        raise bot.QuellenFehler(f"{shop} antwortet mit Fehler {e.code}") from None
    except (OSError, ValueError):
        raise bot.QuellenFehler(f"{shop} ist nicht erreichbar") from None


# ---------------------------------------------------------------- eBay (offizielle Schnittstelle)

EBAY = "https://api.ebay.com"
EBAY_SUCHEN = ["RTX 4070 Grafikkarte", "RTX 5070 Grafikkarte", "RTX 5080 Grafikkarte",
               "RTX 5070 Ti Grafikkarte", "RX 9070 XT Grafikkarte", "RX 9070 Grafikkarte", "Ryzen 7 9800X3D", "Ryzen 9 9950X3D", "Ryzen 5 9600X",
               "Core Ultra 7 Prozessor", "Mainboard", "Arbeitsspeicher DDR5", "NVMe SSD",
               "PC Netzteil", "Gaming Monitor", "Gaming Maus", "Gaming Tastatur", "Gaming Headset",
               "Over-Ear Kopfhörer", "In-Ear Kopfhörer", "Glas Mauspad", "USB Mikrofon"]
_ebay_token = {"wert": "", "bis": 0, "fuer": ""}


def _ebay_json(anfrage):
    try:
        with urllib.request.urlopen(anfrage, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:  # nur eBays eigenes Fehlerwort, zum Beispiel invalid_client
            grund = re.sub(r"[^a-z_]", "", str(json.loads(e.read()).get("error") or ""))[:40]
        except (OSError, ValueError, AttributeError):
            grund = ""
        hinweis = (f" {grund}" if grund else "") + (". Bitte Client-ID und Secret prüfen" if e.code in (400, 401) else "")
        raise bot.QuellenFehler(f"eBay antwortet mit Fehler {e.code}{hinweis}") from None
    except (OSError, ValueError):
        raise bot.QuellenFehler("eBay ist nicht erreichbar") from None


def ebay_token(kennung, geheim):
    if _ebay_token["fuer"] != kennung + geheim or time.time() > _ebay_token["bis"]:
        zugang = base64.b64encode(f"{kennung}:{geheim}".encode()).decode()
        a = _ebay_json(urllib.request.Request(
            EBAY + "/identity/v1/oauth2/token",
            urllib.parse.urlencode({"grant_type": "client_credentials",
                                    "scope": EBAY + "/oauth/api_scope"}).encode(),
            {"Authorization": "Basic " + zugang,
             "Content-Type": "application/x-www-form-urlencoded"}))
        _ebay_token.update(wert=a["access_token"], bis=time.time() + int(a["expires_in"]) - 300,
                           fuer=kennung + geheim)
    return _ebay_token["wert"]


# Zubehör zu einer Karte ist nicht die Karte selbst.
EBAY_ZUBEHOER = re.compile(
    r"\b(?:für|fuer|for|passend|kompatibel|defekt|bastler|leerkarton|nur ovp|nur verpackung|backplate|"
    r"waterblock|wasserblock|riser|halterung|adapter|ersatz\w*|kühlkörper|attrappe|dummy)\b", re.I)
EBAY_JE_SUCHE = 15


def werte_ebay_aus(antwort, f, jetzt=None):
    """Günstigste Neuware gut bewerteter gewerblicher Händler."""
    jetzt = jetzt or time.time()
    treffer = []
    for a in antwort.get("itemSummaries") or []:
        try:
            titel, p = a["title"], float(a["price"]["value"])
            vorher = float(((a.get("marketingPrice") or {}).get("originalPrice") or {}).get("value") or 0)
            verkaeufer = a["seller"]
            gut = (float(verkaeufer["feedbackPercentage"]) >= 98
                   and int(verkaeufer["feedbackScore"]) >= 500)
        except (KeyError, TypeError, ValueError):
            continue
        marke = bot.finde_marke(titel, f["marken"])
        prozent = bot.rabatt(p, vorher) if vorher > p else None
        if (a["price"].get("currency") != "EUR" or not gut or not marke
                or verkaeufer.get("sellerAccountType") != "BUSINESS"  # nur Händler
                or EBAY_ZUBEHOER.search(titel) or not hardware(titel)):
            continue
        treffer.append({
            "id": "ebay:" + a["itemId"], "quelle": "eBay", "titel": titel, "preis": p,
            "vorher": vorher if prozent else None, "prozent": prozent, "link": a["itemWebUrl"], "preisfehler": False,
            "vorher_name": "Früherer Preis laut Verkäufer", "marke": marke,
            "bild": (a.get("image") or {}).get("imageUrl", ""), "zeit": jetzt, "alarm": False,
            # Streichpreise setzt der Verkäufer selbst, darum lösen sie keinen Alarm aus.
            "unsicher": True, "live": True, "haendler": "eBay"})
    if not treffer:
        return []
    # Auffällig billige Treffer sind meist Zubehör oder falsch eingestellt.
    mitte = sorted(t["preis"] for t in treffer)[len(treffer) // 2]
    treffer = [t for t in treffer if t["preis"] >= mitte * 0.4]
    treffer.sort(key=lambda t: t["preis"])
    return treffer[:EBAY_JE_SUCHE]


def ebay_schluessel(kennung, geheim):
    """Häufige Verwechslungen erkennen. Der Text enthält nie einen Schlüssel."""
    kennung, geheim = kennung.strip(" \"'"), geheim.strip(" \"'")
    if re.match(r"(?:PRD|SBX)-", kennung) and not re.match(r"(?:PRD|SBX)-", geheim):
        kennung, geheim = geheim, kennung  # vertauscht eingetragen
    if "-SBX-" in kennung or geheim.startswith("SBX-"):
        raise bot.QuellenFehler("eBay: Das sind Sandbox-Schlüssel, gebraucht werden die aus Production")
    if "-PRD-" not in kennung:
        raise bot.QuellenFehler("eBay: EBAY_ID ist keine App ID (Client ID)")
    if not geheim.startswith("PRD-"):
        raise bot.QuellenFehler("eBay: EBAY_SECRET ist keine Cert ID (Client Secret)")
    return kennung, geheim


def ebay(kennung, geheim, f):
    kennung, geheim = ebay_schluessel(kennung, geheim)
    kopf = {"Authorization": "Bearer " + ebay_token(kennung, geheim),
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_DE"}
    treffer = {}
    for wort in EBAY_SUCHEN:
        url = EBAY + "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode({
            "q": wort, "limit": 200,
            "filter": "price:[15..],priceCurrency:EUR,conditions:{NEW},"
                      "buyingOptions:{FIXED_PRICE},deliveryCountry:DE,"
                      "sellerAccountTypes:{BUSINESS}"})
        for t in werte_ebay_aus(_ebay_json(urllib.request.Request(url, headers=kopf)), f):
            treffer[t["id"]] = t
    return list(treffer.values())


# ---------------------------------------------------------------- Doppelte zusammenfassen

FUELL = {"für", "mit", "bei", "und", "inkl", "versand", "prime", "amazon", "ebay", "statt", "der",
         "die", "das", "im", "von", "zum", "eur", "euro", "gaming", "pc"}


def _worte(d):
    t = BETRAG.sub(" ", d["titel"].lower())
    return {w for w in re.findall(r"[a-z0-9äöüß]+", t) if w not in FUELL and len(w) > 1}


def zusammenfassen(deals):
    """Derselbe Deal aus mehreren Quellen erscheint nur einmal."""
    gruppen, ergebnis = {}, []
    for d in sorted(deals, key=lambda d: (d["vorher"] is None, -d["zeit"])):
        w = _worte(d)
        for anderer, worte in gruppen.get((d["marke"].lower(), d["preis"]), []) if d["preis"] else []:
            gleicher_shop = (d["haendler"].lower() == anderer["haendler"].lower()
                             or "Shop im Deal" in (d["haendler"], anderer["haendler"]))
            # Zwei Einträge derselben Quelle sind verschiedene Produkte.
            neue_quelle = d["quelle"] not in anderer["quelle"].split(", ")
            if (neue_quelle and gleicher_shop and w and worte
                    and len(w & worte) / min(len(w), len(worte)) >= 0.6):
                anderer["quelle"] += ", " + d["quelle"]
                anderer["bild"] = anderer["bild"] or d["bild"]
                if d.get("land", "Deutschland") == "Deutschland":
                    anderer["land"] = "Deutschland"  # auch auf einer deutschen Seite gemeldet
                anderer["preisfehler"] = anderer["preisfehler"] or d["preisfehler"]
                break
        else:
            d = dict(d)
            ergebnis.append(d)
            gruppen.setdefault((d["marke"].lower(), d["preis"]), []).append((d, w))
    return ergebnis
