"""Co přečtené zápisy říkají o lidech a o indexu samém: podklady grafů na stránce statistik (#statistiky).

Počítá z řádků data/precteno.json.gz (viz tools/web.py: [kniha, snimek, datum, typ, obec, osoby, ostatni, jistota, cetl,
odkaz…]). Zápisy nejsou náhodný vzorek, lidé čtou hlavně své předky: čísla popisují index, ne celou zemi.
"""
import collections
import datetime as dt
import heapq
import re
import statistics

import cteni

DATUM = re.compile(r"(1[4-9]\d\d)-(\d\d)")
ROK = re.compile(r"(?<!\d)(1[4-9]\d\d)(?!\d)")
CTENO = re.compile(r"\d{4}-\d{2}-\d{2}")

VEKY = (*range(10), *range(10, 100, 10))  # dolní meze věkových skupin: do deseti let po roce, pak po desetiletích
JEDNOTKA = r"(let\w*|lét\w*|rok\w*|r\.|měs\w*|týd\w*|dn\w*|den)"
POCET = r"(?:(?:asi|přibližně|cca|okolo|kolem|skoro|téměř)\s+)?(\d{1,3})?\s*(\d/\d+)?\s*" + JEDNOTKA
# Věk za slovem věk nebo stáří kdekoli, bez něj jen jako celý údaj mezi středníky a čárkami: „4 dny“ uvnitř věty
# bývají délka nemoci.
VEK_SLOVEM = re.compile(r"(?:věk|stáří|stár\w?)\s*:?\s*" + POCET)
VEK_UDAJ = re.compile(r"(?:^|[;,])\s*" + POCET + r"(?:\s+\d+\s*(?:m\.|měs\w*|týd\w*|dn\w*|den)){0,2}(?:\s+star\w*)?"
                      r"\s*(?:\(\?\)|\[\?\])?\s*(?=[;,(]|$)")

VEKY_SNOUBENCU = (0, *range(20, 65, 5))  # dolní meze věkových skupin snoubenců: do 20 let, pak po pěti letech
VEK_OBOU = re.compile(r"věk:?\s*(?:ženich\s*)?(\d\d)(?:\s*let)?\s*[/,]\s*(?:nevěsta\s*)?(\d\d)(?!\d)")
# Věk jednoho ze snoubenců v jeho údaji (po středník nebo po údaj o nevěstě): „24 let“, „33 10/12 let“, nebo holé číslo před stavem („Písek 26,
# 32, vdovec“). Číslo před slovem katolík se nebere, bývá to číslo domu.
VEK_SNOUBENCE = {kdo: re.compile(rf"(?:^|[;,])\s*(?:věk:?\s*)?{kdo}\b(?:(?!nevěst)[^;])*?(?:(?<![\d/])(\d\d)(?:\s+\d+/\d+)?\s*(?:let|lét|rok|r\.)|"
                                 r",\s*(\d\d)\s*,\s*(?:svob|vdov|ledig))") for kdo in ("ženich", "nevěsta")}

HRANICE_KNIHY = 5  # úmrtí ročně, od kterých se kniha počítá do krizových roků
KNIH_ROKU = 5  # knih, bez kterých se rok nevykreslí

SLOVO = re.compile(r"[^\W\d_]{3,}")
NEJMENA = {"Nepokřtěné", "Nepokřtěný", "Neuvedeno", "Neuvedena", "Neuveden", "Nejmenované", "Mrtvě", "Bez", "Dítě",
           "Dcera", "Syn", "Pan", "Pán", "Paní", "Vdovec", "Mládenec", "Jméno", "Dvojčata"}
