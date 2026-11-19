import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime
from urllib.parse import urlparse

import pandas as pd
import tldextract

TLD = tldextract.TLDExtract(include_psl_private_domains=True)

file_path = r"C:\Users\andre\OneDrive\Desktop\KI-Performance Möbel 2026"
source_file = "Quellenliste_konsolidiert.xlsx"   # Ergebnis der Skripte 10 bis 14 (Tab "Kontrolle")
raw_file = "Quellenliste.xlsx"                   # Ergebnis von Skript 9 (Tab "Fundstellen")
company_file = "Firmenliste_KI-Performance Möbel 2026.xlsx"
research_file = "Quellen_Recherche.json"         # Startseite und Impressum der offenen Quellen (im Studienordner)
manual_file = "Quellen_Einzelzuordnung.json"     # Einzelzuordnung der Quellen, die vorher nur per Regel eingeordnet waren
link_file = "Quellen_Linkpruefung.xlsx"          # Ergebnis von Skript 22
sheet_names = ["ChatGPT", "Claude", "Copilot", "DeepSeek", "Gemini", "Grok",
               "Muse Spark", "Mistral", "Perplexity", "Qwen"]
########################################################################################################################
# Quellenranking der Studie Möbel 2026 (Nachfolger von 16.finalize_source_list.py, dort Arzneimittel).
#   - Zuordnung der Basislinks aus den Skripten 10 bis 14 (Tab "Kontrolle")
#   - Marke, Firma und Anbietergruppe: Firmenliste hat Vorrang, danach Kontrolle, Recherche, Regeln
#   - offene Basislinks: Einzelzuordnung (RECHERCHE) oder Regel nach Domain und Seitentitel
#   - Ranking aus den Fundstellen neu gezaehlt
#   - Nachvollziehbarkeit: Tabs "Basislinks" (Basislink -> Quelle) und "Fundstellen" (URL -> Basislink -> Quelle)

HA, HE, K, B, BS, G, BA = "Möbelhandel allgemein", "Möbelhersteller & -marken", "Küchen", "Bad", "Betten & Schlafzimmer", "Gartenmöbel", "Baby-/Kinder-/Jugendmöbel"
BU, MV, VI, U, F, DV = "Büro und Betriebsbedarf", "Medien und Vergleichsportale", "Verbände und Institutionen", "Universalhändler", "Fachhändler", "Direktvertrieb"
MH, S = "Marktplatzhändler", "sonstige Anbieter"
GRUPPEN = [HA, HE, DV, MH, K, U, S, BS, G, BA, BU, MV, B, VI, F]
# Gruppen aus dem Firmenarchiv (andere Studien) -> Gruppen dieser Studie
ALTGRUPPEN = {"Institutionen & Fachquellen": VI, "Medien & Influencer": MV, "Vergleichsportale": MV, "Sonstige Anbieter": S,
              "sonstiger Handel": S, "Universalhändler / Marktplätze": U, "Universalhändler & Handel": U,
              # fruehere Gruppennamen dieser Studie
              "Hersteller-/Markenshops": DV, "Direktvertrieb eigener Marken": DV, "Marktplatz-Marken": MH}

