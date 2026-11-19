import os
from collections import Counter
from urllib.parse import urlparse

import pandas as pd
import tldextract

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
source_file = "Quellenliste_konsolidiert.xlsx"
company_file = "Firmenliste_KI-Performance Möbel 2026.xlsx"
archive_file = r"C:\Users\andre\OneDrive\Desktop\Marketing\KI-Performance\Firmenliste_Archiv.xlsx"
output_file = "Quellenliste_konsolidiert.xlsx"
########################################################################################################################
# Nachtrag auf der bereits manuell gepflegten Konsolidierungsdatei.
# Bearbeitet werden ausschliesslich Zeilen mit Status "offen" - bestehende Zuordnungen bleiben unveraendert.
#   a) Archivabgleich: Anbieter aus Firmenliste_Archiv.xlsx (YouTube, amazon.de, t-online ...)
#   b) Laenderendungen zusammenfuehren: youtube.de -> youtube.com, sofern der Domainname identisch ist.
#      Mindestlaenge 5 Zeichen, damit kurze Namen wie 'apo' nicht apo.de mit apo.com verschmelzen.

MIN_NAME = 5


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


def domain_name(core: str) -> str:
    """'youtube.com' -> 'youtube'; bei mehrteiligen Endungen ('nhs.uk') den ersten Teil."""
    return core.split(".")[0] if "." in core else core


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
    blaetter = read_locked(source_file, sheet_name=None)
    df = blaetter["Kontrolle"].copy()
    df_comp = read_locked(company_file, sheet_name="Alle Marken")
    df_arch = read_locked(archive_file, sheet_name="Alle Firmen")
    print(f"Kontrolle: {len(df)}   Firmenliste: {len(df_comp)}   Archiv: {len(df_arch)}")

    # ---------------------------------------------------------------- #
    # Nachschlagewerk aus Firmenliste und Archiv
    # ---------------------------------------------------------------- #
    nach_domain, nach_name = {}, {}
    for quelle, tab in (("Firmenliste", df_comp), ("Archiv", df_arch)):
        for _, r in tab.iterrows():
            web = str(r["Website"]).strip()
            if not web.lower().startswith("http"):
                continue
            basis = extract_main_domain(web)
            core = domain_core(basis)
            if not core:
                continue
            eintrag = (str(r["Marke"]).strip(), str(r["Firma"]).strip(),
                       str(r["Anbietergruppe"]).strip(), basis, quelle)
            nach_domain.setdefault(core, eintrag)
            dn = domain_name(core)
            if len(dn) >= MIN_NAME:
                nach_name.setdefault(dn, eintrag)

    # ---------------------------------------------------------------- #
    # Nur offene Zeilen nachtragen
    # ---------------------------------------------------------------- #
    stat = Counter()
    protokoll = []
    for i, row in df.iterrows():
        if str(row.get("Status", "")).strip() != "offen":
            continue
        core = domain_core(row["Basislink"])
        treffer, art = nach_domain.get(core), "Domain exakt"
        if treffer is None:
            dn = domain_name(core)
            if len(dn) >= MIN_NAME:
                kandidat = nach_name.get(dn)
                # nur zusammenfuehren, wenn sich die Domains ausschliesslich in der Endung unterscheiden
                if kandidat and domain_name(domain_core(kandidat[3])) == dn:
                    treffer, art = kandidat, "Landesendung"
        if treffer is None:
            continue

        marke, firma, gruppe, basis, herkunft = treffer
        df.at[i, "korrekte Website"] = basis
        df.at[i, "Marke (korrigiert)"] = marke
        df.at[i, "Firma (korrigiert)"] = firma
        df.at[i, "Anbietergruppe (korrigiert)"] = gruppe
        df.at[i, "Status"] = "identisch" if domain_core(basis) == core else "abweichend"
        if "Marke laut Zuordnung" in df.columns and not str(row.get("Marke laut Zuordnung") or "").strip():
            df.at[i, "Marke laut Zuordnung"] = marke
        stat[f"{art} ({herkunft})"] += 1
        protokoll.append([row["Basislink"], basis, marke, firma, gruppe,
                          int(row.get("Anzahl", 0)), art, herkunft])

    # ---------------------------------------------------------------- #
    # Abhaengige Blaetter neu berechnen
    # ---------------------------------------------------------------- #
    zuo = df[df["Status"] != "offen"]
    df_v = (zuo.groupby(["korrekte Website", "Marke (korrigiert)", "Firma (korrigiert)",
                         "Anbietergruppe (korrigiert)"], as_index=False)
              .agg(Anzahl=("Anzahl", "sum"), **{"Basislinks zusammengeführt": ("Basislink", "count")})
              .sort_values("Anzahl", ascending=False).reset_index(drop=True))
    df_v.index = range(1, len(df_v) + 1)
    df_v.index.name = "Rang"

    spalten_offen = [c for c in ("Basislink", "Anzahl", "Anzahl LLMs", "Beispiel-URL") if c in df.columns]
    df_o = df[df["Status"] == "offen"][spalten_offen].reset_index(drop=True)
    df_o.index = range(1, len(df_o) + 1)
    df_o.index.name = "Nr"

    df_p = pd.DataFrame(protokoll, columns=["Basislink", "korrekte Website", "Marke", "Firma",
                                            "Anbietergruppe", "Anzahl", "Zuordnungsart", "Herkunft"])
    df_p = df_p.sort_values("Anzahl", ascending=False).reset_index(drop=True)
    df_p.index = range(1, len(df_p) + 1)
    df_p.index.name = "Nr"

    try:
        open(output_file, "ab").close()
    except PermissionError:
        output_file = "Quellenliste_konsolidiert_neu.xlsx"
        print(f"Hinweis: Zieldatei gesperrt - Ausgabe nach {output_file}")

    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    with pd.ExcelWriter(output_file, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name="Kontrolle", index=False)
        df_v.to_excel(writer, sheet_name="Vorschau Ranking")
        df_o.to_excel(writer, sheet_name="Offen")
        df_p.to_excel(writer, sheet_name="Nachtrag")
        wb = writer.book
        head = wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "text_wrap": True, "valign": "vcenter", "border": 1})
        gelb = wb.add_format({"bg_color": "#FFF2CC"})
        rot = wb.add_format({"bg_color": "#FCE4E4"})
        breiten = {"Kontrolle": [34, 34, 50, 12, 26, 26, 38, 26, 9, 12, 15] + [9] * 10,
                   "Vorschau Ranking": [6, 34, 26, 38, 26, 9, 20],
                   "Offen": [5, 40, 9, 12, 55],
                   "Nachtrag": [5, 34, 34, 26, 38, 26, 9, 16, 12]}
        for name, d, idx in (("Kontrolle", df, False), ("Vorschau Ranking", df_v, True),
                             ("Offen", df_o, True), ("Nachtrag", df_p, True)):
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

    print()
    for k, v in stat.most_common():
        print(f"  {k:28s} {v:4d}")
    print(f"\n  nachgetragen gesamt : {sum(stat.values())} Basis-URLs "
          f"({df_p['Anzahl'].sum()} Zitationen)")
    print(f"  jetzt offen         : {len(df_o)} (vorher {len(df_o) + sum(stat.values())})")
    print(f"  Zitationen zugeordnet: {zuo['Anzahl'].sum()} von {df['Anzahl'].sum()}")
    print(f"  gespeichert         : {os.path.join(file_path, output_file)}")
