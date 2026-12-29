"""Převod issue z formuláře „Nové čtení“ na data v knihy/ (pro workflow cteni-z-issue.yml).

    python -I tools/z_issue.py <událost issues (JSON)> <složka pro pr.md, titulek.txt a chyby.md>

Pole „Knihy a zápisy“: řádek s odkazem na knihu na portálu archivu (nebo <archiv>/<kniha> knihy, která v indexu
je), u nové knihy za odkazem název a roky; pod ním zápisy té knihy, sloupce oddělené tabulátorem: snimek, datum,
typ, obec, osoby, ostatni, jistota. Sloupec cetl je u všech zápisů text pole „Kdo a čím četl“, odkaz zůstává prázdný.
Pole „Prosba“ (jen z formuláře zápisu na webu) nese číslo prosby o přečtení; popis pull requestu ho uvede, aby po
sloučení workflow prosba-precteno.yml dal žadateli vědět.

Pole „Chyby písaře“ (jen z formulářů na webu, samotné nebo vedle pole „Knihy a zápisy“): řádek <archiv>/<kniha> a pod ním
řádky vyklad.tsv té knihy bez sloupce kdo: snimek, datum, udaj, napsano, spravne, doklady, jistota. Kniha z pole „Knihy
a zápisy“ tu smí být i jako davka/<n>, kde n je její pořadí v něm. Každý řádek musí projít kontrolou výkladů
z kontrola.py; popis pull requestu k němu vypíše, jak vykládaný zápis i doklady znějí.

Kniha se hledá nejdřív v indexu podle id v odkazu (docs/FORMAT.md, „Kniha podle id v adrese“); složku z id dostane
jen kniha, která v indexu ještě není.

Text issue je nedůvěryhodný: skript z něj jen zapisuje do knihy/<archiv>/<kniha>/ (složka vzniká z id v odkazu,
nikdy z volného textu) a co z něj vrací do komentářů, escapuje.
Návratový kód: 0 převedeno (pr.md, titulek.txt), 1 chyby ve formuláři (chyby.md), 2 issue není z formuláře, nic se nedělá.
"""
import html
import json
import re
import sys
from pathlib import Path

import yaml

# Běží s -I; id knih bere z kontrola.py ve vlastní složce, aby knihu poznal stejně jako kontrola.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tsv  # noqa: E402
from kontrola import (Hlaseni, id_knihy, klic_knihy, kontrola_vykladu, rozeber_doklady,  # noqa: E402
                      url_zaopava)
from vyklad import pridej  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KNIHY = ROOT / "knihy"
HLAVICKA = ["snimek", "datum", "typ", "obec", "osoby", "ostatni", "jistota", "cetl", "odkaz", "text"]
POLE_ZAPISY = "Knihy a zápisy"
POLE_VYKLAD = "Chyby písaře"
POLE_CETL = "Kdo a čím četl"
POLE_PROSBA = "Prosba"
MAX_ZAPISU = 10000
ZWSP = "\u200b"

