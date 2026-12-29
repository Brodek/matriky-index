"""Zkouška výpočtů pro web (tools/web.py) bez sestavení celého webu: pořadí strojových čtení knihy, hlavní čtení
strany a pokrytí, krátký název knihy, údaje pokusů o doladění a modely se effortem do statistik; zabalené soubory
a přibližné hledání stránky (web/index.html) v Node; statistiky zápisů (tools/statistiky_zapisu.py).

    python tools/zkouska_webu.py
"""
import csv
import datetime as dt
import gzip
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import statistiky_zapisu as sz  # noqa: E402
import tsv  # noqa: E402
import web  # noqa: E402
import z_issue  # noqa: E402

chyb = 0


def over(podminka, popis):
    global chyb
    print(("ok   " if podminka else "CHYBA") + " " + popis)
    chyb += 0 if podminka else 1


def pis(cesta, radky):
    cesta.write_text("\n".join("\t".join(map(str, r)) for r in radky) + "\n", encoding="utf-8")


# Uvozovky v tabulkách (tools/tsv.py): písařovo „totéž“ na začátku pole nespolkne další řádky a pole zabalené
# csv.writerem se čte bez obalu, v Pythonu i na stránce knihy (poleTsv ve web/index.html).
DOSLOVNE = ['" 26ten/28|Xber.|Idem.', 'den 7ten/9|Februar.', '" 23ten/25|August', '"', '""', '"Pannu" škrtnuto', '" oct 28 " "|',
            '"Letha 1682']
with tempfile.TemporaryDirectory() as tmp:
    rucne, zabalene = Path(tmp) / "rucne.tsv", Path(tmp) / "zabalene.tsv"
    pis(rucne, [["snimek", "text", "odkaz"]] + [[i, t, ""] for i, t in enumerate(DOSLOVNE)])
    with open(zabalene, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter="\t", lineterminator="\n").writerows([["snimek", "text", "odkaz"]]
                                                                     + [[i, t, ""] for i, t in enumerate(DOSLOVNE)])
    for soubor in (rucne, zabalene):
        over(web.read_tsv(soubor) == [[str(i), t, ""] for i, t in enumerate(DOSLOVNE)],
             f"uvozovky ({soubor.stem}): každý řádek souboru je jeden zápis a text je doslova ({web.read_tsv(soubor)})")
        over([r["text"] for r in tsv.slovniky(soubor)] == DOSLOVNE, f"uvozovky ({soubor.stem}): totéž podle hlavičky")
    js = (re.search(r"^function poleTsv\(.*?^}$", (web.REPO / "web" / "index.html").read_text(encoding="utf-8"), re.M | re.S)[0]
          + "\nconsole.log(JSON.stringify(%s.map(poleTsv)));" % json.dumps(
              [r.split("\t")[1] for s in (rucne, zabalene) for r in s.read_text(encoding="utf-8").splitlines()[1:]]))
    vystup = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    over(json.loads(vystup.stdout or "[]") == DOSLOVNE * 2, f"uvozovky: stránka knihy čte pole stejně ({vystup.stdout or vystup.stderr})")

