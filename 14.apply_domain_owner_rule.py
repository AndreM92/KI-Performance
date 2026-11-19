import os
from collections import Counter
from urllib.parse import urlparse

import pandas as pd
import tldextract

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
source_file = "Quellenliste_konsolidiert.xlsx"
company_file = "Firmenliste_KI-Performance Möbel 2026.xlsx"
output_file = "Quellenliste_konsolidiert.xlsx"
########################################################################################################################
# Regel fuer die Benennung einer Domain:
#   Traegt eine Marke den Domainnamen, gewinnt sie (hexal.de -> HEXAL, stada.de -> STADA).
#   Andernfalls faellt die Produktmarke heraus - sie gehoert nachweislich zur Firma, hat aber keine
#   eigene Markenwebsite. An ihre Stelle tritt der aus dem Firmennamen abgeleitete Name:
#       perrigo.de   -> Marken Azaron, Abtei ... -> Firma "Perrigo Deutschland GmbH" -> "Perrigo"
#       theapharma.de-> Marke  Hyabak            -> Firma "Thea Pharma GmbH"         -> "Thea Pharma"
#       kade.de      -> Marke  KadeFungin        -> Firma "DR. KADE ..."             -> "KADE"

RECHTSFORMEN = ("gmbh", "ag", "kg", "se", "mbh", "ohg", "kgaa", "e.k", "ek", "e.v", "ev",
                "co", "inc", "llc", "ltd", "plc", "b.v", "bv", "n.v", "nv", "s.a", "sa",
                "s.p.a", "spa", "s.r.l", "srl", "sas", "aps", "s.r.o", "sro", "pty",
                "deutschland", "germany", "international", "holding", "group", "gruppe")