# (archiv, vzor odkazu, složka z id, kanonická url z id). Id je celé id knihy na portálu; složka nové knihy se
# odvodí z id stejně jako u knih, které už v indexu jsou.
# Za adresou smí stát název knihy i interpunkce; id knihy ale nesmí být jen začátek delšího slova.
PORTALY = [
    ("soapraha", re.compile(r"ebadatelna\.soapraha\.cz/(?:d/|pages/MatrikaPage/matrikaId/)(\d+)"),
     lambda i: i, "https://ebadatelna.soapraha.cz/pages/MatrikaPage/matrikaId/{}"),
    ("mza", re.compile(r"mza\.cz/actapublica/matrika/detail/(\d+)"),
     lambda i: i, "https://www.mza.cz/actapublica/matrika/detail/{}"),
    ("familysearch", re.compile(r"familysearch\.org/(?:[a-z]{2}/)?search/film/(\d{6,9})"),
     lambda i: i.zfill(9), "https://www.familysearch.org/search/film/{}"),
    ("portafontium", re.compile(r"portafontium\.eu/register/(soap-pn/[a-z0-9]+(?:-[a-z0-9]+)*)(?![\w-])"),
     lambda i: i.split("/")[1], "https://www.portafontium.eu/register/{}"),
    ("soatrebon", re.compile(r"digi\.ceskearchivy\.cz/(\d+)(?![\w-])"),
     lambda i: i, "https://digi.ceskearchivy.cz/{}"),
    ("ahmp", re.compile(r"(?:digi|katalog)\.ahmp\.cz/pragapublica/permalink\?xid=([0-9a-f]{32})", re.I),
     lambda i: i[:8].lower(), "https://katalog.ahmp.cz/pragapublica/permalink?xid={}"),
]
# (archiv, vzor adresy portálu, kanonická url z id). U těchto archivů id z adresy i složku nové knihy dávají
# id_knihy a klic_knihy z kontrola.py; vzor jen najde adresu v textu. ZA Opava nemá vzor url: dává ji url_zaopava
# z nalezené adresy.
ADRESA = r"[^\s|<>\"'`()\[\]{}]+"
PORTALY_S_ID = [
    ("vca", re.compile(rf"aron\.vychodoceskearchivy\.cz/{ADRESA}", re.I), "https://aron.vychodoceskearchivy.cz/apu/{}"),
    ("zaopava", re.compile(rf"https?://digi\.archives\.cz/da/{ADRESA}", re.I), None),
    ("soalitomerice", re.compile(rf"digi\.soalitomerice\.cz/digitalnibadatelna/{ADRESA}", re.I),
     "https://digi.soalitomerice.cz/digitalnibadatelna/permalink/{}"),
]
ARCHIVY_S_ID = {archiv for archiv, _, _ in PORTALY_S_ID}
# Interpunkce, kterou věta nebo Markdown přilepí na konec adresy; id knihy jí nikdy nekončí.
ZA_ADRESOU = ".,;:!?*_"
ARCHIV_KNIHA = re.compile(r"^([a-z]+)/([A-Za-z0-9][A-Za-z0-9._-]{0,79})(?=\s|$)")
REJSTRIK = re.compile(r"\s*(?:rejst|index)", re.I)
ROKY = re.compile(r"\b(1[0-9]{3})\s*[–-]\s*(1[0-9]{3})\b")
DATUM = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def bezpecne(text):
    """Text z issue do komentáře: bez HTML, bez označení lidí (@) a odkazů na issues (#)."""
    return html.escape(str(text)).replace("@", "@" + ZWSP).replace("#", "#" + ZWSP)


def pole_formulare(telo):
    """{nadpis pole: text} z těla issue, které GitHub skládá z formuláře jako „### Nadpis\\n\\ntext“."""
    telo = (telo or "").replace("\r\n", "\n")
    return {m[1].strip(): m[2].strip() for m in re.finditer(r"^### (.+?)\n(.*?)(?=^### |\Z)", telo, re.S | re.M)}


def id_v_adrese(i):
    """Id knihy, jak ho píše adresa portálu: uuid s pomlčkami, starší id beze změny."""
    return i if ":" in i else "-".join((i[:8], i[8:12], i[12:16], i[16:20], i[20:]))


def odkazy(text):
    """(archiv, id, složka, kanonická url) každého známého odkazu v textu, po archivech v pořadí vzorů."""
    for archiv, vzor, slozka, url in PORTALY:
        for m in vzor.finditer(text):
            ident = m[1].zfill(9) if archiv == "familysearch" else m[1].lower()
            yield archiv, ident, slozka(m[1]), url.format(ident)
    for archiv, vzor, url in PORTALY_S_ID:
        for m in vzor.finditer(text):
            adresa = m[0].rstrip(ZA_ADRESOU)
            if ident := id_knihy(archiv, adresa):
                kanonicka = url.format(id_v_adrese(ident)) if url else url_zaopava(adresa)
                yield archiv, ident, klic_knihy(ident), kanonicka