STRANKY = ["snimek", "soubor", "sirka_obrazku", "vyska_obrazku", "radku"]
DOLADENI = ["datum", "ruka", "useky", "trenink", "kontrola", "doladeny", "startovni", "tuzka", "jina_cteni", "naskok",
            "vysledek", "cteni", "start", "prepsal", "poznamka"]

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    for soubor in ("ocr-pero.tsv", "ocr-pp6-x-r1.tsv", "ocr-pp6-x-r2.tsv", "ocr-transkribus-czech-m1.tsv",
                   "ocr-trocr-kurrent.tsv"):
        (d / soubor).write_text("snimek\n", encoding="utf-8")
    # PERO čte strany 1–4, r1 strany 2–3, r2 stranu 4, Transkribus stranu 1, zkušební TrOCR stranu 1.
    pis(d / "stranky.tsv", [STRANKY] + [[s, f"s{s}", 100, 100, 30] for s in (1, 2, 3, 4)])
    pis(d / "stranky-pp6-x-r1.tsv", [STRANKY] + [[s, f"s{s}", 100, 100, 40] for s in (2, 3)])
    pis(d / "stranky-pp6-x-r2.tsv", [STRANKY, [4, "s4", 100, 100, 35]])
    pis(d / "stranky-transkribus-czech-m1.tsv", [STRANKY, [1, "s1", 100, 100, 28]])
    pis(d / "stranky-trocr-kurrent.tsv", [STRANKY, [1, "s1", 100, 100, 31]])
    pis(d / "doladeni.tsv", [DOLADENI,
                             ["2026-12-10", "r1", "2–3", 49, 20, 80.5, 70, "", "", 10, "zapsáno", "ocr-pp6-x-r1.tsv", "", "", ""],
                             ["2026-12-11", "r2", "4", 49, 20, 88.4, 75, "", "", 13, "zapsáno", "ocr-pp6-x-r2.tsv", "", "", ""],
                             ["2026-12-09", "r2", "4", 49, 20, 91.0, 75, "", "", 16, "nevede", "ocr-pp6-x-r2.tsv", "", "", ""]])
    ocr = [{"soubor": "ocr-pero.tsv", "nastroj": "PERO OCR (pero-ocr.fit.vutbr.cz)", "model": "Czech Handwritten",
            "datum": "2026-11-01", "snimky": "1–4"},
           {"soubor": "ocr-transkribus-czech-m1.tsv", "nastroj": "Transkribus",
            "model": "Transkribus Czech Handwriting M1", "datum": "2026-11-05"}]
    cteni = web.cteni(d, ocr)
    poradi = [c["soubor"] for c in cteni]
    over(poradi == ["ocr-pp6-x-r2.tsv", "ocr-pp6-x-r1.tsv", "ocr-transkribus-czech-m1.tsv", "ocr-pero.tsv",
                    "ocr-trocr-kurrent.tsv"],
         "pořadí čtení: změřená podle přesnosti (jen zapsané pokusy), pak Transkribus, PERO, ostatní")
    over(cteni[0].get("presnost") == 88.4, "přesnost čtení je nejlepší zapsaný pokus, ne lepší nezapsaný")
    over(cteni[0]["popis"].startswith("PP-OCRv6 doladěný na ruku písaře · 88,4 % znaků"), "popis doladěného čtení")
    over(cteni[2]["popis"] == "Transkribus – Czech Handwriting M1", "popis bez zdvojeného názvu nástroje")
    over(cteni[3]["popis"] == "PERO OCR – Czech Handwritten (sn. 1–4)", "popis PERO s modelem a snímky")
    strany = web.hlavni_cteni_stran(d, cteni)
    dol = "PP-OCRv6 doladěný na ruku písaře"
    over(strany == {"1": ("Transkribus", 28), "2": (dol, 40), "3": (dol, 40), "4": (dol, 35)},
         "hlavní čtení strany: nejlepší čtení, které stranu má")
    over([c["druh"] for c in cteni][2:] == ["Transkribus", "PERO OCR", "TrOCR bez doladění"],
         "druh čtení: nástroj, u PP-OCRv6 a TrOCR i s doladěním nebo bez")
    over(web.nazvy_jinych_cteni("pero 58.8; PERO asi 55.0; 72.0", ocr) == [["PERO Czech Handwritten", "58,8"],
                                                                          ["PERO", "asi 55,0"], ["jiný model", "72,0"]],
         "jiná čtení pokusu: model čtení z kniha.yaml, neznámý text beze změny")
    over(sum(n for _, n in strany.values()) == 143, "pokrytí počítá každou stranu jednou (součet čtení by byl 264)")

    k = {"nazev": "Sbírka matrik Východočeského kraje, sign.: 117-1 (poř.č. 8086), 1721-1771 – Nový Hrádek NZO (farnost)",
         "farnost": "", "signatura": "117-1"}
    over(web.kratky_nazev(k) == "Nový Hrádek NZO, sign. 117-1", "krátký název: místo a signatura")
    over(web.kratky_nazev({"nazev": "Kotouň 02", "farnost": "Kotouň"}) == "Kotouň 02", "krátký název bez signatury")
    over([web.pismo_ruky({"pismo": "latina"}, "r1"), web.pismo_ruky({"pismo": {"r1": "kurent"}}, "r1"),
          web.pismo_ruky({"pismo": {"r1": "kurent"}}, "r2"), web.pismo_ruky({}, "r1")] == ["latina", "kurent", "", ""],
         "písmo ruky: text pro celou knihu nebo slovník rukou")
    over([web.model_a_effort("Jan Novák + claude-opus-5-5/xhigh 2026-11-05"), web.model_a_effort("claude-fable-5-2/high"),
          web.model_a_effort("gemini-3.8-flash/medium"), web.model_a_effort("Jan Novák 2026-11-05")]
         == [("Claude Opus", "xhigh"), ("Claude Fable", "high"), ("jiný model", "medium"), ("očima (bez modelu)", "")],
         "model a effort čtení do statistik")
    over([web.model_doladeni({"cteni": "ocr-trocr-x-r4.tsv"}),
          web.model_doladeni({"poznamka": "kurent; start german_handwriting (UB Mannheim)"}),
          web.model_doladeni({"poznamka": "startovní model doladěný na jiné knize"}), web.model_doladeni({})]
         == ["TrOCR", "german_handwriting", "", ""], "doladěný model, když to není PP-OCRv6")

# Data první obrazovky přímo v index.html
def zapis(kniha, cetl):
    return [kniha, "1L", "1700-01-01", "N", "Lhota", "dítě: Jan", "", "vysoká", cetl, ""]


def kniha_webu(id_, stran, doladeno):
    return {"id": id_, "nazev": f"</script> {id_}", "ocr_stran": stran, "ocr_radku_pokryti": stran * 30,
            "ocr_cteni": [{"doladeno": doladeno}] if stran else []}


zapisy = [zapis(0, "Jan 2026-12-02"), zapis(0, "bez data"), zapis(1, "Jan 2026-12-05"), zapis(1, "Jan 2026-12-02")]
u = web.uvod([kniha_webu("a/1", 0, False), kniha_webu("a/2", 9, False), kniha_webu("a/3", 5, True)], zapisy, 7, "abc")
over(sz.naposledy(zapisy) == [zapisy[2], zapisy[3], zapisy[0], zapisy[1]],
     "naposledy přečtené: podle data čtení, ve stejný den poslední řádek napřed, bez data na konci")
