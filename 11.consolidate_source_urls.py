import os
from collections import Counter
from urllib.parse import urlparse

import pandas as pd
import tldextract

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
source_file = "Quellenliste.xlsx"
company_file = "Firmenliste_KI-Performance Möbel 2026.xlsx"
output_file = "Quellenliste_konsolidiert.xlsx"
sheet_names = ["ChatGPT", "Claude", "Copilot", "DeepSeek", "Gemini", "Grok",
               "Muse Spark", "Mistral", "Perplexity", "Qwen"]
########################################################################################################################
# Kontrollschritt vor der Zusammenfuehrung abweichender Schreibweisen.
# Aufloesungskette:  Quell-Basislink -> zugeordnete Marke -> deren Website laut Firmenliste ("korrekte Website")
#                    -> Marke, die genau diese Domain als eigene Website fuehrt
# Beispiel 1: 1apharma.com / 1a-pharma.de  -> Marke 1A Pharma -> korrekte Website 1apharma.de
# Beispiel 2: acc-akut.de                  -> Marke ACC       -> korrekte Website hexal.de -> gezaehlt als HEXAL
# Nicht zuordenbare Quellen bleiben offen.


def extract_main_domain(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        return ""
    raw = url.strip()
    if "://" not in raw:
        raw = "http://" + raw
    try:
        parsed = urlparse(raw)
        hostname = parsed.hostname
        if not hostname:
            return ""
        ext = tldextract.extract(hostname)
        if not ext.domain or not ext.suffix:
            return ""
        return f"https://{ext.domain}.{ext.suffix}/"
    except Exception:
        return ""


def domain_core(basislink: str) -> str:
    return str(basislink).replace("https://", "").replace("http://", "").replace("www.", "").strip("/").strip().lower()


def name_variants(brand: str):
    """Schreibvarianten eines Markennamens. Beruecksichtigt auch Marken, die selbst eine Domain sind
    ('apotheke.de' -> 'apotheke'), damit diese nicht faelschlich ueberschrieben werden."""
    bl = str(brand).lower().strip()
    basis = {bl}
    for tld in (".de", ".com", ".at", ".ch", ".org", ".net", ".eu", ".info"):
        if bl.endswith(tld):
            basis.add(bl[:-len(tld)])
    out = set()
    for b in basis:
        out |= {b, b.replace(" ", "-"), b.replace(" ", ""),
                b.replace(" ", "").replace(".", ""), b.replace("-", "")}
    return {v for v in out if len(v) >= 2}


RECHTSFORMEN = ("gmbh", "ag", "kg", "se", "mbh", "ohg", "kgaa", "e.k", "ek", "e.v", "ev",
                "co", "inc", "llc", "ltd", "plc", "b.v", "bv", "n.v", "nv", "s.a", "sa",
                "s.p.a", "spa", "s.r.l", "srl", "sas", "aps", "s.r.o", "sro", "pty",
                "deutschland", "germany", "international", "holding", "group", "gruppe")


def brand_from_company(firma: str, dom_name: str) -> str:
    """Leitet den Markennamen aus dem Firmennamen ab.
    Bevorzugt der Namensbestandteil, der dem Domainnamen entspricht, sonst der Firmenname
    ohne Rechtsform- und Landeszusaetze. 'Perrigo Deutschland GmbH' + 'perrigo' -> 'Perrigo'."""
    kern = str(firma).split("(")[0].split("/")[0].split(",")[0]
    tokens = [t.strip(" ,&") for t in kern.split()]
    tokens = [t for t in tokens if t]
    key = "".join(ch for ch in dom_name.lower() if ch.isalnum())
    # 1) Token, das dem Domainnamen entspricht
    for t in tokens:
        tk = "".join(ch for ch in t.lower() if ch.isalnum())
        if tk and (tk == key or key.startswith(tk) and len(tk) >= 4):
            return t
    # 2) Firmenname ohne Rechtsform- und Landeszusaetze
    rest = []
    for t in tokens:
        if t.lower().strip(".") in RECHTSFORMEN:
            break
        rest.append(t)
    return " ".join(rest[:5]).strip(" .&") if rest else str(firma).strip()


def read_locked(path, **kw):
    try:
        open(path, "rb").close()
    except PermissionError:
        import shutil, tempfile
        tmp = os.path.join(tempfile.gettempdir(), "_tmp_" + os.path.basename(path))
        shutil.copy2(path, tmp)
        print(f"Hinweis: {os.path.basename(path)} ist geoeffnet - es wird eine Kopie gelesen.")
        path = tmp
    return pd.read_excel(path, **kw)


if __name__ == "__main__":
    os.chdir(file_path)
    df = read_locked(source_file, sheet_name="Basis-URLs")
    df_comp = read_locked(company_file, sheet_name="Alle Marken")

    # Marke -> korrekte Website (Basisdomain) aus der Firmenliste
    marke_website, domain_brands = {}, {}
    for _, r in df_comp.iterrows():
        marke = str(r["Marke"]).strip()
        web = str(r["Website"]).strip()
        base = extract_main_domain(web) if web.lower().startswith("http") else ""
        marke_website[marke] = base
        if base:
            domain_brands.setdefault(domain_core(base), []).append(
                (marke, str(r["Firma"]).strip(), str(r["Anbietergruppe"]).strip()))

    # Wenn mehrere Marken dieselbe Domain fuehren, gewinnt die namensgleiche (hexal.de -> HEXAL).
    # Fuehrt keine Marke den Domainnamen, wird die Marke aus dem Firmennamen abgeleitet
    # (perrigo.de -> Marken Azaron, Abtei ... -> Firma "Perrigo Deutschland GmbH" -> Marke "Perrigo").
    domain_owner = {}
    for dom, eintraege in domain_brands.items():
        dom_name = dom.rsplit(".", 1)[0]
        gewinner = next((e for e in eintraege if dom_name in name_variants(e[0])), None)
        if gewinner is None and len(eintraege) == 1:
            # nur eine Marke auf dieser Domain - diese bleibt unveraendert
            gewinner = eintraege[0]
        if gewinner is None:
            # mehrere Produktmarken, keine traegt den Domainnamen -> Marke aus dem Firmennamen
            firma = Counter(e[1] for e in eintraege).most_common(1)[0][0]
            gruppe = Counter(e[2] for e in eintraege).most_common(1)[0][0]
            gewinner = (brand_from_company(firma, dom_name), firma, gruppe)
        domain_owner[dom] = (gewinner, len(eintraege))

    rows = []
    stat = {"identisch": 0, "abweichend": 0, "offen": 0}
    for _, row in df.iterrows():
        basis = str(row["Basislink"]).strip()
        marke_alt = str(row.get("Marke") or "").strip()
        korrekt = marke_website.get(marke_alt, "") if marke_alt else ""

        if not korrekt:
            marke_neu, firma_neu, gruppe_neu, status = "", "", "", "offen"
            stat["offen"] += 1
        else:
            (m, f, g), n_marken = domain_owner.get(domain_core(korrekt), ((marke_alt, "", ""), 1))
            marke_neu, firma_neu, gruppe_neu = m, f, g
            if domain_core(korrekt) == domain_core(basis):
                status = "identisch"
                stat["identisch"] += 1
            else:
                status = "abweichend"
                stat["abweichend"] += 1

        rows.append({
            "Basislink": basis,
            "korrekte Website": korrekt,
            "Status": status,
            "Marke laut Zuordnung": marke_alt,
            "Marke (korrigiert)": marke_neu,
            "Firma (korrigiert)": firma_neu,
            "Anbietergruppe (korrigiert)": gruppe_neu,
            "Anzahl": int(row["Anzahl"]),
            "Anzahl LLMs": int(row["Anzahl LLMs"]),
            "Anzahl Abfragen": int(row["Anzahl Abfragen"]),
            **{s: int(row.get(s, 0)) for s in sheet_names},
            "Beispiel-URL": row.get("Beispiel-URL", ""),
        })

    df_k = pd.DataFrame(rows).sort_values(["Anzahl", "Basislink"], ascending=[False, True]).reset_index(drop=True)
    df_k.index = range(1, len(df_k) + 1)
    df_k.index.name = "Nr"

    # Vorschau der Zusammenfuehrung: wie saehe das Ranking nach der Konsolidierung aus
    zuo = df_k[df_k["Status"] != "offen"]
    df_v = (zuo.groupby(["korrekte Website", "Marke (korrigiert)", "Firma (korrigiert)",
                         "Anbietergruppe (korrigiert)"], as_index=False)
              .agg(Anzahl=("Anzahl", "sum"),
                   **{"Basislinks zusammengeführt": ("Basislink", "count")})
              .sort_values("Anzahl", ascending=False).reset_index(drop=True))
    df_v.index = range(1, len(df_v) + 1)
    df_v.index.name = "Rang"

    offen = df_k[df_k["Status"] == "offen"][
        ["Basislink", "Anzahl", "Anzahl LLMs", "Beispiel-URL"]].reset_index(drop=True)
    offen.index = range(1, len(offen) + 1)
    offen.index.name = "Nr"

    try:
        open(output_file, "ab").close()
    except PermissionError:
        output_file = "Quellenliste_konsolidiert_neu.xlsx"
        print(f"Hinweis: Zieldatei gesperrt - Ausgabe nach {output_file}")

    with pd.ExcelWriter(output_file, engine="xlsxwriter") as writer:
        df_k.to_excel(writer, sheet_name="Kontrolle")
        df_v.to_excel(writer, sheet_name="Vorschau Ranking")
        offen.to_excel(writer, sheet_name="Offen")
        wb = writer.book
        head = wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "text_wrap": True, "valign": "vcenter", "border": 1})
        gelb = wb.add_format({"bg_color": "#FFF2CC"})
        rot = wb.add_format({"bg_color": "#FCE4E4"})
        breiten = {"Kontrolle": [5, 34, 34, 12, 26, 26, 38, 24, 9, 12, 15] + [9] * 10 + [50],
                   "Vorschau Ranking": [6, 34, 26, 38, 24, 9, 20],
                   "Offen": [5, 40, 9, 12, 55]}
        for name, d in (("Kontrolle", df_k), ("Vorschau Ranking", df_v), ("Offen", offen)):
            ws = writer.sheets[name]
            spalten = [d.index.name or ""] + list(d.columns)
            for i, c in enumerate(spalten):
                ws.write(0, i, c, head)
            for i, w in enumerate(breiten[name][:len(spalten)]):
                ws.set_column(i, i, w)
            ws.freeze_panes(1, 1)
            ws.autofilter(0, 0, len(d), len(spalten) - 1)
        ws = writer.sheets["Kontrolle"]
        ws.conditional_format(1, 3, len(df_k), 3,
                              {"type": "cell", "criteria": "==", "value": '"abweichend"', "format": gelb})
        ws.conditional_format(1, 3, len(df_k), 3,
                              {"type": "cell", "criteria": "==", "value": '"offen"', "format": rot})

    print(f"\nBasis-URLs gesamt      : {len(df_k)}")
    for k, v in stat.items():
        print(f"  {k:12s} {v:5d}  ({100*v/len(df_k):4.1f} %)")
    print(f"\nnach Konsolidierung    : {len(df_v)} Quellen (von {len(zuo)} Basislinks)")
    print(f"Zitationen zugeordnet  : {zuo['Anzahl'].sum()} von {df_k['Anzahl'].sum()}")
    print(f"gespeichert            : {os.path.join(file_path, output_file)}")
