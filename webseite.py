"""Erzeugt die öffentliche Website im Ordner "oeffentlich". Läuft automatisch bei GitHub."""
import json
import os
import shutil

import preisbot as bot
import preisradar

ZIEL = bot.ORDNER / "oeffentlich"


def main():
    radar = preisradar.Radar()
    # Nur aus geschützten GitHub-Secrets, nie aus einer Datei im Repository.
    for bereich, feld, name in (("keepa", "api_key", "KEEPA_KEY"), ("ebay", "client_id", "EBAY_ID"),
                                ("ebay", "client_secret", "EBAY_SECRET")):
        radar.cfg[bereich][feld] = os.environ.get(name, "")
    radar.cfg["telegram"]["token"] = ""
    radar.pruefe()
    stand = radar.stand()
    if not any(q["ok"] for q in stand["quellen"]):
        raise SystemExit("Keine Quelle erreichbar, die alte Website bleibt online.")
    del stand["einstellungen"]
    ZIEL.mkdir(exist_ok=True)
    (ZIEL / "stand.json").write_text(json.dumps(stand, ensure_ascii=False), encoding="utf-8")
    shutil.copy(bot.ORDNER / "index.html", ZIEL / "index.html")
    for name in ("app.webmanifest", "icon-192.png", "icon-512.png"):
        shutil.copy(bot.ORDNER / "app" / name, ZIEL / name)
    for q in stand["quellen"]:
        print("ok    " if q["ok"] else "FEHLER", q["name"], q.get("anzahl", q["text"]))
    print(len(stand["deals"]), "Deals veröffentlicht")


if __name__ == "__main__":
    main()
