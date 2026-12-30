#!/usr/bin/env python3
"""
Preisradar: Website auf deinem PC, die Hardware-Deals laufend aktualisiert.

Start: "Preisradar starten.bat" doppelklicken oder  py preisradar.py
Die Seite ist nur auf diesem PC erreichbar: http://localhost:8765
"""
import json
import os
import re
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import preisbot as bot
import quellen
import razer
import shops as shopseiten

PORT = 8765
ADRESSE = f"http://localhost:{PORT}"
SEITE = bot.ORDNER / "index.html"
SPEICHER = bot.ORDNER / "deals.json"
STATUS = bot.ORDNER / "status.json"
TAGE = 21  # länger als die 14 Tage, nach denen ein Dauerrabatt nicht mehr zählt
LANGE_TAGE = 14
# Gute Deals dafür sind selten, darum bleiben sie länger sichtbar.
PRUEFUNGEN_JE_LAUF = 60
LANGE_SICHTBAR = {"Grafikkarten", "Prozessoren"}

VERSION = 3
EBAY_TAKT = 15 * 60  # Sekunden, bleibt weit unter dem Tageslimit von eBay
SHOP_TAKT = 30 * 60
VERLAUF_MAX = 20
LIVE_GUELTIG = 80 * 60  # so lange gilt ein Shop-Angebot ohne neue Bestätigung
EBAY_GUELTIG = 40 * 60
PRUEF_TAKT = 9 * 60  # Sekunden zwischen zwei Ablaufprüfungen desselben Deals


