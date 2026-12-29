"""Alarme der öffentlichen Website: Push über ntfy.sh und optional E-Mail."""
import json
import os
import re
import smtplib
import time
import urllib.error
import urllib.request
from email.message import EmailMessage

import preisbot as bot

# Muss mit THEMA in index.html übereinstimmen.
THEMA = "preisradar-h4rdy2099-"
MODELLE = ["RTX 4070", "RTX 5070", "RTX 5070 Ti", "RTX 5080", "RTX 5090", "RX 7800 XT", "RX 9070",
           "RX 9070 XT", "Ryzen 5 9600X", "Ryzen 7 9700X", "Ryzen 7 9800X3D", "Ryzen 7 9850X3D",
           "Ryzen 9 9950X3D", "Core Ultra 5 250K", "Core Ultra 7 270K"]
HOECHSTENS = 20  # Nachrichten je Lauf


def slug(text):
    text = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def passt(suche, d):
    """Alle Wörter der Suche müssen vorkommen, '5070' trifft auch 'RTX5070'."""
    text = f"{d['titel']} {d['marke']} {d['kategorie']}".lower()
    return all(w in text for w in suche.lower().split())


def themen(d):
    t = [slug(d["kategorie"])] + [slug(m) for m in MODELLE
                                  if d["kategorie"] in ("Grafikkarten", "Prozessoren") and passt(m, d)]
    return t + (["preisfehler"] if d["alarm"] else [])


def neue(radar, deals):
    """Frisch entdeckte Deals, die noch nicht gemeldet wurden."""
    jetzt, liste = time.time(), []
    gemeldet = {(d["marke"], d["preis"]) for d in radar.deals.values() if d.get("gemeldet")}
    for d in deals:
        if d.get("live") or d["id"] not in radar.deals:
            continue
        if (not radar.deals[d["id"]].get("gemeldet") and (d["marke"], d["preis"]) not in gemeldet
                and jetzt - d["zeit"] < 86400 and jetzt - d["entdeckt"] < 3 * 3600):
            liste.append(d)
    return sorted(liste, key=lambda d: (not d["alarm"], -(d["prozent"] or 0)))


def text(d):
    preis = bot.euro(d["preis"]) if d["preis"] is not None else "Preis im Deal"
    if d["vorher"]:
        preis += f" statt {bot.euro(d['vorher'])} (−{d['prozent']} %)"
    return f"{preis} bei {d['haendler']}"


def push(thema, d):
    daten = {"topic": THEMA + thema, "title": d["titel"][:120], "message": text(d),
             "click": d["link"], "priority": 5 if d["alarm"] else 3}
    with urllib.request.urlopen(urllib.request.Request(
            "https://ntfy.sh/", json.dumps(daten).encode(),
            {"Content-Type": "application/json"}), timeout=20):
        pass


def mail(deals):
    """E-Mail an den Betreiber. Zugang und Suchwörter stehen in GitHub-Secrets."""
    nutzer, kennwort = os.environ.get("MAIL_USER", ""), os.environ.get("MAIL_PASS", "")
    suchen = [s.strip() for s in os.environ.get("MAIL_SUCHE", "").split(";") if s.strip()]
    if not (nutzer and kennwort and suchen):
        return 0
    liste = [d for d in deals if any(
        d["alarm"] if s.lower() == "preisfehler" else passt(s, d) for s in suchen)]
    if not liste:
        return 0
    m = EmailMessage()
    m["Subject"] = f"Preisradar: {len(liste)} neue Angebote" if len(liste) > 1 else (
        "Preisradar: " + re.sub(r"\s+", " ", liste[0]["titel"])[:90])
    m["From"], m["To"] = nutzer, os.environ.get("MAIL_AN") or nutzer
    m.set_content("\n\n".join(f"{d['titel']}\n{text(d)}\n{d['link']}" for d in liste))
    with smtplib.SMTP_SSL(os.environ.get("MAIL_HOST") or "smtp.gmail.com", 465, timeout=30) as s:
        s.login(nutzer, kennwort)
        s.send_message(m)
    return len(liste)


def sende(radar, deals):
    liste, gesendet = neue(radar, deals), 0
    try:
        for d in liste:
            t = themen(d)
            if gesendet + len(t) > HOECHSTENS:
                break
            for thema in t:
                push(thema, d)
                gesendet += 1
            radar.deals[d["id"]]["gemeldet"] = True
    except (urllib.error.URLError, OSError) as e:
        print("FEHLER Push:", getattr(e, "code", type(e).__name__))
    try:
        print(mail(liste), "Deals per E-Mail verschickt")
    except (smtplib.SMTPException, OSError) as e:
        print("FEHLER E-Mail:", type(e).__name__)  # ohne Details, die Logs sind öffentlich
    for d in liste:
        radar.deals[d["id"]]["gemeldet"] = True
    print(gesendet, "Push-Nachrichten verschickt")
