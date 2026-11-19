import glob
import os
import re
import shutil
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from urllib.parse import urlparse

import pandas as pd

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
company_file = "Firmenliste_KI-Performance Möbel 2026.xlsx"
# leer lassen = jeweils neueste Datei im Ordner
ranking_file = ""   # z.B. "Quellenliste_Ranking_2026-09-09.xlsx"
points_file = ""    # z.B. "Punkte_Marken_2026-09-12_20_58_05.xlsx"

# Alte oder abweichende Domains -> aktuelle Domain
DOMAIN_ALIASES = {
    "posterisan.de": "pogesund.de",
}
# Mindestaehnlichkeit fuer leicht falsch geschriebene Domains (0..1) und Mindestlaenge des Vergleichsnamens
FUZZY_RATIO = 0.85
FUZZY_MIN_LEN = 6
# Allgemeine Begriffe, die als Markenname nicht fuer die unscharfe Zuordnung genutzt werden
GENERIC_NAMES = {"apotheke", "apotheken", "diabetes", "pharma", "gesundheit", "medizin", "medical", "health",
                 "natur", "natural", "vital", "kosmetik", "beauty", "vergleich", "ratgeber", "online", "shop",
                 "service", "produkte", "products",
                 # Moebel
                 "moebel", "mobel", "moebelhaus", "furniture", "home", "living", "wohnen", "einrichtung", "interior",
                 "design", "kueche", "kuechen", "betten", "matratze", "matratzen", "garten", "gartenmoebel", "outdoor",
                 "buero", "bad", "badmoebel", "lampen", "regal", "regale", "sofa", "sofas", "magazin", "test"}
########################################################################################################################
# Quellenanalyse je Marke auf Basis der per KI erzeugten Quellenliste (Quellenliste_Ranking_*.xlsx, Tab "Quellen").
# Die Ranking-Datei wird in das Format von Skript 8 ueberfuehrt ({Basislink: {Marke, Kategorie, Firma, Anzahl}}).
# Anschliessend werden die Quellen jeder Marke (Punkte_Marken, Tab "Insgesamt", Spalte "Alle Quellen") zugeordnet:
#   1. Domain-Alias (DOMAIN_ALIASES)
#   2. Domain bzw. uebergeordnete Domain in Ranking-Liste oder Firmenliste
#   3. Domainname = Markenname (posterisan.de -> Posterisan, sundaynatural.de -> Sunday Natural)
#   4. Domainname beginnt/endet mit Markenname (sinupret-extract.de -> Sinupret)
#   5. leicht falsch geschriebene Domain (ratopharm.de -> ratiopharm)
# Bewertung:
#   - Quelle gehoert zur Marke selbst (Markenname oder Domain der Marken-Website) -> "Eigene Website"
#   - sonst Anbietergruppe der Quelle                                              -> Spalte der Anbietergruppe
#   - keine Zuordnung                                                              -> "Sonstiges"
# Textfragmente ohne URL (z.B. "39: Cetirizin") sind keine Quellen und werden nicht gezaehlt.
# Domains aus dem Tab "Entfallen" (fehlerhafte Links) werden ebenfalls nicht gezaehlt.
# Vorrang hat die genaue URL: Tab "Fundstellen" der Ranking-Datei ordnet jede zitierte URL ihrer Quelle zu
# (inkl. Neuer Link und Zusammenfuehrungen), Tab "Basislinks" jede Domain der Quelle, in der sie aufgegangen ist.
# Die Zuordnungen der Stufen 3-5 stehen zur Kontrolle im Tab "Unscharfe Zuordnungen".


def read_locked(path, **kw):
    # Geoeffnete Excel-Dateien werden ueber eine temporaere Kopie gelesen
    try:
        open(path, "rb").close()
    except PermissionError:
        tmp = os.path.join(tempfile.gettempdir(), "_tmp_" + os.path.basename(path))
        shutil.copy2(path, tmp)
        print(f"Hinweis: {os.path.basename(path)} ist geoeffnet - es wird eine Kopie gelesen.")
        path = tmp
    return pd.read_excel(path, **kw)


def newest(pattern):
    files = [f for f in glob.glob(pattern) if not os.path.basename(f).startswith("~$")]
    if not files:
        raise SystemExit(f"Keine Datei {pattern} im Ordner gefunden.")
    return max(files, key=os.path.getmtime)


def txt(x):
    return "" if pd.isna(x) else str(x).strip()


