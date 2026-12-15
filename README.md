# Zombie Survival

2D top-down hra v Pythonu (Pygame). Ocitneš se v opuštěném městě plném zombíků a tvým úkolem je přežít co nejvíc vln. S každou vlnou jich přibývá, jsou rychlejší a odolnější. Po smrti se zobrazí obrazovka **Konec hry** se skóre a žebříčkem nejlepších výsledků.

## Spuštění

Potřebuješ Python 3.9+.

```bash
pip install -r requirements.txt
python main.py
```

(Funguje i `python -m zombie_survival`.) Hra nepotřebuje žádné obrázky ani zvukové soubory – grafika se kreslí a zvuky se generují přímo v kódu.

## Ovládání

| Klávesa / myš | Akce |
|---|---|
| **W A S D** (nebo šipky) | pohyb |
| **Myš** | míření |
| **Levé tlačítko myši** | střelba (automatické zbraně lze držet) |
| **G** / **pravé tlačítko myši** | hod granátu (dolétne ke kurzoru) |
| **R** | přebití |
| **1 – 8** / kolečko myši | výběr zbraně |
| **I** / **Tab** | inventář (zbraně, přílepky, batoh) |
| **E** | obchod (když stojíš u stánku obchodníka) |
| **ESC** / **P** | pauza (v multiplayeru hra běží dál) |
| **M** | zvuk zap./vyp. |
| **F11** / **Alt+Enter** | celá obrazovka (jde přepnout i tlačítkem v menu a v pauze; hra si volbu pamatuje v `config.json`) |

## Jak se hraje

- **Vlny** – po krátké pauze přijde další vlna. Za přežitou vlnu je bonus ke skóre a trocha zdraví navíc.
- **Pohyb** – hráč je pomalejší než dřív (175 px/s), takže se zombíkům hůř uhýbá. Od 2. vlny jsou *běžci* skoro stejně rychlí jako ty, proto se vyplatí kličkovat mezi překážkami a střílet z dálky.
- **Zombíci** – *běžný*, rychlý *běžec* (od 2. vlny) a pomalý, ale odolný *silák* (od 3. vlny; každá 5. vlna jich má víc). Zombíci obcházejí překážky a pronásledují tě (v multiplayeru nejbližšího hráče), dokud tě nedostanou.
- **Zbraně** – osm zbraní: pistole (nekonečná munice), brokovnice, samopal, útočná puška (prostřelí zombíky), revolver, bojová (automatická) brokovnice, kulomet a odstřelovačka (prostřelí až 4 zombíky). První čtyři se odemykají v zásobovacích bednách ve 2.–4. vlně, další čtyři v 5.–8. vlně; kteroukoli lze koupit v obchodě a mohou padnout i jako kořist ze zombíků.
- **Peníze a obchodník** – za každého zabitého zombíka dostaneš tolik peněz, kolik má bodů, a za přežitou vlnu `50 × číslo vlny`. Na mapě stojí u jedné z budov stánek s obchodníkem (zlatá šipka se symbolem `$` ukazuje, kde je). Když k němu přijdeš, stiskni **E**. Prodává:
  - **přílepky** – každá zbraň má tři sloty, optiku (kolimátor / optika), zásobník (zvětšený / rychlonabíječ) a hlaveň (zesílená / kompenzátor); do jednoho slotu jde jen jeden přílepek,
  - **zbraně** a **zásoby** (munice, granáty, lékárnička).
- **Inventář** (**I** / **Tab**) – seznam zbraní s jejich parametry, sloty pro přílepky a batoh s nenasazenými přílepky. Klik na přílepek v batohu ho nasadí na vybranou zbraň, klik na obsazený slot ho sundá. V sólo hře se při otevření inventáře/obchodu hra zastaví, v multiplayeru běží dál. Peníze, přílepky i zbraně má každý hráč vlastní.
- **Výbušniny**
  - *Granáty* (start 2, max. 6) – hodíš je klávesou **G** nebo pravým tlačítkem a dolétnou ke kurzoru; po 1,6 s vybuchnou. Poškození je největší uprostřed a k okraji klesá. Pozor, zraní i tebe a spoluhráče.
  - *Výbušné sudy* – červené sudy na mapě vybuchnou, když do nich střelíš (nebo je zasáhne jiný výbuch, takže se řetězí). Na začátku každé vlny se doplní.
