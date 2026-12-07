---
name: diktovani
description: "Místní diktování a přepis hlasovek v češtině, bez cloudu."
version: 1.0.0
author: Hermes start skills contributors
license: MIT
metadata:
  hermes:
    tags: [dictation, speech-to-text, parakeet, voice, telegram, windows]
    related_skills: [presne-hlaseni]
---

# Diktování

Platí, když uživatel chce diktovat do Hermes Desktopu česky („nainstaluj diktování“, „chci mluvit místo psaní“), chce mít hlasovky z Telegramu přepsané v počítači, hlásí potíže s diktováním („text naskočí až po domluvení“, „diktování nefunguje“), nebo má přijít nový model diktování.

Co balík dělá: na počítači uživatele běží malý server s modelem rozpoznávání řeči Parakeet doladěným na češtinu (jen procesor, žádná grafická karta). Hermes Desktop pak při diktování ukazuje text už během mluvení a hlasovky z Telegramu přepisuje stejný model. Zvuk ani text neopouštějí počítač a nikam se neukládají. Když místní server neběží, přepis převezme to, co měl uživatel nastavené dřív (obvykle `local`).

Všechny skripty jsou ve složce `scripts/` tohoto skillu. Spouštěj je takto (cestu doplň):
`powershell -NoProfile -ExecutionPolicy Bypass -File "<složka skillu>\scripts\<skript>.ps1"`.
Složku skillu zjistíš nástrojem `skill_view` (pole `skill_dir`).

## Kdy balík nepoužít

- **Jen Windows 10/11 na procesoru Intel nebo AMD (x64).** Na macOS, Linuxu a Windows na ARM zatím nefunguje. Řekni to uživateli rovnou a nic neinstaluj.
- Počítač: aspoň 4 jádra procesoru a 8 GB RAM. Naměřeno na Ryzen 3 PRO 5450U (4 jádra, 8 vláken): první slova asi za 1 s, další přibývají zhruba každou sekundu, server bere při diktování asi 2 jádra a 0,8 GB RAM, v klidu nic. Na slabším počítači instalace varuje a diktování může zaostávat.
- Místo na disku asi 1 GB, stahuje se asi 0,5 GB (model 416 MB). Práva správce nejsou potřeba.

## Instalace (asi 5 až 10 minut)

1. Napiš uživateli jednou větou, co uděláš: nainstaluješ místní diktování, stáhne se asi 0,5 GB, Hermes se na konci přepne a Desktop bude potřeba jednou zavřít a znovu otevřít. Na souhlas nečekej, o instalaci požádal.
2. Spusť `install.ps1`. Když lektor rozdal model na flashce nebo sdílené složce, přidej `-ModelFile "<cesta k .bin>"` (ušetří stahování; skript soubor stejně ověří kontrolním součtem). Skript:
   - zkontroluje procesor, paměť a místo na disku (varování „POZOR“ přepiš uživateli, chybu „CHYBA“ řeš podle oddílu Potíže),
   - stáhne a ověří (SHA256) runtime whisper.cpp, model, Python a knihovny do `%LOCALAPPDATA%\hermes-diktovani`,
   - zaregistruje úlohu `Hermes_Diktovani`, která server spouští po každém přihlášení (když to Windows nedovolí, použije zástupce ve složce Po spuštění),
   - spustí server a ověří ho: musíš vidět řádky `HEALTH OK`, `FILE OK`, `STREAM OK`, `RESULT OK` a nakonec `HOTOVO`.
3. Spusť `enable-in-hermes.ps1`. Uloží si dosavadní přepis řeči jako zálohu, zazálohuje `config.yaml`, nainstaluje a zapne plugin `parakeet-diktovani` a nastaví `stt.provider: parakeet_diktovani`, `stt.streaming: true`, jazyk `cs`. Na konci požádá o restart gateway; ten proběhne až po dokončení tvé odpovědi.
4. Dokonči odpověď a skonči oddílem „Co uděláš ty“:
   - zavřít Hermes Desktop úplně, i ikonu v liště u hodin (pravé tlačítko, Ukončit), a znovu ho spustit,
   - otevřít nový chat, kliknout na mikrofon v poli pro zprávu a říct jednu dvě věty; slova mají naskakovat už během mluvení,
   - napsat ti, jestli text naskakoval průběžně, nebo až po skončení.