over([u[x] for x in ("knih", "zapisu", "prispevatelu", "ocr_knih", "ocr_stran", "ocr_radku")] == [3, 4, 7, 2, 14, 420]
     and u["priklad"]["id"] == "a/3", "úvod: počty a ukázka s doladěným modelem")
stranka = web.stranka(f"<script>const UVOD = {web.UVOD};</script>", u)
over(stranka.count("</script>") == 1 and json.loads(re.search(r"UVOD = (.*);</script>", stranka)[1]) == u,
     "data v index.html neukončí skript a přečtou se beze změny")

# Hledání na webu (web/index.html): přibližné tvary jména a sjednocení starých pravopisů, spuštěné v Node.
html = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
over(html.count(web.UVOD) == 1, "web/index.html má jedno místo pro data úvodu")
over(html.count("history.replaceState(") == 2 and "history.replaceState(history.state, " in html,
     "adresu mění jen zmenAdresu, místo na stránce v historii tím nezmizí")

# Zabalené soubory: web.py je zabalí, stránka rozbalí v Node totéž, i když je server pošle už rozbalené.
with tempfile.TemporaryDirectory() as tmp:
    zdroj, cil = Path(tmp) / "knihy", Path(tmp) / "web"
    kniha, OCR = zdroj / "vca" / "k1", "snimek\ttext\r\n1\tJiří Dvořák z Přívětic\r\n".encode("utf-8")
    for d in (kniha, zdroj / "testy" / "t1"):
        d.mkdir(parents=True)
        for soubor in ("kniha.yaml", "precteno.tsv", "stranky.tsv", "opravy.tsv", "ocr-pero.tsv", "ocr-pp6-x-r1.tsv"):
            (d / soubor).write_bytes(OCR)
    web.kopie_knih(zdroj, cil)
    over(sorted(p.relative_to(cil).as_posix() for p in cil.rglob("*") if p.is_file())
         == [f"vca/k1/{x}" for x in ("kniha.yaml", "ocr-pero.tsv.gz", "ocr-pp6-x-r1.tsv.gz", "opravy.tsv", "stranky.tsv")],
         "kopie knih: strojový text jen zabalený, bez precteno.tsv a bez zkušebních knih")
    zabaleny = cil / "vca" / "k1" / "ocr-pero.tsv.gz"
    over(gzip.decompress(zabaleny.read_bytes()) == OCR, "zabalený strojový text je beze změny")
    (Path(tmp) / "gz.mjs").write_text("import { readFileSync } from 'node:fs';\nconst window = globalThis;\n"
        + re.search(r"^async function textSouboru\(.*?^}$", html, re.M | re.S)[0] + """
const [gz, tsv] = process.argv.slice(2).map(f => readFileSync(f)), text = b => textSouboru(new Response(b));
const vysledek = [await text(gz), await text(tsv), await text("")];
delete window.DecompressionStream;
vysledek.push(await text(gz).catch(e => e.message), await text(tsv));
console.log(JSON.stringify(vysledek));
""", encoding="utf-8")
    vystup = subprocess.run(["node", str(Path(tmp) / "gz.mjs"), str(zabaleny), str(kniha / "ocr-pero.tsv")],
                            capture_output=True, text=True, encoding="utf-8")
    t, v = OCR.decode("utf-8"), json.loads(vystup.stdout or "[]")
    over(v[:3] == [t, t, ""], f"stránka přečte zabalený i nezabalený soubor {vystup.stderr[-300:]}")
    over(len(v) == 5 and "příliš starý" in v[3] and v[4] == t, "starý prohlížeč: srozumitelná chyba u zabaleného souboru")

# Anglická stránka: čísla z úvodu, odkazy na adresy, které české stránky znají, a odkaz na ni v obou nabídkách.
en, cist = ((Path(__file__).resolve().parent.parent / "web" / x).read_text(encoding="utf-8") for x in ("en.html", "cist.html"))
over("en.html" in web.STRANKY and en.count(web.UVOD) == 1 and set(re.findall(r'data-pocet="(\w+)"', en)) <= set(u),
     "web/en.html: čísla vkládá web.py z úvodu")
adresy = re.findall(r'href="(\./|cist\.html)#([\w-]+)', en)
nezname = [a for a in adresy if not re.search(rf'h === "{a[1]}"|h\.startsWith\("{a[1]}/"\)', html if a[0] == "./" else cist)]
over(len(adresy) >= 8 and not nezname, f"web/en.html: odkazy vedou na známé adresy (neznámé: {nezname})")
# Zadání pro převod poznámek (cist.html česky, en.html anglicky) popisuje tvar, který bere formulář „Nové čtení“.
sloupcu = len(z_issue.HLAVICKA) - 2  # cetl a odkaz doplní převod
for soubor, text, vzor in (("en.html", en, r'<pre class="zadani"[^>]*>(.*?)</pre>'), ("cist.html", cist, r"ZADANI_PREVODU = `(.*?)`;")):
    zadani = re.search(vzor, text, re.S)[1]
    adresa = re.search(r"https://www\.familysearch\.org\S+", zadani)[0]
    over(len(re.findall(r"^  \d\. ", zadani, re.M)) == sloupcu and z_issue.id_z_odkazu(adresa + "004911234 Lhota N 1784–1800"),
         f"web/{soubor}: zadání pro převod poznámek odpovídá formuláři")
