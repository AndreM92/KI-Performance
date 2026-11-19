import os
import re
from collections import Counter
from urllib.parse import urlparse

import pandas as pd
import tldextract

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
source_file = "Quellenliste_konsolidiert.xlsx"
raw_file = "Quellenliste.xlsx"
company_file = "Firmenliste_KI-Performance Möbel 2026.xlsx"
archive_file = r"C:\Users\andre\OneDrive\Desktop\Marketing\KI-Performance\Firmenliste_Archiv.xlsx"
output_file = "Quellenliste_konsolidiert.xlsx"
sheet_names = ["ChatGPT", "Claude", "Copilot", "DeepSeek", "Gemini", "Grok",
               "Muse Spark", "Mistral", "Perplexity", "Qwen"]
########################################################################################################################
# Drei Korrekturen an der Konsolidierungsdatei:
#   1) Sammeldomains aufteilen: 'de.com' ist eine oeffentliche Endung (Public Suffix), keine Website.
#      Die Zitationen werden auf die tatsaechlichen Hosts verteilt (online-apotheke.de.com,
#      versandapotheken.de.com) und aus den Fundstellen neu ausgezaehlt.
#   2) Marken, die im Archiv geloescht wurden, neu aufloesen (amazon.de: Mishansha -> Amazon).
#   3) Laenderendungen nur bei einteiligen Endungen zusammenfuehren. 'gesundheit.gv.at' ist ein
#      anderer Anbieter als 'gesundheit.de', ebenso 'diabetes.org' vs. 'diabetes.org.uk'.

SAMMEL_ENDUNGEN = ("de.com", "com.de", "eu.com", "co.com")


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