def fold(x):
    x = str(x).lower().replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue').replace('ß', 'ss')
    x = unicodedata.normalize('NFKD', x).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z0-9]', '', x)


def get_domain(url):
    # "5: https://www.ratiopharm.de/produkte/..." -> "ratiopharm.de"
    s = txt(url).strip('"').strip("'").strip()
    s = re.sub(r"^\d+:\s*", "", s).strip().strip('"').strip("'").strip()
    if not re.match(r"^(https?://|www\.)", s, re.I):
        return ""
    if not s.lower().startswith("http"):
        s = "https://" + s
    host = urlparse(s.replace(" ", "")).netloc.lower().split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def domain_label(host):
    # "shop.sundaynatural.de" -> "sundaynatural", "online-apotheke.de.com" -> "onlineapotheke"
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 3 and parts[-2] in ("de", "co", "com", "org", "gov", "ac", "or"):
        return fold(parts[-3])
    return fold(parts[-2]) if len(parts) >= 2 else fold(host)


def lookup_domain(host, table):
    # exakte Domain oder uebergeordnete Domain (pubmed.ncbi.nlm.nih.gov -> nih.gov)
    parts = host.split(".")
    for i in range(len(parts) - 1):
        d = ".".join(parts[i:])
        if d in table:
            return d
    return None