# Einzelzuordnung der offenen Quellen ab drei Zitationen: Domain -> (Marke, Anbietergruppe, Firma oder "")
RECHERCHE = {
 "kuechenliebhaber.de": ("Küchenliebhaber", MV, ""), "schoener-wohnen.de": ("SCHÖNER WOHNEN", MV, "G+J LIVING Digital GmbH"),
 "heise.de": ("heise online", MV, "Heise Medien GmbH & Co. KG"), "eltern.de": ("ELTERN", MV, ""), "testundtipps.de": ("TestundTipps", MV, ""),
 "retourenheld.de": ("RetourenHeld", MV, ""), "familie.de": ("familie.de", MV, ""), "wmn.de": ("wmn", MV, "FUNKE DIGITAL GmbH"),
 "moms.de": ("moms.de", MV, ""), "moebel-und-garten.de": ("Möbel & Garten", HA, ""), "deinkuechenplaner.de": ("Dein Küchenplaner", K, "Küchen digital GmbH"),
 "besser-schlafen-jetzt.de": ("Besser schlafen jetzt", MV, ""), "moebel-staude.de": ("Möbel Staude", HA, ""),
 "nachhaltiges-zuhause.de": ("Nachhaltiges Zuhause", MV, "Benjamin Fritz & Laura Fritz GbR"), "vetter-kueche.de": ("Vetter Küche", K, ""),
 "architonic.com": ("Architonic", MV, ""), "gartenmoebelcompany.de": ("Gartenmöbel Company", G, ""), "kuechen-design-magazin.de": ("Küchen&Design Magazin", MV, ""),
 "ottoversand.at": ("OTTO Österreich", U, ""), "test-stiftung.de": ("test-stiftung.de", MV, ""), "wunschkueche.com": ("Wunschküche", K, "InterFurn GmbH"),
 "blauarbeit.de": ("Blauarbeit", MV, "Portal United GmbH"), "choicedeals.com": ("ChoiceDeals", MV, ""), "kueche.de": ("Kueche.de", K, "MHK Kueche.de GmbH"),
 "moebelfaktor.de": ("Möbelfaktor", HA, ""), "moebelmarkt.de": ("MÖBELMARKT", MV, "Verlag Matthias Ritthammer GmbH"),
 "tonn-kuechen.de": ("Küchen Tonn", K, "Küchen Tonn & Wohnkonzepte KG"), "consumerreports.org": ("Consumer Reports", MV, ""),
 "ergonomie-am-arbeitsplatz.de": ("Ergonomie am Arbeitsplatz", MV, ""), "leospardo.de": ("Leospardo", MV, "Agentur Picasso GmbH"), "shopmohd.com": ("Mohd", F, ""),
 "system-idee.de": ("System-Idee", K, "System & Idee Handelsgesellschaft mbH"), "topkuechen.de": ("TOP KÜCHEN", K, "Elzer Küchen Centrum GmbH"),
 "wintotal.de": ("WinTotal", MV, ""), "zdfheute.de": ("ZDFheute", MV, "Zweites Deutsches Fernsehen"), "beckermann.de": ("Beckermann Küchen", K, "Beckermann Küchen GmbH"),
 "gamestar.de": ("GameStar", MV, ""), "immowelt.de": ("immowelt", S, "AVIV Germany GmbH"), "koenigkuechen.de": ("König Küchen", K, "Möbel König GmbH"),
 "orasleep.ch": ("Ora", BS, ""), "schwanekamp-interior.com": ("Schwanekamp Interior", S, "Holztechnik Schwanekamp GmbH"), "wohnglueck.de": ("Wohnglück", S, ""),
 "gorillagesund.de": ("Gorilla Gesund", BS, ""), "massivum.de": ("massivum", HA, ""), "smow.de": ("smow", F, ""), "vdb-verband.org": ("VDB", VI, ""),
 "bestestaubsauger.de": ("bestestaubsauger.de", MV, ""), "forbes.com": ("Forbes", MV, ""), "germankitchencenter.com": ("German Kitchen Center", K, ""),
 "heimwerker.de": ("Heimwerker.de", MV, ""), "moebel-henrich.de": ("Möbel Henrich", HA, "Möbelhaus Henrich GmbH"),
 "moebelindustrie.de": ("VDM", VI, "Verband der Deutschen Möbelindustrie e.V."), "nachhaltigkeit-mit-kopf.de": ("Nachhaltigkeit mit Kopf", MV, ""),
 "preisdrache.de": ("Preisdrache", MV, ""), "rossittis.de": ("ROSSITTIS", S, "ROSSITTIS GmbH"), "tag24.de": ("TAG24", MV, "TAG24 NEWS Deutschland GmbH"),
 "tuvsud.com": ("TÜV SÜD", VI, "TÜV SÜD AG"), "beleuchtungs-ratgeber.de": ("Beleuchtungs Ratgeber", MV, ""), "buerostuhl-experte.de": ("Bürostuhl-Experte", MV, "Krüger Online Marketing GmbH"),
 "cleverkuechenkaufen.de": ("Clever Küchen kaufen", MV, ""), "cocoli.com": ("Cocoli", F, ""), "daunenspiel.at": ("Daunenspiel", F, ""),
 "dietestente.de": ("Die TestEnte", MV, "Octopus Ink Network GmbH"), "expertmensch.de": ("expertmensch", MV, ""), "garten.schule": ("Garten.Schule", MV, ""),
 "heimnavi.de": ("HeimNavi", MV, ""), "home-mag.com": ("Home Magazine", MV, ""), "kettler.co.uk": ("KETTLER UK", G, ""), "kuechenmegastore.de": ("Küchenmegastore", K, ""),
 "lieblingskuechen.de": ("Lieblingsküchen", K, "Lieblingsküchen GmbH"), "micasa.ch": ("micasa", HA, ""), "moebelkultur.de": ("möbel kultur", MV, ""),
 "np-coburg.de": ("Neue Presse Coburg", MV, ""), "ordnungsgenie.de": ("Ordnungsgenie", MV, ""), "paidis-world.de": ("paidis-world.de", BA, ""), "ral.de": ("RAL", VI, ""),
 "schlafen-aktuell.de": ("Schlafen Aktuell", MV, ""), "sleep-hero.co.uk": ("Sleep Hero", MV, ""), "sleepdoctor.com": ("Sleep Doctor", MV, ""),
 "swisspur-shop.ch": ("SWISSpur", BS, ""), "teltarif.de": ("teltarif.de", MV, ""), "wissenschaft.de": ("bild der wissenschaft", MV, "Konradin Medien GmbH"),
 "alco-moebel.de": ("ALCO Möbel", HA, ""), "b-cube.com": ("b-cube", B, ""), "buero-project.de": ("büro Project", BU, ""), "bureau-expert.fr": ("Bureau Expert", MV, "Zoomzen SAS"),
 "cpsc.gov": ("CPSC", VI, "U.S. Consumer Product Safety Commission"), "deinetraumkueche.de": ("Deine Traumküche", MV, ""), "deingartenbegleiter.de": ("deingartenbegleiter.de", MV, ""),
 "design-bestseller.de": ("Connox", F, ""), "eco-institut.de": ("eco-INSTITUT", VI, "eco-INSTITUT Germany GmbH"), "eigenheimerverband.de": ("Eigenheimerverband Bayern", VI, "Eigenheimerverband Bayern e.V."),
 "einrichten-design.de": ("einrichten-design", F, ""), "factory-shop.eu": ("Factoryshop", S, "Factoryshop GmbH"), "feinewahl.de": ("FeineWahl", MV, ""),
 "hausbauen24.eu": ("Hausbauen24", MV, ""), "home-herz.de": ("Home-Herz", MV, "DTILE GmbH"), "homeandsmart.de": ("home&smart", MV, ""), "houzz.de": ("Houzz", MV, "Houzz Inc."),
 "interismo.de": ("Interismo", HA, ""), "kilean.de": ("KILEAN", K, ""), "kitchen-concept.de": ("Kitchen Concept", K, "PREMIUMWERK GmbH"), "leuchtenland.com": ("Leuchtenland", F, ""),
 "megabad.com": ("MEGABAD", B, "MEGABAD GmbH"), "mein-eigenheim.de": ("Mein EigenHeim", MV, ""), "mein-gartenshop24.de": ("Mein-Gartenshop24", G, ""),
 "moebel-lenz.de": ("Möbel Lenz", HA, ""), "moebel24.de": ("Möbel 24", MV, "Hometiger GmbH"), "moebelheinrich.de": ("Möbel Heinrich", HA, ""), "nyvo.pro": ("NYVO", DV, "NYVO SAS"),
 "pcwelt.de": ("PC-WELT", MV, ""), "presseportal.de": ("Presseportal", MV, "news aktuell GmbH"), "sanitastroesch.ch": ("Sanitas Troesch", B, ""), "thelocal.de": ("The Local", MV, ""),
 "trend-online-regal-konfigurator.de": ("TREND natur", HE, ""), "vernunftigewahl.de": ("VernünftigeWahl", MV, ""), "well-tested.de": ("well-tested.de", MV, "Well GmbH"),
 "123homeoffice.net": ("123HomeOffice", BU, ""), "4mybaby.ch": ("4mybaby", BA, "4mybaby AG"), "abendblatt.de": ("Hamburger Abendblatt", MV, ""),
 "bathroomandkitchenupdate.com": ("Bathroom + Kitchen Update", MV, ""), "beco-matratzen.de": ("BeCo", BS, ""), "bienchezeux.fr": ("Bien Chez Eux", MV, ""),
 "bx.eu": ("Boxspring Xpert", BS, ""), "decorias.de": ("Decoria", MV, ""), "derkuechenmacher.de": ("der küchenmacher", K, ""), "deubaxxl.co.uk": ("DEUBA", MH, ""),
 "die-kuechenfachleute.de": ("Küchen von Goll", K, ""), "din.de": ("DIN", VI, "DIN Deutsches Institut für Normung e.V."), "einrichtungspartnerring.com": ("Einrichtungspartnerring VME", VI, "Einrichtungspartnerring VME GmbH & Co. KG"),
 "erstewohnung.com": ("erstewohnung.com", MV, ""), "exzellente-kuechen.de": ("Exzellente Küchen", K, "Kappenhagen GbR"), "freshouse.de": ("fresHouse", MV, ""),
 "geberit.co.uk": ("Geberit", B, ""), "hma-interior.ch": ("HMA Interior", K, "HMA Interior GmbH"), "kkrbath.com": ("KKR", B, ""), "konsument.at": ("KONSUMENT", MV, "Verein für Konsumenteninformation"),
 "lampe.de": ("Lampe.de", F, ""), "lekoni.de": ("Lekoni", F, ""), "lesjouetsenbois.eu": ("Les jouets en bois", S, ""), "licht.de": ("licht.de", VI, ""),
 "liebwein-kuechen.de": ("Liebwein Küchen", K, ""), "livetoxfree.com": ("LiveToxFree", MV, ""), "megakuechen.com": ("MEGA Küchen", K, "MEGA Möbel SB GmbH"),
 "mickbrehmen.de": ("Mickbrehmen Wohnideen", MV, ""), "moebel-eins.de": ("Möbel-Eins", HA, ""), "moebel-schaumann.de": ("Möbel Schaumann", HA, ""),
 "osha.gov": ("OSHA", VI, "Occupational Safety and Health Administration"), "productbible.com": ("Product Bible", MV, ""), "reklamation24.de": ("Reklamation24", MV, "Reklamation24 GmbH"),
 "rombs-gmbh.de": ("Rombs", S, ""), "schlafsessel.org": ("schlafsessel.org", MV, "GFDK Gesellschaft für digitale Kaufberatung mbH"),
 "schreinerei-kaelin-ag.ch": ("Schreinerei Kälin", DV, "Schreinerei Kälin AG"), "steelwood-interior.de": ("Steelwood Interior", DV, ""), "stilpunkte.de": ("STILPUNKTE", MV, "STILPUNKTE GmbH"),
 "sukhi.de": ("Sukhi", MV, ""), "tellmebaby.de": ("Tell Me Baby", MV, ""), "the-gadgeteer.com": ("The Gadgeteer", MV, ""), "top-bewertung.ai": ("Top Bewertung AI", MV, "CSW.AGENCY e.K."),
 "trendmoebel24.de": ("Trendmöbel24", HA, ""), "velux.at": ("VELUX", S, ""), "velux.de": ("VELUX", S, ""), "vente-unique.ch": ("Vente-unique", HA, ""),
 "wohnparc.de": ("wohnparc", HA, ""), "wohnwolf.de": ("Wohnstudio Wolf", HA, ""), "xtwostore.de": ("xTWOstore", F, ""), "yourhouse24.de": ("yourhouse24", HA, ""),
 "123such.de": ("123such", MV, ""), "aachener-zeitung.de": ("Aachener Zeitung", MV, ""), "alltagshelfer-fuer-senioren.de": ("Alltagshelfer für Senioren", MV, "Nadine Orth und Isabell Orth GbR"),
 "bau.de": ("BAU.DE", MV, ""), "betterpick.de": ("betterpick", MV, "betterpick GbR"), "boxspring-kiki.de": ("boxspring-kiki.de", MV, ""), "casalist.de": ("Casalist", MV, ""),
 "dadslife.at": ("Dad's Life", MV, ""), "deskmodder.de": ("Deskmodder", MV, ""), "deskspace.de": ("DESKSPACE", BU, ""), "ecommercegermany.com": ("E-commerce Germany News", MV, ""),
 "einrichten-design.fr": ("einrichten-design", F, ""), "eltern-kind-tipps.de": ("ElternKindTipps", MV, ""), "elternchecker.de": ("Elternchecker", MV, ""),
 "emiluxlights.com": ("Emilux", F, ""), "emma-sleep.co.uk": ("Emma", BS, ""), "esstische.at": ("esstische.at", DV, ""), "foliumbiosciences.com": ("foliumbiosciences.com", MV, ""),
 "fshuobuilding.com": ("FenSo Building", S, ""), "fuersie.de": ("FürSie", MV, "Klambt-Verlag GmbH & Co. KG"), "gartenfeeling.com": ("gartenfeeling", MV, "Mad Dog Media GmbH"),
 "gleissner-wohnen.de": ("Gleissner Wohnen", HA, ""), "gorilla.green": ("gorilla.green", MV, ""), "graingold.at": ("graingold", HA, ""), "growinbackyard.com": ("Grow In Backyard", MV, ""),
 "gschwendtalm.at": ("Gschwendtalm Tischlerei", S, ""), "gutefrage.net": ("gutefrage.net", MV, ""), "handelsdaten.de": ("Handelsdaten.de", MV, "EHI Retail Institute GmbH"),
 "hartware.de": ("Hartware", MV, ""), "hausbauoase.de": ("Hausbauoase", MV, "Lucky Pets GmbH"), "hey.nhs.uk": ("Hull University Teaching Hospitals", VI, "Hull University Teaching Hospitals NHS Trust"), "nhs.uk": ("NHS", VI, "National Health Service (UK)"),
 "homeoffice-guide.de": ("homeoffice-guide.de", MV, "Vizora Digital UG (haftungsbeschränkt)"), "homeofficeresearch.com": ("Home Office Research", MV, ""),
 "hubertischlerei.at": ("Huber Tischlerei", DV, ""), "infranken.de": ("inFranken.de", MV, ""), "ixtenso.de": ("iXtenso", MV, ""), "kleinezeitung.at": ("Kleine Zeitung", MV, "Kleine Zeitung GmbH"),
 "kuechenfinder.com": ("Küchenfinder", MV, "Molindo Plus GmbH"), "label-online.de": ("Label-online", VI, "Die VERBRAUCHER INITIATIVE e.V."), "landhausdielenguenstig.de": ("landhausdielenguenstig.de", S, ""),
 "livarea.de": ("Livarea", F, "Livarea GmbH"), "lovedecors.com": ("Love Decors", F, ""), "luxus-mode-blog.de": ("Luxus-Mode-Blog", MV, ""), "magubo.de": ("MAGUBO", DV, ""),
 "manuals.plus": ("Manuals+", MV, ""), "matratzen-concord.de": ("Matratzen Concord", BS, "Matratzen Concord GmbH"), "mindfulhealth.de": ("Mindful Health", MV, ""),
 "moebelmeile24.de": ("Möbelmeile24", HA, ""), "moebelpunkt-thalau.de": ("Möbelpunkt Thalau", HA, "Möbelpunkt Thalau Erich Link GmbH"), "moebeltischlerei-uzun.de": ("Möbeltischlerei Uzun", DV, ""),
 "motherandbaby.com": ("Mother & Baby", MV, ""), "nest.co.uk": ("Nest", F, ""), "openpr.de": ("openPR", MV, ""), "planungswelten.de": ("Planungswelten", MV, "TRENDVIEW GmbH"),
 "propelrc.com": ("propelrc.com", MV, ""), "retourenampel.de": ("RetourenAmpel", MV, "Retourenampel UG (haftungsbeschränkt)"), "saniweb.de": ("Saniweb", B, ""),
 "schrank-express.de": ("Schrank-Express", K, ""), "schubiger.ch": ("Möbel Schubiger", HA, "Möbel Schubiger AG"), "seipp.com": ("Seipp Wohnen", HA, ""), "simplegermany.com": ("Simple Germany", MV, ""),
 "smartzone.de": ("Smartzone", MV, "smartzone GmbH"), "sn-home.de": ("SN-Home.de", MV, "SN-Verlag Michael Steinert e.K."), "stylepark.com": ("Stylepark", MV, ""), "testwatch.de": ("Testwatch", MV, ""),
 "tiefschlafexperten.de": ("TiefschlafExperten", MV, ""), "tomsguide.com": ("Tom's Guide", MV, ""), "toysandgarden.de": ("Toys and Garden", S, ""), "tradesourcefurniture.com": ("Trade Source Furniture", HA, ""),
 "tuev-verband.de": ("TÜV-Verband", VI, ""), "ubuy.cr": ("Ubuy", U, ""), "urbia.de": ("urbia", MV, ""), "wohnen-magazin.de": ("Wohnen Magazin", MV, ""), "womenshealthmag.com": ("Women's Health", MV, ""),
 "yumpu.com": ("Yumpu", MV, ""),
}

