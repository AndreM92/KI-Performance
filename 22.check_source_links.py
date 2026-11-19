import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlparse

import pandas as pd
import requests

requests.packages.urllib3.disable_warnings()

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
raw_file = "Quellenliste.xlsx"              # Ergebnis von Skript 9 (Tab "Fundstellen")
output_file = "Quellen_Linkpruefung.xlsx"
########################################################################################################################
# Prueft jede distinkte URL aus den Antworttexten der LLMs auf Erreichbarkeit.
# Bewertung:
#   funktioniert               - Seite antwortet mit 2xx (auch nach Weiterleitung auf eine Unterseite)
#   Weiterleitung auf Startseite - tiefer Link landet auf der Startseite (meist entfernte oder nie existente Seite)
#   nicht gefunden             - 404 oder 410
#   gesperrt (Bot-Schutz)      - 401, 403, 429 oder Cloudflare-Pruefseite: Seite existiert vermutlich, nicht pruefbar
#   Serverfehler               - 5xx
#   Domain nicht erreichbar    - DNS-, Verbindungs-, Zertifikats- oder Zeitfehler
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "de-DE,de;q=0.9,en;q=0.7"}
BOT = re.compile(r"just a moment|attention required|verifying you are human|access denied|captcha|cf-chl|bot detection|are you a robot", re.I)


def tiefer_link(u):
    p = urlparse(u)
    return bool(p.path.strip("/")) or bool(p.query)


def ist_startseite(u):
    p = urlparse(u)
    return not p.path.strip("/") or re.fullmatch(r"/?(de|de-de|de_de|en|home|index\.html?)/?", p.path, re.I) is not None


def pruefe(u):
    for versuch in range(2):
        try:
            r = requests.get(u, headers=H, timeout=20, allow_redirects=True, verify=False, stream=True)
            kopf = r.raw.read(60000, decode_content=True).decode("utf-8", "ignore") if r.status_code < 400 or r.status_code in (403, 429, 503) else ""
            r.close()
            s, fin = r.status_code, r.url
            if s in (401, 403, 429) or (s == 503 and BOT.search(kopf)) or (s < 400 and BOT.search(kopf[:20000]) and len(kopf) < 30000):
                return s, fin, "gesperrt (Bot-Schutz)"
            if s in (404, 410):
                return s, fin, "nicht gefunden"
            if s >= 500:
                return s, fin, "Serverfehler"
            if s >= 400:
                return s, fin, f"Fehler {s}"
            if tiefer_link(u) and ist_startseite(fin) and urlparse(fin).netloc.replace("www.", "") .split(".")[-2:] == urlparse(u).netloc.replace("www.", "").split(".")[-2:]:
                return s, fin, "Weiterleitung auf Startseite"
            return s, fin, "funktioniert"
        except requests.exceptions.SSLError:
            return "SSL", u, "Domain nicht erreichbar"
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            err = type(e).__name__
            if versuch == 0:
                continue
            return err, u, "Domain nicht erreichbar"
        except Exception as e:
            return type(e).__name__, u, "Domain nicht erreichbar"


# Shops, die automatisierte Abrufe mit Fehlercodes statt einer Pruefseite abweisen:
# otto.de antwortet mit 400, ashleyfurniture.com mit 406, amazon mit 5xx. Diese Links sind nicht pruefbar, nicht defekt.
BOT_CODES = {"otto.de": {400}, "ashleyfurniture.com": {406}, "amazon.de": {500, 502, 503}, "amazon.com": {500, 502, 503}}


def nachklassifizieren(row):
    host = re.sub(r"^www\.", "", urlparse(str(row["URL"]).lower()).hostname or "")
    for dom, codes in BOT_CODES.items():
        if (host == dom or host.endswith("." + dom)) and str(row["HTTP-Status"]).isdigit() and int(row["HTTP-Status"]) in codes:
            return "gesperrt (Bot-Schutz)"
    return row["Linkstatus"]


if __name__ == "__main__":
    import sys
    os.chdir(file_path)
    fund = pd.read_excel(raw_file, sheet_name="Fundstellen")
    anzahl = fund.groupby("URL_normalisiert").size()
    if "--nur-auswerten" in sys.argv:
        # vorhandene Pruefung neu bewerten, ohne die URLs erneut abzurufen
        df = pd.read_excel(output_file, sheet_name="URLs")[["URL_normalisiert", "URL", "Basislink", "HTTP-Status", "Ziel-URL", "Linkstatus"]]
    else:
        urls = fund.drop_duplicates("URL_normalisiert")[["URL_normalisiert", "URL", "Basislink"]]
        print(f"pruefe {len(urls)} URLs ...", flush=True)
        with ThreadPoolExecutor(24) as ex:
            erg = list(ex.map(pruefe, urls["URL"]))
        df = urls.assign(**{"HTTP-Status": [e[0] for e in erg], "Ziel-URL": [e[1] for e in erg], "Linkstatus": [e[2] for e in erg]})
    df["Linkstatus"] = df.apply(nachklassifizieren, axis=1)
    df["Zitationen"] = df["URL_normalisiert"].map(anzahl)
    df = df.sort_values(["Linkstatus", "Zitationen"], ascending=[True, False]).reset_index(drop=True)
    zus = df.groupby("Linkstatus").agg(URLs=("URL", "count"), Zitationen=("Zitationen", "sum")).sort_values("URLs", ascending=False).reset_index()
    zus["Anteil URLs"] = (zus["URLs"] / zus["URLs"].sum() * 100).round(1)
    with pd.ExcelWriter(output_file, engine="xlsxwriter") as w:
        df.to_excel(w, sheet_name="URLs", index=False)
        zus.to_excel(w, sheet_name="Übersicht", index=False)
        w.sheets["URLs"].set_column(0, 1, 70); w.sheets["URLs"].set_column(2, 2, 32); w.sheets["URLs"].set_column(4, 4, 70); w.sheets["URLs"].set_column(5, 5, 26)
        w.sheets["URLs"].autofilter(0, 0, len(df), len(df.columns) - 1); w.sheets["URLs"].freeze_panes(1, 0)
    print(zus.to_string(index=False))
    print("gespeichert:", output_file, datetime.now().strftime("%H:%M"))
