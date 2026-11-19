import os
from collections import Counter
from urllib.parse import urlparse

import pandas as pd
import tldextract

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
source_file = "Quellenliste.xlsx"
company_file = "Firmenliste_KI-Performance Möbel 2026.xlsx"
archive_file = r"C:\Users\andre\OneDrive\Desktop\Marketing\KI-Performance\Firmenliste_Archiv.xlsx"
output_file = "Quellenliste.xlsx"
sheet_names = ["ChatGPT", "Claude", "Copilot", "DeepSeek", "Gemini", "Grok",
               "Muse Spark", "Mistral", "Perplexity", "Qwen"]
########################################################################################################################
# Abgleich der extrahierten Basis-URLs mit der Firmenliste, anschliessend mit dem Firmenarchiv.
# Zuordnung in fuenf Stufen:
#   1) Basisdomain exakt       - bei mehreren Marken auf einer Domain gewinnt die namensgleiche
#                                (stada.de -> STADA statt Mastu)
#   2) Domain aus der Rohform  - Domainvarianten, die in der Firmenliste zusammengefuehrt wurden
#                                (stada-otc-generika.de -> STADA)
#   3) Markenname = Domainname - mit Umlautangleichung (woerwag-pharma.de -> Woerwag Pharma)
#   4) Archiv (Domain)         - branchenfremde Anbieter aus frueheren Studien
#   5) Archiv (Marke)
# Bewusst KEIN Teilstringabgleich auf Domains: 'apotheke.de' steckt in 'shop-apotheke.de',
# 'apo.com' in 'bio-apo.com' - das sind verschiedene Anbieter.


def extract_main_domain(url: str) -> str:
    """Rueckgabe der Hauptwebsite als 'https://domain.tld/' - identisch zu 5.generate_sources_list.py"""
    if not isinstance(url, str) or not url.strip():
        return "no url"
    raw = url.strip()
    if "://" not in raw:
        raw = "http://" + raw
    try:
        parsed = urlparse(raw)
        hostname = parsed.hostname
        if not hostname:
            return "no url"
        ext = tldextract.extract(hostname)
        if not ext.domain or not ext.suffix:
            return "no url"
        return f"https://{ext.domain}.{ext.suffix}/"
    except Exception:
        return "no url"


def domain_core(basislink: str) -> str:
    return str(basislink).replace("https://", "").replace("http://", "").replace("www.", "").strip("/").strip().lower()


def fold(text: str) -> str:
    """Umlaute angleichen, damit 'woerwag' und 'woerwag' zusammenfinden."""
    t = str(text).lower().strip()
    for a, b in (("\u00e4", "ae"), ("\u00f6", "oe"), ("\u00fc", "ue"), ("\u00df", "ss"),
                 ("\u00e9", "e"), ("\u00e8", "e"), ("\u00f4", "o"), ("\u2019", "'")):
        t = t.replace(a, b)
    return t


