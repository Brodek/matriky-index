"""Builds the browsable web page (GitHub Pages) of the index into a folder.

    python tools/web.py [--out _site]

Writes <out>/index.html and <out>/en.html (from web/, with the numbers of the first screen filled in, see uvod; en.html is
the only page in English, an introduction and a glossary), <out>/data/knihy.json
(one entry per book), <out>/data/precteno.json.gz and <out>/data/vyklad.json (all eye-read entries and interpretations,
rows referring to a book by its position in knihy.json), <out>/data/precteno/<n>.json.gz (the same entries in parts of
CAST_ZAPISU rows, which the page loads as it needs them; the page never loads the whole file, it is for scripts),
<out>/data/obce/<obec>.json (one village's eye-read entries and interpretations with their books, so a search by village
need not download precteno.json.gz) with the list of villages <out>/data/obce.json (with vyskyty: archive and parish of
the books the entries come from), <out>/data/mapa.json (entries per village point for the map, see Mapa) and copies
knihy/ without precteno.tsv, with ocr-*.tsv as ocr-*.tsv.gz, so the page can load a book's OCR and corrections on demand.
GitHub Pages allows a site of 1 GB, counted unpacked: files that only the page reads are gzipped here and unpacked by the
page (web/index.html, textSouboru); data/obce stays plain JSON, AI assistants read it by its address. Mind the size before adding
another copy of the entries. Run by the GitHub Action .github/workflows/pages.yml on every push to main; locally:
python tools/web.py && python -m http.server -d _site.

Villages of one name: where RÚIAN (ciselniky/ruian_casti_obci.tsv) knows the name in several districts, an entry goes
to <obec>-<okres>.json when its book points to one of them (okres_obce); the rest stay in <obec>.json. An entry read by
several readers carries the state of its readings (cteni.py): "shoda" or "rozpor" and the number of readers.
"""
import argparse
import collections
import csv
import datetime as dt
import gzip
import hashlib
import json
import math
import re
import shutil
import sys
import unicodedata
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import statistiky_zapisu  # noqa: E402
from cteni import MODEL_EFFORT, PRODUKT, kdo_cetl, stavy  # noqa: E402
from mapa import kniha as kniha_mapy  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
RUIAN = REPO / "ciselniky" / "ruian_casti_obci.tsv"
RUIAN_BODY = REPO / "ciselniky" / "ruian_casti_obci_body.tsv"
FARY = REPO / "ciselniky" / "fary.tsv"
MISTA = REPO / "ciselniky" / "mista.tsv"
SLOUPCE_MIST = ("fara", "obec", "napsano", "misto", "nazev", "okres", "lat", "lon", "stav", "zdroj")
SPRAVCE = "pe-pan"
DALEKO_OD_FARY = 40  # km
# Váha okresů celého archivu, přidaná k váze knihy pro mapu: kniha jedné obce s víceznačným jménem (Kaplice,
# Žižkov) sama okres neurčí, archiv ano (AHMP leží v Praze, Třeboň na jihu Čech).
VAHA_ARCHIVU = 3
ROZPTYL_OBLASTI = 60  # km; průměrná vzdálenost okresů archivu od jeho středu, nad ní archiv oblast nemá
MODELY = ("Opus", "Sonnet", "jiný model", "očima (bez modelu)")
csv.field_size_limit(10_000_000)

# Region of the country an archive covers; the national archive and FamilySearch hold books from everywhere.
ARCHIVY = {
    "portafontium": ("SOA Plzeň (Porta fontium)", "západní Čechy"),
    "soatrebon": ("SOA Třeboň (DigiArchiv)", "jižní Čechy"),
    "soapraha": ("SOA Praha (eBadatelna)", "střední Čechy"),
    "ahmp": ("Archiv hl. m. Prahy", "Praha"),
    "konskripce": ("NA – pražské policejní přihlášky", "Praha"),
    "soalitomerice": ("SOA Litoměřice (digitální badatelna)", "severní Čechy"),
    "vca": ("SOA Zámrsk (VČA, ARON)", "východní Čechy"),
    "mza": ("Moravský zemský archiv (Acta Publica)", "jižní Morava"),
    "zaopava": ("Zemský archiv v Opavě", "severní Morava a Slezsko"),
    "zayt": ("NA – židovské matriky (zayt.org)", "celé Čechy"),
    "nacr": ("Národní archiv", "celé Čechy"),
    "cuzk": ("ČÚZK – indikační skici", "celé Čechy"),
    "ndk": ("Národní digitální knihovna", "edice a tisky"),
    "familysearch": ("FamilySearch", "různé"),
}


def url_snimku(archiv, kniha, url):
    """Address template of one scan ({snimek}), where the archive's viewer allows it; otherwise empty."""
    if archiv == "zayt":
        return url.split("?")[0] + "?p={snimek}"
    if archiv == "soatrebon" and re.fullmatch(r"\d+", kniha):
        return f"https://digi.ceskearchivy.cz/DA?lang=cs&menu=3&id={kniha}&page={{snimek}}"
    if archiv == "ahmp" and "permalink?xid=" in url:
        return url + "&scan={snimek}"
    return ""


# Signatura v názvu knihy VČA, jak ji píše ARON: „…, sign.: 170-2 (poř.č. …)“, „…, sign. 2278“.
SIGNATURA_V_NAZVU = re.compile(r"sign\.?:?\s*([^,(–\"]+?)\s*(?:[,(–\"]|$)")
POLE_INDEXOVANO = ("kde", "url", "typ", "roky", "rozsah", "poznamka")


def signatura(archiv, meta):
    """Signature of a book: the field in kniha.yaml, or for VČA the one in its name (books are not rewritten in bulk)."""
    if meta.get("signatura") not in (None, ""):
        return str(meta["signatura"]).strip()
    if archiv == "vca" and (m := SIGNATURA_V_NAZVU.search(str(meta.get("nazev") or ""))):
        s = m[1].strip()
        if re.search(r"\d", s) and len(s) <= 20:
            return s
    return ""


def indexovano(meta):
    """Indexes of the book made elsewhere (kniha.yaml `indexovano`), only the fields the web shows."""
    jinde = meta.get("indexovano")
    return [{k: str(e[k]) for k in POLE_INDEXOVANO if e.get(k) not in (None, "")}
            for e in (jinde if isinstance(jinde, list) else []) if isinstance(e, dict) and e.get("kde")]


SLOUPCE_PRECTENO = ("snimek", "datum", "typ", "obec", "osoby", "ostatni", "jistota", "cetl", "odkaz")
SLOUPCE_VYKLADU = ("snimek", "datum", "udaj", "napsano", "spravne", "doklady", "kdo", "jistota")
KNIHA_OBCE = ("archiv_nazev", "nazev", "farnost", "druh", "roky", "url", "url_snimku")


