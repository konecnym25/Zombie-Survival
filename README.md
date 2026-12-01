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
| **R** | přebití |
| **1 – 4** / kolečko myši | výběr zbraně |
| **ESC** / **P** | pauza |
| **M** | zvuk zap./vyp. |
| **F11** / **Alt+Enter** | celá obrazovka (jde přepnout i tlačítkem v menu a v pauze; hra si volbu pamatuje v `config.json`) |

## Jak se hraje

- **Vlny** – po krátké pauze přijde další vlna. Za přežitou vlnu je bonus ke skóre a trocha zdraví navíc.
- **Zombíci** – *běžný*, rychlý *běžec* (od 2. vlny) a pomalý, ale odolný *silák* (od 3. vlny; každá 5. vlna jich má víc). Zombíci obcházejí překážky a pronásledují tě, dokud tě nedostanou.
- **Zbraně** – pistole (nekonečná munice), brokovnice, samopal a útočná puška (prostřelí zombíky). Nové zbraně se odemykají v zásobovacích bednách ve 2.–4. vlně, další se mohou objevit jako kořist ze zombíků.
- **Předměty** – lékárničky, munice a zbraně. Na začátku každé vlny se někde na mapě objeví zásobovací bedna; šipka na okraji obrazovky ukazuje, kde leží. Předměty po čase zmizí.
- **Skóre** – body za každého zabitého zombíka (silnější = víc bodů) a bonus za každou přežitou vlnu. Nejlepší výsledky se ukládají do `highscore.json`.

## Struktura projektu

```
main.py                  vstupní bod
zombie_survival/
  game.py                menu, nápověda, pauza, Game Over, hlavní smyčka
  session.py             jedna herní relace (logika hry, kolize, vykreslení světa)
  entities.py            hráč, zombíci, kulky, předměty, částice
  weapons.py             definice zbraní a stav zásobníku
  waves.py               složení a tempo vln
  world.py               mapa města, překážky, obcházení překážek
  ui.py                  HUD, tlačítka, text
  sound.py               procedurálně generované zvuky
  highscore.py           ukládání nejlepších výsledků
  settings.py, utils.py  konstanty a pomocné funkce
tests/                   automatické testy
```

## Testy

```bash
python -m unittest discover -s tests
```

Testy běží bez okna i zvuku (používají SDL `dummy` ovladače) a ověřují mimo jiné zbraně, vlny, ukládání rekordů, sbírání předmětů, kolize kulek se zdmi a to, že zombíci vždy najdou cestu k hráči.