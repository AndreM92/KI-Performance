import os
import re
from collections import Counter, defaultdict
from datetime import datetime
from urllib.parse import urlparse

import pandas as pd
import tldextract

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
response_path = file_path
output_file = "Quellenliste.xlsx"

# Zuordnung Dateiname -> LLM-Bezeichnung (identisch zu den sheet_names der uebrigen Skripte)
llm_files = {
    "full_responses_gpt-6-luna.txt": "ChatGPT",
    "full_responses_claude-sonnet-5-5.txt": "Claude",
    "full_responses_Copilot_gpt-6-luna.txt": "Copilot",
    "full_responses_deepseek-flash.txt": "DeepSeek",
    "full_responses_gemini_hybrid.txt": "Gemini",
    "full_responses_grok-4.3.txt": "Grok",
    "full_responses_meta_muse_spark_1.3.txt": "Muse Spark",
    "full_responses_mistralai_mistral_medium_3_5.txt": "Mistral",
    "full_responses_sonar.txt": "Perplexity",
    "full_responses_qwen_qwen3.7_plus.txt": "Qwen",
}
sheet_names = ["ChatGPT", "Claude", "Copilot", "DeepSeek", "Gemini", "Grok",
               "Muse Spark", "Mistral", "Perplexity", "Qwen"]
########################################################################################################################
# Extraktion aller Quellen-URLs aus den Original-Responses der 10 LLMs.
# Die Rohtexte enthalten die URLs inline im Fliesstext (vereinzelt als Markdown-Link).
# Ergebnis: eine bereinigte, duplikatfreie Quellenliste je Basis-URL und je Einzel-URL,
# als Grundlage fuer das Zitationsranking in 8.analyze sources.py

# URLs im Fliesstext; Endezeichen sind Whitespace sowie schliessende Klammern/Anfuehrungszeichen
URL_PATTERN = re.compile(r'https?://[^\s<>"\'\)\]\}]+', re.IGNORECASE)
# Zeilenmarker der einzelnen Abfragen, z.B. "1::"
QUERY_PATTERN = re.compile(r'^\s*(\d+)\s*::')
# Satzzeichen und Markdown-Reste am Ende einer URL
TRAILING = '.,;:!?*_"\'`)]}>„“”»«…'


def clean_url(url: str) -> str:
    """Entfernt Satzzeichen und Markdown-Reste am Ende einer URL."""
    u = url.strip()
    # Markdown-Fettschrift direkt an der URL
    while u.endswith('**'):
        u = u[:-2]
    u = u.rstrip(TRAILING)
    # Klammern nur entfernen, wenn sie nicht Teil der URL sind (z.B. Wikipedia-Klammerlemma)
    if u.count('(') > u.count(')'):
        u = u + ')' * (u.count('(') - u.count(')'))
    return u.strip()


def normalize_url(url: str) -> str:
    """Vereinheitlicht eine URL fuer den Duplikatabgleich.
    Schema und Host klein, www. entfernt, Fragment entfernt, abschliessender Slash entfernt.
    Der Pfad bleibt in Originalschreibweise, da Pfade case-sensitiv sein koennen."""
    try:
        p = urlparse(url)
        host = (p.hostname or '').lower()
        if host.startswith('www.'):
            host = host[4:]
        if not host:
            return ''
        path = p.path.rstrip('/')
        query = ('?' + p.query) if p.query else ''
        return f"https://{host}{path}{query}"
    except Exception:
        return ''


def extract_main_domain(url: str) -> str:
    """Rueckgabe der Hauptwebsite als 'https://domain.tld/' - identische Logik wie in 5.generate_sources_list.py"""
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


def get_host(url: str) -> str:
    """Vollstaendiger Host inklusive Subdomain, ohne www."""
    try:
        h = (urlparse(url).hostname or '').lower()
        return h[4:] if h.startswith('www.') else h
    except Exception:
        return ''