over(all('<a href="en.html" lang="en" translate="no">English</a>' in x for x in (html, cist)), "odkaz English je v obou nabídkách")
kod = "\n".join(re.search(vzor, html, re.M | re.S)[0] for vzor in (
    r"^const esc = .*?$", r"^const norm = .*?$", r"^function highlight\(.*?^}$", r"^function lev\(.*?^}$", r"^const STARE_PRAVOPISY = .*?^const prvniOk = .*?$",
    r"^function podobne\(.*?^}$", r"^function matcher\(.*?^}$"))
zkouska_js = kod + """
const m = matcher("Kratochvíl", true), tvary = t => m.tvary(t).map(x => x[1]), kral = matcher("Král", true);
const ano = ["Kratochvíl", "Kratochwil", "Kratochwill", "Kratochvýl", "Kratochvílová", "Kratochwilowa", "Kratochwyle"];
const ne = ["Hrabánek", "Krátký", "Chvála", "Gratochvil"];
console.log(JSON.stringify({
  ano: ano.filter(x => !m(x)), ne: ne.filter(x => m(x)),
  presne: [matcher("Kratochvíl", false)("Kratochvil"), matcher("Kratochvíl", false)("Kratochwil")],
  stare: [matcher("Dvořák", true)("Dworzak"), matcher("Svoboda", true)("Swoboda"), matcher("Jan", true)("Bogan")],
  zvyrazni: [highlight("otec Jan Králíček z Lhoty", "Král"), highlight("Jan & Anna", "Novák")],
  tvary: tvary("otec Kratochwil z Lhoty, kmotr Novák"),
  dve: [matcher("Novák Lhota", true)("Nowak z Lhoty"), matcher("Novák Lhota", true)("Nowak z Brodu")],
  skupiny: [...ano.map(x => m.skupina(0, x)), ...["Král", "Králová", "Kralowa", "Králík", "králová"].map(x => kral.skupina(0, x))],
}));
"""
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "zkouska.mjs").write_text(zkouska_js, encoding="utf-8")
    vystup = subprocess.run(["node", str(Path(tmp) / "zkouska.mjs")], capture_output=True, text=True, encoding="utf-8")
    v = json.loads(vystup.stdout or "{}")
# Tabulka zápisů ve formuláři (web/cist.html): z vloženého textu do dávky, prostředníkem do issue a z něj převodem do indexu.
cast = cist[cist.index("// --- zápis přečtený čtenářem"):cist.index("const ZADANI_PREVODU")]
cast += re.search(r"^const SLOUPCE = .*?\]\];$", cist, re.M | re.S)[0]
FILM = "https://www.familysearch.org/search/film/004911234"
MZA = "https://www.mza.cz/actapublica/matrika/detail/5136"
VLOZENO = "\n".join((
    "```", f"{MZA} Lhota N 1790–1812",
    "15L\t1793-03-03\tN\tLhota 14\tdítě: Jan; otec: Josef Dworzak\tkmotr: Jan Malý\tvysoká\tJan | Otecz Josef Dworzak",
    "15 r\t3. 4. 1793\tn\tLhota 7\tdítě: Kateřina; matka: Dorota Růžička[?]\t\tStřední\t", "",
    f"{FILM} Brod O a Z 1780–1801\t\t\t\t\t\t", "snímek\tdatum\ttyp\tobec\tosoby\tostatní\tjistota",
    '40\t1794-02-11\tO\tLhota 3\tženich: Václav Novák\t\tvysoká\t"Václav Novák\nz Lhoty ""dolní"""',
    "80\t1801\t\tLhota 14\tJosef Dworzak\t\tvysoká", "81\t1801-05\tZ\tLhota 2", "```"))
tabulka_js = "\n".join((*(re.search(rf"^const {f} = .*$", cist, re.M)[0] for f in ("esc", "num")), cast, """
import { overZapis, teloZapisu } from %s;
VSECHNY = [{ id: "mza/5136", nazev: "Lhota N 1790–1812", url: %s }];
const text = %s, prazdna = { kniha: "", url: "", nazev: "" }, d = [], v = pridejTabulku(text, d, prazdna);
const telo = teloZapisu(d.map(z => overZapis(z, 2026)), "Jan Novák 2026-12-28", 0);
const radek = i => `${i}\\t1793\\tN\\tLhota\\tdítě: Jan\\t\\tvysoká`, moc = [], m = pridejTabulku(Array.from({ length: 53 }, (_, i) => radek(i + 1)).join("\\n"), moc, { kniha: "mza/5136", url: "", nazev: "" });
const oprava = [], o = pridejTabulku(v.zbytek.replace("1801\\t\\t", "1801\\tZ\\t"), oprava, prazdna);
console.log(JSON.stringify({ d, telo, zbytek: v.zbytek, chyby: [...v.chyby], zpet: rozeberDavku(telo).zapisy, opraveno: [o.pridano, oprava[0]?.url, o.chyby.size],
  moc: [m.pridano, m.neveslo, m.zbytek.split("\\n").length, moc.length], bezKnihy: [...pridejTabulku(radek(1), [], prazdna).chyby.keys()],
  vzor: [...pridejTabulku([SLOUPCE, ...VZOR_TABULKY].map(r => r.join("\\t")).join("\\n"), [], { kniha: "mza/5136", url: "", nazev: "" }).chyby.keys()],
  ark: [...pridejTabulku("https://www.familysearch.org/ark:/61903/3:1:ABC Lhota N 1790–1812\\n" + radek(1), [], prazdna).chyby.keys()] }));
""" % tuple(json.dumps(x) for x in ((Path(__file__).resolve().parent / "cteni_relay" / "worker.js").as_uri(), MZA, VLOZENO))))
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "tabulka.mjs").write_text(tabulka_js, encoding="utf-8")
    vystup = subprocess.run(["node", str(Path(tmp) / "tabulka.mjs")], capture_output=True, text=True, encoding="utf-8")
    t = json.loads(vystup.stdout or "{}") or print(vystup.stderr) or {}