# Další tvary křestních jmen k tabulce v cteni.py (porovnávají se po cteni._tvar): staré pravopisy, latinský 4. pád
# („baptizavi Josephum“) a domácké podoby. Tabulka v cteni.py rozhoduje o shodě čtení, proto se tady nerozšiřuje.
_DALSI_TVARY = {
    "anna": "annam ana", "jan": "johan joannem joanne johannem ian jann", "josef": "jozef josephum",
    "frantisek": "frantz franciscum francz frantjsek", "vaclav": "wenceslaum wenzl wentzl waczslaw vaczlav wenceslau vazlav",
    "matej": "matieg mathiam matthiam", "jiri": "jiřík georgium girzik irzik", "jakub": "jacobum jakoub iakub",
    "tomas": "thomam", "martin": "martinum", "ondrej": "andream ondrzeg ondrzej", "vojtech": "wogtiech woytiech adalbertum",
    "petr": "petrum", "pavel": "paulum", "antonin": "antonium antonjn", "karel": "carl carolum", "adam": "adamus adamum",
    "kaspar": "casparus caspar casparum", "marie": "mariam maří marii marije", "marina": "marinam mařena marzena",
    "mariana": "marjana mariannam marigana", "katerina": "catharinam katharinam katerzynu cateřina catarina",
    "alzbeta": "alžbieta elizabeth elisabetham alzbieta", "barbora": "barbaram", "dorota": "dorotheam",
    "magdalena": "mandelena mandalena magdalenam mandalina", "ludmila": "lidmila lidmilla ludmilam",
    "rozina": "rosina rosinam", "marketa": "markyta margaretham markita", "tereza": "theresiam terezia teresia",
    "rozalie": "rosaliam", "josefa": "jozefa josepham", "antonie": "antonia", "frantiska": "franciska",
    "eva": "evam",
}
TVARY_JMEN = {cteni._tvar(x): cteni._tvar(k) for k, tvary in _DALSI_TVARY.items() for x in tvary.split()}
MUZ = {"N": re.compile(r"(?:^|;)\s*otec:?\s+([^;,(†]+)"), "O": re.compile(r"(?:^|;)\s*ženich:?\s+([^;,(†]+)"),
       "Z": re.compile(r"(?:^|;)\s*zemřelý:?\s+([^;,(†]+)")}


def mesice(zapisy):
    """{typ: počty zápisů v lednu až prosinci}."""
    v = {t: [0] * 12 for t in "NOZ"}
    for r in zapisy:
        if r[3] in v and (m := DATUM.match(r[2])) and 1 <= int(m[2]) <= 12:
            v[r[3]][int(m[2]) - 1] += 1
    return v


def umrtnost(zapisy):
    """[[rok, úmrtí v % obvyklého počtu, knih]]: obvyklý je průměr pěti let před a pěti po, jen z knih, které mají
    v každém z těch let aspoň HRANICE_KNIHY úmrtí a v daném roce aspoň jedno. Kniha s mezerou by jinak vypadala jako
    mor nebo jako rok bez úmrtí."""
    knihy = collections.defaultdict(collections.Counter)
    for r in zapisy:
        if r[3] == "Z" and (m := ROK.search(r[2])):
            knihy[r[0]][int(m[1])] += 1
    v = []
    for rok in range(1600, 1950):
        umrti = obvykle = knih = 0
        for c in knihy.values():
            okoli = [c[x] for x in range(rok - 5, rok + 6) if x != rok]
            if c[rok] and min(okoli) >= HRANICE_KNIHY:
                knih += 1
                umrti += c[rok]
                obvykle += sum(okoli) / 10
        if knih >= KNIH_ROKU:
            v.append([rok, round(100 * umrti / obvykle), knih])
    return v


def vek(text):
    """Věk zemřelého v celých letech, nebo None."""
    m = VEK_SLOVEM.search(text) or VEK_UDAJ.search(text)
    if not m or not (m[1] or m[2]):
        return None
    let = int(m[1] or 0) if m[3][0] in "lr" else 0
    return let if let <= 105 else None


def veky(zapisy):
    """[[dolní mez věkové skupiny, zemřelých]]"""
    c = collections.Counter()
    for r in zapisy:
        if r[3] == "Z" and (v := vek(f"{r[5]}; {r[6]}")) is not None:
            c[max(mez for mez in VEKY if mez <= v)] += 1
    return [[mez, c[mez]] for mez in VEKY]


def vek_snoubencu(text):
    """(věk ženicha, věk nevěsty), nebo None, když oba uvedené nejsou."""
    if m := VEK_OBOU.search(text):
        v = int(m[1]), int(m[2])
    else:
        nalezy = [VEK_SNOUBENCE[kdo].search(text) for kdo in ("ženich", "nevěsta")]
        if not all(nalezy):
            return None
        v = tuple(int(m[1] or m[2]) for m in nalezy)
    return v if all(14 <= x <= 90 for x in v) else None