def read_responses(path: str, filename: str):
    """Liest eine Response-Datei und gibt eine Liste von (Abfrage-Nr, Text) zurueck."""
    full = os.path.join(path, filename)
    for enc in ('utf-8', 'utf-8-sig', 'cp1252', 'latin-1'):
        try:
            with open(full, 'r', encoding=enc) as f:
                content = f.read()
            break
        except UnicodeDecodeError:
            continue
    else:
        raise IOError(f'Datei nicht lesbar: {filename}')

    blocks, current_no, buffer = [], 0, []
    for line in content.splitlines():
        m = QUERY_PATTERN.match(line)
        if m:
            if buffer:
                blocks.append((current_no, '\n'.join(buffer)))
            current_no = int(m.group(1))
            buffer = [line[m.end():]]
        else:
            buffer.append(line)
    if buffer:
        blocks.append((current_no, '\n'.join(buffer)))
    return blocks


if __name__ == '__main__':
    if not os.path.isdir(response_path):
        raise SystemExit(f'Ordner nicht gefunden: {response_path}')

    fundstellen = []          # jedes einzelne Vorkommen
    roh_counter = Counter()   # unbereinigte Trefferzahl je Datei

    for filename, llm in llm_files.items():
        if not os.path.isfile(os.path.join(response_path, filename)):
            print(f'  WARNUNG: {filename} nicht gefunden - uebersprungen')
            continue
        blocks = read_responses(response_path, filename)
        n = 0
        for query_no, text in blocks:
            for raw in URL_PATTERN.findall(text):
                url = clean_url(raw)
                norm = normalize_url(url)
                if not norm or len(norm) < 12:
                    continue
                fundstellen.append({
                    'LLM': llm,
                    'Abfrage': query_no,
                    'URL': url,
                    'URL_normalisiert': norm,
                    'Host': get_host(url),
                    'Basislink': extract_main_domain(url),
                })
                n += 1
        roh_counter[llm] = n
        print(f'{llm:12s} {len(blocks):3d} Abfragen  {n:5d} URL-Vorkommen')

    if not fundstellen:
        raise SystemExit('Keine URLs gefunden.')

    df_f = pd.DataFrame(fundstellen)
    df_f = df_f[df_f['Basislink'] != 'no url'].copy()

    # ------------------------------------------------------------------ #
    # Blatt 1: Ranking der Basis-URLs
    # ------------------------------------------------------------------ #
    rows = []
    for basis, grp in df_f.groupby('Basislink'):
        je_llm = grp.groupby('LLM').size().to_dict()
        rows.append({
            'Basislink': basis,
            'Marke': '',
            'Kategorie': '',
            'Anzahl': len(grp),
            'Anzahl LLMs': grp['LLM'].nunique(),
            'Anzahl Abfragen': grp.groupby(['LLM', 'Abfrage']).ngroups,
            'Distinkte URLs': grp['URL_normalisiert'].nunique(),
            **{s: je_llm.get(s, 0) for s in sheet_names},
            'Beispiel-URL': grp['URL'].iloc[0],
        })
    df_basis = pd.DataFrame(rows).sort_values(
        ['Anzahl', 'Basislink'], ascending=[False, True]).reset_index(drop=True)
    df_basis.index = range(1, len(df_basis) + 1)
    df_basis.index.name = 'Rang'

    # ------------------------------------------------------------------ #
    # Blatt 2: alle Einzel-URLs, dedupliziert
    # ------------------------------------------------------------------ #
    rows = []
    for norm, grp in df_f.groupby('URL_normalisiert'):
        je_llm = grp.groupby('LLM').size().to_dict()
        rows.append({
            'URL': grp['URL'].iloc[0],
            'URL_normalisiert': norm,
            'Host': grp['Host'].iloc[0],
            'Basislink': grp['Basislink'].iloc[0],
            'Anzahl': len(grp),
            'Anzahl LLMs': grp['LLM'].nunique(),
            **{s: je_llm.get(s, 0) for s in sheet_names},
        })
    df_urls = pd.DataFrame(rows).sort_values(
        ['Anzahl', 'URL_normalisiert'], ascending=[False, True]).reset_index(drop=True)
    df_urls.index = range(1, len(df_urls) + 1)
    df_urls.index.name = 'Nr'

    # ------------------------------------------------------------------ #
    # Blatt 3: Hosts inklusive Subdomains (z.B. pubmed.ncbi.nlm.nih.gov)
    # ------------------------------------------------------------------ #
    rows = []
    for host, grp in df_f.groupby('Host'):
        rows.append({
            'Host': host,
            'Basislink': grp['Basislink'].iloc[0],
            'Anzahl': len(grp),
            'Anzahl LLMs': grp['LLM'].nunique(),
            'Distinkte URLs': grp['URL_normalisiert'].nunique(),
        })
    df_hosts = pd.DataFrame(rows).sort_values(
        ['Anzahl', 'Host'], ascending=[False, True]).reset_index(drop=True)
    df_hosts.index = range(1, len(df_hosts) + 1)
    df_hosts.index.name = 'Rang'

    # ------------------------------------------------------------------ #
    # Blatt 4: Uebersicht je LLM
    # ------------------------------------------------------------------ #
    rows = []
    for s in sheet_names:
        g = df_f[df_f['LLM'] == s]
        if g.empty:
            continue
        rows.append({
            'LLM': s,
            'URL-Vorkommen': len(g),
            'Distinkte URLs': g['URL_normalisiert'].nunique(),
            'Distinkte Basis-URLs': g['Basislink'].nunique(),
            'Abfragen mit Quellen': g['Abfrage'].nunique(),
            'URLs je Abfrage': round(len(g) / max(g['Abfrage'].nunique(), 1), 1),
        })
    df_llm = pd.DataFrame(rows)
    gesamt = {
        'LLM': 'GESAMT',
        'URL-Vorkommen': len(df_f),
        'Distinkte URLs': df_f['URL_normalisiert'].nunique(),
        'Distinkte Basis-URLs': df_f['Basislink'].nunique(),
        'Abfragen mit Quellen': '',
        'URLs je Abfrage': '',
    }
    df_llm = pd.concat([df_llm, pd.DataFrame([gesamt])], ignore_index=True)

    # ------------------------------------------------------------------ #
    # Export
    # ------------------------------------------------------------------ #
    os.chdir(file_path)
    with pd.ExcelWriter(output_file, engine='xlsxwriter') as writer:
        df_basis.to_excel(writer, sheet_name='Basis-URLs')
        df_urls.to_excel(writer, sheet_name='Alle URLs')
        df_hosts.to_excel(writer, sheet_name='Hosts')
        df_llm.to_excel(writer, sheet_name='Übersicht', index=False)
        df_f.to_excel(writer, sheet_name='Fundstellen', index=False)

        wb = writer.book
        head = wb.add_format({'bold': True, 'bg_color': '#1F3864', 'font_color': 'white',
                              'text_wrap': True, 'valign': 'vcenter', 'border': 1})
        for name, df, widths in (
                ('Basis-URLs', df_basis, [6, 38, 22, 22, 9, 12, 15, 14] + [10] * 10 + [55]),
                ('Alle URLs', df_urls, [6, 62, 62, 26, 34, 9, 12] + [10] * 10),
                ('Hosts', df_hosts, [6, 34, 34, 9, 12, 14]),
                ('Übersicht', df_llm, [14, 15, 15, 20, 20, 16]),
                ('Fundstellen', df_f, [12, 9, 62, 62, 26, 34])):
            ws = writer.sheets[name]
            # Übersicht und Fundstellen werden ohne Index geschrieben
            cols = ([df.index.name or ''] + list(df.columns)) if name not in ('Übersicht', 'Fundstellen') else list(df.columns)
            for i, c in enumerate(cols):
                ws.write(0, i, c, head)
            for i, w in enumerate(widths[:len(cols)]):
                ws.set_column(i, i, w)
            ws.freeze_panes(1, 1)
            ws.autofilter(0, 0, len(df), len(cols) - 1)

    print()
    print(f'Basis-URLs      : {len(df_basis):5d}')
    print(f'Distinkte URLs  : {len(df_urls):5d}')
    print(f'Hosts           : {len(df_hosts):5d}')
    print(f'URL-Vorkommen   : {len(df_f):5d}')
    print(f'gespeichert     : {os.path.join(file_path, output_file)}')
