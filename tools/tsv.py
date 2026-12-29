"""Čtení tabulek indexu (knihy/**/*.tsv, ciselniky/*.tsv): jedno pravidlo pro uvozovky, viz docs/FORMAT.md.

Řádek souboru je řádek tabulky a uvozovka je obyčejný znak: doslovný text jí smí začínat, písaři jí značí „totéž co
výše“. Jen pole, které je celé v uvozovkách a uvozovky uvnitř má zdvojené, je zabalené; tak ukládá pole s uvozovkou
csv.writer i Excel. Samotný csv.reader by od uvozovky na začátku pole spolkl i další řádky, proto se tabulky z knihy/
čtou těmito funkcemi. Zapisují se csv.writer(f, delimiter="\\t") s výchozím uvozováním.
"""
import csv
import re

ZABALENE = re.compile(r'"((?:[^"]|"")*)"')


def pole(text):
    """Hodnota pole: zabalené bez obalu, každé jiné beze změny."""
    m = ZABALENE.fullmatch(text)
    return m[1].replace('""', '"') if m and '""' in m[1] else text


def radky(cesta):
    """Řádky souboru i s hlavičkou jako seznamy polí; prázdný řádek je prázdný seznam."""
    with open(cesta, encoding="utf-8", newline="") as f:
        return [[pole(p) if p[:1] == '"' else p for p in r]
                for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)]


def slovniky(cesta):
    """Řádky souboru jako slovníky podle hlavičky (chybějící pole None, prázdné řádky vynechané)."""
    with open(cesta, encoding="utf-8", newline="") as f:
        return [{k: pole(p) if isinstance(p, str) and p[:1] == '"' else p for k, p in r.items()}
                for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)]