# Korrekturen aus der manuellen Linkpruefung des Nutzers (Quellen_Linkpruefung.xlsx, Stand 19.11.2026).
# Gehen jeder anderen Zuordnung vor. Domain -> (Marke, Firma, Anbietergruppe); None = bisherige Zuordnung behalten
KORREKTUR = {
    "bestestaubsauger.de": ("Beste Staubsauger", None, None),
    "fabricresource.com": ("FabricResource", None, None),
    "kuechenliebhaber.de": ("Küchenliebhaber.de", "Küchenliebhaber.de (Einzelunternehmen Jan Kotzorek)", None),
    "vitracircle.com": ("Vitra Circle", "Vitra GmbH", None),
    "idaw.eu": ("IDAW", "IDAW s.r.l. Uninominale (kein deutscher Rechtsträger)", DV),
    "motherandbaby.com": ("Mother & Baby", "H Bauer Publishing (Bauer Media Group, kein deutscher Rechtsträger)", MV),
    "amazon.com": ("Amazon", "Amazon.com, Inc. (kein deutscher Rechtsträger)", U),
    "google.com": ("Google", "Google LLC (kein deutscher Rechtsträger)", S),
    "hafele.com": ("Häfele", "Häfele SE & Co KG", S),
    "frag-einen-anwalt.de": (None, "QNC GmbH", None),
    "letaido.app": (None, "HEEY GmbH", None),
    "moebelheinrich.de": (None, "Möbel Heinrich GmbH & Co. KG", None),
    "pricecomparison.it": (None, "AlgorithMedia s.r.l. (kein deutscher Rechtsträger)", None),
    "sato.ch": (None, "Sato Furnishings AG (kein deutscher Rechtsträger)", None),
    "pefc.de": (None, "PEFC Deutschland e.V.", None),
    "omm-moebel.de": ("TREND natur", "Odenwälder Möbel Manufaktur GmbH", None),   # trend-online-regal-konfigurator.de leitet dorthin weiter
    # Gleichstand mehrerer Marken mit derselben Website in der Firmenliste: bisherige Zuordnung beibehalten
    "das-goldene-m.de": ("Deutsche Gütegemeinschaft Möbel", None, None),
    "wayfair.com": ("Wrought Studio", None, None),
}