d = t.get("d", [])
over([(z["kniha"] or z["url"], z["snimek"], z["datum"], z["typ"], z["jistota"], z["text"]) for z in d] == [
    ("mza/5136", "15L", "1793-03-03", "N", "vysoká", "Jan|Otecz Josef Dworzak"), ("mza/5136", "15R", "1793-04-03", "N", "střední", ""),
    (FILM, "40", "1794-02-11", "O", "vysoká", 'Václav Novák|z Lhoty "dolní"')],
     f"tabulka: zápisy ze dvou knih, datum s tečkami i buňka na víc řádků ({d})")
over(t.get("zbytek", "").split("\n")[0] == f"{FILM} Brod O a Z 1780–1801" and len(t.get("chyby", [])) == 2 and t.get("opraveno") == [1, FILM, 1],
     f"tabulka: chybné řádky zůstanou v poli i s knihou a po opravě projdou ({t.get('chyby')})")
over(d and [{k: x for k, x in z.items() if k != "id"} for z in t.get("zpet", [])] == d, "tabulka: dávka se z issue přečte zpátky beze změny")
over(t.get("moc") == [50, 3, 3, 50], f"tabulka: do dávky jen 50 zápisů, ostatní zůstanou v poli ({t.get('moc')})")
over(t.get("vzor") == [], f"tabulka: vzor na stránce projde i s hlavičkou ({t.get('vzor')})")
over("odkazem na knihu" in str(t.get("bezKnihy")) and "search/film" in str(t.get("ark")), "tabulka: chybějící kniha a odkaz ark se vysvětlí")
knihy_issue, chyby_issue = z_issue.nacti(z_issue.pole_formulare(t.get("telo", ""))["Knihy a zápisy"] if d else "", {("mza", "5136"): "5136"})
over(not chyby_issue and [(k["archiv"], len(k["radky"])) for k in knihy_issue] == [("mza", 2), ("familysearch", 1)],
     f"tabulka: issue z dávky převod přečte ({chyby_issue})")

# Chyba písaře (web/cist.html): hledání zápisu v částech dat, výběr podle snímku a jména a cesta issue a zpátky.
over(f"const CAST_ZAPISU = {web.CAST_ZAPISU};" in cist, "chyba písaře: stejně velké části zápisů jako v tools/web.py")
vyklad_js = "\n".join((*(re.search(rf"^const {f} = .*$", cist, re.M)[0] for f in ("esc", "norm", "num")), cast,
                       cist[cist.index("// --- chyba písaře"):cist.index("async function formularVykladu")], """
import { overVyklad, overZapis, teloVykladu, teloZapisu, vykladyDavky } from %s;
VSECHNY = [{ id: "vca/abc", nazev: "Lhota Z 1784–1800 " + "a".repeat(200) }];
const zapisy = [["12L", "1790-03-01", "Jan Dvořák"], ["12R", "1790-03-02", "Anna"], ["112", "1791", "Jan Novák"], ["13", "1790 [?]", "Jan"]]
  .map(([snimek, datum, osoby]) => ({ kniha: "vca/abc", snimek, datum, typ: "Z", obec: "Lhota", osoby, ostatni: "" }));
const najdi = q => najdiZapisy(zapisy, q).map(z => z.snimek);
const doklady = [{ kniha: "vca/def", snimek: "88R", datum: "1735-02-04", popis: "křest (dvojče)" }, { kniha: "vca/abc", snimek: "13", datum: "1760", popis: "sňatek" }];
const v = { kniha: "vca/abc", snimek: "12L", datum: "1790-03-01", napsano: "50", spravne: "54", jistota: "střední", doklady };
const knihy = [4999, 2, 0, 12000].map(precteno => ({ precteno }));
// dávka: chyba u zápisu z indexové knihy, důkaz ze zápisu nové knihy a z indexu
const chyba = { udaj: "věk", osoba: "Jan", napsano: "50", spravne: "54", jistota: "vysoká" };
const nova = { kniha: "", url: "https://www.portafontium.eu/register/soap-pn/lhota-01", nazev: "Lhota N 1700–1750" };
const spolecne = { obec: "Lhota", ostatni: "", jistota: "vysoká", text: "" };
const davka = [{ id: "z0", kniha: "vca/abc", url: "", nazev: VSECHNY[0].nazev, ...spolecne, snimek: "12L", datum: "1790-03-01", typ: "Z", osoby: "zemřelý: Jan",
    vyklady: [{ ...chyba, doklady: [{ zapis: "z1", popis: "křest" }, doklady[0]] }] },
  { id: "z1", ...nova, ...spolecne, snimek: "7R", datum: "1736-02-01", typ: "N", osoby: "dítě: Jan" }];
const poslana = davka.map(z => zapisKOdeslani(z, davka)), overena = poslana.map(z => overZapis(z, 2026));
const kratsi = structuredClone(davka), bezData = structuredClone(davka);
odeberZDavky(kratsi, 1);
bezData[1].datum = "";
console.log(JSON.stringify({ davka: [davka, rozeberDavku(teloZapisu(overena, "Eva Malá 2026-12-28", 0, vykladyDavky(poslana, overena))).zapisy],
  dlouhyNazev: chybaZapisu(davka[0]), odebrano: kratsi[0].vyklady[0].doklady.length,
  chybyDavky: [davka, bezData, [{ ...davka[0], vyklady: [{ ...chyba, doklady: [] }] }]].map(x => chybyDavky(x).length),
  casti: knihy.map((_, i) => castiKnihy(knihy, i)), najdi: ["12", "12l", "dvorak", "jan lhota", "", "1791"].map(najdi),
  dolozit: zapisy.map(jdeDolozit),
  zpet: rozeberVyklad(teloVykladu(overVyklad({ ...v, udaj: "věk zemřelého (Jan Dvořák)" }), "Eva Malá + claude-opus-5-5/xhigh 2026-12-28")),
  ma: { ...v, udaj: "věk zemřelého", osoba: "Jan Dvořák", jmeno: "Eva Malá", model: "claude-opus-5-5/xhigh" },
  chyby: [chybyVykladu({ ...v, zapis: zapisy[0], udaj: "věk", osoba: "Jan" }).length, chybyVykladu({ zapis: null, udaj: "", osoba: "", napsano: "", spravne: "", doklady: [] }).length] }));
""" % json.dumps((Path(__file__).resolve().parent / "cteni_relay" / "worker.js").as_uri())))
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "vyklad.mjs").write_text(vyklad_js, encoding="utf-8")
    vystup = subprocess.run(["node", str(Path(tmp) / "vyklad.mjs")], capture_output=True, text=True, encoding="utf-8")
    p = json.loads(vystup.stdout or "{}") or print(vystup.stderr) or {}
