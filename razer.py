"""Liest die öffentlichen Übersichtsseiten im Razer-Shop. Läuft nur bei GitHub.

Die Preise erscheinen dort erst im fertig geladenen Browserfenster, darum Playwright.
Abgerufen werden wenige Seiten pro Stunde und nur, was die robots.txt erlaubt.
"""
import json
import re
import sys
import time

import preisbot as bot

DATEI = bot.ORDNER / "razer.json"
BASIS = "https://www.razer.com"
TAKT = 55 * 60
STAND = 2  # erhöhen, wenn alte gespeicherte Daten neu gelesen werden sollen
SEITEN = [("gaming-mice", "Gaming-Maus"), ("gaming-keyboards", "Gaming-Tastatur"),
          ("gaming-audio", "Gaming-Headset"), ("gaming-mouse-mats", "Gaming-Mauspad"),
          ("content-creation", ""), ("gaming-laptops", "Gaming-Laptop")]
# Zubehör und Lautsprecher gehören nicht dazu.
OHNE = re.compile(r"\bdock\b|\bgrip\b|dongle|\bpuck\b|kabel\b|\bcable|sleeve|\bskin|handballen|wrist rest|keycap|"
                  r"tastenkappen|nommo|leviathan|\bclio\b|ohrpolster|cushion|stream controller|\bstand\b|"
                  r"key light|\baether\b|ripsaw|\bbundle\b|refurbished|generalüberholt", re.I)
LESEN = """() => {
  const aus = [], da = new Set();
  for (const e of document.querySelectorAll('[data-sku][data-price]')) {
    const d = e.dataset, k = e.closest('.card-wrapper-main')?.querySelector('[data-url]')?.dataset.url || '';
    if (da.has(d.sku)) continue;
    da.add(d.sku);
    aus.push({sku: d.sku, name: d.name || '', alt: +d.price, neu: +(d.mdprice || 0), waehrung: d.currency,
              lager: d.stocklevelstatus, bild: d.thumbnail || '', url: k});
  }
  // Karten ohne Farbauswahl haben keine data-Felder.
  const euro = e => parseFloat((e?.textContent || '').replace(/[^\\d,]/g, '').replace(',', '.')) || 0;
  for (const c of document.querySelectorAll('.card-wrapper-main')) {
    const url = c.querySelector('[data-url]')?.dataset.url || '', sku = url.split('/').pop();
    if (c.querySelector('[data-sku]') || !sku || da.has(sku)) continue;
    da.add(sku);
    const alt = c.querySelector('.price-original del'), neu = c.querySelector('.price-current span:last-child');
    aus.push({sku, name: c.querySelector('h3')?.textContent || '', alt: euro(alt), neu: euro(neu),
              waehrung: (alt?.textContent || '').includes('€') ? 'EUR' : '',
              lager: c.querySelector('a[aria-label^="BUY"]') ? 'inStock' : '',
              bild: [...c.querySelectorAll('img')].flatMap(i => [i.src, i.dataset.src || ''])
                .find(u => u.startsWith('https://') && !/icon/i.test(u)) || '', url});
  }
  return aus;
}"""


def art(name, seite):
    for muster, wort in ((r"seiren", "Mikrofon"), (r"kiyo", "Webcam"), (r"hammerhead", "In-Ear Kopfhörer")):
        if re.search(muster, name, re.I):
            return wort
    return seite


def werte_aus(karten, seite):
    treffer, da = [], set()
    for k in karten:
        wort = art(k["name"], seite)
        url = re.sub(r"[^/]+$", k["sku"], k["url"])
        if (not wort or not k["name"] or OHNE.search(k["name"]) or k["waehrung"] != "EUR"
                or k["lager"] not in ("inStock", "lowStock") or not 10 <= k["neu"] < k["alt"]
                or bot.rabatt(k["neu"], k["alt"]) < 10
                or not re.fullmatch(r"RZ[\w-]+", k["sku"]) or not url.startswith(BASIS + "/de-de/")):
            continue
        name = re.sub(r"\s+", " ", k["name"]).strip()
        name = re.sub(r" - (?:Weiß|Schwarz|Quartz|Mercury|Pink|Grün|Rosa)$", "", name)
        if (name, k["neu"]) in da:
            continue  # nur andere Farbe
        da.add((name, k["neu"]))
        treffer.append({
            "id": "shop:Razer:" + k["sku"], "quelle": "Razer", "haendler": "Razer Shop", "marke": "Razer",
            "titel": f"{name} ({wort})", "typ": "", "preis": k["neu"], "vorher": k["alt"],
            "prozent": bot.rabatt(k["neu"], k["alt"]), "link": url,
            "bild": k["bild"] if k["bild"].startswith("https://") else "", "preisfehler": False, "alarm": False,
            "unsicher": True, "live": True, "vorher_name": "Früherer Preis laut Shop"})
    return treffer