if __name__ == '__main__':
    os.chdir(file_path)
    ranking_file = ranking_file or newest("Quellenliste_Ranking_*.xlsx")
    points_file = points_file or newest("Punkte_Marken_*.xlsx")
    print(f"Ranking-Datei : {ranking_file}")
    print(f"Punkte-Datei  : {points_file}")

    # 1. Laden der KI-erzeugten Ranking-Datei und Konvertierung in das Format von Skript 8
    ranking = read_locked(ranking_file, sheet_name=None)
    df_rank = ranking["Quellen"]
    dict_ranking_sources = {}
    for _, row in df_rank.iterrows():
        dict_ranking_sources[txt(row["Website"])] = {
            "Marke": txt(row["Marke"]),
            "Firma": txt(row["Firma"]),
            "Kategorie": txt(row["Anbietergruppe"]),
            "Anzahl": int(row["Anzahl"])}

    # Domain -> Eintrag (Ranking hat Vorrang, Firmenliste ergaenzt fehlende Domains)
    domain_entries = {}
    for bl, v in dict_ranking_sources.items():
        d = get_domain(bl)
        if d and d not in domain_entries:
            domain_entries[d] = {"Marke": v["Marke"], "Kategorie": v["Kategorie"], "Domain": d}
    df_comp = read_locked(company_file, sheet_name='Alle Marken')
    for _, row in df_comp.iterrows():
        d = get_domain(row['Website'])
        if d and d not in domain_entries:
            domain_entries[d] = {"Marke": txt(row['Marke']), "Kategorie": txt(row['Anbietergruppe']), "Domain": d}

    # Markenname -> Eintrag: Firmenliste zuerst (Marke + deren Website), dann Marken der Ranking-Liste.
    # So wird z.B. posterisan.de der Marke Posterisan (Website pogesund.de) zugeordnet.
    brand_entries = {}
    for _, row in df_comp.iterrows():
        k = fold(row['Marke'])
        if len(k) >= 4 and k not in GENERIC_NAMES and k not in brand_entries:
            brand_entries[k] = {"Marke": txt(row['Marke']), "Kategorie": txt(row['Anbietergruppe']),
                                "Domain": get_domain(row['Website'])}
    for d, e in domain_entries.items():
        k = fold(e["Marke"])
        if len(k) >= 4 and k not in GENERIC_NAMES and k not in brand_entries:
            brand_entries[k] = e
    # Domainnamen der bekannten Domains (fuer Tippfehler wie ratopharm.de)
    label_entries = {}
    for d, e in domain_entries.items():
        k = domain_label(d)
        if len(k) >= FUZZY_MIN_LEN and k not in GENERIC_NAMES and k not in label_entries:
            label_entries[k] = e
    long_brands = sorted([k for k in brand_entries if len(k) >= FUZZY_MIN_LEN], key=len, reverse=True)

    dropped_domains = set()
    if "Entfallen" in ranking:
        dropped_domains = {get_domain(b) for b in ranking["Entfallen"]["Basislink"].astype(str)} - {""}

    # Genaue Zuordnung je URL (Fundstellen) und je Basislink (Basislinks) aus der Ranking-Datei
    def norm_url(u):
        u = re.sub(r"^\d+:\s*", "", txt(u)).strip().strip('"').strip("'")
        u = re.sub(r"^https?://(www\.)?", "", u, flags=re.I).split("#")[0]
        return u.rstrip("/").lower()

    site_entry = {w: {"Marke": v["Marke"], "Kategorie": v["Kategorie"], "Domain": get_domain(w)} for w, v in dict_ranking_sources.items()}
    url_map, dropped_urls = {}, set()
    if "Fundstellen" in ranking:
        for u, w in zip(ranking["Fundstellen"]["URL"], ranking["Fundstellen"]["Quelle (Website)"]):
            if txt(w) in site_entry:
                url_map.setdefault(norm_url(u), site_entry[txt(w)])
    if "Entfallen" in ranking:
        dropped_urls = {norm_url(u) for u in ranking["Entfallen"]["URL"]}
    if "Basislinks" in ranking:
        for b, w in zip(ranking["Basislinks"]["Basislink"], ranking["Basislinks"]["Quelle (Website)"]):
            d = get_domain(b)
            if d and txt(w) in site_entry:
                domain_entries[d] = site_entry[txt(w)]

    fuzzy_log = {}
    resolved = {}

    def resolve(host):
        if host in resolved:
            return resolved[host]
        h = DOMAIN_ALIASES.get(host, host)
        d = lookup_domain(h, domain_entries)
        entry, how = (domain_entries[d], "Domain") if d else (None, "")
        if entry is None:
            label = domain_label(h)
            if label in brand_entries:
                entry, how = brand_entries[label], "Markenname"
            elif label in label_entries:
                entry, how = label_entries[label], "Domainname"
            else:
                for k in long_brands:
                    if label.startswith(k) or label.endswith(k):
                        entry, how = brand_entries[k], "Markenname enthalten"
                        break
            # Tippfehler: gleicher Anfang, aehnliche Laenge, keine allgemeinen Begriffe (meda-pharma != Omega Pharma)
            if entry is None and len(label) >= FUZZY_MIN_LEN and not any(g in label for g in GENERIC_NAMES):
                best, best_r = None, FUZZY_RATIO
                for k, e in list(brand_entries.items()) + list(label_entries.items()):
                    if len(k) < FUZZY_MIN_LEN or abs(len(k) - len(label)) > 3 or k[:3] != label[:3]:
                        continue
                    r = SequenceMatcher(None, label, k).ratio()
                    if r >= best_r:
                        best, best_r = e, r
                if best is not None:
                    entry, how = best, f"aehnlich ({best_r:.2f})"
            if entry is not None:
                fuzzy_log[host] = [host, entry["Marke"], entry["Domain"], entry["Kategorie"], how]
        if host in DOMAIN_ALIASES and entry is not None:
            fuzzy_log.setdefault(host, [host, entry["Marke"], entry["Domain"], entry["Kategorie"], "Alias"])
        resolved[host] = entry
        return entry

    # Anbietergruppen: Reihenfolge aus der Firmenliste, fehlende Gruppen der Ranking-Datei ergaenzen
    df_sources_categories = read_locked(company_file, sheet_name='Anbietergruppen')
    all_sources_categories = [str(e).strip() for e in df_sources_categories.iloc[:, 0].dropna()]
    sources_categories = [e for e in all_sources_categories if e not in ('Gesamt', 'Gesamtergebnis')]
    for c in df_rank["Anbietergruppe"].dropna().astype(str).str.strip().unique():
        if c not in sources_categories:
            sources_categories.append(c)
    sources_categories.append('Sonstiges')
    cat_pos = {c: i for i, c in enumerate(sources_categories)}

    # 2. Erstellung der Quellenliste fuer die Marken
    df_agg = read_locked(points_file, sheet_name='Insgesamt')
    data = []
    stats = Counter()
    unmatched = Counter()
    for ID, row in df_agg.iterrows():
        if 'ID' in df_agg.columns:
            ID = row['ID']
        brand = txt(row['Marke'])
        brand_f = fold(brand)
        company = txt(row['Firma'])
        website = txt(row['Website'])
        category = row['Anbietergruppe']
        brand_domain = DOMAIN_ALIASES.get(get_domain(website), get_domain(website))
        category_count = [0 for _ in range(len(sources_categories))]
        own_page = 0

        for s in txt(row['Alle Quellen']).split('|'):
            host = get_domain(s)
            if not host:
                stats['Textfragment (ignoriert)'] += 1
                continue
            key = norm_url(s)
            if key in dropped_urls:
                stats['entfallen (ignoriert)'] += 1
                continue
            entry = url_map.get(key)
            if entry is not None:
                stats['Zuordnung per URL'] += 1
            else:
                entry = resolve(host)
            if entry is None and lookup_domain(host, dropped_domains):
                stats['entfallen (ignoriert)'] += 1
                continue
            h = DOMAIN_ALIASES.get(host, host)
            own = brand_domain and (h == brand_domain or h.endswith('.' + brand_domain))
            if entry is not None:
                own = own or fold(entry['Marke']) == brand_f or (brand_domain and entry['Domain'] == brand_domain)
            if own:
                own_page += 1
                stats['Eigene Website'] += 1
            elif entry is None:
                category_count[-1] += 1
                unmatched[host] += 1
                stats['Sonstiges'] += 1
            else:
                category_count[cat_pos.get(entry['Kategorie'], len(sources_categories) - 1)] += 1
                stats['Anbietergruppe'] += 1

        data.append([ID, brand, company, website, category, own_page] + category_count)

    # Dataframes
    dt_str_now = datetime.now().strftime("%Y-%m-%d_%H_%M_%S")
    col_names = ['ID', 'Marke', 'Firma', 'Website', 'Branche'] + ['Eigene Website'] + sources_categories
    count_cols = ['Eigene Website'] + sources_categories
    df_brand_sources = pd.DataFrame(data, columns=col_names).set_index("ID")
    df_brand_sources['Summe'] = df_brand_sources[count_cols].sum(axis=1)
    # Reihenfolge wie im Markenranking (Gesamtpunkte absteigend)
    if 'Gesamtpunkte' in df_agg.columns:
        pts = df_agg.set_index('ID')['Gesamtpunkte'] if 'ID' in df_agg.columns else df_agg['Gesamtpunkte']
        df_brand_sources = df_brand_sources.loc[pts.reindex(df_brand_sources.index).sort_values(ascending=False, kind='stable').index]
    # Uebersicht je Anbietergruppe der Marke: woher stammen die Quellen der Marken dieser Gruppe?
    df_groups = df_brand_sources.groupby('Branche')[count_cols + ['Summe']].sum()
    df_groups.insert(0, 'Marken', df_brand_sources.groupby('Branche').size())
    df_groups.loc['Gesamt'] = df_groups.sum()
    df_groups_perc = df_groups.copy()
    df_groups_perc[count_cols] = df_groups[count_cols].div(df_groups['Summe'].replace(0, float('nan')), axis=0).mul(100).round(1).fillna(0)
    # Neues DataFrame mit Anteilen
    df_brand_sources_perc = df_brand_sources.copy()
    df_brand_sources_perc[count_cols] = (df_brand_sources[count_cols]
                                         .div(df_brand_sources['Summe'].replace(0, float('nan')), axis=0)
                                         .mul(100).round(1).fillna(0))
    df_brand_sources_perc = df_brand_sources_perc.drop(columns='Summe')
    df_unmatched = pd.DataFrame(unmatched.most_common(), columns=['Domain', 'Anzahl'])
    df_fuzzy = pd.DataFrame(sorted(fuzzy_log.values()),
                            columns=['Domain', 'zugeordnete Marke', 'Website der Marke', 'Anbietergruppe', 'Regel'])

    # Export als xlsx
    filename2 = 'Quellenliste_Marken_' + dt_str_now + '.xlsx'
    with pd.ExcelWriter(filename2, engine='xlsxwriter') as writer:
        df_brand_sources.to_excel(writer, sheet_name='Punkte')
        df_brand_sources_perc.to_excel(writer, sheet_name='Anteile')
        df_groups.to_excel(writer, sheet_name='Anbietergruppen', index_label='Anbietergruppe der Marke')
        df_groups_perc.to_excel(writer, sheet_name='Anbietergruppen Anteile', index_label='Anbietergruppe der Marke')
        df_fuzzy.to_excel(writer, sheet_name='Unscharfe Zuordnungen', index=False)
        df_unmatched.to_excel(writer, sheet_name='Sonstiges (Domains)', index=False)

    print(f"\nMarken: {len(df_brand_sources)}")
    for k, v in stats.most_common():
        print(f"  {k:26s} {v:6d}")
    print(f"  unscharf zugeordnete Domains: {len(df_fuzzy)}")
    print(f"\ngespeichert: {os.path.join(file_path, filename2)}")