# Regeln fuer die uebrigen offenen Quellen (Domain plus Seitentitel), Reihenfolge entscheidet
REGELN = [
 (r"\.gov\b|\.gov\.|verband|verein|institut|stiftung|bundes|ministerium|kammer|e\. ?v\.|gütegemeinschaft|normung|tüv|tuev", VI),
 (r"test|vergleich|ratgeber|magazin|zeitung|journal|news|nachrichten|presse|blog|portal|forum|wissen|lexikon|tipps|guide|review|deals|gutschein|coupon|ideen|inspiration|redaktion|rezept", MV),
 (r"küche|kueche|kitchen|cucina", K),
 (r"\bbad\b|badshop|badmöbel|sanitär|sanitaer|bathroom|baignoire", B),
 (r"matratze|boxspring|\bbett|betten|schlaf|sleep|mattress", BS),
 (r"garten|outdoor|teak|lounge|garden|terrasse", G),
 (r"baby|kinder|kids|jugend|nursery", BA),
 (r"büro|buero|office|bureau|ergonom|schreibtisch|gastro|objekt", BU),
 (r"leuchte|lampe|licht|lighting|lamp|gardine|vorhang|teppich|plissee|rollo", F),
 (r"tischlerei|schreinerei|manufaktur|maßmöbel|massmoebel|nach maß|nach mass", DV),
 (r"möbel|moebel|einricht|furniture|interior|wohnen|sofa|mobilier|meuble|design", HA),
 (r"shop|store|markt|handel|kaufen", U),
]
NE = "Betreiber nicht ermittelbar"
LEG = re.compile(r"((?:[A-ZÄÖÜ][\w&'’.+-]*\s){0,4}(?:GmbH(?: & Co\.? KG(?:aA)?)?|UG \(haftungsbeschränkt\)|AG|KG|SE|e\.\s?K\.|e\.\s?V\.|GbR|OHG|Ltd\.?|Limited|LLC|Inc\.|B\.V\.|S\.L\.|SAS|S\.r\.l\.|S\.p\.A\.|Sp\. z o\.o\.|gGmbH|mbH))(?![\w])")
JUNK = re.compile(r"impressum|datenschutz|cookie|warenkorb|kontakt|startseite|suche|menü|newsletter|anbieter|verantwortlich|angaben|gemäß|copyright", re.I)