def erlaubt(robots, pfad):
    """Gilt für User-agent: *. Kennt die Platzhalter * und $."""
    gilt, sperren, vorige = False, [], ""
    for zeile in robots.splitlines():
        feld, _, wert = zeile.split("#")[0].partition(":")
        feld, wert = feld.strip().lower(), wert.strip()
        if feld == "user-agent":
            gilt = wert == "*" or (gilt and vorige == "user-agent")
        elif feld == "disallow" and gilt and wert:
            sperren.append(wert)
        if feld:
            vorige = feld
    return not any(re.match(re.escape(s).replace(r"\*", ".*").replace(r"\$", "$"), pfad) for s in sperren)


def lade():
    from playwright.sync_api import sync_playwright
    alle = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        seite = browser.new_page(locale="de-DE", viewport={"width": 1400, "height": 1000})
        antwort = seite.goto(BASIS + "/robots.txt", timeout=30000)
        if antwort.status != 200:
            raise bot.QuellenFehler(f"Razer antwortet mit Fehler {antwort.status}")
        robots, karten_gesamt = antwort.text(), 0
        for name, wort in SEITEN:
            pfad = "/de-de/store/" + name
            if not erlaubt(robots, pfad):
                continue
            antwort = seite.goto(BASIS + pfad, timeout=45000, wait_until="domcontentloaded")
            if antwort.status != 200:
                raise bot.QuellenFehler(f"Razer antwortet mit Fehler {antwort.status}")
            anzahl = ruhig = 0
            for _ in range(20):
                seite.mouse.wheel(0, 2500)
                seite.wait_for_timeout(900)
                neu = seite.locator("[data-sku][data-price]").count()
                ruhig = ruhig + 1 if neu == anzahl and neu else 0
                anzahl = neu
                if ruhig >= 5:
                    break
            karten = seite.evaluate(LESEN)
            karten_gesamt += len(karten)
            gefunden = werte_aus(karten, wort)
            print(name, len(karten), "Produkte,", len(gefunden), "reduziert")
            for t in gefunden:
                alle.setdefault(t["id"], t)
        browser.close()
    if not karten_gesamt:
        raise bot.QuellenFehler("Razer zeigt gerade keine Produkte")
    return list(alle.values())


def gespeichert():
    try:
        return json.loads(DATEI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def treffer():
    """Für preisradar.py: zuletzt gelesene Angebote."""
    d = gespeichert()
    if d.get("fehler"):
        raise bot.QuellenFehler(d["fehler"])
    if time.time() - d["zeit"] > 3 * 3600:
        raise bot.QuellenFehler("Razer wurde länger nicht erreicht")
    return [dict(t, zeit=time.time()) for t in d["treffer"]]


def main():
    alt = gespeichert()
    if "faellig" in sys.argv:
        sys.exit(0 if not alt or alt.get("stand") != STAND or time.time() - alt["zeit"] >= TAKT else 1)
    neu = {"stand": STAND, "zeit": time.time(), "fehler": "", "treffer": []}
    try:
        neu["treffer"] = lade()
    except bot.QuellenFehler as e:
        neu["fehler"] = str(e)
    except Exception as e:
        neu["fehler"] = f"Razer ist nicht erreichbar ({type(e).__name__})"
    print(neu["fehler"] or f"{len(neu['treffer'])} Razer-Angebote")
    DATEI.write_text(json.dumps(neu, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