- **Bonus každou minutu** – každých 60 s dostane celý tým na omezený čas jeden náhodný bonus (dvakrát po sobě nikdy stejný). Odpočet i aktivní bonus jsou nahoře na obrazovce:

  | Bonus | Trvání | Efekt |
  |---|---|---|
  | Rychlost | 20 s | pohyb ×1,5 |
  | Neomezené náboje | 15 s | střelba bez úbytku munice a bez přebíjení |
  | Dvojnásobný damage | 20 s | zbraně, granáty i sudy zraňují 2× víc |
  | Rychlá palba | 20 s | zbraně střílejí 2× rychleji |
  | Nezranitelnost | 8 s | nic ti neublíží |
- **Předměty** – lékárničky, munice, granáty a zbraně. Na začátku každé vlny se někde na mapě objeví zásobovací bedna (pro každého hráče jedna); šipka na okraji obrazovky ukazuje, kde leží. Předměty po čase zmizí.
- **Skóre** – body za každého zabitého zombíka (silnější = víc bodů) a bonus za každou přežitou vlnu.

## Žebříčky

V menu **Žebříčky** jsou tři tabulky Top 10: podle **skóre**, **dosažené vlny** a **počtu zabití**. U každého výsledku je jméno hráče (změníš ho v menu tlačítkem *Jméno*), režim (sólo / co-op) a datum. Ukládají se do `highscore.json`; starší soubor se správně načte.

## Multiplayer (kooperace v místní síti, 2–4 hráči)

1. Jeden hráč zvolí **Multiplayer → Hostovat hru**. V lobby uvidí svou IP adresu a port (výchozí `5555`).
2. Ostatní zvolí **Multiplayer → Připojit se** a zadají tuto adresu (např. `192.168.1.20` nebo `192.168.1.20:5555`).
3. Hostitel spustí hru, jakmile jsou v lobby alespoň dva hráči.

Hostitel počítá celou hru, ostatní posílají svůj vstup a vykreslují stav. Tým má společné skóre a vlny, ale každý má vlastní zbraně, munici, granáty a počet zabití. Se zvyšujícím se počtem hráčů přibývá zombíků. Padlý hráč sleduje spoluhráče a po konci vlny se oživí s polovinou zdraví; hra končí, když padnou všichni. Výsledek týmu se uloží do žebříčků každému hráči u něj v počítači.

Pozn.: pokud na hostiteli běží firewall, musí povolit příchozí TCP spojení na port 5555. Přes internet je nutné na routeru přesměrovat tento port.

## Struktura projektu

```
main.py                  vstupní bod
zombie_survival/
  game.py                menu, žebříčky, lobby, pauza, Game Over, hlavní smyčka
  session.py             jedna herní relace (hráči, zombíci, výbuchy, bonusy, kolize, vykreslení)
  entities.py            hráč, zombíci, kulky, granáty, sudy, předměty, částice
  effects.py             minutové bonusy (rychlost, munice, damage...)
  attachments.py         přílepky na zbraně (sloty a jejich vliv na parametry)
  shop.py                zboží obchodníka, ceny a nákup
  panel.py               obrazovka inventáře a obchodu
  weapons.py             definice zbraní a stav zásobníku
  waves.py               složení a tempo vln
  world.py               mapa města, překážky, obcházení překážek
  net.py                 TCP spojení, lobby, hostitel a klient
  netstate.py            snímek stavu hry pro klienty (a jeho aplikace)
  ui.py                  HUD, tlačítka, textové pole, tabulka žebříčku
  sound.py               procedurálně generované zvuky
  highscore.py           tři žebříčky a jejich ukládání
  config.py              nastavení (celá obrazovka, jméno, poslední IP)
  settings.py, utils.py  konstanty a pomocné funkce
tests/                   automatické testy
```

## Testy

```bash
python -m unittest discover -s tests
```

Testy běží bez okna i zvuku (používají SDL `dummy` ovladače) a ověřují mimo jiné zbraně, vlny, žebříčky, bonusy, granáty a sudy, kooperativní hru a síťovou komunikaci přes loopback (lobby, vstupy klientů, synchronizaci stavu i odpojení).