def klic_obce(nazev):
    """File name of a village: lower case, without diacritics, other characters as hyphens."""
    ascii_ = unicodedata.normalize("NFKD", nazev.replace("ß", "ss")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")


def obce_zapisu(obec):
    """Villages of an entry's obec column: {key: name as written, without the house number}.

    A cell can name several villages, separated by ";" or ","; a name not starting with a capital letter ("grunt …",
    "[nečitelné]") is none. The key is the name before any parenthesis, without the house number and "[?]", or the
    parenthesis when the text before it is no name ("nemanželské (Lužná)"); the name as written keeps the parenthesis,
    where the index gives e.g. the present-day name of an old spelling."""
    def cisty(text):
        text = re.sub(r"\([^)]*\)|[\[\]?„“…]", "", text)
        return " ".join(re.sub(r"\s+(?:č\.\s*p\.|čp\.|č\.)?\s*\d.*$", "", text).split())

    out = {}
    for cast in re.split(r"[;,](?![^(]*\))", obec):
        zavorky = re.findall(r"\(([^)]*)\)", cast)
        jak_psano = (cisty(cast) + "".join(f" ({z.strip()})" for z in zavorky)).strip()
        for nazev in [cisty(cast)] + [cisty(z) for z in zavorky]:
            klic = klic_obce(nazev)
            if nazev[:1].isupper() and klic:
                out.setdefault(klic, jak_psano)
                break
    return out


def read_tsv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t"))[1:]


def nacti_ruian():
    """{klíč názvu části obce: {okresy}} z ciselniky/ruian_casti_obci.tsv (kod, nazev, obec, obec_kod, okres)."""
    okresy = {}
    for r in read_tsv(RUIAN):
        if len(r) >= 5:
            okresy.setdefault(klic_obce(r[1]), set()).add(r[4])
    return okresy


def obce_knihy(meta, radky, fara):
    """Klíče obcí knihy: ze sloupce obec, z nazev, farnost a obsah v kniha.yaml a z fary, kterou knize přiřazuje převod
    do Mapy matrik (i části „Brno-Líšeň“)."""
    klice = {k for r in radky for k in obce_zapisu(r[3])}
    for text in [str(meta.get(pole) or "") for pole in ("nazev", "farnost", "obsah")] + [fara or ""]:
        for cast in re.split(r"[,;()/]|\s[-–]\s", text):
            for nazev in [cast] + cast.split("-"):
                klice.update(obce_zapisu(nazev))
    return klice


def vaha_okresu(klice, ruian):
    """Váha okresů knihy: obec, kterou RÚIAN zná v jediném okrese, dá okresu 1, víceznačná se dělí rovným dílem."""
    vaha = collections.Counter()
    for k in klice:
        for okres in ruian.get(k, ()):
            vaha[okres] += 1 / len(ruian[k])
    return vaha


def okres_obce(klic, vaha, ruian):
    """Okres obce podle okresů ostatních obcí její knihy, nebo None. Z okresů, kde RÚIAN obec zná, vyhraje ten s největší
    váhou knihy, když má aspoň polovinu váhy nejsilnějšího okresu knihy a víc než ostatní; obec mimo RÚIAN (zaniklá,
    německý tvar, osada) okres nemá."""
    okresy = ruian.get(klic)
    if not okresy or not vaha:
        return None
    poradi = sorted(((vaha.get(o, 0), o) for o in okresy), reverse=True) + [(0, None)]
    (v1, o1), (v2, _) = poradi[0], poradi[1]
    return o1 if v1 >= max(vaha.values()) / 2 and v1 > v2 else None


def nacti_polohy():
    """Definiční body z RÚIAN: ({klíč místa: [bod]}, {klíč obce: [bod]}, {klíč místa: {okresy}}); bod = (okres,
    klíč obce, lat, lon, název, kód: část obce, nebo „obec:<kód obce>“ u středu obce). Místa jsou části obcí a k nim obce, které část svého jména nemají (Beroun má části
    Beroun-Centrum, Beroun-Město …): jinak by se město spletlo se stejnojmennou vsí jinde. Bod obce je střed jejích
    částí."""
    body = {r[0]: (float(r[1]), float(r[2])) for r in read_tsv(RUIAN_BODY) if len(r) >= 3}
    casti, obce = collections.defaultdict(list), collections.defaultdict(list)
    for r in read_tsv(RUIAN):
        if len(r) >= 5 and r[0] in body:
            casti[klic_obce(r[1])].append((r[4], klic_obce(r[2]), *body[r[0]], r[1], r[0]))
            obce[(r[3], r[2], r[4])].append((klic_obce(r[1]), *body[r[0]]))
    stredy = collections.defaultdict(list)
    for (kod, nazev, okres), b in obce.items():
        klic = klic_obce(nazev)
        stred = (okres, klic, round(sum(x[1] for x in b) / len(b), 5), round(sum(x[2] for x in b) / len(b), 5), nazev,
                 f"obec:{kod}")
        stredy[klic].append(stred)
        if klic not in {x[0] for x in b}:
            casti[klic].append(stred)
    okresy = {k: {p[0] for p in v} for k, v in casti.items()}
    return casti, stredy, okresy


def nacti_fary():
    """{klíč farnosti: bod farního kostela} z ciselniky/fary.tsv; pro fary, jejichž zápisy obec neuvádějí a jejichž
    obec je velká (pražské Nové Město má čtyři fary)."""
    return {klic_fary(r[0]): (r[1], obec_fary(r[0]), float(r[2]), float(r[3]), r[0], "")
            for r in read_tsv(FARY) if len(r) >= 4}


def nacti_mista():
    """{(fara, obec): řádek} z ciselniky/mista.tsv: kam patří jméno obce, jak ho píšou zápisy jedné fary (tabulku
    vyrábí a doplňuje tools/mista.py)."""
    if not MISTA.exists():
        return {}
    with open(MISTA, encoding="utf-8", newline="") as f:
        return {(r["fara"], r["obec"]): r for r in csv.DictReader(f, delimiter="\t")}


# Části názvu knihy, které nejsou jménem fary: signatura AHMP („UH N10“, „ŽKR Z19“), inventární číslo, druh zápisů
# s lety („N 1784–1813“, „N+O+Z 1735–1747“, „Zi“).
SIGNATURA = re.compile(r"^(?:[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]{2,5}\s+[NOZ]{1,3}\s?\d+\w*|(?:\w+\s+)?inv\..*)$")
DRUH = r"[NOZD]{1,3}i?(?:\s*[+/]\s*[NOZD]{1,3}i?)*"
DRUH_ZAPISU = re.compile(rf"^{DRUH}(?:\s+\d{{4}}.*)?$")
ZKRATKA_ARCHIVU = re.compile(r"[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]{2,6}")  # „MZA, Batelov, pozemková kniha …“
PATRON = re.compile(r"^(?:kostel\s+|chrám\s+)?(?:sv\.|svat[éáýí]|Všech svatých|Nanebevzetí|Neposkvrněn|Narození P|Panny Marie"
                    r"|P\. Marie|Nejsvětější)")


def _casti(text):
    """Části textu oddělené čárkou mimo závorky."""
    casti, hloubka, zacatek = [], 0, 0
    for i, c in enumerate(text):
        hloubka += (c == "(") - (c == ")")
        if c == "," and hloubka <= 0:
            casti.append(text[zacatek:i].strip())
            zacatek = i + 1
    return [c for c in casti + [text[zacatek:].strip()] if c]


def _bez_zavorek(text):
    return re.sub(r"\s*\([^)]*(?:\)|$)", "", text).strip()


def _patron(text):
    """Světec z textu, který jím začíná („kostel sv. Mikuláše“ → „sv. Mikuláše“), jinak prázdné."""
    t = _bez_zavorek(text)
    return re.sub(r"^(?:kostel|chrám)\s+", "", t) if PATRON.match(t) else ""


def _misto_fary(cast):
    """Obec fary z části názvu knihy: bez závorky, druhu zápisů, let a čísla knihy („Albrechtice nad Vltavou 5
    1801-1839“ → „Albrechtice nad Vltavou“); za pomlčkou zůstane světec („Uhříněves – Všech svatých“) nebo co fara je."""
    obec, _, za = _bez_zavorek(cast).partition(" – ")
    t = re.sub(r"^(?:kontrolní\s+)?matrika(?:\s+(?:narozených|oddaných|zemřelých))?\s+(?:židovské obce\s+)?", "",
               obec, flags=re.I)
    if t != obec:
        za = ""  # „matrika narozených Zbečno – Račice“: za pomlčkou je ves farnosti
    if m := re.match(r"(?:(římskokatolick\w*\s+)|(evang\w*\.?\s+))?(?:(?:fara|farní úřad|FÚ)\s+)?(?:[ah]\.\s*v\.\s+)?"
                     r"(.+)$", t, re.I):
        if m[2]:
            t, za = m[3], "evangelická fara"  # „evang. Pozděchov“ je jiná fara než katolická „fara Pozděchov“
        elif m[3] != t:
            t = m[3]  # „římskokatolická fara Buchlovice“, „FÚ Kolín“
    t = re.sub(rf"^{DRUH}(?:\s*\+\s*rejstřík)?\s+", "", t)
    t = re.sub(rf"\s+{DRUH}(?:\s*\d.*|\s+sign\..*)?$", "", t)
    t = re.sub(r"\s+\d{4}\s*[-–]\s*\d{4}$", "", t)
    t = re.sub(r"\s+\d+[A-Z]?$", "", t).strip()
    # „Chroustovice + filiální obvod Radhošť“, „Přepychy: Bolehošť“, „Břeclav a Stará Břeclav“, „Bzenec index“
    t = re.split(r"\s*[:+]\s*|\s+a\s+(?=[A-ZÁČĎÉÍŘŠŤÚŽ])", t)[0]
    t = re.sub(r"\s+(?:index|rejstřík)$", "", t, flags=re.I)
    if DRUH_ZAPISU.match(t) or not re.search(r"[^\W\d_]", t):
        return ""
    if _patron(za):
        return f"{t} – {_patron(za)}"
    # Za pomlčkou zůstane, co fara je („Praha VIII – civilní matriční úřad“), ne druh zápisů s lety nebo knihy.
    jine = r"(?:narozen|oddan|zemřel|křt|sňat|pohřb|kniha|rejstřík|pozemk)"
    return f"{t} – {za}" if za and not re.match(jine, za, re.I) and not re.search(r"\d", za) else t


def nazev_fary(text):
    """Jméno fary z názvu knihy nebo farnosti: první část, která není signatura ani druh zápisů, se světcem z další
    části („Žižkov, sv. Roch, ŽKR Z19 (1912–1916)“ → „Žižkov – sv. Roch“); jinak z obsahu závorky („inv. č. 17
    (Batelov, O 1788–1846)“ → „Batelov“). Prázdné, když nic takového text nemá."""
    casti = _casti(text)
    for j, cast in enumerate(casti):
        holy = _bez_zavorek(cast)
        if SIGNATURA.match(holy) and (m := re.search(r"\(([^)]*)\)", cast)):
            return nazev_fary(m[1])  # „inv. č. 873 (Kostelec nad Černými Lesy, NOZ 1896–1943)“
        if (not holy or SIGNATURA.match(holy) or DRUH_ZAPISU.match(holy) or ZKRATKA_ARCHIVU.fullmatch(holy)
                or not (misto := _misto_fary(cast))):
            continue
        if " – " not in misto and j + 1 < len(casti) and _patron(casti[j + 1]):
            misto += " – " + _patron(casti[j + 1])
        return misto
    for cast in casti:
        if m := re.search(r"\(([^)]*)\)", cast):
            return nazev_fary(m[1])
    return ""


def obec_fary(jmeno):
    """Klíč obce fary („Žižkov – sv. Roch“ → „zizkov“)."""
    return klic_obce(jmeno.partition(" – ")[0])


def klic_fary(jmeno):
    """Klíč fary z jejího jména: klíč obce, u fary se světcem i první čtyři písmena jeho jména, aby se pády nerozešly
    („Žižkov – sv. Roch“ i „Žižkov – sv. Rocha“ → „zizkov-sv-roch“, „Uhříněves – Všech svatých“ → „uhrineves-vsec“)."""
    obec, _, za = jmeno.partition(" – ")
    if not (patron := _patron(za)):
        return klic_obce(jmeno)
    slova = klic_obce(patron).split("-")
    kmen = f"sv-{slova[1][:4]}" if slova[0].startswith("sv") and len(slova) > 1 else slova[0][:4]
    return f"{klic_obce(obec)}-{kmen}"


def fara_knihy(archiv, d, meta):
    """(fara, jak ji odvozuje převod do Mapy matrik, nebo None; jméno fary pro mapu čtení, nebo ""). Bez farnosti
    v kniha.yaml se jméno bere z názvu knihy, když z něj vychází i převod do Mapy matrik: název nese i světce, který
    rozliší fary jedné obce (Žižkov, sv. Roch / sv. Prokop)."""
    fara = (kniha_mapy(archiv, d, meta) or (None,) * 4)[3]
    farnost, nazev = str(meta.get("farnost") or ""), str(meta.get("nazev") or "")
    text = farnost or (nazev if fara and nazev.startswith(fara) else fara or "")
    jmeno = nazev_fary(text) or re.split(r"[,(]", fara or farnost)[0].strip()
    # Židovská obec, evangelická fara a civilní matrika mají jméno odlišné od katolické fary téže obce, aby se jejich
    # knihy a řádky fary.tsv nepletly („Kolín – židovská obec“, „Pozděchov – evangelická fara“).
    if zidovska_matrika(archiv, d, meta):
        obec = OBEC_DRUHU.sub("", jmeno or nazev_fary(nazev))
        return fara, f"{obec} – židovská obec" if obec else ""
    if jmeno and EVANGELICKA.search(farnost or nazev) and not KATOLICKA.search(farnost or nazev):
        return fara, f"{OBEC_DRUHU.sub('', jmeno)} – evangelická fara"
    if jmeno and "civilní" in (farnost or nazev) and "civilní" not in jmeno:
        return fara, f"{jmeno} – civilní matrika"
    return fara, jmeno


EVANGELICKA = re.compile(r"\bevang|helvet|augšpur|\b[ah]\.\s?v\.|-ev\b", re.I)
KATOLICKA = re.compile(r"římskokatol|ř\.-kat", re.I)
OBEC_DRUHU = re.compile(r"^evang\w*\.?\s+|\s*\(evang[^)]*\)|-ev$|\s+–\s+(?:evangelická fara|židovská obec)$", re.I)
ZAYT_MATRIKY = ("n", "o", "z", "no", "nz", "oz", "noz")


def zidovska_matrika(archiv, d, meta):
    """Matrika židovské obce: zayt.org (bez knih familiantů), Národní archiv (HBMa, „inv. č.“), nebo farnost
    „… – židovská obec“ v kniha.yaml."""
    if "židovská obec" in str(meta.get("farnost") or ""):
        return True
    if archiv == "zayt":
        return d.name.split("-")[0] in ZAYT_MATRIKY
    return (archiv == "nacr" and "inv. č." in str(meta.get("nazev") or "")
            and str(meta.get("druh") or "matrika") == "matrika")


def vzdalenost(a, b):
    """Přibližná vzdálenost dvou bodů (okres, klíč, lat, lon, název) v km; pro Česko stačí rovinný odhad."""
    return math.hypot((a[2] - b[2]) * 111.2, (a[3] - b[3]) * 71.5)


def poloha(klic, vaha, polohy, blizko=None, obce_knihy=(), oblast=None):
    """Bod obce nebo fary, nebo None. Místo se bere jen v okrese, který mu určí ostatní obce knihy (okres_obce):
    stejný název jinde v republice by tečku zanesl daleko od knihy. Jinak „obec-část“ (Praha-Nové Město), kde název
    sám určuje obec, a celá obec v okrese knihy (bez okresů knihy jen jednoznačná v republice). Název, který nesedí
    celý, se zkracuje zprava („Praha Nové Město – sv. Jindřich“ → Praha-Nové Město). Víc stejnojmenných míst rozhodne
    obec, kterou kniha zmiňuje (obce_knihy), pak blízkost k faře (blizko: Polom u Sedloňova, ne obec Polom 31 km
    daleko) a nakonec hlavní část obce téhož jména. Kniha jedné obce s víceznačným jménem, kterou nerozhodne ani váha
    archivu (Novosedly v MZA), dostane místo nejbližší ke středu oblasti archivu (oblast), když je do 100 km a aspoň
    o polovinu bližší než ostatní; co rozhodnout nejde, nemá bod."""
    casti, obce, okresy_mist = polohy
    hlavni = max(vaha, key=vaha.get) if vaha else None

    def vyber(kandidati, k):
        if len(kandidati) > 1 and obce_knihy:
            # Obec, pod kterou místo patří a kterou kniha zmiňuje jinde (Domašín pod Dobruškou); jméno místa samo
            # v obcích knihy je vždy, to nerozhoduje.
            kandidati = [p for p in kandidati if p[1] != k and p[1] in obce_knihy] or kandidati
        if len(kandidati) > 1 and blizko:
            kandidati = [min(kandidati, key=lambda p: vzdalenost(p, blizko))]
        if len(kandidati) > 1:
            kandidati = [p for p in kandidati if p[1] == k] or kandidati
        return kandidati[0] if len(kandidati) == 1 else None

    slova = klic.split("-")
    for n in range(len(slova), 0, -1):
        k = "-".join(slova[:n])
        okres = okres_obce(k, vaha, okresy_mist)
        if okres and (bod := vyber([p for p in casti.get(k, ()) if p[0] == okres], k)):
            return bod
        if n == len(slova) > 1 and len(jedine := casti.get(k) or obce.get(k, ())) == 1:
            # Víceslovné jméno, které je v republice jediné (Rychnov nad Kněžnou), platí i mimo okresy knihy: zkrácené
            # by našlo stejnojmennou ves v okrese knihy (Rychnov u Chrudimi).
            return jedine[0]
        for j in range(1, n):
            obec, cast = "-".join(slova[:j]), "-".join(slova[j:n])
            if bod := vyber([p for p in casti.get(cast, ()) if p[1] == obec], cast):
                return bod
        okres_obce_knihy = okres or hlavni
        if bod := vyber([p for p in obce.get(k, ()) if not okres_obce_knihy or p[0] == okres_obce_knihy], k):
            return bod
    if oblast and (kandidati := sorted(casti.get(klic, ()), key=lambda p: vzdalenost(p, oblast))):
        prvni = vzdalenost(kandidati[0], oblast)
        if prvni < 100 and (len(kandidati) == 1 or vzdalenost(kandidati[1], oblast) > 1.5 * prvni):
            return kandidati[0]
    return None


def sjednot_fary(knihy, ruian):
    """Knihy [(id, archiv, jméno fary, klíče obcí)] se zkráceným jménem fary („Deštné“) pod jediné delší jméno fary
    téhož archivu („Deštné v Orlických horách“), když spolu sdílejí jinou obec z RÚIAN než farní: stejnojmenné fary
    na různých místech (Doudleby a Doudleby nad Orlicí) nesdílejí nic."""
    obce = collections.defaultdict(set)
    for _, archiv, jmeno, klice in knihy:
        if jmeno:
            obce[(archiv, jmeno)] |= {k for k in klice if k in ruian}
    plne = {}
    for (archiv, jmeno), klice in obce.items():
        klic = klic_fary(jmeno)
        delsi = [j for a, j in obce if a == archiv and " – " not in j and klic_fary(j).startswith(klic + "-")]
        if len(delsi) == 1 and (klice & obce[(archiv, delsi[0])]) - {klic, klic_fary(delsi[0])}:
            plne[(archiv, jmeno)] = delsi[0]
    return [(kniha, archiv, plne.get((archiv, jmeno), jmeno), klice) for kniha, archiv, jmeno, klice in knihy]


class Umisteni:
    """Body obcí a far pro mapu. Přednost má tabulka míst (ciselniky/mista.tsv; stav „fara“ = zápis patří k faře,
    místo se nedá určit), jinak odhad: poloha() s váhou okresů fary a archivu, blízkostí k faře a středem oblasti
    archivu. Řádek tabulky se týká fary (archiv/klíč fary), u knihy bez fary knihy (archiv/kniha)."""

    def __init__(self, knihy, ruian, polohy, fary_body, mista):
        """knihy: [(id knihy, archiv, jméno fary nebo "", klíče obcí knihy)]."""
        knihy = sjednot_fary(knihy, ruian)
        self.knihy, self.ruian, self.polohy, self.fary_body, self.mista = knihy, ruian, polohy, fary_body, mista
        # Okres obce se řídí obcemi všech knih fary (kniha může mít jedinou obec fary, která leží za hranicí okresu).
        self.obce_farnosti = collections.defaultdict(set)
        for _, archiv, jmeno, klice in knihy:
            if jmeno:
                self.obce_farnosti[(archiv, klic_fary(jmeno))] |= klice
        self.podil_archivu = collections.defaultdict(collections.Counter)
        for _, archiv, _, klice in knihy:
            # Jen jednoznačná jména: víceznačné by váhu archivu rozlilo po celé republice.
            self.podil_archivu[archiv].update(next(iter(ruian[k])) for k in klice if len(ruian.get(k, ())) == 1)
        for vahy in self.podil_archivu.values():
            soucet = sum(vahy.values())
            for okres in vahy:
                vahy[okres] *= VAHA_ARCHIVU / soucet
        # Střed oblasti archivu podle okresů jeho knih; archiv s knihami z celé republiky (FamilySearch, židovské
        # matriky) střed nemá, protože by nic neříkal.
        okresy_body = collections.defaultdict(list)
        for mista_jmena in polohy[0].values():
            for b in mista_jmena:
                okresy_body[b[0]].append(b)
        stredy_okresu = {o: (o, "", sum(b[2] for b in v) / len(v), sum(b[3] for b in v) / len(v), o)
                         for o, v in okresy_body.items()}
        self.stred_archivu = {}
        for archiv, vahy in self.podil_archivu.items():
            vahy_okresu = {o: v for o, v in vahy.items() if o in stredy_okresu}
            soucet = sum(vahy_okresu.values())
            if not soucet:
                continue
            stred = ("", "", sum(stredy_okresu[o][2] * v for o, v in vahy_okresu.items()) / soucet,
                     sum(stredy_okresu[o][3] * v for o, v in vahy_okresu.items()) / soucet, archiv)
            if sum(vzdalenost(stredy_okresu[o], stred) * v for o, v in vahy_okresu.items()) / soucet < ROZPTYL_OBLASTI:
                self.stred_archivu[archiv] = stred
        self._kontext = {}

    def kontext(self, i):
        """Údaje knihy i pro umísťování: fara (klíč tabulky), farnost (klíč fary), obec a jméno fary, váha okresů
        (vaha jen fary, vaha_mapy i archivu), oblast archivu a bod fary."""
        if i not in self._kontext:
            kniha, archiv, jmeno, klice = self.knihy[i]
            farnost, obec = (klic_fary(jmeno), obec_fary(jmeno)) if jmeno else ("", "")
            vaha = vaha_okresu(self.obce_farnosti[(archiv, farnost)] if farnost else klice, self.ruian)
            vaha_mapy = vaha + self.podil_archivu[archiv]
            oblast = self.stred_archivu.get(archiv)
            bod_fary = None
            if farnost:
                bod_fary = (self.fary_body.get(farnost) or poloha(farnost, vaha_mapy, self.polohy, None, klice, oblast)
                            or poloha(obec, vaha_mapy, self.polohy, None, klice, oblast))
            self._kontext[i] = {"fara": f"{archiv}/{farnost}" if farnost else kniha, "farnost": farnost,
                                "obec_fary": obec, "jmeno_fary": jmeno, "vaha": vaha, "vaha_mapy": vaha_mapy,
                                "oblast": oblast, "bod_fary": bod_fary, "klice": klice, "body": {}}
        return self._kontext[i]

    def obec(self, i, klic):
        """(bod obce, odkud je), nebo (None, proč není): bod se pak bere u fary jako přibližný."""
        k = self.kontext(i)
        if klic not in k["body"]:
            radek = self.mista.get((k["fara"], klic))
            if radek and radek["stav"] == "fara":
                k["body"][klic] = None, "tabulka: k faře"
            elif radek and radek["lat"] and radek["lon"]:
                k["body"][klic] = ((radek["okres"], klic, float(radek["lat"]), float(radek["lon"]),
                                    radek["nazev"] or radek["napsano"], radek["misto"]), "tabulka")
            else:
                k["body"][klic] = self.odhad(k, klic)
        return k["body"][klic]

    def odhad(self, k, klic):
        bod_fary, obec = k["bod_fary"], k["obec_fary"]
        slova, slova_obce = klic.split("-"), obec.split("-")
        if (bod_fary and slova[0] == slova_obce[0] and len(slova) <= len(slova_obce)
                and all(b.startswith(a) for a, b in zip(slova[1:], slova_obce[1:]))):
            # Zkrácené jméno farní obce („Deštné“ u fary Deštné v Orlických horách, „Rychnov n. Kn.“) je fara sama.
            return bod_fary, "farní obec"
        bod = poloha(klic, k["vaha_mapy"], self.polohy, bod_fary, k["klice"], k["oblast"])
        if bod and bod_fary and vzdalenost(bod, bod_fary) > DALEKO_OD_FARY:
            # Místo daleko od fary je spíš stejnojmenná ves jinde než skutečné místo zápisu (zaniklé Záhořice
            # u Kasejovic nejsou v RÚIAN, Záhořice u Žlutic ano); zápis půjde přibližně k faře.
            return None, f"daleko od fary ({round(vzdalenost(bod, bod_fary))} km)"
        return (bod, "odhad") if bod else (None, "nenalezeno")


def model_cteni(cetl):
    """Index do MODELY podle prvního modelu v cetl; produkt bez id modelu (ChatGPT, Copilot) je jiný model."""
    m = MODEL_EFFORT.search(cetl)
    if not m:
        return 2 if PRODUKT.search(cetl) else 3
    nazev = m[0].lower()
    return 0 if "opus" in nazev else 1 if "sonnet" in nazev else 2


class Mapa:
    """Počty zápisů po bodech mapy. Bod je část obce z RÚIAN; zápis bez dohledatelné obce jde na bod fary knihy
    s příznakem přibližné polohy. Bod fary, který je zároveň bodem obce, je jeden bod: na mapě by se dva kruhy
    překryly a horní by skryl spodní. Skupina = (čtenář, model, typ, desetiletí, přibližně): stránka z nich filtruje
    a barví."""

    def __init__(self):
        self.ctenari = collections.Counter()
        self.body = {}  # (lat, lon) -> {"bod": …, "nazvy": set, "radky": {řádek: skupina}, "skupiny": Counter}
        self.pero = {}  # (lat, lon) -> {"bod": …, "knihy": […]}
        self.bez_polohy = 0

    def zapis(self, bod, priblizne, nazev, r, radek):
        if not bod:
            self.bez_polohy += 1
            return
        ctenar = kdo_cetl(r[7]) or SPRAVCE
        b = self.body.setdefault((bod[2], bod[3]), {"bod": bod, "nazvy": set(), "radky": {},
                                                    "skupiny": collections.Counter()})
        if nazev:
            b["nazvy"].add(nazev)
        if radek in b["radky"]:
            return
        self.ctenari[ctenar] += 1
        rok_zapisu = re.search(r"(?<!\d)(1[4-9]\d\d)(?!\d)", r[1])
        dekada = int(rok_zapisu[1]) // 10 * 10 if rok_zapisu else 0
        typ = r[2] if r[2] in ("N", "O", "Z", "P", "S", "K") else "J"
        skupina = (ctenar, model_cteni(r[7]), typ, dekada, int(priblizne))
        b["skupiny"][skupina] += 1
        b["radky"][radek] = skupina

    def kniha_pero(self, bod, kniha):
        if bod and kniha["ocr_radku"]:
            hlavni = kniha["ocr_cteni"][0] if kniha["ocr_cteni"] else {}
            self.pero.setdefault((bod[2], bod[3]), {"bod": bod, "knihy": []})["knihy"].append(
                [kniha["id"], kniha["nazev"], kniha["ocr_stran"], kniha["ocr_radku_pokryti"], kniha["opravy"],
                 ", ".join(dict.fromkeys(c["nastroj"] for c in kniha["ocr_cteni"])), int(bool(hlavni.get("doladeno")))])

    def json(self):
        """{ctenari: [jméno] od nejvíc zápisů, modely, body: [{lat, lon, nazev, okres, nazvy, pribl?, g: [[čtenář,
        model, typ, desetiletí, počet, přibližně]], r: [řádek precteno.json.gz], rg: [skupina řádku v g]}], pero: [{lat,
        lon, nazev, okres, knihy: [[id, název, stran, řádků (každá strana jednou), oprav, nástroje, doladěno]]}],
        bez_polohy}. pribl = počet zápisů bodu
        s přibližnou polohou. Skupinu řádku potřebuje stránka, když zápisy filtruje podle jejich textu (příjmení)."""
        ctenari = [c for c, _ in self.ctenari.most_common()]
        poradi = {c: i for i, c in enumerate(ctenari)}
        body = []
        for (lat, lon), b in self.body.items():
            skupiny = sorted(b["skupiny"].items())
            cislo = {s: i for i, (s, _) in enumerate(skupiny)}
            radky = sorted(b["radky"].items())
            bod = {"lat": lat, "lon": lon, "nazev": b["bod"][4], "okres": b["bod"][0], "nazvy": sorted(b["nazvy"])[:8],
                   "g": [[poradi[c], m, t, d, n, p] for (c, m, t, d, p), n in skupiny],
                   "r": [r for r, _ in radky], "rg": [cislo[s] for _, s in radky]}
            if priblizne := sum(n for s, n in skupiny if s[4]):
                bod["pribl"] = priblizne
            body.append(bod)
        pero = [{"lat": lat, "lon": lon, "nazev": p["bod"][4], "okres": p["bod"][0], "knihy": p["knihy"]}
                for (lat, lon), p in self.pero.items()]
        return {"ctenari": ctenari, "modely": list(MODELY), "body": body, "pero": pero, "bez_polohy": self.bez_polohy}



# Order of machine readings without a measured accuracy: tuned model, base model, Transkribus, PERO, the rest.
PORADI_NASTROJU = {"pp6": 1, "pp6start": 2, "transkribus": 3, "pero": 4}
NAZVY_NASTROJU = {"pero": "PERO OCR", "pp6": "PP-OCRv6", "pp6start": "PP-OCRv6", "trocr": "TrOCR",
                  "transkribus": "Transkribus"}
# Where the statistics page links a kind of reading; a relative path is a file in the repository.
POPIS_DOLADENI = "docs/STROJOVE-CTENI.md#jak-funguje-doladěný-model"
ODKAZY_CTENI = {"PERO OCR": "https://pero-ocr.fit.vutbr.cz/", "Transkribus": "https://www.transkribus.org/",
                "PP-OCRv6 bez doladění": "https://zenodo.org/records/21788405",
                "TrOCR bez doladění": "https://huggingface.co/dh-unibe/trocr-kurrent",
                "PP-OCRv6 doladěný na ruku písaře": POPIS_DOLADENI, "TrOCR doladěný na ruku písaře": POPIS_DOLADENI}
RODINY_MODELU = (("opus", "Claude Opus"), ("sonnet", "Claude Sonnet"), ("fable", "Claude Fable"),
                 ("haiku", "Claude Haiku"))
PORADI_EFFORTU = ("low", "medium", "high", "xhigh", "max")


def mereni_cteni(d):
    """{soubor čtení: přesnost znaků v %} z doladeni.tsv: nejlepší pokus, který se zapsal."""
    out = {}
    if not (d / "doladeni.tsv").exists():
        return out
    with open(d / "doladeni.tsv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            try:
                presnost = float(r.get("doladeny") or "")
            except ValueError:
                continue
            soubor = r.get("cteni") or ""
            if r.get("vysledek") == "zapsáno" and soubor and presnost > out.get(soubor, -1):
                out[soubor] = presnost
    return out


def cteni(d, ocr):
    """Machine readings of the book for the viewer, best first: [{soubor, stranky, popis, nastroj, doladeno, presnost}].
    The best is the one with the highest measured accuracy (doladeni.tsv); unmeasured ones follow PORADI_NASTROJU,
    a newer reading before an older one."""
    mereni = mereni_cteni(d)
    out = []
    for p in d.glob("ocr-*.tsv"):
        suffix = p.stem.removeprefix("ocr-")
        rodina = suffix.split("-")[0]
        stranky = "stranky.tsv" if suffix == "pero" else f"stranky-{suffix}.tsv"
        info = [o for o in ocr if isinstance(o, dict) and o.get("soubor", "ocr-pero.tsv") == p.name]
        nazev = NAZVY_NASTROJU.get(rodina, rodina)
        model = ", ".join(dict.fromkeys(str(o.get("model", "")).removeprefix(nazev + " ") for o in info if o.get("model")))
        snimky = ", ".join(str(o["snimky"]) for o in info if o.get("snimky"))
        datum = max((str(o.get("datum", "")) for o in info), default="")
        presnost = mereni.get(p.name)
        doladeno = rodina in ("pp6", "trocr") and (presnost is not None or rodina == "pp6")
        if rodina == "pp6start":
            popis = f"{nazev} bez doladění"
        elif doladeno:
            popis = f"{nazev} doladěný na ruku písaře"
        else:
            popis = f"{nazev}{' – ' + model if model else ''}"
        popis += f"{f' · {presnost:.1f} % znaků'.replace('.', ',') if presnost is not None else ''}"
        popis += f"{' (sn. ' + snimky + ')' if snimky else ''}"
        druh = (f"{nazev} doladěný na ruku písaře" if doladeno
                else f"{nazev} bez doladění" if rodina in ("pp6start", "trocr") else nazev)
        klic = (0, -presnost) if presnost is not None else (1, PORADI_NASTROJU.get(rodina, 5))
        out.append((klic, datum, {"soubor": p.name, "stranky": stranky, "popis": popis, "nastroj": nazev,
                                  "druh": druh, "doladeno": doladeno,
                                  **({"presnost": presnost} if presnost is not None else {})}))
    out.sort(key=lambda x: x[2]["soubor"])
    out.sort(key=lambda x: x[1], reverse=True)
    out.sort(key=lambda x: x[0])
    return [x[2] for x in out]


def hlavni_cteni_stran(d, cteni_knihy):
    """{snímek: (druh čtení, řádků)} podle hlavního čtení strany: nejlepšího čtení, které stranu má."""
    strany = {}
    for c in reversed(cteni_knihy):
        for s in read_tsv(d / c["stranky"]):
            if s and len(s) > 4 and s[4].isdigit():
                strany[s[0]] = (c["druh"], int(s[4]))
    return strany


def model_a_effort(cetl):
    """(model, effort) zápisu pro statistiky: rodina modelu Claude nebo „jiný model“, bez modelu „očima“."""
    m = MODEL_EFFORT.search(cetl)
    if not m:
        return ("jiný model", "neuvedeno") if PRODUKT.search(cetl) else ("očima (bez modelu)", "")
    nazev = m[0].lower()
    return next((n for k, n in RODINY_MODELU if k in nazev), "jiný model"), m[1].lower()


def pismo_ruky(meta, ruka):
    """Písmo ruky podle pole `pismo` v kniha.yaml: text pro celou knihu, nebo slovník ruka → písmo."""
    p = meta.get("pismo")
    return str((p.get(ruka) if isinstance(p, dict) else p) or "")


def nazvy_jinych_cteni(text, ocr):
    """„pero 71.3; pero-czech 82.3“ z doladeni.tsv jako [[„PERO Kurrent (German, Czech)“, „71,3“], …]: klíč je
    čtení knihy (ocr-<klíč>.tsv) a jeho model z kniha.yaml; jiný text zůstane, jak je."""
    out = []
    for cast in filter(None, (c.strip() for c in str(text).split(";"))):
        klic, _, hodnota = cast.partition(" ")
        if re.fullmatch(r"[\d.,]+", klic) and not hodnota:
            # bez klíče: model doladěný na jiné knize (poznámka pokusu to vysvětluje)
            klic, hodnota = "jiný model", klic
        info = [o for o in ocr if isinstance(o, dict) and o.get("soubor", "ocr-pero.tsv") == f"ocr-{klic}.tsv"]
        nazev = klic
        if info:
            rodina = klic.split("-")[0]
            nazev = "PERO" if rodina == "pero" else NAZVY_NASTROJU.get(rodina, rodina)
            model = re.sub(r"\s*\(.*\)$", "", str(info[0].get("model") or "").removeprefix(NAZVY_NASTROJU.get(rodina, "") + " "))
            if model and len(model) <= 40:
                nazev += " " + model
        out.append([nazev, re.sub(r"(\d)\.(\d)", r"\1,\2", hodnota.strip())])
    return out


def model_doladeni(r):
    """Model, který se v pokusu doladil, když to není PP-OCRv6: TrOCR podle čtení, jiný start podle poznámky
    („start german_handwriting“)."""
    if str(r.get("cteni") or "").startswith("ocr-trocr"):
        return "TrOCR"
    m = re.search(r"\bstart ([A-Za-z][\w.-]*)", r.get("poznamka") or "")
    return m[1] if m and not m[1].lower().startswith(("pp", "lit")) else ""


def kratky_nazev(k):
    """Místo a signatura knihy do úzké tabulky: „Nový Hrádek NZO, sign. 117-1“."""
    if " – " in k["nazev"]:
        misto = re.sub(r"\s*\(.*$", "", re.split(r"\s+–\s+", k["nazev"])[-1])
    elif k["nazev"].startswith("Sbírka"):
        misto = re.sub(r"\s*\(.*$", "", k["farnost"])
    else:
        misto = k["nazev"]
    misto = misto.strip()[:40]
    if k.get("signatura") and k["signatura"] not in misto:
        return f"{misto}, sign. {k['signatura']}" if misto else f"sign. {k['signatura']}"
    return misto


def tyden(datum):
    """Pondělí týdne data YYYY-MM-DD."""
    den = dt.date.fromisoformat(datum)
    return (den - dt.timedelta(days=den.weekday())).isoformat()


def statistiky(knihy, precteno, vyklad):
    """Data stránky statistik (#statistiky): knihy, zápisy, kdo četl, strojové čtení součtem i pokrytím, pokusy
    o doladění, přispěvatelé a přírůstek po týdnech. Počty z GitHubu doplní tools/cteni_issue.py web."""
    datum = re.compile(r"\d{4}-\d{2}-\d{2}")
    kdo, modely, typy, stoleti = (collections.Counter() for _ in range(4))
    efforty = collections.defaultdict(collections.Counter)
    prispevatele = collections.defaultdict(lambda: [0, 0])
    tydny = collections.defaultdict(lambda: [0, 0])
    archivy = collections.defaultdict(lambda: [0, 0, 0])
    for r in precteno:
        cetl = r[8]
        jmeno = kdo_cetl(cetl)
        model = bool(MODEL_EFFORT.search(cetl) or PRODUKT.search(cetl))
        kdo["clovek_model" if jmeno and model else "clovek" if jmeno else "model_spravce" if model else "spravce"] += 1
        modely[MODELY[model_cteni(cetl)]] += 1
        model, effort = model_a_effort(cetl)
        efforty[model][effort] += 1
        typy[r[3] if r[3] in ("N", "O", "Z", "P", "S", "K") else "J"] += 1
        rok = re.search(r"(?<!\d)(1[4-9]\d\d)(?!\d)", r[2])
        stoleti[int(rok[1]) // 100 + 1 if rok else 0] += 1
        prispevatele[jmeno or SPRAVCE][0] += 1
        if m := datum.search(cetl):
            tydny[tyden(m[0])][0] += 1
    nastroje = collections.defaultdict(lambda: [0, set(), 0, 0])  # čtení, knihy, strany, řádky
    hlavni = collections.defaultdict(lambda: [0, 0])
    doladeni, rukou = [], set()
    for k in knihy:
        d = REPO / "knihy" / k["id"]
        a = archivy[k["archiv_nazev"]]
        a[0] += 1
        a[1] += k["precteno"]
        a[2] += k["ocr_stran"]
        for c in k["ocr_cteni"]:
            n = nastroje[c["druh"]]
            n[0] += 1
            n[1].add(k["id"])
            for s in read_tsv(d / c["stranky"]):
                if s and len(s) > 4 and s[4].isdigit():
                    n[2] += 1
                    n[3] += int(s[4])
        for nastroj, radku in hlavni_cteni_stran(d, k["ocr_cteni"]).values():
            hlavni[nastroj][0] += 1
            hlavni[nastroj][1] += radku
        prepisy = d / "prepisy-radku.tsv"
        if prepisy.exists():
            with open(prepisy, encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    prepsal = r.get("prepsal") or ""
                    prispevatele[kdo_cetl(prepsal) or SPRAVCE][1] += 1
                    rukou.add((k["id"], r.get("ruka") or ""))
                    if m := datum.search(prepsal):
                        tydny[tyden(m[0])][1] += 1
        if (d / "doladeni.tsv").exists():
            meta = yaml.safe_load((d / "kniha.yaml").read_text(encoding="utf-8")) or {}
            ocr = meta.get("ocr") or []
            ocr = [ocr] if isinstance(ocr, dict) else ocr
            with open(d / "doladeni.tsv", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    doladeni.append({
                        **{x: r.get(x) or "" for x in ("datum", "ruka", "trenink", "kontrola", "doladeny", "startovni",
                                                      "tuzka", "naskok", "vysledek", "cteni", "start", "prepsal",
                                                      "poznamka")},
                        "jina_cteni": nazvy_jinych_cteni(r.get("jina_cteni") or "", ocr),
                        "model": model_doladeni(r), "pismo": pismo_ruky(meta, r.get("ruka") or ""),
                        "kniha": k["id"], "nazev": kratky_nazev(k)})
    s_cteni = [k for k in knihy if k["ocr_cteni"]]
    return {
        "knihy": {"celkem": len(knihy), "s_zapisy": sum(1 for k in knihy if k["precteno"]),
                  "se_strojovym": len(s_cteni), "s_doladenym": sum(1 for k in s_cteni if any(c["doladeno"] for c in k["ocr_cteni"])),
                  "jinde": sum(1 for k in knihy if k.get("indexovano"))},
        "archivy": sorted(([n, *v] for n, v in archivy.items()), key=lambda x: (-x[2], -x[1], x[0])),
        "zapisy": {"celkem": len(precteno), "typy": dict(typy.most_common()),
                   "stoleti": sorted(stoleti.items()), "kdo": dict(kdo), "modely": dict(modely.most_common()),
                   "efforty": [x for x in (*PORADI_EFFORTU, *sorted({e for c in efforty.values() for e in c}
                                                                     - {*PORADI_EFFORTU, "neuvedeno", ""}), "neuvedeno")
                               if any(x in c for c in efforty.values())],
                   "modely_effort": sorted(([m, dict(c)] for m, c in efforty.items()),
                                           key=lambda x: (x[0] in ("jiný model", "očima (bez modelu)"),
                                                          -sum(x[1].values()))),
                   "shod": sum(1 for r in precteno if len(r) > 10 and r[10] == "shoda"),
                   "rozporu": sum(1 for r in precteno if len(r) > 10 and r[10] == "rozpor")},
        "vykladu": len(vyklad), "oprav": sum(k["opravy"] for k in knihy),
        "prepsanych_radku": sum(v[1] for v in prispevatele.values()), "rukou": len(rukou),
        "strojove": {
            "cteni": sorted(([n, v[0], len(v[1]), v[2], v[3]] for n, v in nastroje.items()), key=lambda x: -x[3]),
            "pokryti": {"knih": len(s_cteni), "stran": sum(v[0] for v in hlavni.values()),
                        "radku": sum(v[1] for v in hlavni.values()),
                        "hlavni": sorted(([n, *v] for n, v in hlavni.items()), key=lambda x: -x[1])}},
        "doladeni": sorted(doladeni, key=lambda r: (r["datum"], r["kniha"], r["ruka"]), reverse=True),
        "odkazy_cteni": ODKAZY_CTENI,
        "prispevatele": sorted(([n, *v] for n, v in prispevatele.items()), key=lambda x: (-x[1] - x[2], x[0])),
        "tydny": sorted([t, *v] for t, v in tydny.items()),
    }


CAST_ZAPISU = 5000  # zápisů v jednom souboru data/precteno/<n>.json.gz
STRANKY = ("index.html", "en.html")  # stránky ve web/ s místem pro data z uvod()
UVOD = "/*UVOD*/{}"  # to místo


def uvod(knihy, precteno, prispevatelu, verze):
    """Data první obrazovky, která jsou přímo v index.html, aby se ukázala bez čekání na další soubory: počty, kniha
    na ukázku strojového textu (doladěný model, nejvíc stran) a verze dat do adres souborů."""
    doladene = [k for k in knihy if any(c["doladeno"] for c in k["ocr_cteni"])]
    priklad = max(doladene, key=lambda k: k["ocr_stran"], default=None)
    return {"verze": verze, "cast": CAST_ZAPISU, "knih": len(knihy), "zapisu": len(precteno), "prispevatelu": prispevatelu,
            "ocr_knih": sum(1 for k in knihy if k["ocr_stran"]), "ocr_stran": sum(k["ocr_stran"] for k in knihy),
            "ocr_radku": sum(k["ocr_radku_pokryti"] for k in knihy),
            "priklad": priklad and {"id": priklad["id"], "nazev": priklad["nazev"]}}


def stranka(html, data):
    """Stránka z web/ s daty z uvod(); „<“ v datech nesmí ukončit skript stránky."""
    if html.count(UVOD) != 1:
        raise ValueError(f"stránka musí mít právě jedno místo {UVOD}")
    return html.replace(UVOD, json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))


def zabal(cesta, obsah):
    """Zapíše bajty zabalené gzipem do <cesta>.gz; bez času v hlavičce, aby stejná data dala stejný soubor."""
    cesta.with_name(cesta.name + ".gz").write_bytes(gzip.compress(obsah, 6, mtime=0))


def kopie_knih(zdroj, cil):
    """Složky knih pro web: bez precteno.tsv (zápisy jsou v data/) a se strojovým textem zabaleným (ocr-*.tsv.gz)."""
    shutil.copytree(zdroj, cil, ignore=shutil.ignore_patterns("testy", "precteno.tsv", "ocr-*.tsv"))
    for ocr in zdroj.glob("*/*/ocr-*.tsv"):
        slozka = cil / ocr.parent.relative_to(zdroj)
        if slozka.is_dir():
            zabal(slozka / ocr.name, ocr.read_bytes())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(REPO / "_site"))
    args = parser.parse_args()
    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)

    ruian = nacti_ruian()
    polohy, fary_body, mapa = nacti_polohy(), nacti_fary(), Mapa()
    knihy, precteno, vyklad = [], [], []
    # file key -> {"nazvy": set, "okresy": set, "precteno": [(book index, row, stav, readers)], "vyklad": [(book, row)]}
    obce = {}

    def obec(klic):
        return obce.setdefault(klic, {"nazvy": set(), "okresy": set(), "precteno": [], "vyklad": []})

    cteni_knih = []  # (book index, rows, their states, interpretations, parish, village keys of the book)
    zacatky = []  # index of each book's first row in precteno (map points list their rows)
    fary = []  # parish of each book as the conversion to Mapa matrik derives it, or None
    for meta_path in sorted(REPO.glob("knihy/*/*/kniha.yaml")):
        d = meta_path.parent
        archiv, kniha = d.parent.name, d.name
        if archiv == "testy":
            continue
        meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
        i = len(knihy)
        rows = [(r + [""])[:9] for r in read_tsv(d / "precteno.tsv") if len(r) >= 8]
        stavy_knihy = stavy(rows)
        zacatky.append(len(precteno))
        for r, (st, n) in zip(rows, stavy_knihy):
            precteno.append([i] + r + ([st, n] if st else []))
        vyklady = [(r + [""])[:8] for r in read_tsv(d / "vyklad.tsv") if len(r) >= 7]
        vyklad += [[i] + r for r in vyklady]
        fara, jmeno_fary = fara_knihy(archiv, d, meta)
        fary.append(fara)
        cteni_knih.append((i, rows, stavy_knihy, vyklady, jmeno_fary, obce_knihy(meta, rows, fara)))
        rozpory = sum(st == "rozpor" for st, _ in stavy_knihy)
        stranky = [s for p in sorted(d.glob("stranky*.tsv")) for s in read_tsv(p)]
        ocr = meta.get("ocr") or []
        if isinstance(ocr, dict):
            ocr = [ocr]
        cteni_knihy = cteni(d, ocr)
        roky = [int(m) for r in rows for m in re.findall(r"(?<!\d)(1[4-9]\d\d)(?!\d)", r[1])]
        nazev_archivu, oblast = ARCHIVY.get(archiv, (archiv, "různé"))
        url = str(meta.get("url") or "")
        knihy.append({
            "id": f"{archiv}/{kniha}", "archiv": archiv, "archiv_nazev": nazev_archivu, "oblast": oblast, "kniha": kniha,
            "nazev": str(meta.get("nazev") or kniha), "farnost": str(meta.get("farnost") or ""),
            "druh": str(meta.get("druh") or "matrika"), "roky": str(meta.get("roky") or ""),
            "obsah": str(meta.get("obsah") or ""), "poznamka": str(meta.get("poznamka") or ""), "url": url,
            "mapa": str(meta.get("mapa") or ""), "url_snimku": url_snimku(archiv, kniha, url),
            "precteno": len(rows), "vyklad": sum(1 for v in vyklad if v[0] == i), "rozpory": rozpory,
            "ocr_stran": len({s[0] for s in stranky if s}), "ocr_radku": sum(int(s[4]) for s in stranky if len(s) > 4 and s[4].isdigit()),
            "ocr_radku_pokryti": sum(n for _, n in hlavni_cteni_stran(d, cteni_knihy).values()),
            "opravy": len(read_tsv(d / "opravy.tsv")),
            "ocr_cteni": cteni_knihy,
            "precteno_od": min(roky) if roky else None, "precteno_do": max(roky) if roky else None,
            **({"signatura": s} if (s := signatura(archiv, meta)) else {}),
            **({"indexovano": jinde} if (jinde := indexovano(meta)) else {}),
        })

    umisteni = Umisteni([(knihy[i]["id"], knihy[i]["archiv"], jmeno, klice) for i, *_, jmeno, klice in cteni_knih],
                        ruian, polohy, fary_body, nacti_mista())
    for i, rows, stavy_knihy, vyklady, _, klice in cteni_knih:
        kontext = umisteni.kontext(i)
        vaha, bod_fary = kontext["vaha"], kontext["bod_fary"]
        okresy = {}  # village key -> its district by this book
        mista = {}  # (snimek, datum) -> village files, to file an interpretation under its entry's villages
        body_knihy = collections.Counter()
        for j, (r, (st, n)) in enumerate(zip(rows, stavy_knihy)):
            radek = zacatky[i] + j
            obce_radku = obce_zapisu(r[3])
            for klic, nazev in obce_radku.items():
                if klic not in okresy:
                    okresy[klic] = okres_obce(klic, vaha, ruian)
                okres = okresy[klic]
                soubor = f"{klic}-{klic_obce(okres)}" if okres and len(ruian[klic]) > 1 else klic
                o = obec(soubor)
                o["nazvy"].add(nazev)
                if okres:
                    o["okresy"].add(okres)
                o["precteno"].append((i, r, st, n))
                mista.setdefault((r[0], r[1]), set()).add(soubor)
                bod = umisteni.obec(i, klic)[0]
                if bod:
                    body_knihy[bod] += 1
                mapa.zapis(bod or bod_fary, not bod, nazev, r, radek)
            if not obce_radku:
                mapa.zapis(bod_fary, True, "", r, radek)
        mapa.kniha_pero(bod_fary or (body_knihy.most_common(1)[0][0] if body_knihy else None), knihy[i])
        for r in vyklady:
            for soubor in sorted(mista.get((r[0], r[1]), ())):
                obec(soubor)["vyklad"].append((i, r))

    verze = hashlib.sha256()

    def dump(name, value, gz=False):
        obsah = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        verze.update(obsah)
        if gz:
            zabal(out / "data" / name, obsah)
        else:
            (out / "data" / name).write_bytes(obsah)

    dump("knihy.json", knihy)
    dump("precteno.json", precteno, gz=True)
    dump("vyklad.json", vyklad)
    (out / "data" / "precteno").mkdir()
    for od in range(0, len(precteno), CAST_ZAPISU):
        dump(f"precteno/{od // CAST_ZAPISU}.json", precteno[od:od + CAST_ZAPISU], gz=True)
    (out / "data" / "obce").mkdir()
    seznam = {}
    for klic in sorted(obce):
        o = obce[klic]
        nazvy = sorted(o["nazvy"])
        okres = {"okres": next(iter(o["okresy"]))} if len(o["okresy"]) == 1 else {}
        dump(f"obce/{klic}.json", {
            "obec": klic, **okres, "nazvy": nazvy,
            "knihy": {knihy[i]["id"]: {k: knihy[i][k] for k in KNIHA_OBCE if knihy[i][k]}
                      for i in sorted({x[0] for x in o["precteno"] + o["vyklad"]})},
            "precteno": [{"kniha": knihy[i]["id"], **{k: v for k, v in zip(SLOUPCE_PRECTENO, r) if v},
                          **({"stav": st, "ctenaru": n} if st else {})} for i, r, st, n in o["precteno"]],
            "vyklad": [{"kniha": knihy[i]["id"], **{k: v for k, v in zip(SLOUPCE_VYKLADU, r) if v}}
                       for i, r in o["vyklad"]],
        })
        # A file can still hold several villages of one name (a name without its district, an old spelling, a
        # hamlet): list where its entries come from, one item per archive and parish of the books (the parish without
        # its villages in parentheses, at most 60 characters; the full one is in the village's file).
        vyskyty = {}
        for i, *_ in o["precteno"]:
            k = knihy[i]
            farnost = re.sub(r"\s*\(.*$", "", k["farnost"]).strip() or fary[i] or k["nazev"]
            misto = (k["archiv"], farnost if len(farnost) <= 60 else farnost[:59].rstrip() + "…")
            v = vyskyty.setdefault(misto, {"archiv": misto[0], "farnost": misto[1], "knihy": set(), "zapisu": 0})
            v["knihy"].add(k["id"])
            v["zapisu"] += 1
        stavy_obce = collections.Counter(st for *_, st, _ in o["precteno"] if st)
        seznam[klic] = {**okres, "nazvy": nazvy, "zapisu": len(o["precteno"]), "vykladu": len(o["vyklad"]),
                        **{k: stavy_obce[s] for k, s in (("shod", "shoda"), ("rozporu", "rozpor")) if stavy_obce[s]}}
        # Where entries come from more than one parish, or RÚIAN knows the name in several districts and none was
        # chosen: there a mix-up is possible.
        if len(vyskyty) > 1 or (not okres and len(ruian.get(klic, ())) > 1):
            seznam[klic]["vyskyty"] = [{**v, "knihy": len(v["knihy"])}
                                       for v in sorted(vyskyty.values(), key=lambda v: (-v["zapisu"], v["farnost"]))]
    dump("obce.json", seznam)
    body = mapa.json()
    dump("mapa.json", body)
    stat, dnes = statistiky(knihy, precteno, vyklad), dt.date.today()
    zapisy_rikaji = statistiky_zapisu.souhrn(precteno, knihy, body["body"], set().union(*ruian.values()), dnes, SPRAVCE)
    dump("statistiky.json", {"datum": dnes.isoformat(), **stat, "zapisy_rikaji": zapisy_rikaji})
    data = uvod(knihy, precteno, len(stat["prispevatele"]), verze.hexdigest()[:12])
    for jmeno in STRANKY:
        (out / jmeno).write_text(stranka((REPO / "web" / jmeno).read_text(encoding="utf-8"), data), encoding="utf-8")
    kopie_knih(REPO / "knihy", out / "knihy")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    print(f"{out}: {len(knihy)} knih, {len(precteno)} přečtených zápisů, {len(vyklad)} výkladů, {len(obce)} obcí")


if __name__ == "__main__":
    main()