def get_brandlink_variations(brand: str, strip_tld: bool = False):
    """Schreibvarianten eines Markennamens fuer den Domainabgleich, inklusive Umlautangleichung.
    strip_tld nur fuer die Ermittlung des Domainbesitzers verwenden: Marken, die selbst eine Domain
    sind, liefern dann auch die Form ohne Endung ('apotheke.de' -> 'apotheke').
    Beim Abgleich gegen fremde Domains muss die Endung erhalten bleiben, sonst trifft
    die Marke 'apo.com' auf die fremde Domain 'apo.de'."""
    bl = fold(brand)
    basis = {bl}
    if strip_tld:
        for tld in (".de", ".com", ".at", ".ch", ".org", ".net", ".eu", ".info"):
            if bl.endswith(tld):
                basis.add(bl[:-len(tld)])
    out = set()
    for b in basis:
        out |= {b, b.replace(" ", "-"), b.replace(" ", ""),
                b.replace(" ", "").replace(".", ""), b.replace("-", "")}
    return {v for v in out if len(v) >= 3}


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

    df_basis = read_locked(source_file, sheet_name="Basis-URLs")
    df_comp = read_locked(company_file, sheet_name="Alle Marken")
    df_arch = read_locked(archive_file, sheet_name="Alle Firmen")
    print(f"Basis-URLs: {len(df_basis)}   Firmenliste: {len(df_comp)}   Archiv: {len(df_arch)}")

    # ---------------------------------------------------------------- #
    # Lookups aus der Firmenliste
    # ---------------------------------------------------------------- #
    domain_brands, rohform_domain, marken = {}, {}, []
    for _, r in df_comp.iterrows():
        marke, firma = str(r["Marke"]).strip(), str(r["Firma"]).strip()
        gruppe, website = str(r["Anbietergruppe"]).strip(), str(r["Website"]).strip()
        eintrag = (marke, firma, gruppe)
        if website.lower().startswith("http"):
            domain_brands.setdefault(domain_core(extract_main_domain(website)), []).append(eintrag)
        # In der Firmenliste zusammengefuehrte Schreibvarianten, die selbst Domains sind
        for teil in str(r.get("Marken laut Datei (Rohform)") or "").replace("->", "|").split("|"):
            teil = teil.strip()
            if "." in teil and " " not in teil and len(teil) > 5:
                rohform_domain.setdefault(domain_core(teil), eintrag)
        marken.append((get_brandlink_variations(marke), marke, firma, gruppe))
    marken.sort(key=lambda x: -max((len(v) for v in x[0]), default=0))

    # Bei mehreren Marken auf einer Domain gewinnt die namensgleiche
    domain_owner = {}
    for dom, eintraege in domain_brands.items():
        dom_name = fold(dom.rsplit(".", 1)[0])
        treffer = next((e for e in eintraege if dom_name in get_brandlink_variations(e[0], strip_tld=True)), None)
        if treffer is None and dom in rohform_domain:
            # Domain wurde in der Firmenliste einer Dachmarke zugeschlagen
            # (stada-otc-generika.de steht in der Rohform von STADA)
            treffer = rohform_domain[dom]
        if treffer is None:
            # Domain traegt den Markennamen als Praefix: stada-otc-generika -> STADA
            treffer = next(((m, f, g) for varianten, m, f, g in marken
                            if any(len(v) >= 5 and dom_name.startswith(v + "-") for v in varianten)), None)
        domain_owner[dom] = treffer or eintraege[0]

    # ---------------------------------------------------------------- #
    # Lookup aus dem Firmenarchiv
    # ---------------------------------------------------------------- #
    arch_domain, arch_marken = {}, []
    for _, r in df_arch.iterrows():
        marke, firma = str(r["Marke"]).strip(), str(r["Firma"]).strip()
        gruppe, website = str(r["Anbietergruppe"]).strip(), str(r["Website"]).strip()
        eintrag = (marke, firma, gruppe)
        if website.lower().startswith("http"):
            arch_domain.setdefault(domain_core(extract_main_domain(website)), eintrag)
        arch_marken.append((get_brandlink_variations(marke), marke, firma, gruppe))
    arch_marken.sort(key=lambda x: -max((len(v) for v in x[0]), default=0))

    # ---------------------------------------------------------------- #
    # Zuordnung
    # ---------------------------------------------------------------- #
    stufen = ["Basisdomain exakt", "Domain aus Rohform", "Markenname in Domain",
              "Archiv (Domain)", "Archiv (Marke)", "nicht zugeordnet"]
    stat, zuordnung = Counter(), []
    for _, row in df_basis.iterrows():
        core = domain_core(row["Basislink"])
        dn = fold(core.rsplit(".", 1)[0] if "." in core else core)
        marke = firma = gruppe = ""
        quelle = "nicht zugeordnet"

        if core in domain_owner:
            marke, firma, gruppe = domain_owner[core]
            quelle = "Basisdomain exakt"
        elif core in rohform_domain:
            marke, firma, gruppe = rohform_domain[core]
            quelle = "Domain aus Rohform"
        else:
            for varianten, m, f, g in marken:
                if any(v == dn or (len(v) >= 5 and (dn.startswith(v + "-") or dn.endswith("-" + v)))
                       for v in varianten):
                    marke, firma, gruppe, quelle = m, f, g, "Markenname in Domain"
                    break
            if quelle == "nicht zugeordnet" and core in arch_domain:
                marke, firma, gruppe = arch_domain[core]
                quelle = "Archiv (Domain)"
            if quelle == "nicht zugeordnet":
                for varianten, m, f, g in arch_marken:
                    if any(v == dn or (len(v) >= 5 and (dn.startswith(v + "-") or dn.endswith("-" + v)))
                           for v in varianten):
                        marke, firma, gruppe, quelle = m, f, g, "Archiv (Marke)"
                        break

        stat[quelle] += 1
        zuordnung.append((marke, firma, gruppe, quelle))

    df_basis["Marke"] = [z[0] for z in zuordnung]
    df_basis["Firma"] = [z[1] for z in zuordnung]
    df_basis["Anbietergruppe"] = [z[2] for z in zuordnung]
    df_basis["Zuordnung"] = [z[3] for z in zuordnung]
    df_basis = df_basis.drop(columns=[c for c in ("Kategorie",) if c in df_basis.columns])

    # ---------------------------------------------------------------- #
    # Rankingblatt im Format der Vorlage, ergaenzt um die Firma
    # ---------------------------------------------------------------- #
    df_rank = df_basis[["Basislink", "Marke", "Firma", "Anbietergruppe", "Anzahl",
                        "Anzahl LLMs", "Anzahl Abfragen"]].copy()
    df_rank = df_rank.sort_values(["Anzahl", "Basislink"], ascending=[False, True]).reset_index(drop=True)
    df_rank.index = range(1, len(df_rank) + 1)
    df_rank.index.name = "Rang"

    cols = ["Basislink", "Marke", "Firma", "Anbietergruppe", "Zuordnung", "Anzahl",
            "Anzahl LLMs", "Anzahl Abfragen", "Distinkte URLs"] + sheet_names + ["Beispiel-URL"]
    df_basis = df_basis[[c for c in cols if c in df_basis.columns]]
    df_basis = df_basis.sort_values(["Anzahl", "Basislink"], ascending=[False, True]).reset_index(drop=True)
    df_basis.index = range(1, len(df_basis) + 1)
    df_basis.index.name = "Rang"

    df_g = (df_rank[df_rank["Anbietergruppe"] != ""]
            .groupby("Anbietergruppe")
            .agg(**{"Basis-URLs": ("Basislink", "count"), "Zitationen": ("Anzahl", "sum")})
            .sort_values("Zitationen", ascending=False).reset_index())
    nz = df_rank[df_rank["Anbietergruppe"] == ""]
    df_g.loc[len(df_g)] = ["(nicht zugeordnet)", len(nz), nz["Anzahl"].sum()]
    df_g["Anteil Zitationen"] = (df_g["Zitationen"] / df_g["Zitationen"].sum() * 100).round(1)

    # ---------------------------------------------------------------- #
    # Export
    # ---------------------------------------------------------------- #
    alt = read_locked(source_file, sheet_name=None)
    try:
        open(output_file, "ab").close()
    except PermissionError:
        output_file = "Quellenliste_neu.xlsx"
        print(f"Hinweis: Zieldatei gesperrt - Ausgabe nach {output_file}")

    with pd.ExcelWriter(output_file, engine="xlsxwriter") as writer:
        df_rank.to_excel(writer, sheet_name="Ranking")
        df_basis.to_excel(writer, sheet_name="Basis-URLs")
        df_g.to_excel(writer, sheet_name="Anbietergruppen", index=False)
        for name in ("Alle URLs", "Hosts", "\u00dcbersicht", "Fundstellen"):
            if name in alt:
                alt[name].to_excel(writer, sheet_name=name, index=False)

        wb = writer.book
        head = wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "text_wrap": True, "valign": "vcenter", "border": 1})
        breiten = {
            "Ranking": [6, 38, 26, 40, 24, 9, 12, 15],
            "Basis-URLs": [6, 38, 26, 40, 24, 20, 9, 12, 15, 14] + [10] * 10 + [55],
            "Anbietergruppen": [34, 12, 12, 17],
            "Alle URLs": [62, 62, 26, 34, 9, 12] + [10] * 10,
            "Hosts": [34, 34, 9, 12, 14],
            "\u00dcbersicht": [14, 15, 15, 20, 20, 16],
            "Fundstellen": [12, 9, 62, 62, 26, 34],
        }
        for name, ws in writer.sheets.items():
            df = {"Ranking": df_rank, "Basis-URLs": df_basis, "Anbietergruppen": df_g}.get(name, alt.get(name))
            hat_index = name in ("Ranking", "Basis-URLs")
            spalten = ([df.index.name or ""] if hat_index else []) + list(df.columns)
            for i, c in enumerate(spalten):
                ws.write(0, i, c, head)
            for i, w in enumerate(breiten.get(name, [])[:len(spalten)]):
                ws.set_column(i, i, w)
            ws.freeze_panes(1, 1)
            ws.autofilter(0, 0, len(df), len(spalten) - 1)

    print()
    for s in stufen:
        if stat[s]:
            print(f"  {s:22s} {stat[s]:5d}  ({100*stat[s]/len(df_basis):4.1f} %)")
    zug = df_rank[df_rank["Anbietergruppe"] != ""]["Anzahl"].sum()
    print(f"\n  Zitationen zugeordnet : {zug} von {df_rank['Anzahl'].sum()} "
          f"({100*zug/df_rank['Anzahl'].sum():.1f} %)")
    print(f"  gespeichert           : {os.path.join(file_path, output_file)}")