def extract_main_domain(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        return ""
    raw = url.strip()
    if "://" not in raw:
        raw = "http://" + raw
    try:
        p = urlparse(raw)
        if not p.hostname:
            return ""
        ext = tldextract.extract(p.hostname)
        if not ext.domain or not ext.suffix:
            return ""
        return f"https://{ext.domain}.{ext.suffix}/"
    except Exception:
        return ""


def domain_core(link: str) -> str:
    return str(link).replace("https://", "").replace("http://", "").replace("www.", "").strip("/").strip().lower()


def fold(text: str) -> str:
    t = str(text).lower().strip()
    for a, b in (("\u00e4", "ae"), ("\u00f6", "oe"), ("\u00fc", "ue"), ("\u00df", "ss"),
                 ("\u00e9", "e"), ("\u00e8", "e"), ("\u00f4", "o"), ("\u2019", "'")):
        t = t.replace(a, b)
    return t


def name_variants(brand: str):
    bl = fold(brand)
    basis = {bl}
    for tld in (".de", ".com", ".at", ".ch", ".org", ".net", ".eu", ".info"):
        if bl.endswith(tld):
            basis.add(bl[:-len(tld)])
    out = set()
    for b in basis:
        out |= {b, b.replace(" ", "-"), b.replace(" ", ""),
                b.replace(" ", "").replace(".", ""), b.replace("-", "")}
    return {v for v in out if len(v) >= 2}


def brand_from_company(firma: str, dom_name: str) -> str:
    """Namensbestandteil, der dem Domainnamen entspricht, sonst Firmenname ohne Rechtsformzusaetze."""
    kern = str(firma).split("(")[0].split("/")[0].split(",")[0]
    tokens = [t.strip(" ,&") for t in kern.split() if t.strip(" ,&")]
    key = "".join(ch for ch in fold(dom_name) if ch.isalnum())
    for t in tokens:
        tk = "".join(ch for ch in fold(t) if ch.isalnum())
        if tk and (tk == key or (key.startswith(tk) and len(tk) >= 4)):
            return t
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
    df = read_locked(source_file, sheet_name="Kontrolle")
    df_comp = read_locked(company_file, sheet_name="Alle Marken")

    # Domain -> alle Marken der Firmenliste auf dieser Domain
    domain_brands = {}
    for _, r in df_comp.iterrows():
        web = str(r["Website"]).strip()
        if not web.lower().startswith("http"):
            continue
        core = domain_core(extract_main_domain(web))
        if core:
            domain_brands.setdefault(core, []).append(
                (str(r["Marke"]).strip(), str(r["Firma"]).strip(), str(r["Anbietergruppe"]).strip()))

    # Benennung je Domain nach der Regel bestimmen
    def key(t):
        return "".join(ch for ch in fold(t) if ch.isalnum())

    def ist_firmendomain(firma, dom_name):
        """Die Domain traegt den Firmennamen - dann ist es die Unternehmensseite, nicht die
        Markenseite. 'kade.de' zu 'DR. KADE Pharmazeutische Fabrik' ja, 'dynexan.de' zu
        'Kreussler Pharma' nein."""
        d = key(dom_name)
        if len(d) < 4:
            return False
        return any(key(t).startswith(d) for t in str(firma).replace("&", " ").split())

    def guete(marke, firma, dom_name):
        """Rangfolge der Namenstreffer; 0 = kein Treffer, hoeher ist besser."""
        d, m = key(dom_name), key(marke)
        if len(d) < 3 or len(m) < 3:
            return 0
        if d == m:
            return 4
        if d.startswith(m):          # Domain erweitert die Marke: loranopro / Lorano
            return 3
        if ist_firmendomain(firma, dom_name):
            return 0                 # Firmendomain - Produktmarke faellt heraus
        if m.startswith(d):          # Marke erweitert die Domain: Dynexan Mundgel / dynexan
            return 2
        if m.endswith(d):            # Magnesium Verla / verla
            return 1
        return 0

    owner = {}
    for dom, eintraege in domain_brands.items():
        dom_name = fold(dom.split(".")[0])
        treffer = next((e for e in eintraege if dom_name in name_variants(e[0])), None)
        if treffer is None:
            bewertet = [(guete(e[0], e[1], dom_name), -len(key(e[0])), e) for e in eintraege]
            bewertet = [b for b in bewertet if b[0] > 0]
            treffer = max(bewertet)[2] if bewertet else None
        if treffer is None:
            firma = Counter(e[1] for e in eintraege).most_common(1)[0][0]
            gruppe = Counter(e[2] for e in eintraege).most_common(1)[0][0]
            treffer = (brand_from_company(firma, dom_name), firma, gruppe)
        owner[dom] = treffer

    aenderungen = []
    for i, row in df.iterrows():
        ziel = domain_core(row.get("korrekte Website"))
        if not ziel or ziel not in owner:
            continue
        m, f, g = owner[ziel]
        alt = str(row.get("Marke (korrigiert)") or "").strip()
        if alt == m:
            continue
        aenderungen.append([row["Basislink"], row.get("korrekte Website"), alt, m,
                            int(row.get("Anzahl", 0))])
        df.at[i, "Marke (korrigiert)"] = m
        df.at[i, "Firma (korrigiert)"] = f
        df.at[i, "Anbietergruppe (korrigiert)"] = g

    # Abhaengige Blaetter neu berechnen
    zuo = df[df["Status"] != "offen"]
    df_v = (zuo.groupby(["korrekte Website", "Marke (korrigiert)", "Firma (korrigiert)",
                         "Anbietergruppe (korrigiert)"], as_index=False)
              .agg(Anzahl=("Anzahl", "sum"), **{"Basislinks zusammengeführt": ("Basislink", "count")})
              .sort_values("Anzahl", ascending=False).reset_index(drop=True))
    df_v.index = range(1, len(df_v) + 1)
    df_v.index.name = "Rang"

    sp = [c for c in ("Basislink", "Anzahl", "Anzahl LLMs", "Beispiel-URL") if c in df.columns]
    df_o = df[df["Status"] == "offen"][sp].reset_index(drop=True)
    df_o.index = range(1, len(df_o) + 1)
    df_o.index.name = "Nr"

    df_a = pd.DataFrame(aenderungen, columns=["Basislink", "korrekte Website",
                                              "Marke alt", "Marke neu", "Anzahl"])
    df_a = df_a.sort_values("Anzahl", ascending=False).reset_index(drop=True)
    df_a.index = range(1, len(df_a) + 1)
    df_a.index.name = "Nr"

    try:
        open(output_file, "ab").close()
    except PermissionError:
        output_file = "Quellenliste_konsolidiert_neu.xlsx"
        print(f"Hinweis: Zieldatei gesperrt - Ausgabe nach {output_file}")

    alt_blaetter = read_locked(source_file, sheet_name=None)
    with pd.ExcelWriter(output_file, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name="Kontrolle", index=False)
        df_v.to_excel(writer, sheet_name="Vorschau Ranking")
        df_o.to_excel(writer, sheet_name="Offen")
        df_a.to_excel(writer, sheet_name="Umbenennungen")
        if "Korrekturen" in alt_blaetter:
            alt_blaetter["Korrekturen"].to_excel(writer, sheet_name="Korrekturen", index=False)
        wb = writer.book
        head = wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "text_wrap": True, "valign": "vcenter", "border": 1})
        gelb = wb.add_format({"bg_color": "#FFF2CC"})
        rot = wb.add_format({"bg_color": "#FCE4E4"})
        breiten = {"Kontrolle": [34, 34, 50, 12, 26, 26, 38, 26, 9, 12, 15] + [9] * 10,
                   "Vorschau Ranking": [6, 34, 26, 38, 26, 9, 20],
                   "Offen": [5, 40, 9, 12, 55],
                   "Umbenennungen": [5, 34, 34, 26, 26, 9],
                   "Korrekturen": [34, 34, 30, 9, 40]}
        for name, d, idx in (("Kontrolle", df, False), ("Vorschau Ranking", df_v, True),
                             ("Offen", df_o, True), ("Umbenennungen", df_a, True)):
            ws = writer.sheets[name]
            spalten = ([d.index.name or ""] if idx else []) + list(d.columns)
            for j, c in enumerate(spalten):
                ws.write(0, j, c, head)
            for j, w in enumerate(breiten[name][:len(spalten)]):
                ws.set_column(j, j, w)
            ws.freeze_panes(1, 1)
            ws.autofilter(0, 0, len(d), len(spalten) - 1)
        if "Status" in df.columns:
            si = list(df.columns).index("Status")
            ws = writer.sheets["Kontrolle"]
            ws.conditional_format(1, si, len(df), si,
                                  {"type": "cell", "criteria": "==", "value": '"abweichend"', "format": gelb})
            ws.conditional_format(1, si, len(df), si,
                                  {"type": "cell", "criteria": "==", "value": '"offen"', "format": rot})

    print(f"umbenannt: {len(df_a)} Basis-URLs ({df_a['Anzahl'].sum()} Zitationen)")
    print(f"Quellen nach Konsolidierung: {len(df_v)}")
    print(f"gespeichert: {os.path.join(file_path, output_file)}")