def base_url(u):
    u = str(u).strip()
    if not u or u.lower() == "nan":
        return ""
    if "://" not in u:
        u = "http://" + u
    try:
        h = urlparse(u).hostname
        e = TLD(h) if h else None
        if e and e.domain and e.suffix:
            return f"https://{e.domain}.{e.suffix}/"
        h = re.sub(r"^www\.", "", (h or "").lower())
        return f"https://{h}/" if "." in h else ""
    except Exception:
        return ""


def core(u):
    return re.sub(r"^https?://(www\.)?", "", str(u)).strip("/").lower()


def txt(v):
    t = str(v).strip()
    return "" if t.lower() == "nan" else t


def firma_aus_impressum(kandidaten):
    for k in kandidaten:
        for m in reversed(LEG.findall(k)):
            m = m.strip()
            if 4 < len(m) < 70 and not JUNK.search(m) and not re.search(r"\d{3}", m):
                return m
    return ""


def marke_aus_titel(titel, domain):
    t = re.split(r"\s+[|–—:\-»]\s+|\s+-\s+", str(titel or "").strip())[0].strip()
    generisch = r"just a moment|access denied|default page|forbidden|verifying|too many|^(startseite|home|homepage|willkommen|welcome|nachrichten|news|start|index|shop|blog|accueil)$"
    return t if 2 < len(t) <= 40 and not re.search(generisch, t, re.I) else domain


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
    k = read_locked(source_file, sheet_name="Kontrolle")
    fund = read_locked(raw_file, sheet_name="Fundstellen")
    df_comp = read_locked(company_file, sheet_name="Alle Marken").fillna("")
    research = {core(r["basis"]): r for r in json.load(open(research_file, encoding="utf-8"))}
    # Einzelzuordnung der Quellen mit ein bis zwei Zitationen (vorher per Regel): Domain -> [Marke, Anbietergruppe, Firma]
    nachtrag = json.load(open(manual_file, encoding="utf-8")) if os.path.exists(manual_file) else {}
    # Linkpruefung (Skript 22): URL_normalisiert -> Linkstatus
    # Spalte "Neuer Link": funktionierende Adresse der Quelle, die den Basislink ersetzt
    # Blatt "Entfernt": nicht belegbare Quellen, deren Zitationen aus dem Ranking fallen
    linkstatus, neuer_link, entfernt = {}, {}, {}
    if os.path.exists(link_file):
        lp = read_locked(link_file, sheet_name=None)
        u_ = lp["URLs"]
        linkstatus = dict(zip(u_["URL_normalisiert"], u_["Linkstatus"]))
        if "Neuer Link" in u_.columns:
            neuer_link = {a: str(n).strip() for a, n in zip(u_["URL_normalisiert"], u_["Neuer Link"]) if str(n).strip().lower().startswith("http")}
        if "Entfernt" in lp:
            entfernt = dict(zip(lp["Entfernt"]["URL_normalisiert"], lp["Entfernt"]["Grund der Entfernung"]))

    # Firmenliste: Domain -> meistgenannte Marke dieser Domain
    liste = {}
    for _, r in df_comp.assign(_l=df_comp["Website"].astype(str).str.len()).sort_values(["Nennungszeilen", "_l"], ascending=[False, True], kind="stable").iterrows():
        c = core(base_url(r["Website"])) if str(r["Website"]).startswith("http") else ""
        if c and c not in liste:
            liste[c] = (txt(r["Marke"]), txt(r["Firma"]), txt(r["Anbietergruppe"]))

    # Basislink -> Quelle (Website) samt Herkunft der Zuordnung
    ziel, detail, herkunft_bl = {}, {}, {}
    for _, r in k.iterrows():
        b = base_url(r["Basislink"])
        if not b:
            continue
        if str(r["Status"]).strip() != "offen" and txt(r["korrekte Website"]):
            w = base_url(r["korrekte Website"]) or b
            ziel[b] = w
            herkunft_bl[b] = "zusammengeführt" if core(w) != core(b) else "Firmenliste/Archiv"
            n = int(r["Anzahl"] or 0)
            if w not in detail or n > detail[w][4]:
                detail[w] = (txt(r["Marke (korrigiert)"]), txt(r["Firma (korrigiert)"]), txt(r["Anbietergruppe (korrigiert)"]), "Firmenliste/Archiv", n)
        else:
            ziel[b] = b
            herkunft_bl[b] = "offen, recherchiert"

    def zuordnung(w):
        c = core(w)
        if c in liste:
            m, fi, g = liste[c]
            return m, fi, g, "Firmenliste"
        if w in detail and detail[w][0]:
            m, fi, g, h, _ = detail[w]
            return m, fi, ALTGRUPPEN.get(g, g), h
        rec = research.get(c, {})
        imp = firma_aus_impressum(rec.get("firma", []))
        if c in RECHERCHE:
            m, g, fi = RECHERCHE[c]
            return m, fi or imp, g, "Einzelrecherche"
        if c in nachtrag:
            m, g, fi = nachtrag[c]
            return m or marke_aus_titel(rec.get("title"), c), fi or imp, g, "Einzelrecherche (Nachtrag)"
        text = f"{c} {rec.get('title', '')} {rec.get('desc', '')}".lower()
        for pat, g in REGELN:
            if re.search(pat, text, re.I):
                return marke_aus_titel(rec.get("title"), c), imp, g, "Regel (Domain/Titel)"
        return marke_aus_titel(rec.get("title"), c), imp, S, "Regel (keine Einordnung)"

    # Ranking aus den Fundstellen
    treffer = defaultdict(lambda: {"n": 0, "llm": Counter(), "abf": set(), "urls": set(), "bl": Counter(), "bsp": ""})
    fund_rows, weg_rows = [], []
    for _, f in fund.iterrows():
        u = str(f["URL"])
        if f["URL_normalisiert"] in entfernt:
            weg_rows.append({"LLM": f["LLM"], "Abfrage": f["Abfrage"], "URL": u, "Basislink": base_url(u), "Grund": entfernt[f["URL_normalisiert"]]})
            continue
        b = base_url(f["Basislink"]) if txt(f["Basislink"]) else base_url(u)
        b2 = base_url(u)
        nl = neuer_link.get(f["URL_normalisiert"])
        if nl:
            nb = base_url(nl)
            w = ziel.get(nb) or nb
            herkunft_bl[b2 or b] = f"ersetzt durch Neuer Link ({core(nb)})"
        else:
            w = ziel.get(b2) or ziel.get(b) or b2 or b
        t = treffer[w]
        t["n"] += 1; t["llm"][f["LLM"]] += 1; t["abf"].add((f["LLM"], f["Abfrage"])); t["urls"].add(f["URL_normalisiert"]); t["bl"][b2 or b] += 1
        t["bsp"] = t["bsp"] or u
        fund_rows.append({"LLM": f["LLM"], "Abfrage": f["Abfrage"], "URL": u, "Host": f["Host"], "Basislink": b2 or b, "Quelle (Website)": w,
                          "Linkstatus": linkstatus.get(f["URL_normalisiert"], "nicht geprüft"), "Neuer Link": nl or ""})

    def regelgruppe(w):
        c = core(w); rec = research.get(c, {})
        if c in RECHERCHE:
            return RECHERCHE[c][1]
        if c in nachtrag:
            return nachtrag[c][1]
        text = f"{c} {rec.get('title', '')} {rec.get('desc', '')}".lower()
        return next((g for pat, g in REGELN if re.search(pat, text, re.I)), S)

    # Gleiche Marke auf mehreren Websites (emma-sleep.co.uk / emma-matratze.de) zur meistzitierten Website zusammenfassen
    def zuordnung_korr(w):
        m, fi, g, h = zuordnung(w)
        km, kf, kg = KORREKTUR.get(core(w), (None, None, None))
        if km or kf or kg:
            return km or m, kf or fi, kg or g, h + " + Nutzerprüfung"
        return m, fi, g, h

    zuo = {w: zuordnung_korr(w) for w in treffer}
    beste = {}
    # bei gleicher Zitationszahl gewinnt die Website aus der Firmenliste (pefc.de vor pefc.co.uk)
    for w, t in sorted(treffer.items(), key=lambda x: (-x[1]["n"], not zuo[x[0]][3].startswith("Firmenliste"))):
        m = zuo[w][0]
        if m and m.lower() != core(w):
            beste.setdefault(m.lower(), w)
    for w in list(treffer):
        m = zuo[w][0]
        z = beste.get((m or "").lower())
        if z and z != w:
            t, tz = treffer.pop(w), treffer[z]
            tz["n"] += t["n"]; tz["llm"].update(t["llm"]); tz["abf"] |= t["abf"]; tz["urls"] |= t["urls"]; tz["bl"].update(t["bl"])
            for fr in fund_rows:
                if fr["Quelle (Website)"] == w:
                    fr["Quelle (Website)"] = z
            herkunft_bl.update({b: "zusammengeführt (gleiche Marke)" for b in t["bl"] if core(b) != core(z)})

    def art(status):
        """funktioniert / nicht prüfbar (Bot-Schutz, Wartung, ungeprüft) / defekt (alles andere)"""
        s_ = str(status)
        if s_ == "funktioniert":
            return "ok"
        if s_.startswith(("gesperrt", "nicht prüfbar", "nicht geprüft")):
            return "np"
        return "defekt"

    rows = []
    for w, t in treffer.items():
        m, fi, g, herk = zuo[w]
        if not g:
            g, herk = regelgruppe(w), herk + " / Gruppe per Regel"
        st = Counter(art(linkstatus.get(u, "nicht geprüft")) for u in t["urls"])
        rows.append({"Website": w, "Marke": m or core(w), "Firma": fi or NE, "Anbietergruppe": g, "Herkunft": herk,
                     "Anzahl": t["n"], "Anzahl LLMs": len(t["llm"]), "Anzahl Abfragen": len(t["abf"]), "Distinkte URLs": len(t["urls"]),
                     "URLs funktionieren": st["ok"], "URLs defekt": st["defekt"], "URLs nicht prüfbar": st["np"],
                     "Basislinks": len(t["bl"]), **{s: t["llm"].get(s, 0) for s in sheet_names}, "Beispiel-URL": t["bsp"]})
    df = pd.DataFrame(rows).sort_values(["Anzahl", "Website"], ascending=[False, True]).reset_index(drop=True)
    df.index = range(1, len(df) + 1); df.index.name = "Rang"
    assert set(df["Anbietergruppe"]) <= set(GRUPPEN), set(df["Anbietergruppe"]) - set(GRUPPEN)

    df_g = (df.groupby("Anbietergruppe").agg(**{"Quellen": ("Website", "count"), "Zitationen": ("Anzahl", "sum")})
            .sort_values("Zitationen", ascending=False).reset_index())
    df_g["Anteil"] = (df_g["Zitationen"] / df_g["Zitationen"].sum() * 100).round(1)

    rang = dict(zip(df["Website"], df.index))
    bl_rows = []
    for w, t in treffer.items():
        for b, n in t["bl"].items():
            bl_rows.append({"Basislink": b, "Quelle (Website)": w, "Rang der Quelle": rang[w], "Zuordnung": herkunft_bl.get(b, "nicht in Kontrolle"), "Zitationen": n})
    df_bl = pd.DataFrame(bl_rows).sort_values(["Rang der Quelle", "Zitationen"], ascending=[True, False]).reset_index(drop=True)
    df_f = pd.DataFrame(fund_rows)
    # Linkstatus je LLM (Zitationen)
    df_l = pd.crosstab(df_f["LLM"], df_f["Linkstatus"]).reindex(sheet_names).fillna(0).astype(int)
    df_l.loc["Gesamt"] = df_l.sum()
    df_l["Zitationen"] = df_l.sum(axis=1)
    defekt = [c for c in df_l.columns if c != "Zitationen" and art(c) == "defekt"]
    df_l["Anteil defekt"] = (df_l[defekt].sum(axis=1) / df_l["Zitationen"] * 100).round(1)
    df_l["Anteil funktioniert"] = (df_l.get("funktioniert", 0) / df_l["Zitationen"] * 100).round(1)
    df_l = df_l.reset_index()
    df_w = pd.DataFrame(weg_rows, columns=["LLM", "Abfrage", "URL", "Basislink", "Grund"])

    dt = datetime.now().strftime("%Y-%m-%d_%H_%M_%S")
    out = f"Quellenliste_Ranking_{dt}.xlsx"
    with pd.ExcelWriter(out, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name="Quellen")
        df_g.to_excel(writer, sheet_name="Anbietergruppen", index=False)
        df_bl.to_excel(writer, sheet_name="Basislinks", index=False)
        df_f.to_excel(writer, sheet_name="Fundstellen", index=False)
        df_l.to_excel(writer, sheet_name="Linkprüfung je LLM", index=False)
        df_w.to_excel(writer, sheet_name="Entfallen", index=False)
        wb = writer.book
        head = wb.add_format({"bold": True, "bg_color": "#1F3864", "font_color": "white", "text_wrap": True, "valign": "vcenter", "border": 1})
        for name, d, idx, widths in (("Quellen", df, True, [6, 38, 28, 42, 28, 20, 9, 11, 12, 12, 12, 10, 12, 10] + [9] * 10 + [50]),
                                     ("Anbietergruppen", df_g, False, [34, 10, 12, 10]),
                                     ("Basislinks", df_bl, False, [40, 40, 10, 22, 11]),
                                     ("Fundstellen", df_f, False, [12, 9, 70, 30, 34, 34, 26, 40]),
                                     ("Linkprüfung je LLM", df_l, False, [12] + [14] * (len(df_l.columns) - 1)),
                                     ("Entfallen", df_w, False, [12, 9, 70, 34, 60])):
            ws = writer.sheets[name]
            cols = ([d.index.name] if idx else []) + list(d.columns)
            for j, c in enumerate(cols):
                ws.write(0, j, c, head)
            for j, wd in enumerate(widths[:len(cols)]):
                ws.set_column(j, j, wd)
            ws.freeze_panes(1, 1 if idx else 0)
            ws.autofilter(0, 0, len(d), len(cols) - 1)
    print(f"Quellen: {len(df)} | Zitationen: {df['Anzahl'].sum()} von {len(fund)} (entfallen: {len(df_w)}) | Basislinks: {len(df_bl)}")
    print(df["Herkunft"].value_counts().to_string())
    print(df_g.to_string(index=False))
    print("gespeichert:", out)