def id_z_odkazu(text):
    """(archiv, id, složka, kanonická url) podle prvního známého odkazu v textu, jinak None."""
    return next(odkazy(text), None)


def roky_knihy(nazev):
    """Od nejstaršího po nejmladší rok všech rozsahů v názvu knihy („N 1709–1739, Z 1727–1740“ → 1709–1740), "" bez nich.
    Rejstřík uvedený zvlášť („O 1919–1928, rejstřík 1911–1949“) se počítá, jen když jiný rozsah v názvu není."""
    rozsahy = [(m[1], m[2], bool(REJSTRIK.match(re.split(r"[,;(]", nazev[:m.start()])[-1]))) for m in ROKY.finditer(nazev)]
    kniha = [r for r in rozsahy if not r[2]] or rozsahy
    return f"{min(r[0] for r in kniha)}–{max(r[1] for r in kniha)}" if kniha else ""


def knihy_v_indexu(knihy=KNIHY):
    """{(archiv, id knihy na portálu): složka} knih, které už v indexu jsou; složka se z url odvodit nemusí."""
    znamo = {}
    for ky in sorted(knihy.glob("*/*/kniha.yaml")):
        try:
            meta = yaml.safe_load(ky.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        if isinstance(meta, dict) and (z := id_z_odkazu(str(meta.get("url") or ""))) and z[0] == ky.parent.parent.name:
            znamo.setdefault((z[0], z[1]), ky.parent.name)
    return znamo


def radky_tsv(p):
    if not p.exists():
        return set()
    return {"\t".join(c.strip() for c in r.split("\t")[:7]) for r in p.read_text(encoding="utf-8").splitlines()[1:]}


def nacti(zapisy, znamo):
    """Rozdělí pole „Knihy a zápisy“ na knihy. Vrací ([kniha], [chyba]); kniha = dict archiv, kniha, nova, nazev,
    roky, url, radky, poradi (kolikátý řádek s knihou to je; víckrát uvedená kniha jich má víc)."""
    knihy, chyby, kniha, poradi = [], [], None, 0
    text = re.sub(r"^```[a-z]*\n|\n```$", "", zapisy.strip())
    for n, radek in enumerate(text.split("\n"), 1):
        if not radek.strip():
            continue
        bunky = radek.split("\t")
        while len(bunky) > 7 and not bunky[-1].strip():
            bunky.pop()
        if len(bunky) >= 6:
            if bunky[0].strip().lower() in ("snimek", "snímek"):
                continue
            if kniha is None:
                chyby.append(f"řádek {n}: zápis bez knihy – nad zápisy patří řádek s odkazem na knihu")
            elif len(bunky) not in (7, 8):
                chyby.append(f"řádek {n}: {len(bunky)} sloupců místo 7 nebo 8 (snimek, datum, typ, obec, osoby, "
                             f"ostatni, jistota, doslovný text): {radek[:80]}")
            else:
                kniha["radky"].append([b.strip() for b in bunky])
            continue
        radek = radek.strip()
        poradi += 1
        if m := ARCHIV_KNIHA.match(radek):
            if not (KNIHY / m[1] / m[2] / "kniha.yaml").exists():
                chyby.append(f"řádek {n}: kniha {m[0]} v indexu není – u nové knihy napište odkaz na portál archivu")
                kniha = None
                continue
            kniha = {"archiv": m[1], "kniha": m[2], "nova": False, "radky": []}
        elif z := id_z_odkazu(radek):
            archiv, ident, slozka, url = z
            popis = re.sub(r"https?://\S+", " ", radek).strip(" \t|,;:–-")
            if (archiv, ident) in znamo:
                kniha = {"archiv": archiv, "kniha": znamo[(archiv, ident)], "nova": False, "radky": []}
            elif archiv in ARCHIVY_S_ID and (KNIHY / archiv / slozka / "kniha.yaml").exists():
                # Kniha s tímto id v indexu není, ale složka z id ano: patří jiné knize se stejně začínajícím id.
                # Jen u těchto archivů: jinde mívá kniha v url jiný tvar adresy a složka může být táž kniha.
                chyby.append(f"řádek {n}: složka {archiv}/{slozka}, kterou by kniha dostala z id v odkazu, v indexu "
                             f"už patří jiné knize – tuto knihu založí správce, napište to prosím do issue")
                kniha = None
                continue
            elif not popis:
                chyby.append(f"řádek {n}: kniha {archiv}/{slozka} v indexu ještě není – za odkaz napište její název "
                             f"a roky (např. „Poděbrady 71, Z 1893–1909“)")
                kniha = None
                continue
            else:
                kniha = {"archiv": archiv, "kniha": slozka, "nova": True, "nazev": popis,
                         "roky": roky_knihy(popis), "url": url, "radky": []}
        elif re.search(r"https?://", radek):
            chyby.append(f"řádek {n}: odkaz na knihu se nepodařilo rozpoznat – použijte adresu knihy na portálu "
                         f"archivu (eBadatelna, Acta Publica, ARON, FamilySearch, Porta fontium …) nebo "
                         f"<archiv>/<kniha> z indexu: {radek[:80]}")
            kniha = None
            continue
        else:
            chyby.append(f"řádek {n}: není to odkaz na knihu ani zápis se sloupci oddělenými tabulátorem: "
                         f"{radek[:80]}")
            continue
        stejna = next((k for k in knihy if (k["archiv"], k["kniha"]) == (kniha["archiv"], kniha["kniha"])), None)
        if stejna:
            kniha = stejna
        else:
            knihy.append(kniha)
        kniha.setdefault("poradi", []).append(poradi)
    return knihy, chyby


def zapis(knihy, cetl, cislo):
    """Zapíše knihy do knihy/; vrací {(archiv, kniha): (přidáno, už v indexu)}."""
    vysledek = {}
    for k in knihy:
        d = KNIHY / k["archiv"] / k["kniha"]
        d.mkdir(parents=True, exist_ok=True)
        if k["nova"] and not (d / "kniha.yaml").exists():
            pole = {"archiv": k["archiv"], "kniha": k["kniha"], "nazev": k["nazev"], "roky": k["roky"],
                    "url": k["url"],
                    "poznamka": f"zápisy z formuláře Nové čtení (issue #{cislo}); jen vybrané zápisy, ne celá kniha"}
            (d / "kniha.yaml").write_text(
                "".join(f"{p}: {json.dumps(h, ensure_ascii=False)}\n" for p, h in pole.items() if h),
                encoding="utf-8", newline="\n")
        tsv = d / "precteno.tsv"
        stare = radky_tsv(tsv)
        nove = [r for r in k["radky"] if "\t".join(r) not in stare]
        if nove:
            if not tsv.exists():
                tsv.write_text("\t".join(HLAVICKA) + "\n", encoding="utf-8", newline="\n")
            obsah = tsv.read_text(encoding="utf-8")
            if not obsah.endswith("\n"):
                obsah += "\n"
            bez_textu = "\t".join(HLAVICKA[:-1]) + "\n"
            if any(len(r) > 7 for r in nove) and obsah.startswith(bez_textu):
                obsah = "\t".join(HLAVICKA) + "\n" + obsah[len(bez_textu):]
            obsah += "".join("\t".join(r[:7] + [cetl, ""] + r[7:]).rstrip("\t") + "\n" for r in nove)
            tsv.write_text(obsah, encoding="utf-8", newline="\n")
        vysledek[(k["archiv"], k["kniha"])] = (len(nove), len(k["radky"]) - len(nove))
    return vysledek


def nacti_vyklady(text, kdo, knihy=()):
    """Pole „Chyby písaře“. Vrací ([(archiv, kniha, řádek vyklad.tsv)], [chyba]). knihy = zápisy téže dávky z nacti();
    kniha davka/<n> je ta na n-tém řádku s knihou v poli „Knihy a zápisy“."""
    vyklady, chyby, kniha = [], [], None
    z_davky = {str(n): f"{k['archiv']}/{k['kniha']}" for k in knihy for n in k["poradi"]}
    nove = {(k["archiv"], k["kniha"], *r[:2]) for k in knihy for r in k["radky"]}
    text = re.sub(r"(?m)(^|\t|; )davka/(\d+)(?=/|$)", lambda m: m[1] + z_davky.get(m[2], f"davka/{m[2]}"), text)
    for n, radek in enumerate(re.sub(r"^```[a-z]*\n|\n```$", "", text.strip()).split("\n"), 1):
        bunky = [b.strip() for b in radek.split("\t")]
        if not any(bunky):
            continue
        if len(bunky) == 1:
            m = ARCHIV_KNIHA.fullmatch(bunky[0])
            kniha = (m[1], m[2]) if m and (m[0] in z_davky.values() or (KNIHY / m[1] / m[2] / "kniha.yaml").exists()) else None
            if not kniha:
                chyby.append(f"řádek {n}: kniha {bunky[0][:80]} v indexu není")
        elif len(bunky) != 7:
            chyby.append(f"řádek {n}: {len(bunky)} sloupců místo 7 (snimek, datum, udaj, napsano, spravne, doklady, "
                         f"jistota): {radek[:80]}")
        elif kniha:
            h = Hlaseni()
            r = [*bunky[:6], kdo, bunky[6]]
            kontrola_vykladu(KNIHY / kniha[0] / kniha[1] / "vyklad.tsv", r, f"chyba písaře, řádek {n}", h, nove)
            chyby += h.chyby
            vyklady.append((*kniha, r))
        elif not chyby:
            chyby.append(f"řádek {n}: chyba písaře bez knihy – nad ni patří řádek <archiv>/<kniha>")
    return vyklady, chyby


def bunka_md(text):
    return bezpecne(text).replace("|", "/")


def zapis_v_indexu(archiv, kniha, snimek, datum):
    """Jak zápis v indexu zní, do popisu pull requestu; u víc zápisů s týmž snímkem a datem všechny."""
    radky = [r for r in tsv.radky(KNIHY / archiv / kniha / "precteno.tsv")[1:] if r[:2] == [snimek, datum]]
    return "<br>".join(f"{bunka_md(r[2])}, {bunka_md(r[3])}: {bunka_md(r[4])}" for r in radky)


def preved_vyklady(vyklady):
    """Zapíše výklady do vyklad.tsv; vrací řádky popisu pull requestu."""
    pr = []
    for archiv, kniha, r in vyklady:
        p = KNIHY / archiv / kniha / "vyklad.tsv"
        if p.exists() and any(s[:6] == r[:6] for s in tsv.radky(p)[1:]):
            pr += [f"{archiv}/{kniha} {bunka_md(r[0])}: tento výklad už v indexu je.", ""]
            continue
        pridej(p, r)
        pr += [f"Chyba písaře, **{bunka_md(r[2])}**: zapsáno „{bunka_md(r[3])}“, správně „{bunka_md(r[4])}“ (jistota {bunka_md(r[7])})", "",
               "| | zápis | jak zní v indexu | co dokazuje |", "|---|---|---|---|",
               f"| vykládaný | {archiv}/{kniha}/{bunka_md(r[0])} {bunka_md(r[1])} | {zapis_v_indexu(archiv, kniha, *r[:2])} | |",
               *(f"| doklad | {bunka_md('/'.join(d[:3]))} {bunka_md(d[3])} | {zapis_v_indexu(*d[:4])} | {bunka_md(d[4] or '')} |"
                 for d in rozeber_doklady(r[5])), ""]
    return pr


def preved_zapisy(knihy, pole, cislo, autor, cetl):
    """Zapíše knihy a jejich zápisy; vrací řádky popisu pull requestu."""
    vysledek = zapis(knihy, cetl, cislo)
    tabulka = ["| kniha | přidáno | už v indexu | |", "|---|---|---|---|"]
    for k in knihy:
        pridano, bylo = vysledek[(k["archiv"], k["kniha"])]
        popis = f"nová kniha: {bezpecne(k['nazev'])}" if k["nova"] else ""
        tabulka.append(f"| {k['archiv']}/{k['kniha']} | {pridano} | {bylo} | {popis.replace('|', '/')} |")
    prosba = pole.get(POLE_PROSBA, "").strip()
    prosba = int(prosba) if re.fullmatch(r"\d{1,7}", prosba) else None
    return [f"Zápisy z formuláře Nové čtení v issue #{cislo} (přispěvatel: {bezpecne(autor)}), převedené automaticky.",
            "", *tabulka, "", f"Četl: {bezpecne(cetl)}", "",
            *([f"Čtení k prosbě o přečtení #{prosba}.", f"<!-- prosba: {prosba} -->", ""] if prosba else [])]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    udalost, ven = Path(sys.argv[1]), Path(sys.argv[2])
    issue = json.loads(udalost.read_text(encoding="utf-8"))["issue"]
    cislo, autor = int(issue["number"]), str(issue["user"]["login"])
    pole = pole_formulare(issue.get("body"))
    if POLE_ZAPISY not in pole and POLE_VYKLAD not in pole:
        print("issue není z formuláře Nové čtení (chybí pole „Knihy a zápisy“)")
        return 2
    ven.mkdir(parents=True, exist_ok=True)
    cetl = " ".join(pole.get(POLE_CETL, "").split())
    je_vyklad = POLE_ZAPISY not in pole
    knihy, chyby = ([], []) if je_vyklad else nacti(pole[POLE_ZAPISY], knihy_v_indexu())
    vyklady = []
    if not chyby:
        vyklady, chyby = nacti_vyklady(pole.get(POLE_VYKLAD, ""), cetl, knihy)
    if not DATUM.search(cetl):
        chyby.append(f"pole „{POLE_CETL}“ potřebuje jméno, čím se četlo a datum čtení, např. "
                     f"„Jan Novák + claude-opus-5-5/xhigh 2026-11-05“ (je tam: „{cetl[:80]}“)")
    pocet = sum(len(k["radky"]) for k in knihy)
    if not pocet and not vyklady and not chyby:
        chyby.append(f"ve formuláři není žádn{'á chyba písaře' if je_vyklad else 'ý zápis'}")
    if pocet > MAX_ZAPISU:
        chyby.append(f"{pocet} zápisů – víc než {MAX_ZAPISU} pošlete prosím jako pull request")
    if chyby:
        (ven / "chyby.md").write_text("\n".join(f"- {bezpecne(c)}" for c in chyby) + "\n", encoding="utf-8")
        print("\n".join(chyby))
        return 1
    paticka = [f"<!-- prispevatel-issue: {bezpecne(autor)} -->", f"Closes #{cislo}"]
    titulek = f"Chyba písaře z issue #{cislo}" if je_vyklad else f"Nové čtení z issue #{cislo}"
    uvod = [f"Chyba písaře z formuláře na webu v issue #{cislo} (přispěvatel: {bezpecne(autor)}), převedená automaticky.",
            "", f"Poslal: {bezpecne(cetl)}", ""] if je_vyklad else preved_zapisy(knihy, pole, cislo, autor, cetl)
    pr = [*uvod, *preved_vyklady(vyklady), *paticka]
    (ven / "pr.md").write_text("\n".join(pr) + "\n", encoding="utf-8")
    (ven / "titulek.txt").write_text(titulek + "\n", encoding="utf-8")
    print("\n".join(pr))
    return 0


if __name__ == "__main__":
    sys.exit(main())