def host_of(url: str) -> str:
    m = re.search(r"https?://(?:www\.)?([^/\s,]+)", str(url).lower())
    return m.group(1) if m else ""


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
    fund = read_locked(raw_file, sheet_name="Fundstellen")
    df_comp = read_locked(company_file, sheet_name="Alle Marken")
    df_arch = read_locked(archive_file, sheet_name="Alle Firmen")

    # Fundstellen: die Spaltenbeschriftung ist um den Index verschoben, daher ueber URL und LLM arbeiten
    fund = fund.rename(columns={c: c for c in fund.columns})
    url_col = "URL" if "URL" in fund.columns else fund.columns[3]
    llm_col = "LLM" if "LLM" in fund.columns else fund.columns[1]
    abf_col = "Abfrage" if "Abfrage" in fund.columns else fund.columns[2]

    # Bekannte Anbieter aus Firmenliste und Archiv
    bekannt_domain, bekannt_marke = {}, set()
    for tab in (df_comp, df_arch):
        for _, r in tab.iterrows():
            web = str(r["Website"]).strip()
            bekannt_marke.add(str(r["Marke"]).strip())
            if web.lower().startswith("http"):
                core = domain_core(extract_main_domain(web))
                if core:
                    bekannt_domain.setdefault(core, (str(r["Marke"]).strip(), str(r["Firma"]).strip(),
                                                     str(r["Anbietergruppe"]).strip(), extract_main_domain(web)))

    aenderungen = []

    # ------------------------------------------------------------------ #
    # 1) Sammeldomains aufteilen
    # ------------------------------------------------------------------ #
    neue_zeilen, drop_idx = [], []
    for i, row in df.iterrows():
        core = domain_core(row["Basislink"])
        if core not in SAMMEL_ENDUNGEN:
            continue
        treffer = fund[fund[url_col].astype(str).str.contains("." + core, regex=False)]
        hosts = Counter(host_of(u) for u in treffer[url_col])
        hosts.pop("", None)
        if not hosts:
            continue
        drop_idx.append(i)
        for host, anzahl in hosts.most_common():
            sub = treffer[treffer[url_col].astype(str).apply(lambda u: host_of(u) == host)]
            je_llm = Counter(sub[llm_col])
            neu = dict(row)
            neu["Basislink"] = f"https://{host}/"
            neu["korrekte Website"] = f"https://{host}/"
            neu["Status"] = "identisch"
            neu["Marke laut Zuordnung"] = host
            neu["Marke (korrigiert)"] = host
            neu["Firma (korrigiert)"] = ""
            neu["Anbietergruppe (korrigiert)"] = ""
            neu["Anzahl"] = anzahl
            neu["Anzahl LLMs"] = sub[llm_col].nunique()
            if "Anzahl Abfragen" in neu:
                neu["Anzahl Abfragen"] = sub.groupby([llm_col, abf_col]).ngroups
            for s in sheet_names:
                if s in neu:
                    neu[s] = je_llm.get(s, 0)
            if "Beispiel-URL" in neu:
                neu["Beispiel-URL"] = sub[url_col].iloc[0]
            neue_zeilen.append(neu)
            aenderungen.append([row["Basislink"], f"https://{host}/", host, anzahl,
                                "Sammeldomain aufgeteilt"])
    if drop_idx:
        df = df.drop(index=drop_idx)
        df = pd.concat([df, pd.DataFrame(neue_zeilen)], ignore_index=True)

    # ------------------------------------------------------------------ #
    # 2) Geloeschte Archivmarken neu aufloesen
    # ------------------------------------------------------------------ #
    for i, row in df.iterrows():
        marke = str(row.get("Marke (korrigiert)") or "").strip()
        if not marke or marke in bekannt_marke:
            continue
        core = domain_core(row["Basislink"])
        if core in bekannt_domain:
            m, f, g, basis = bekannt_domain[core]
            aenderungen.append([row["Basislink"], basis, f"{marke} -> {m}", int(row.get("Anzahl", 0)),
                                "Marke im Archiv entfallen"])
            df.at[i, "Marke (korrigiert)"] = m
            df.at[i, "Firma (korrigiert)"] = f
            df.at[i, "Anbietergruppe (korrigiert)"] = g
            df.at[i, "korrekte Website"] = basis
            df.at[i, "Status"] = "identisch" if domain_core(basis) == core else "abweichend"
            if "Marke laut Zuordnung" in df.columns:
                df.at[i, "Marke laut Zuordnung"] = m

    # ------------------------------------------------------------------ #
    # 3) Zusammenfuehrungen ueber mehrteilige Endungen zuruecknehmen
    # ------------------------------------------------------------------ #
    for i, row in df.iterrows():
        if str(row.get("Status", "")).strip() != "abweichend":
            continue
        q, z = domain_core(row["Basislink"]), domain_core(row.get("korrekte Website"))
        if not q or not z or q == z:
            continue
        q_name, z_name = q.split(".")[0], z.split(".")[0]
        q_suf, z_suf = q[len(q_name) + 1:], z[len(z_name) + 1:]
        # nur zurueckdrehen, wenn der Name gleich ist und eine Seite eine mehrteilige Endung hat
        if q_name == z_name and ("." in q_suf or "." in z_suf):
            aenderungen.append([row["Basislink"], row.get("korrekte Website"),
                                str(row.get("Marke (korrigiert)")), int(row.get("Anzahl", 0)),
                                "Endung mehrteilig - Zusammenfuehrung aufgehoben"])
            df.at[i, "korrekte Website"] = ""
            df.at[i, "Marke (korrigiert)"] = ""
            df.at[i, "Firma (korrigiert)"] = ""
            df.at[i, "Anbietergruppe (korrigiert)"] = ""
            df.at[i, "Status"] = "offen"

    # ------------------------------------------------------------------ #
    # Abhaengige Blaetter neu berechnen
    # ------------------------------------------------------------------ #
    df = df.sort_values(["Anzahl", "Basislink"], ascending=[False, True]).reset_index(drop=True)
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

    df_a = pd.DataFrame(aenderungen, columns=["Basislink alt", "Basislink/Website neu",
                                              "Marke", "Anzahl", "Korrektur"])
    df_a = df_a.sort_values("Anzahl", ascending=False).reset_index(drop=True)
    df_a.index = range(1, len(df_a) + 1)
    df_a.index.name = "Nr"

    try:
        open(output_file, "ab").close()
    except PermissionError:
        output_file = "Quellenliste_konsolidiert_neu.xlsx"
        print(f"Hinweis: Zieldatei gesperrt - Ausgabe nach {output_file}")

    with pd.ExcelWriter(output_file, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name="Kontrolle", index=False)
        df_v.to_excel(writer, sheet_name="Vorschau Ranking")
        df_o.to_excel(writer, sheet_name="Offen")
        df_a.to_excel(writer, sheet_name="Korrekturen")
        wb = writer.book
        head = wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white",
                              "text_wrap": True, "valign": "vcenter", "border": 1})
        gelb = wb.add_format({"bg_color": "#FFF2CC"})
        rot = wb.add_format({"bg_color": "#FCE4E4"})
        breiten = {"Kontrolle": [34, 34, 50, 12, 26, 26, 38, 26, 9, 12, 15] + [9] * 10,
                   "Vorschau Ranking": [6, 34, 26, 38, 26, 9, 20],
                   "Offen": [5, 40, 9, 12, 55],
                   "Korrekturen": [5, 34, 34, 30, 9, 40]}
        for name, d, idx in (("Kontrolle", df, False), ("Vorschau Ranking", df_v, True),
                             ("Offen", df_o, True), ("Korrekturen", df_a, True)):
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

    print(f"Korrekturen: {len(df_a)}")
    for k, v in Counter(df_a["Korrektur"]).most_common():
        print(f"  {k:44s} {v:3d}")
    print(f"\n  Basis-URLs           : {len(df)}")
    print(f"  Status               : {dict(Counter(df['Status']))}")
    print(f"  Zitationen zugeordnet: {zuo['Anzahl'].sum()} von {df['Anzahl'].sum()}")
    print(f"  gespeichert          : {os.path.join(file_path, output_file)}")