5. V novém chatu spusť `check.ps1`. Když uživatel potvrdí, že text naskakoval během mluvení, je hotovo. Když naskočil až po skončení, postupuj podle Potíží.

Hlášení piš podle skillu `presne-hlaseni`: co je nainstalované a kde, co jsi ověřil (řádky z kontroly) a co ověřit nešlo.

## Kontrola kdykoli

`check.ps1` nic nemění. Vypíše stav úlohy, jestli server běží, výsledek zkušebního přepisu veřejné nahrávky (soubor i živě) a nastavení Hermesu. `RESULT OK` znamená, že server funguje. `Hermes: stt.provider = parakeet_diktovani` znamená, že ho Hermes používá.

## Nový model

Lektor může vydat lepší model. Přijde jako nová verze tohoto skillu (změní se soubor `model.json`), nebo jako soubor `.bin` s kontrolním součtem SHA256.

- Po aktualizaci skillu spusť `swap-model.ps1` bez parametrů: vezme adresu, verzi a kontrolní součet z `model.json`.
- Se souborem: `swap-model.ps1 -ModelFile "<cesta>" -Sha256 <součet> -Version <název verze>`.
- Skript nový model nejdřív stáhne a ověří, server zastaví jen ve chvíli, kdy nikdo nediktuje, starý model nechá jako zálohu `.prev`, server spustí a otestuje. Když test neprojde, sám vrátí předchozí model. Hermes ani plugin se nemění a restart Desktopu není potřeba.
- Zpět na předchozí model: `swap-model.ps1 -Revert`.
- Model bez kontrolního součtu nenasazuj.

## Návrat

- Nejdřív vždy `rollback.ps1 -DryRun`: vypíše, co by udělal.
- `rollback.ps1` (režim `uplne`): Hermes zase používá původní přepis řeči, plugin se vypne a přesune do zálohy, server se zastaví a úloha zmizí. Složka s modelem zůstane.
- `rollback.ps1 -SmazatSoubory`: navíc smaže `%LOCALAPPDATA%\hermes-diktovani` (model, Python, zálohy configu).
- `rollback.ps1 -Rezim bez-streamingu`: Desktop přepíše diktát místně až po skončení nahrávání (když živý text dělá potíže).
- `rollback.ps1 -Rezim soubory-puvodne`: hlasovky z Telegramu půjdou zase přímo původnímu přepisu, živé diktování zůstane.
- Po návratu řekni uživateli, ať Desktop zavře a znovu spustí.

## Potíže

| Co vidíš | Co udělat |
| --- | --- |
| Text naskočí až po skončení diktování | Desktop úplně zavřít (i v liště) a spustit znovu. Pak `check.ps1`. Když `STREAM OK` a Hermes ukazuje `parakeet_diktovani`, je chyba v Desktopu: zkus jiný mikrofon a zavři jiné aplikace, které mikrofon drží. |
| `check.ps1`: server neodpovídá | Skript vypíše konec logu. Server spustíš znovu: `Start-ScheduledTask Hermes_Diktovani`, nebo znovu `install.ps1` (stažené soubory použije). |
| `CHYBA: kontrolní součet nesedí` | Stažený soubor je poškozený nebo podvržený. Spusť skript znovu; když se to opakuje, nic dalšího nedělej a řekni to uživateli. |
| `CHYBA: porty 8017 až 8030 jsou obsazené` | `install.ps1 -Port <volný port>`, potom znovu `enable-in-hermes.ps1`. |
| Hlasovka se přepsala hůř než obvykle | Místní server asi neběžel a přepis převzala záloha. `check.ps1`. |
| Pomalé, text zaostává | Slabý procesor nebo hodně zátěže. Zavři náročné aplikace; jinak `rollback.ps1 -Rezim bez-streamingu`. |

Logy jsou ve `%LOCALAPPDATA%\hermes-diktovani\logs` a neobsahují žádný text diktátu ani zvuk.

## Pravidla

- `config.yaml` neupravuj ručně ani ho celý nepřepisuj; skripty mění jen klíče `stt` přes `hermes config set` a zálohy dávají do `backup`.
- Zálohy ve složce `backup` nemaž.
- Nahrávky uživatele nikam neposílej a neukládej; ke kontrole slouží jen přiložená veřejná věta.
- Na nepodporovaném systému (macOS, Linux, Windows na ARM) nic neinstaluj a řekni proč.
- Podrobnosti (soubory, porty, naměřená čísla, licence) jsou v `README.md` vedle tohoto souboru.
