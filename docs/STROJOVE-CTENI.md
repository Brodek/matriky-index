# Strojové čtení

**Strojové čtení** (OCR, u rukopisů také HTR) je text, který ze snímku knihy přečte program, řádek po řádku. V indexu
slouží jako vyhledávač jmen v knihách bez rejstříku: text je nekontrolovaný, s chybami, a každý zásah se ověřuje na
skenu. Celé zápisy čtené člověkem nebo Claudem jsou jinde, v `precteno.tsv` ([FORMAT.md](FORMAT.md)).

Index nepoužívá jeden nástroj. Kniha může mít víc **čtení**, každé ve vlastním souboru `ocr-<čtení>.tsv` (text řádku
s jeho polohou na snímku) a `stranky-<čtení>.tsv`; v `kniha.yaml` je u každého nástroj, model a datum. Žádné čtení
se nepřepisuje ani nemaže, další se přidá vedle.

## Pojmy

| pojem | význam |
|---|---|
| čtení | jeden průchod knihou (nebo jejím úsekem) jedním nástrojem a modelem; soubor `ocr-<čtení>.tsv` |
| dělení na řádky (rozložení) | najde na snímku řádky textu; na něm záleží stejně jako na čtení: řádek, který se nenajde, se nepřečte |
| model | naučená síť, která čte; tentýž nástroj má modely na různá písma |
| startovní model | obecný model bez doladění na konkrétní knihu |
| doladění na ruku písaře | model se doučí na 50–70 řádcích jednoho písaře, které přepsal člověk nebo Claude ([CTENI-KNIHY.md](../CTENI-KNIHY.md)) |
| kontrolní řádky | přepsané řádky, které model při učení neviděl; na nich se měří přesnost |
| přesnost znaků | podíl správně přečtených znaků na kontrolních řádcích (100 % minus chybovost znaků) |
| nalezená slova | podíl slov z doslovně přečtených zápisů, která se ve strojovém textu téže strany najdou; blíž tomu, k čemu čtení slouží |
| hlavní čtení strany | když má strana víc čtení, je hlavní to s nejvyšší změřenou přesností; bez měření v pořadí doladěný model, startovní model, Transkribus, PERO, ostatní, při shodě novější. Web ho ukazuje první a počítá z něj pokrytí ve [statistikách](https://pe-pan.github.io/matriky-index/#statistiky) |

## Nástroje

| nástroj | kdo ho dělá | jak ho index používá | soubory |
|---|---|---|---|
| [PERO OCR](https://pero-ocr.fit.vutbr.cz/) | FIT VUT Brno | první čtení většiny knih, na webu služby; modely Czech Handwritten (latinka, česky psané ruce), Kurrent (German, Czech), Czech Fraktur Printed; postup v [PERO.md](../PERO.md) | `ocr-pero.tsv`, `ocr-pero-<model>.tsv` |
| [Transkribus](https://www.transkribus.org/) | READ-COOP | úzké úseky česky psaných rukou 17.–18. století (model Czech Handwriting M1); platí se kredity za stranu | `ocr-transkribus-<model>.tsv` |
| [TužkaOCR](https://github.com/moravianlibrary/TuzkaOCR) | Moravská zemská knihovna | běží na vlastním počítači; dělení na řádky a druhé čtení při dělení knihy na písaře; do indexu se jeho text nedává | – |
| [kraken](https://kraken.re/) | Inria, EPHE | běží na vlastním počítači; čte modely PP-OCRv6 a dělí na řádky (blla) | – |
| [PP-OCRv6](https://zenodo.org/records/21788405) | model pro kraken (Apache-2.0) | startovní model pro doladění; úhlednou ruku čte dobře i bez něj | `ocr-pp6start-<kniha>-<ruka>.tsv` |
| PP-OCRv6 doladěný na ruku písaře | index (`tools/ocr`) | hlavní čtení tam, kde vede aspoň o 2 body přesnosti; [CTENI-KNIHY.md](../CTENI-KNIHY.md) | `ocr-pp6-<kniha>-<ruka>.tsv` |
| [TrOCR pro kurent](https://huggingface.co/dh-unibe/trocr-kurrent) | Universität Bern (dh-unibe) | doladěný na ruku písaře na německém kurentu 19. století, kde PP-OCRv6 nestačí | `ocr-trocr-<kniha>-<ruka>.tsv`; zkušební čtení bez doladění `ocr-trocr-kurrent*.tsv` |
| Claude | Anthropic | nečte plošně: přepisuje řádky pro doladění, čte celé zápisy a zásahy ve strojovém textu (`precteno.tsv`) | – |

Kolik knih a stran má které čtení, ukazují [statistiky](https://pe-pan.github.io/matriky-index/#statistiky).

## Jak funguje doladěný model

Doladěný model je podle písma knihy buď PP-OCRv6 (česky psané ruce 17.–18. století, kurent i latinka, a latina), nebo
TrOCR (německý kurent 19. století; na jediné zkoušené ruce, Rokytnice 138-11, PP-OCRv6 ani po doladění nevedl).
Postup je u obou stejný; popsaný je na PP-OCRv6. Při přepisu řádků v prohlížeči se zatím ladí jen PP-OCRv6, TrOCR jen
se skripty (`ocr.py dokonci --trocr`, [CTENI-KNIHY.md](../CTENI-KNIHY.md)).

**PP-OCRv6** je obecný model pro rozpoznávání textu ve 44 jazycích (PaddleOCR, verze small, převedený pro kraken).
Staré rukopisy se neučil, matriky bez doladění čte na 55–90 % znaků podle ruky. Ve srovnáních je to **startovní
model**. **Doladěný model** je jeho kopie, která se doučila ruku jednoho písaře:

1. **Přepis:** člověk nebo Claude přepíše doslova 50–70 řádků jednoho písaře (výřezy ze skenů, starý pravopis,
   zkratky nerozvedené). Asi 20 řádků se odloží jako kontrolní, na zbytku se model učí.
2. **Učení:** model projde tréninkové řádky zhruba dvacetkrát a pokaždé si upraví váhy podle rozdílu mezi tím, co
   přečetl, a přepisem. Na procesoru to trvá minuty až desítky minut. Vznikne nový soubor modelu jen pro tuto ruku.
3. **Měření:** doladěný model přečte kontrolní řádky, které při učení neviděl. Jeho přesnost znaků se porovná se
   startovním modelem, TužkouOCR a PERO; čtení se do indexu zapíše, jen když vede aspoň o 2 body.
4. **Čtení:** doladěný model přečte strany, které psal tentýž písař. Text jde do `ocr-pp6-<kniha>-<ruka>.tsv` vedle
   ostatních čtení a hledá se ve všech naráz.

Učit se nemusí začít od obecného PP-OCRv6: někdy se začíná od modelu doladěného dřív na podobné ruce (v Litomyšli
modely LIT3 a LIT4), na německém kurentu od modelu TrOCR z Univerzity v Bernu, který kurent už zná. Ve srovnání je pak
startovním modelem ten. Postup krok za krokem popisuje [CTENI-KNIHY.md](../CTENI-KNIHY.md).

## Výsledky pokusů

Stav k 19. 12. 2026. Pokusy o doladění od prosince 2026, i neúspěšné, jsou v `doladeni.tsv` knih a v tabulce na
stránce [statistik](https://pe-pan.github.io/matriky-index/#statistiky); starší (Litomyšl 1314, Malý Bor 02, Opočno
120-1) jen tady. Tady je shrnutí podle písma.

**Výhrady:** kontrolních řádků bývá 7–41, nejčastěji 14–20, jeden bod přesnosti je pár znaků a čísla jsou orientační (chyba několik
bodů). Vzorem je většinou přepis Clauda, který člověk nekontroloval. Dva běhy téhož doladění se liší až o 1,6 bodu.

### Přesnost znaků podle písma (%)

| písmo | doladěný PP-OCRv6 | startovní PP-OCRv6 | TužkaOCR | PERO | jiné | knihy |
|---|---|---|---|---|---|---|
| čeština 17.–18. století, kurent i latinka | 76–90 | 64–77 | 60–73 | 56–62 | Transkribus Czech M1 71,1 (Opočno); Transkribus Old Czech 27,5; kraken German 37, doladěný 67–70 | Nové Město n. M. 114-1 89,8, 114-4 87,7, Opočno 120-1 80,8, Litomyšl 1314 80,6–88,1, Malý Bor 02 78,5–80,5; purkrechtní knihy Horažďovice K 1559 83,8 (PERO 69,1, doladěný TrOCR 80,4) a K 1564 83,1 (PERO 76,6, doladěný TrOCR 73,5) |
| latina 18. století, souvislý text | 81–89 | 75–83 | 74–80 | Kurrent 59–71, Czech Handwritten 75–82 | – | Deštné 24-4 88,4 a 88,6; Nový Hrádek 117-1 88,5 (PERO 71,0), 87,8, 81,2 |
| úhledná ruka v latinské tabulce | 90,6 | 89,8 | 88,0 | – | – | Deštné 24-4: doladění přidalo 0,8 bodu |
| latina v tabulce, 17. století | 86,8 | 71,6 | – | – | – | Nové Město n. M. 114-1 |
| tištěná tabulka s ručními údaji | 83–86 | 74–81 | – | – | – | Česká Třebová 1944, Ústí nad Orlicí 2061 |
| německý kurent 19. století, rychlý, v tabulce | 63,1 (nevede) | 55,5 | 63,8 | 65,8 | **TrOCR doladěný 70,2, se 4 paprsky 72,7** (bez doladění 58,8 a 62,2); kraken german_handwriting doladěný 60,0; rec_bohemica doladěný 47,2 | Rokytnice v Orl. h. 138-11 |

### Nalezená slova

- **Doladěný model najde víc vzácných slov:** proti PERO o třetinu (Malý Bor 02: 42,6 proti 31,5 % vzácných slov)
  až dvakrát (Horažďovice 05: 35,8 proti 17,7 %). Jmen s velkým písmenem v latině (Deštné 24-4) 50–54 % proti 9–38 %
  u startovního modelu.
- **Nejvíc najde hledání ve všech čteních naráz:** doladěné čtení PERO doplňuje, nenahrazuje (Malý Bor 02: doladěný
  62,5 %, s PERO 70,7 %, i s TužkouOCR 73,9 % slov; Horažďovice 05 s PERO 52,9 %; Litomyšl 1314 všechna čtení 67,6 %).
- **Doladěný TrOCR na české kurzívě** (Horažďovice K 1559 a K 1564, 800 řádků tréninku, 630 kontrolních) sám za doladěným PP-OCRv6
  zaostává: 75,3 proti 83,4 % znaků, 45,8 proti 47,1 % slov. Jako další čtení ale přidává: slov s velkým písmenem (shoda až na 1–2
  písmena) najde PP-OCRv6 83 %, s PERO 89 %, s TrOCR 90 %, všechna tři 92 %. Čte asi 1,6 s na řádek.
- **Transkribus Czech Handwriting M1** našel na česky psaných rukou víc než PERO (Horažďovice 05: 35,8 proti 24,1 %;
  Opočno: 27 proti 15 slovům ze 37), méně než doladěný model; s ním dohromady 52,6 %.
- Část zásahů je náhodná (totéž slovo jinde na straně): 12–32 % u všech čtení, v české části Opočna až 60 %.

### Co rozhoduje kromě modelu

- **Model jen pro svou ruku.** Na ruce jiného písaře čte doladěný model hůř, někdy hůř než PERO (Litomyšl 1314:
  59,9 proti 80,6 % na vlastní ruce). Ladí se proto každá ruka zvlášť a čtení se zapíše, jen když vede aspoň o 2 body.
- **Dělení na řádky.** Na husté šikmé ruce (Nové Město n. M. 114-2) najde TužkaOCR asi 40 % řádků, kraken blla
  všechny; doladění na řádcích blla dalo 86,0 % proti 64,4 % startu. Trénovat na řádcích téhož dělení, kterým se
  pak čte.
- **Čtení po základních linkách**, ne po obdélnících řádků: 86,0 proti 71,1 % (114-2), 89,8 proti 81,8 % (114-1).
- **Úhledná ruka** nepotřebuje doladění; stačí startovní model (rozhodne `shoda.tsv` při přípravě knihy).

### Claude

Claude je ve všech měřeních vzorem; jeho přesnost proti člověku změřená není. Srovnání modelů a nastavení:

- **Opus proti Sonnetu:** na Kadově 1 (1659–1703) četl Opus s effortem xhigh jména matek, dětí a místní jména znatelně
  přesněji než Sonnet s medium (test zároveň měnil i výřezy).
- **Effort high proti xhigh** (Opus, 20 kontrolních řádků Deštného 24-4): shoda 95 % znaků, každý se spletl v jiných
  jménech. Na přepis řádků pro doladění stačí high.
- **Fable proti Opusu** (Nový Hrádek 117-1, ruka r1745, 69 řádků; vzorem přepis Opusu zkontrolovaný člověkem): Fable
  s effortem high se shodl na 95,7 % znaků a 78,7 % slov; rozdíly jsou zčásti konvence (zkratky, æ, ij), zčásti
  sporná čtení jmen. Modely doladěné na obou přepisech čtou stejně (87,0 a 86,9 %). Fable tedy nečte lépe a je dražší;
  index ho dál nepoužívá. Na hustém řádkování vyřazuje řádky přísněji, sada pro doladění je pak menší.
- **Kontrolní řádky** má přepsat nebo zkontrolovat člověk: dva přepisy Clauda se shodují jen na 94–96 %.

### Co nečte nic a co se nezkoušelo

- **Hebrejštinu** nečte žádný z nástrojů.
- **Nezkoušeno:** latinka 19. století, tisk (fraktura), další ruce německého kurentu.

### Doporučení podle písma

| písmo | jednorázové hledání v knize | kniha, ve které se hledá opakovaně | nevyplatí se |
|---|---|---|---|
| čeština 17.–18. století, kurent i latinka | PERO Czech Handwritten; úzký úsek Transkribem Czech M1 | PP-OCRv6 doladěný na každou ruku, hledat ve všech čteních naráz | model jiné ruky bez kontroly; PERO Kurrent; Transkribus Old Czech; TrOCR bez doladění; kraken German |
| latina 18. století | PERO Czech Handwritten | PP-OCRv6 doladěný; úhlednou ruku startovní model | TrOCR bez doladění |
| německý kurent 19. století | PERO Kurrent | TrOCR doladěný na ruku (PP-OCRv6 na zkoušené ruce nevedl) | modely Transkribu pro němčinu |
| latinka 19. století | PERO Czech Handwritten | nezkoušeno | – |
| tisk, fraktura | PERO Czech Fraktur Printed | nezkoušeno | – |
| hebrejština | – | – | všechny nástroje |

Kdo zkusí jiné písmo nebo nástroj, napište výsledek do `doladeni.tsv` knihy, nebo do
[Diskuzí](https://github.com/pe-pan/matriky-index/discussions).