def snoubenci(zapisy):
    """Sňatky, u kterých jsou zapsané oba věky: počet, první rok bez ojedinělých starších, podíl pěti nejčetnějších
    knih, mediány, [starší ženich, stejně staří, starší nevěsta] a [[dolní mez skupiny, ženichů, nevěst]]."""
    dvojice, knihy, roky = [], collections.Counter(), []
    for r in zapisy:
        if r[3] == "O" and (v := vek_snoubencu(f"{r[5]}; {r[6]}")):
            dvojice.append(v)
            knihy[r[0]] += 1
            if m := ROK.search(r[2]):
                roky.append(int(m[1]))
    if not dvojice:
        return None
    skupiny = [collections.Counter(max(mez for mez in VEKY_SNOUBENCU if mez <= x) for x in veky) for veky in zip(*dvojice)]
    return {"snatku": len(dvojice), "od": sorted(roky)[len(roky) // 100] if roky else None,
            "pet_knih": round(100 * sum(n for _, n in knihy.most_common(5)) / len(dvojice)),
            "median": [round(statistics.median(veky)) for veky in zip(*dvojice)],
            "starsi": [sum(z > n for z, n in dvojice), sum(z == n for z, n in dvojice), sum(z < n for z, n in dvojice)],
            "skupiny": [[mez, skupiny[0][mez], skupiny[1][mez]] for mez in VEKY_SNOUBENCU]}


def _jmena(text):
    return [x for x in SLOVO.findall(text) if x[0].isupper() and x[1:].islower() and x not in NEJMENA]


def _ceske_jmeno(slovo):
    """Klíč jména společný jeho českému, latinskému i německému tvaru (Franciscus, Franz → frantisek)."""
    t = cteni._tvar(slovo)
    return TVARY_JMEN.get(t) or cteni.KRESTNI.get(t, t)


def krestni(zapisy, pocet=10):
    """{"stoleti": [[století, křtů se jménem, [[jméno, počet]]]], "tvary": [[jméno, [sečtené tvary]]]}: první jméno
    dítěte; tvary téhož jména jsou sečtené pod českým, v pořadí podle četnosti."""
    c, zapsano = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for r in zapisy:
        if r[3] == "N" and (m := ROK.search(r[2])) and (d := re.match(r"\s*dítě:\s*([^;,(]+)", r[5])) and (j := _jmena(d[1])):
            klic = _ceske_jmeno(j[0])
            c[int(m[1]) // 100 + 1][klic] += 1
            zapsano[klic][j[0]] += 1

    def nazev(klic):
        return next((x for x, _ in zapsano[klic].most_common() if cteni._tvar(x) == klic), klic.capitalize())

    stoleti = [[s, sum(c[s].values()), [[nazev(k), n] for k, n in c[s].most_common(pocet)]]
               for s in sorted(c) if sum(c[s].values()) >= 1000]
    ukazana = {j for _, _, jmena in stoleti for j, _ in jmena}
    tvary = [[nazev(k), [x for x, _ in zapsano[k].most_common(9) if x != nazev(k)]]
             for k in sorted(zapsano, key=lambda k: -sum(zapsano[k].values())) if nazev(k) in ukazana]
    return {"stoleti": stoleti, "tvary": tvary}


def prijmeni(zapisy, pocet=20):
    """[[příjmení, zápisů, obcí]] otců, ženichů a zemřelých mužů podle počtu obcí: podle zápisů by vedla příjmení
    lidí, jejichž rod někdo soustavně čte. Pravopisy, které hledání na webu bere za jedno slovo (Nowak, Novák), jsou
    spolu pod nejčastějším."""
    deti = collections.Counter()
    for r in zapisy:
        if r[3] == "N" and (d := re.match(r"\s*dítě:\s*([^;,(]+)", r[5])):
            deti.update({cteni._tvar(x) for x in _jmena(d[1])[:1]})
    krestni_jmena = {x for x, n in deti.items() if n >= 20}
    zapisu, obce, tvary = collections.Counter(), collections.defaultdict(set), collections.defaultdict(collections.Counter)
    for r in zapisy:
        if r[3] not in MUZ or not (m := MUZ[r[3]].search(r[5])):
            continue
        slova = [(x, cteni._tvar(x)) for x in _jmena(m[1])]
        ostatni = [(x, t) for x, t in slova if t not in krestni_jmena]
        # Právě jedno slovo vedle křestního jména, v kterémkoli pořadí (Jan Novák i Novák Jan).
        if len(ostatni) != 1 or len(slova) < 2 or ostatni[0][0].endswith(("ová", "owa", "ova")):
            continue
        x, t = ostatni[0]
        zapisu[t] += 1
        tvary[t][x] += 1
        if r[4]:
            obce[t].add(cteni._tvar(re.split(r"[,(\d]", r[4])[0].strip()))
    nej = sorted(zapisu, key=lambda t: (-len(obce[t]), -zapisu[t], t))[:pocet]
    return [[tvary[t].most_common(1)[0][0], zapisu[t], len(obce[t])] for t in nej]


def okresy(mista, vsechny):
    """[[okres, zápisů]] od nejvíc přečteného, i s okresy bez zápisu; mista = body z data/mapa.json."""
    c = collections.Counter(dict.fromkeys(vsechny, 0))
    for b in mista:
        if b["okres"]:
            c[b["okres"]] += len(b["r"])
    return [[o, n] for o, n in sorted(c.items(), key=lambda x: (-x[1], x[0]))]


def hloubka(knihy):
    """[[zápisů v knize, knih]]: kolik knih je přečtených do hloubky a z kolika je jen pár zápisů."""
    meze = ((10, "1–9 zápisů"), (100, "10–99"), (1000, "100–999"), (10 ** 9, "1 000 a víc"))
    c = collections.Counter(next(n for mez, n in meze if k["precteno"] < mez) for k in knihy if k["precteno"])
    return [[n, c[n]] for _, n in meze]


def novinky(zapisy, dnes, spravce, dni=7):
    """Co přibylo za posledních dni dní podle data čtení v cetl: zápisy a týž počet dní předtím, knihy, přispěvatelé
    podle počtu zápisů a ti z nich, kdo v indexu dřív nebyli."""
    od, predtim = ((dnes - dt.timedelta(days=x)).isoformat() for x in (dni - 1, 2 * dni - 1))
    lide, knihy, prvni, drive = collections.Counter(), set(), {}, 0
    for r in zapisy:
        den = (m := CTENO.search(r[8])) and m[0] or ""
        kdo = cteni.kdo_cetl(r[8]) or spravce
        prvni[kdo] = min(prvni.get(kdo, den), den)
        if od <= den <= dnes.isoformat():
            lide[kdo] += 1
            knihy.add(r[0])
        elif predtim <= den < od:
            drive += 1
    return {"od": od, "zapisu": sum(lide.values()), "drive": drive, "knih": len(knihy),
            "lide": [[k, n] for k, n in lide.most_common()], "novi": sorted(k for k in lide if prvni[k] >= od and k != "Anonym")}


def naposledy(zapisy, pocet=12):
    """Zápisy s nejnovějším datem čtení, při shodě ty, které jsou v indexu dál."""
    def poradi(i):
        den = CTENO.search(zapisy[i][8])
        return den[0] if den else "", i

    return [zapisy[i] for i in heapq.nlargest(pocet, range(len(zapisy)), key=poradi)]


def souhrn(zapisy, knihy, mista, vsechny_okresy, dnes, spravce):
    """Všechny podklady najednou, jak je web čeká v data/statistiky.json pod klíčem zapisy_rikaji."""
    return {"mesice": mesice(zapisy), "umrtnost": umrtnost(zapisy), "veky": veky(zapisy), "snoubenci": snoubenci(zapisy),
            "krestni": krestni(zapisy), "prijmeni": prijmeni(zapisy), "okresy": okresy(mista, vsechny_okresy),
            "hloubka": hloubka(knihy), "novinky": novinky(zapisy, dnes, spravce), "naposledy": naposledy(zapisy)}
