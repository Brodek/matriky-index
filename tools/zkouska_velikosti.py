"""Zkouška hlídání velikosti webu (tools/velikost_webu.py) bez GitHubu.

    python tools/zkouska_velikosti.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import velikost_webu as vw  # noqa: E402

chyb = 0


def over(podminka, popis):
    global chyb
    print(("ok   " if podminka else "CHYBA") + " " + popis)
    chyb += 0 if podminka else 1


def web(slozka, soubory):
    for cesta, mb in soubory.items():
        p = Path(slozka) / cesta
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as f:
            os.truncate(f.fileno(), int(mb * 1e6))
    return vw.zmer(Path(slozka))


class GitHub:
    """Místo gh: pamatuje si založená issues a štítky."""

    def __init__(self, nazvy=()):
        self.issues, self.volani = [{"title": n} for n in nazvy], []

    def __call__(self, *a):
        self.volani.append(a[:2])
        if a[:2] == ("issue", "list"):
            return json.dumps(self.issues)
        if a[:2] == ("issue", "create"):
            self.issues.append({"title": a[a.index("--title") + 1], "body": a[a.index("--body") + 1]})
            return "https://github.com/x/y/issues/1\n"
        return ""


with tempfile.TemporaryDirectory() as tmp:
    maly = web(tmp, {"index.html": 1, "data/obce/lhota.json": 2, "data/obce/brod.json": 3,
                     "knihy/vca/k1/ocr-pero.tsv.gz": 4, "knihy/vca/k1/stranky.tsv": 1})
over(maly == {"mb": 11, "hranice": None, "casti": [["data/obce", 5], ["knihy (strojový text)", 4], ["index.html", 1],
                                                   ["knihy (ostatní)", 1]]}, "velikost a části webu")
g = GitHub()
over(vw.zaloz(maly, "x/y", g) is None and not g.volani, "pod hranicí se GitHubu na nic neptá")


def velikost(mb):
    return {"mb": mb, "hranice": max((h for h in vw.HRANICE if mb >= h), default=None), "casti": [["data/obce", mb]]}


g = GitHub()
over([bool(vw.zaloz(velikost(mb), "x/y", g)) for mb in (699, 700, 712, 790, 805, 750, 950, 990)]
     == [False, True, False, False, True, False, True, False] and len(g.issues) == 3,
     "každá hranice se ohlásí jednou, i když web mezitím klesne")
over([i["title"][:26] for i in g.issues] == [f"Web indexu má přes {h} MB " for h in vw.HRANICE], "názvy issues")
over("má 700 MB" in g.issues[0]["body"] and "při 800 a 900 MB" in g.issues[0]["body"]
     and "Další přijde" not in g.issues[2]["body"], "text issue: velikost a další hranice")
over(not vw.zaloz(velikost(850), "x/y", GitHub(["Web indexu má přes 900 MB (limit GitHub Pages je 1 GB)"])),
     "vyšší hranice už ohlášená: nižší se nehlásí")

print("všechno prošlo" if not chyb else f"chyb: {chyb}")
sys.exit(1 if chyb else 0)