class Radar:
    def __init__(self):
        self.schloss = threading.RLock()
        self.wecker = threading.Event()
        self.cfg = bot.lade_config()
        self.gesehen = bot.lade_gesehen()
        self.quellen = {}
        self.prueft = False
        self.ebay_zuletzt = self.shops_zuletzt = 0
        try:
            # Einträge der ersten Version kennen noch keinen Händler.
            self.deals = {k: d for k, d in json.loads(
                SPEICHER.read_text(encoding="utf-8")).items() if "haendler" in d}
            self._raeume_auf()
        except (OSError, ValueError):
            self.deals = {}
        try:
            # Bei GitHub startet das Programm jedes Mal neu. Die Abstände müssen trotzdem gelten.
            alt = json.loads(STATUS.read_text(encoding="utf-8"))
            if alt["quellen"].get("eBay", {}).get("ok"):
                self.ebay_zuletzt = float(alt["ebay_zuletzt"])
                ebay_stand = {"eBay": alt["quellen"]["eBay"]}
            else:
                ebay_stand = {}
            self.quellen = dict(ebay_stand)
            namen = {s + " Shop" for s in [h[0] for h in quellen.HERSTELLER] + list(shopseiten.SHOPS)}
            if self.deals and namen <= set(alt["quellen"]):
                self.quellen = {k: q for k, q in alt["quellen"].items() if k in namen} | ebay_stand
                self.shops_zuletzt = float(alt["shops_zuletzt"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _raeume_auf(self):
        """Gespeichertes nach den aktuellen Regeln neu einordnen."""
        shops = tuple(basis + "/" for _, _, basis in quellen.HERSTELLER) + (razer.BASIS + "/",) + tuple(
            s[0] + "/" for s in shopseiten.SHOPS.values())
        for k, d in list(self.deals.items()):
            d["kategorie"] = quellen.hardware(d["titel"], d.get("typ", ""))
            d["stichwort"] = quellen.stichworte(d["titel"], d["kategorie"], d.get("typ", ""))
            if not d["kategorie"] or (d["preis"] is None and not d["preisfehler"]) or (k.startswith("shop:") and not d["link"].startswith(shops)):
                del self.deals[k]

    # ------------------------------------------------ Quellen abfragen
    def pruefe(self, sofort=False):
        self.prueft = True
        try:
            with self.schloss:
                f = bot.filterwerte(self.cfg)
                key = self.cfg["keepa"]["api_key"].strip()
                ebay = [self.cfg["ebay"][k].strip() for k in ("client_id", "client_secret")]
            breit = dict(f, max_alter=TAGE * 24)
            # Nacheinander: höflich zu den Seiten und leicht nachzuvollziehen.
            for name, url, art in quellen.FEEDS:
                self._quelle(name, lambda: quellen.feed(name, url, art, breit))
            if time.time() - self.shops_zuletzt >= SHOP_TAKT:
                self.shops_zuletzt = time.time()
                for shop, marke, basis in quellen.HERSTELLER:
                    self._quelle(shop + " Shop", lambda: quellen.hersteller(shop, marke, basis))
                for shop in shopseiten.SHOPS:
                    self._quelle(shop + " Shop", lambda: shopseiten.lade(shop, f["marken"]))
            if razer.gespeichert():  # gibt es nur bei GitHub
                self._quelle("Razer Shop", razer.treffer)
            if key:
                self._quelle("Keepa (Amazon)", lambda: bot.pruefe_keepa(self.cfg, f))
            else:
                self.quellen.pop("Keepa (Amazon)", None)
            if not all(ebay):
                self.quellen.pop("eBay", None)
            elif time.time() - self.ebay_zuletzt >= EBAY_TAKT:
                self.ebay_zuletzt = time.time()
                self._quelle("eBay", lambda: quellen.ebay(*ebay, breit))
                if not self.quellen["eBay"]["ok"]:
                    self.ebay_zuletzt = 0  # beim nächsten Mal gleich wieder versuchen
            self._pruefe_abgelaufen()
            self._melde_alarme(f)
            self._speichere()
        finally:
            self.prueft = False

    def _quelle(self, name, abruf):
        jetzt = time.time()
        alt = self.quellen.get(name, {})
        try:
            treffer = abruf()
        except bot.QuellenFehler as e:
            self.quellen[name] = {"ok": False, "text": str(e), "zeit": alt.get("zeit")}
            return
        except Exception as e:  # eine kaputte Quelle darf die Seite nicht stoppen
            self.quellen[name] = {"ok": False, "text": f"Unerwarteter Fehler ({type(e).__name__})",
                                  "zeit": alt.get("zeit")}
            return
        anzahl = 0
        with self.schloss:
            for t in treffer:
                t["kategorie"] = quellen.hardware(t["titel"], t.get("typ", ""))
                if not t["kategorie"] or (t["preis"] is None and not t["preisfehler"]):
                    continue
                anzahl += 1
                t["stichwort"] = quellen.stichworte(t["titel"], t["kategorie"], t.get("typ", ""))
                vorher = self.deals.get(t["id"], {})
                t["entdeckt"] = vorher.get("entdeckt", jetzt)
                for feld in ("abgelaufen", "geprueft", "vergleich"):
                    if feld in vorher and not t.get("live"):
                        t[feld] = vorher[feld]
                self._setze_vergleich(t)
                gleich = vorher.get("preis") == t["preis"]
                t["preis_seit"] = vorher.get("preis_seit", jetzt) if gleich else jetzt
                t["verlauf"] = self._verlauf(vorher, t["preis"], jetzt)
                t["preisfehler"] = t["preisfehler"] or vorher.get("preisfehler", False)
                self.deals[t["id"]] = t
            if name.endswith(" Shop"):
                # Steht ein Produkt nicht mehr reduziert in der Liste, ist das Angebot vorbei.
                da = {t["id"] for t in treffer}
                for d in self.deals.values():
                    if d.get("live") and d["haendler"] == name and d["id"] not in da:
                        d["abgelaufen"] = True
        self.quellen[name] = {"ok": True, "text": "", "zeit": jetzt, "anzahl": anzahl}

    @staticmethod
    def _verlauf(vorher, preis, jetzt):
        """Liste aus [Zeit, Preis]. Unter 1 % Unterschied sind es meist nur Wechselkurse."""
        v = list(vorher.get("verlauf") or [])
        if not v and vorher.get("preis"):
            v = [[round(vorher.get("preis_seit", vorher.get("entdeckt", jetzt))), vorher["preis"]]]
        if preis and (not v or abs(preis - v[-1][1]) >= v[-1][1] * 0.01):
            v.append([round(jetzt), preis])
        return v[-VERLAUF_MAX:]

    def _pruefe_abgelaufen(self):
        """Fragt die Deal-Seiten, ob ein Angebot noch läuft."""
        jetzt = time.time()

        def faellig(d):
            if d.get("live") or not quellen.pruefbar(d["link"]):
                return False
            if "vergleich" not in d:
                return True  # Vergleichspreis noch nie abgefragt
            if not d.get("abgelaufen") and not self.echtes_angebot(d, jetzt):
                return False  # wird ohnehin nicht angezeigt
            return jetzt - d.get("geprueft", 0) >= (12 * 3600 if d.get("abgelaufen") else PRUEF_TAKT)

        with self.schloss:
            offen = sorted((d for d in self.deals.values() if faellig(d) and self._zeigbar(d, jetzt)),
                           key=lambda d: d.get("geprueft", 0))[:PRUEFUNGEN_JE_LAUF]
        weg = 0
        for d in offen:
            status, vergleich = quellen.pruefe_deal(d["link"])
            if status is not None:
                d["vergleich"] = vergleich or 0
                self._setze_vergleich(d)
            if status is not None:
                d["abgelaufen"], d["geprueft"] = status, time.time()
                weg += status
            time.sleep(0.5)  # höflich bleiben
        if offen:
            bot.log(f"{len(offen)} Deals geprüft, {weg} davon abgelaufen")

    @staticmethod
    def _setze_vergleich(d):
        """Der nächstbeste Preis der Deal-Seite ist verlässlicher als der aus dem Text."""
        if d.get("vergleich") and d["preis"] is not None:
            teurer = d["vergleich"] > d["preis"]
            d["vorher"] = d["vergleich"] if teurer else None
            d["prozent"] = bot.rabatt(d["preis"], d["vergleich"]) if teurer else None

    @staticmethod
    def echtes_angebot(d, jetzt):
        if d["preisfehler"]:
            return True
        if d.get("live"):
            # Steht derselbe "Rabatt" wochenlang im Shop, ist er der normale Preis.
            return (d["prozent"] or 0) >= (15 if d.get("unsicher", True) else 5) and jetzt - d.get("preis_seit", jetzt) < 14 * 86400
        return (d["prozent"] or 0) >= 5

    def _zeigbar(self, d, jetzt):
        """Liegt der Deal im angezeigten Zeitraum?"""
        if d.get("live"):
            return jetzt - d["zeit"] <= (EBAY_GUELTIG if d["quelle"] == "eBay" else LIVE_GUELTIG)
        tage = d["kategorie"] in LANGE_SICHTBAR
        return jetzt - d["zeit"] <= (LANGE_TAGE * 86400 if tage else self.cfg["anzeige"].getfloat("stunden") * 3600)

    def _melde_alarme(self, f):
        """Telegram, falls eingerichtet. Nur frische Alarme."""
        if not self.cfg["telegram"]["token"].strip():
            return
        grenze = time.time() - f["max_alter"] * 3600
        with self.schloss:
            frisch = [d for d in self.deals.values()
                      if self.alarm(d, f) and d["zeit"] >= grenze and not d.get("abgelaufen")]
        bot.verarbeite(self.cfg, quellen.zusammenfassen(frisch), self.gesehen)

    def _speichere(self):
        grenze = time.time() - TAGE * 86400
        with self.schloss:
            self.deals = {k: d for k, d in self.deals.items() if d["zeit"] >= grenze}
            temp = SPEICHER.with_suffix(".tmp")
            temp.write_text(json.dumps(self.deals, ensure_ascii=False), encoding="utf-8")
            temp.replace(SPEICHER)
            STATUS.write_text(json.dumps({"shops_zuletzt": self.shops_zuletzt, "ebay_zuletzt": self.ebay_zuletzt, "quellen": self.quellen},
                                         ensure_ascii=False), encoding="utf-8")

    def schleife(self):
        while True:
            try:
                self.pruefe()
            except Exception as e:
                bot.log(f"Fehler beim Prüfen: {type(e).__name__}")
            self.wecker.wait(self.intervall())
            self.wecker.clear()

    def intervall(self):
        return max(2.0, self.cfg["mydealz"].getfloat("intervall_minuten")) * 60

    # ------------------------------------------------ Daten für die Seite
    @staticmethod
    def alarm(d, f):
        return bool(d["preisfehler"] or (
            not d.get("unsicher")
            and d["prozent"] is not None and d["prozent"] >= f["min_rabatt"]
            and (d["vorher"] or 0) >= f["min_vorher"]))

    def stand(self):
        with self.schloss:
            f = bot.filterwerte(self.cfg)
            stunden = self.cfg["anzeige"].getfloat("stunden")
            jetzt = time.time()
            marken = {m.lower() for m in f["marken"]}
            deals = [d for d in self.deals.values()
                     if (d.get("live") or d["marke"].lower() in marken)
                     and self._zeigbar(d, jetzt) and not d.get("abgelaufen")
                     # Älteres nur, wenn die Deal-Seite es als aktiv bestätigt hat.
                     and (d.get("live") or jetzt - d["zeit"] <= 86400 or d.get("geprueft"))]
            # Alarm nur, solange der Deal frisch ist.
            deals = [dict(d, alarm=self.alarm(d, f) and jetzt - d["zeit"] <= stunden * 3600)
                     for d in quellen.zusammenfassen(deals) if self.echtes_angebot(d, jetzt)]
            return {
                "version": VERSION, "jetzt": jetzt, "prueft": self.prueft, "deals": deals,
                "quellen": [dict(q, name=n) for n, q in self.quellen.items()],
                "einstellungen": {
                    "min_rabatt": int(f["min_rabatt"]), "marken": ", ".join(f["marken"]),
                    "stunden": stunden,
                    "ebay": all(self.cfg["ebay"][k].strip() for k in ("client_id", "client_secret")),
                    "intervall": self.intervall() / 60,
                    "keepa": bool(self.cfg["keepa"]["api_key"].strip()),
                    "telegram": bool(self.cfg["telegram"]["token"].strip()),
                    "autostart": autostart_datei().exists() if autostart_datei() else None}}

    def setze(self, neu):
        with self.schloss:
            rabatt = int(neu["min_rabatt"])
            takt = float(neu["intervall"])
            stunden = float(neu["stunden"])
            marken = [m.strip() for m in re.sub(r"[\r\n]+", ",", str(neu["marken"])).split(",") if m.strip()]
            if not 10 <= rabatt <= 95 or not 2 <= takt <= 120 or not 1 <= stunden <= 168 or not marken:
                raise ValueError
            keepa, ebay_id, ebay_geheim = (
                str(neu.get(k) or "").strip() for k in ("keepa_key", "ebay_id", "ebay_geheim"))
            if (not re.fullmatch(r"([A-Za-z0-9]{20,100})?", keepa)
                    or not re.fullmatch(r"[\w-]{0,200}", ebay_id + ebay_geheim)
                    or bool(ebay_id) != bool(ebay_geheim)):
                raise ValueError
            self.cfg["filter"]["min_rabatt_prozent"] = str(rabatt)
            self.cfg["filter"]["marken"] = ", ".join(marken)
            self.cfg["mydealz"]["intervall_minuten"] = f"{takt:g}"
            self.cfg["anzeige"]["stunden"] = f"{stunden:g}"
            if keepa or neu.get("keepa_loeschen"):
                self.cfg["keepa"]["api_key"] = keepa
            if ebay_id or neu.get("ebay_loeschen"):
                self.cfg["ebay"]["client_id"], self.cfg["ebay"]["client_secret"] = ebay_id, ebay_geheim
                self.ebay_zuletzt = 0
            bot.speichere_config(self.cfg)
        if "autostart" in neu and autostart_datei():
            setze_autostart(bool(neu["autostart"]))
        self.wecker.set()


# ---------------------------------------------------- Mit Windows starten
def autostart_datei():
    if sys.platform != "win32" or not os.environ.get("APPDATA"):
        return None
    return Path(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs",
                "Startup", "Preisradar.cmd")


def setze_autostart(an):
    datei = autostart_datei()
    if not an:
        datei.unlink(missing_ok=True)
        return
    leise = Path(sys.executable).with_name("pythonw.exe")
    programm = leise if leise.exists() else Path(sys.executable)
    skript = str(Path(__file__).resolve()).replace("%", "%%")
    datei.write_text(f'@echo off\r\nchcp 65001 >nul\r\nstart "" "{programm}" "{skript}" --still\r\n',
                     encoding="utf-8", newline="")


# ---------------------------------------------------- Webserver, nur für diesen PC
class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"


class Anfrage(BaseHTTPRequestHandler):
    radar = None

    def log_message(self, *_):
        pass

    def _antwort(self, code, inhalt, art="application/json; charset=utf-8"):
        daten = inhalt if isinstance(inhalt, bytes) else json.dumps(inhalt, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in {
            "Content-Type": art, "Content-Length": str(len(daten)), "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
            "style-src 'unsafe-inline'; img-src https: data:; connect-src 'self' https://script.google.com https://script.googleusercontent.com; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(daten)

    def _fremd(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}")

    def do_GET(self):
        if self._fremd():
            return self._antwort(403, {"fehler": "Nur lokal"})
        if self.path == "/":
            return self._antwort(200, SEITE.read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/stand":
            return self._antwort(200, self.radar.stand())
        self._antwort(404, {"fehler": "Nicht gefunden"})

    def do_POST(self):
        # Der eigene Header verhindert, dass fremde Websites hier etwas auslösen.
        if self._fremd() or self.headers.get("X-Preisradar") != "1":
            return self._antwort(403, {"fehler": "Nur lokal"})
        laenge = int(self.headers.get("Content-Length") or 0)
        if laenge > 20000:
            return self._antwort(413, {"fehler": "Zu groß"})
        roh = self.rfile.read(laenge)
        if self.path == "/api/pruefen":
            self.radar.wecker.set()
            return self._antwort(200, {"ok": True})
        if self.path == "/api/einstellungen":
            try:
                self.radar.setze(json.loads(roh))
            except (ValueError, KeyError, TypeError):
                return self._antwort(400, {"fehler": "Bitte prüfe deine Eingaben."})
            except OSError:
                return self._antwort(500, {"fehler": "Speichern hat nicht geklappt."})
            return self._antwort(200, {"ok": True})
        if self.path == "/api/beenden":
            self._antwort(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        self._antwort(404, {"fehler": "Nicht gefunden"})


def laeuft_schon():
    try:
        with urllib.request.urlopen(ADRESSE + "/api/stand", timeout=3) as r:
            return "quellen" in json.loads(r.read())
    except (OSError, ValueError):
        return False


def main():
    still = "--still" in sys.argv
    if laeuft_schon():
        if not still:
            webbrowser.open(ADRESSE)
        return
    try:
        server = Server(("127.0.0.1", PORT), Anfrage)
    except OSError:
        raise SystemExit(f"Port {PORT} ist schon von einem anderen Programm belegt.")
    Anfrage.radar = Radar()
    threading.Thread(target=Anfrage.radar.schleife, daemon=True).start()
    bot.log(f"Preisradar läuft: {ADRESSE}")
    bot.log("Dieses Fenster offen lassen. Beenden mit Strg+C.")
    if not still:
        webbrowser.open(ADRESSE)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    bot.log("Preisradar beendet.")


if __name__ == "__main__":
    main()