over(p.get("casti") == [[0], [0, 1], [], [1, 2, 3]], f"chyba písaře: části dat, ve kterých kniha leží ({p.get('casti')})")
over(p.get("najdi") == [["12L", "12R"], ["12L"], ["12L"], ["12L", "112", "13"], [], []],
     f"chyba písaře: zápis podle snímku, strany a jména ({p.get('najdi')})")
over(p.get("dolozit") == [True, True, True, False], "chyba písaře: zápis s nejistým datem důkazem být nemůže")
over(p and {k: x for k, x in p["zpet"].items()} == p["ma"], f"chyba písaře: z issue se přečte zpátky beze změny ({p.get('zpet')})")
over(p.get("chyby") == [0, 5], f"chyba písaře: co ve formuláři chybí ({p.get('chyby')})")
over(p and p["davka"][0] == p["davka"][1], f"chyba písaře v dávce: z issue se přečte zpátky beze změny ({p.get('davka')})")
over(p.get("dlouhyNazev") == "", f"kniha z indexu s dlouhým názvem do dávky jde ({p.get('dlouhyNazev')})")
over(p.get("odebrano") == 1 and p.get("chybyDavky") == [0, 1, 1],
     f"chyba písaře v dávce: odebraný zápis zmizí z důkazů, chybějící důkaz a datum se ohlásí ({p.get('odebrano')}, {p.get('chybyDavky')})")
over("cist.html#vyklad?" in html and 'h === "vyklad"' in cist, "u zápisu v indexu je odkaz na formulář chyby písaře")

# Kniha, o kterou se žádá: odkaz na formulář zápisu s předvyplněnou knihou.
zadost_js = re.search(r"^function zapisDoKnihy\(.*?^}$", cist, re.M | re.S)[0] + """
console.log(JSON.stringify([{ kniha: "vca/abc", nazev: "Lhota", useky: [{ typ: "N", obec: "Lhota" }] },
  { kniha: "vca/abc", useky: [{ typ: "NZ", obec: "Lhota, Brod" }] }, { url: "https://a.cz/1", nazev: "Lhota N 1800–1850", useky: [] }].map(zapisDoKnihy)
  .map(u => Object.fromEntries(new URLSearchParams(u.split("?")[1])))));"""
vystup = subprocess.run(["node", "-e", zadost_js], capture_output=True, text=True, encoding="utf-8")
over(json.loads(vystup.stdout or "[]") == [{"kniha": "vca/abc", "typ": "N", "obec": "Lhota"}, {"kniha": "vca/abc"},
                                           {"url": "https://a.cz/1", "nazev": "Lhota N 1800–1850"}],
     f"žádaná kniha: formulář zápisu s předvyplněnou knihou ({vystup.stdout or vystup.stderr})")

