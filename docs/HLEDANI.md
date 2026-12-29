# Hledání v indexu

Nejjednodušší je hledat na webu [pe-pan.github.io/matriky-index](https://pe-pan.github.io/matriky-index/): podle
jména a obce v přečtených zápisech, ve strojovém textu uvnitř knihy, s odkazem na snímek v archivu. Tady je hledání pro
skripty a AI asistenty a vysvětlení, co znamená shoda a rozpor čtení.

## Hledání ve všech knihách skriptem

    python tools/hledej.py plozar --maxd 2 [--kniha dnesice-01] [--skip '^(ploze|plota)'] [--kontext 1]

Strojové čtení komolí vzácná příjmení (PERO: Plocar → „Klozara“, „Plogar“), proto volné hledání; prázdný výsledek nedokazuje, že jméno
v knize není. Zásah se ověřuje na skenu (snímek a strana jsou ve výpisu).

Běžné příjmení má stovky zásahů z celé republiky. Výpis zúží `--obec 'choce|slatin'` (sloupec `obec` nebo název,
farnost a obsah knihy; bez diakritiky), `--archiv vca` a `--jen-ocima` (bez strojového textu); `--souhrn` vypíše jen
počty po knihách, `--json` jeden objekt na zásah (pro skripty a AI asistenty). `--stary-pravopis` hledá i staré podoby
(Příhoda → Przihoda, Wick místo Vick).

    python tools/hledej.py Příhoda --maxd 1 --stary-pravopis --obec choce

Zásah v zápisu, který četlo víc lidí, nese stav jejich čtení (`[shoda]`, `[rozpor]`). Bez slova vypíše
`--rozpory` všechny zápisy, jejichž čtení se liší, každé čtení na vlastním řádku (filtry `--obec`, `--archiv`,
`--kniha` a `--json` platí i tady): fronta pro toho, kdo ten snímek stejně otevírá.

    python tools/hledej.py --rozpory --obec choce

## Soubory obcí pro AI asistenty

Hledání podle obce (třeba z AI asistenta) nemusí stahovat celé `data/precteno.json.gz` (přes 20 MB, po rozbalení přes
150 MB): web má pro každou obec malý soubor s jejími přečtenými zápisy a výklady i s knihami, ve kterých stojí, např.
[data/obce/damnikov.json](https://pe-pan.github.io/matriky-index/data/obce/damnikov.json). Název souboru je obec ze
sloupce `obec` bez čísla domu, bez diakritiky, malými písmeny, mezery jako pomlčky (`panska-ves`). Seznam obcí s počty
zápisů a s tvary, jak stojí v indexu (staré tvary i s dnešním názvem v závorce, např. `Weselcz (Oselce)`), je v
[data/obce.json](https://pe-pan.github.io/matriky-index/data/obce.json); obec hledejte i v jeho poli `nazvy`.

Stejnojmenné obce (Slatina u Brna i u Kladna, různé Petrovice) rozlišuje okres: zná-li RÚIAN jméno ve víc okresech
(`ciselniky/ruian_casti_obci.tsv`), jde zápis do souboru `<obec>-<okres>.json` (`slatina-brno-mesto`,
`tis-rychnov-nad-kneznou`), když jeho farnost jeden z těch okresů jasně ukazuje: ze všech obcí knih téže farnosti
převažuje ten okres. Ostatní zápisy, i obce, které RÚIAN nezná (zaniklé, staré a německé tvary, osady), zůstávají
v souboru jen se jménem. Okres je v `obce.json` u obce v poli `okres`. Kde se v souboru můžou sejít různé obce (zápisy
z víc farností, nebo jméno víceznačné a okres neurčený), uvádí `obce.json` i `vyskyty` (archiv, farnost, počet knih
a zápisů) a v souboru obce má každá kniha v `knihy` svou farnost: svou obec vyberte podle farnosti. Zápisy bez obce
a strojový text (OCR) v souborech obcí nejsou.

## Víc čtení téhož zápisu: shoda a rozpor

Kdo zápis přečte znovu, protože ho pro svůj rodokmen stejně potřebuje, přidá svoje čtení
jako další řádek (viz [CONTRIBUTING](../CONTRIBUTING.md)). Zápis, který četlo víc lidí (různá jména ve sloupci `cetl`;
řádky bez jména jsou správce indexu), má na webu, v souborech obcí i ve výpisu `hledej.py` stav: **shoda**, když jména
jednoho čtení jsou všechna i ve druhém, nebo **rozpor**, když se čtení ve jménech liší – ten rozhodne sken. Jména se
porovnávají bez diakritiky, se sjednoceným starým pravopisem a ženskými tvary a s latinskými a německými křestními
jmény převedenými na česká (`tools/cteni.py`). `python tools/hledej.py --rozpory [--obec …]` vypíše všechny rozpory.

Na webu se u zápisu přečteného víckrát (stejný snímek, datum a typ) ukazuje nejnovější čtení a starší jsou na
rozkliknutí.

## Co v indexu je

Co v indexu je (knihy, rozsah OCR, počty přečtených zápisů): [PREHLED.md](../PREHLED.md), po každé změně dat v `main` ho
přegeneruje GitHub Action (`tools/prehled.py`). Totéž po knihách s počty zápisů a stran strojového textu ukazuje web.

## Web lokálně

Stránku (`web/index.html`, `web/cist.html`) i její data vyrábí `python tools/web.py` (GitHub Action `pages.yml` po
každém pushi do `main`). Lokálně: `python tools/web.py` a `python -m http.server -d _site`. Všechny zápisy
(`data/precteno.json.gz`) a strojový text knih (`knihy/<archiv>/<kniha>/ocr-*.tsv.gz`) jsou na webu zabalené gzipem,
nezabalený strojový text je v repozitáři.
