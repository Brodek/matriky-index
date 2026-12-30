"""Hlídá velikost sestaveného webu: GitHub Pages dovolují 1 GB, počítáno po rozbalení.

    python tools/velikost_webu.py zmer _site            vypíše velikost a největší části, i do souhrnu běhu
    python tools/velikost_webu.py issue --repo R        založí upozornění, když web přerostl hranici z HRANICE

`zmer` předá výsledek (JSON) přes GITHUB_OUTPUT jako `velikost` a překročenou hranici jako `hranice`, `issue` ho čte
z proměnné VELIKOST. Upozornění se pozná podle štítku STITEK a čísla v názvu: každá hranice se ohlásí jednou, i když je
její issue zavřené. Odebráním štítku z issue se hranice začne hlídat znovu. Spouští .github/workflows/pages.yml.
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys
from pathlib import Path

LIMIT = 1000  # MB
HRANICE = (700, 800, 900)  # MB
STITEK = "velikost webu"
SPRAVCE = "pe-pan"
CASTI = 6  # nejvíc řádků v tabulce částí


def cast(cesta):
    """Část webu, do které soubor patří: „data/obce“, „knihy (strojový text)“, „data/mapa.json“."""
    slozky = cesta.parts
    if slozky[0] == "knihy":
        return "knihy (strojový text)" if slozky[-1].startswith("ocr-") else "knihy (ostatní)"
    return "/".join(slozky[:2])


def zmer(web):
    """{"mb": celkem, "hranice": nejvyšší překročená nebo None, "casti": [[část, MB], …] od největší}"""
    casti = collections.Counter()
    for p in web.rglob("*"):
        if p.is_file():
            casti[cast(p.relative_to(web))] += p.stat().st_size
    mb = sum(casti.values()) / 1e6
    return {"mb": round(mb), "hranice": max((h for h in HRANICE if mb >= h), default=None),
            "casti": [[c, round(b / 1e6)] for c, b in casti.most_common(CASTI)]}


def tabulka(casti):
    return "\n".join(["| část webu | MB |", "|---|---:|", *(f"| {c} | {mb} |" for c, mb in casti)])


def nazev(hranice):
    return f"Web indexu má přes {hranice} MB (limit GitHub Pages je 1 GB)"


def telo(v):
    dalsi = [str(h) for h in HRANICE if h > v["hranice"]]
    return f"""Sestavený web má {v["mb"]} MB. GitHub Pages dovolují 1 GB a nad ním nasazení nezaručují \
([limity](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)).

{tabulka(v["casti"])}

Jak ho zmenšit:

1. Soubory obcí `data/obce/*.json` zabalit gzipem jako strojový text a zápisy (`zabal` v `tools/web.py`) a upravit \
návod v `docs/HLEDANI.md`.
2. Když to nestačí, přesunout data na jiný hosting a na GitHub Pages nechat jen stránku.

Upozornění založil workflow „Webová stránka (GitHub Pages)“.{f" Další přijde při {' a '.join(dalsi)} MB." if dalsi else ""}
"""


def gh(*argumenty):
    return subprocess.run(["gh", *argumenty], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def zaloz(v, repo, gh=gh):
    """Založí issue pro překročenou hranici; vrátí jeho adresu, nebo None, když tahle nebo vyšší hranice už ohlášená je."""
    if not v["hranice"]:
        return None
    gh("label", "create", STITEK, "--repo", repo, "--color", "D93F0B", "--force",
       "--description", "Web se blíží limitu GitHub Pages 1 GB")
    nazvy = [i["title"] for i in json.loads(gh("issue", "list", "--repo", repo, "--label", STITEK, "--state", "all",
                                               "--limit", "100", "--json", "title"))]
    if any(int(m[1]) >= v["hranice"] for n in nazvy if (m := re.search(r"přes (\d+) MB", n))):
        return None
    return gh("issue", "create", "--repo", repo, "--title", nazev(v["hranice"]), "--body", telo(v),
              "--label", STITEK, "--assignee", SPRAVCE).strip()


def pripis(promenna, text):
    if cesta := os.environ.get(promenna):
        with open(cesta, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def main():
    parser = argparse.ArgumentParser()
    prikazy = parser.add_subparsers(dest="prikaz", required=True)
    prikazy.add_parser("zmer").add_argument("web")
    prikazy.add_parser("issue").add_argument("--repo", required=True)
    a = parser.parse_args()
    if a.prikaz == "zmer":
        v = zmer(Path(a.web))
        souhrn = f"Web má {v['mb']} MB z {LIMIT} MB.\n\n{tabulka(v['casti'])}"
        print(souhrn)
        if v["hranice"]:
            print(f"::warning::Web má {v['mb']} MB, limit GitHub Pages je 1 GB")
        pripis("GITHUB_STEP_SUMMARY", souhrn)
        pripis("GITHUB_OUTPUT", f"velikost={json.dumps(v, ensure_ascii=False)}\nhranice={v['hranice'] or ''}")
    else:
        print(zaloz(json.loads(os.environ["VELIKOST"]), a.repo) or "už ohlášeno")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