# Kdo zápis četl (cteni.kdo_cetl): jméno před prvním modelem nebo datem, poznámka za ním jménem není.
for cetl, kdo in (("Jan Novák + claude-opus-5-5/xhigh 2026-11-05", "Jan Novák"), ("Jan Novák 2026-11-05", "Jan Novák"),
                  ("claude-opus-5-5/high 2026-12-23, druhé čtení claude-opus-5-5/xhigh 2026-12-23", ""),
                  ("J. N. + claude-opus-5-5/medium 2026-12-13, kmotry doplnil claude-opus-5-5/medium 2026-12-16", "J. N."),
                  ("claude-opus-5-5/medium (z rodokmenu, přeneseno 2026-12-18)", ""), ("Copilot gpt-4.1/neuvedeno", ""),
                  ("agent1492-cell + claude-opus-5-5/medium 2026-11-06 až 2026-12-04", "agent1492-cell"),
                  ("anonym + claude-opus-5-5/high 2026-12-23", "Anonym"), ("Jan Novák ověřil pe-pan", "Jan Novák"),
                  ("Jan Novák + antigravity/neuvedeno 2026-12-26", "Jan Novák"), ("antigravity/neuvedeno 2026-12-26", ""),
                  ("pe-pan 2026-11-05", "")):
    over(web.kdo_cetl(cetl) == kdo, f"čtenář z cetl „{cetl}“ je „{kdo}“ (vyšlo „{web.kdo_cetl(cetl)}“)")

over(v.get("ano") == [], f"přibližně najde staré tvary a koncovky jména (nenašlo: {v.get('ano')})")
over(v.get("ne") == [], f"přibližně nenajde jiná jména (našlo: {v.get('ne')})")
over(v.get("presne") == [True, False], "bez „přibližně“ jen přesně, bez ohledu na diakritiku")
over(v.get("stare") == [True, True, False], "starý pravopis Dworzak a Swoboda; krátké Jan jen od začátku slova")
over(v.get("zvyrazni") == ['otec Jan<span translate="no"> <mark>Král</mark>íček </span>z Lhoty', "Jan &amp; Anna"],
     f"zvýrazněné slovo se celé i s mezerami nepřekládá ({v.get('zvyrazni')})")
over(v.get("tvary") == ["Kratochwil"], "tvary: slovo textu, které se našlo")
over(v.get("dve") == [True, False], "víc slov dotazu: musí se najít všechna")
over(v.get("skupiny") == ["kratochvil"] * 7 + ["kral", "kral", "kral", "kralik", "_kral"],
     f"skupiny tvarů: koncovky a pravopisy jednoho jména spolu, jiné jméno a malé písmeno zvlášť ({v.get('skupiny')})")

# Statistiky zápisů. Věk: za slovem věk kdekoli, jinak jen jako celý údaj; délka nemoci uvnitř věty věk není.
for text, let in (("věk 55 let; katolík", 55), ("věk: asi 60 let", 60), ("věk 1 rok 9 měsíců", 1), ("věk skoro 4 roky", 4),
                  ("věk 9 měsíců", 0), ("; 3/4 roku; psotník", 0), ("dům č. 5; 85 let 2 měsíce 17 dní; zemřel", 85),
                  ("; 55 leth stary; na sauchotiny", 55), ("věk 58 r. (?); čp. 52", 58), ("stáří 1 den; jména", 0),
                  ("příčina: po porodu; 3 dny předtím opatřena svátostmi", None), ("zemřel v 1 hod. odpoledne", None),
                  ("věk 53 (?)", None), ("věk 400 let", None), ("", None)):
    over(sz.vek(text) == let, f"věk z „{text}“ je {let} (vyšlo {sz.vek(text)})")


def zapis(kniha, datum, typ, osoby, obec="Lhota", cetl="Jan Novák 2026-12-20"):
    return [kniha, "1", datum, typ, obec, osoby, "", "vysoká", cetl, ""]


zemreli = [zapis("k", "1750", "Z", f"zemřelý: Jan; věk {v}") for v in ("3 dny", "1 rok", "4 roky", "5 let", "61 let", "90 let", "101 let")]
over([x for x in sz.veky(zemreli) if x[1]] == [[0, 1], [1, 1], [4, 1], [5, 1], [60, 1], [90, 2]],
     "věk: do deseti let po roce, pak po desetiletích")

# Věk snoubenců: jen když jsou zapsané oba; číslo domu ani věk toho druhého to není.
for text, dvojice in (("ženich: Jan; nevěsta: Anna; svědci: Petr; věk 24 / 21; čp. 5", (24, 21)),
                      ("ženich: Jan; nevěsta: Anna; věk: ženich 23, nevěsta 20[?]", (23, 20)),
                      ("ženich: Jan Novák, kovář; nevěsta: Anna; č. 260; ženich 20 let, svobodný; nevěsta 33 let, vdova", (20, 33)),
                      ("ženich: Jan; nevěsta: Anna; č. 1; ženich 29 let, nevěsta 20 let", (29, 20)),
                      ("ženich: Jan, Písek 26, 32, vdovec; nevěsta: Marina, 19, svobodná", (32, 19)),
                      ("ženich 33 10/12 let; nevěsta 25 3/12 let", (33, 25)), ("ženich: Jan, čp. 24, katolík; nevěsta 25 let", None),
                      ("ženich: Jan, nevěsta 20 let", None), ("ženich: Jan; nevěsta: Anna", None),
                      ("ženich 5 let vdovec; nevěsta 30 let", None)):
    over(sz.vek_snoubencu(text) == dvojice, f"věk snoubenců z „{text}“ je {dvojice} (vyšlo {sz.vek_snoubencu(text)})")
pary = [zapis("k", "1800", "O", f"ženich: Jan; nevěsta: Anna; věk {v}") for v in ("19/19", "24/20", "26/30", "65/25")]
s = sz.snoubenci(pary + [zapis("k", "1800", "O", "ženich: Jan; nevěsta: Anna"), zapis("k", "1800", "N", "věk 20/20")])
over((s["snatku"], s["starsi"], [x for x in s["skupiny"] if x[1] or x[2]]) ==
     (4, [2, 1, 1], [[0, 1, 1], [20, 1, 1], [25, 1, 1], [30, 0, 1], [60, 1, 0]]) and sz.snoubenci([]) is None,
     f"věk snoubenců: skupiny a kdo byl starší ({s})")

svatby = [zapis("k", d, "O", "ženich: Jan Novák") for d in ("1750-02-01", "1750-02-10", "1750-11-05", "1750", "1750-13-01")]
over(sz.mesice(svatby)["O"] == [0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0], "měsíce: jen úplné datum s platným měsícem")

mor = [zapis(f"k{k}", f"{rok}-05-01", "Z", "zemřelý: Jan Novák") for k in range(sz.KNIH_ROKU) for rok in range(1765, 1778)
       for _ in range(20 if rok == 1772 else 10)]
over([x for x in sz.umrtnost(mor) if x[0] == 1772] == [[1772, 200, sz.KNIH_ROKU]], "úmrtnost: dvojnásobek obvyklého počtu je 200 %")
over(sz.umrtnost([r for r in mor if not r[2].startswith("1770")]) == [], "úmrtnost: kniha s mezerou se nepočítá")

krty = [zapis("k", "1750-01-01", "N", f"dítě: {j}; otec: {o}", obec) for j, o, obec in
        [("Jan", "Jan Swoboda, sedlák", "Lhota")] * 30 + [("Joannes", "Josef Svoboda", "Brod 5")] * 25
        + [("Josef", "Král Jan", "Lhota")] * 20 + [("Nepokřtěné", "Jan", "Lhota")] * 5 + [("Anna", "Jan", "Lhota")] * 940]
over(sz.krestni(krty) == {"stoleti": [[18, 1015, [["Anna", 940], ["Jan", 55], ["Josef", 20]]]],
                          "tvary": [["Anna", []], ["Jan", ["Joannes"]], ["Josef", []]]},
     f"křestní jména: Jan a Joannes spolu, nepokřtěné dítě jméno nemá ({sz.krestni(krty)})")
for klic, tvary in (("František", "Franz Franciscus Frantissek Frantz"), ("Jan", "Johann Joannes Joannem Gan"),
                    ("Josef", "Joseph Josephus Jozef Joſeph"), ("Kateřina", "Catharina Katharina Katerzina"),
                    ("Magdalena", "Magdaléna Mandelena"), ("Václav", "Wenceslaus Wenzl Waczlaw")):
    over({sz._ceske_jmeno(x) for x in tvary.split()} == {sz._ceske_jmeno(klic)}, f"tvary jména {klic}: {tvary}")
over(len({sz._ceske_jmeno(x) for x in "Marie Mariana Marina Josef Josefa František Františka Jan Johana".split()}) == 9,
     "příbuzná, ale různá jména zůstávají zvlášť")
over(sz.prijmeni(krty) == [["Swoboda", 55, 2], ["Král", 20, 1]],
     f"příjmení: pravopisy spolu, i v pořadí Král Jan, bez otců jen s křestním jménem ({sz.prijmeni(krty)})")

nove = [zapis("a", "1750", "N", "", cetl="Jan Novák 2026-12-20"), zapis("a", "1750", "N", "", cetl="Jan Novák 2026-12-28"),
        zapis("b", "1750", "N", "", cetl="Eva Malá + claude-opus-5-5/high 2026-12-22"),
        zapis("c", "1750", "N", "", cetl="claude-opus-5-5/high 2026-12-21"), zapis("d", "1750", "N", "", cetl="anonym 2026-12-28")]
n = sz.novinky(nove, dt.date(2026, 12, 28), "pe-pan")
over((n["od"], n["zapisu"], n["drive"], n["knih"], n["novi"]) == ("2026-12-22", 3, 2, 3, ["Eva Malá"]),
     f"novinky: posledních 7 dní i s dneškem, noví přispěvatelé bez anonymů ({n})")
over(sz.okresy([{"okres": "Tábor", "r": [1, 2]}, {"okres": "", "r": [3]}], {"Tábor", "Most"}) == [["Tábor", 2], ["Most", 0]],
     "okresy: i okres bez zápisu, místo bez okresu se nepočítá")
over(sz.hloubka([{"precteno": x} for x in (0, 1, 9, 10, 999, 1000)]) ==
     [["1–9 zápisů", 2], ["10–99", 1], ["100–999", 1], ["1 000 a víc", 1]], "hloubka čtení: meze skupin, kniha bez zápisů ne")

print("všechno prošlo" if not chyb else f"chyb: {chyb}")
sys.exit(1 if chyb else 0)
