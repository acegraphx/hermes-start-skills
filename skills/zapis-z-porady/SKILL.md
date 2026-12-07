---
name: zapis-z-porady
description: "Zápis z porady z přepisu či poznámek: rozhodnutí a úkoly."
version: 1.0.0
author: Hermes start skills contributors
license: MIT
metadata:
  hermes:
    tags: [meetings, minutes, tasks, transcripts]
    related_skills: [osobni-wiki, psani-bez-slopu, presne-hlaseni]
---

# Zápis z porady

Platí, když uživatel pošle přepis porady, schůzky nebo hovoru, svoje poznámky, hlasovku nebo nahrávku a chce z nich zápis, úkoly nebo shrnutí („udělej zápis“, „co jsme se dohodli“, „sepiš úkoly z porady“).

## Vstup

1. Přepis z Teams, Zoomu, Google Meet nebo jiného nástroje, případně poznámky, zpracuj celý, ne jen začátek.
2. Nahrávku přepiš nástrojem na přepis řeči, který máš k dispozici. Když žádný nemáš, řekni to a požádej o přepis z nástroje, ve kterém porada běžela.
3. Zkontroluj, že přepis pokrývá celou poradu: porovnej délku nahrávky s prvním a posledním časem v přepisu. Chybějící úsek přiznej v zápisu.

## Postup

1. Přečti celý přepis. Mluvčí urči podle obsahu: kdo se ptá, kdo slibuje, kdo vysvětluje. Jména uváděj jen ta, která zazněla, jsou v přepisu nebo ti je řekl uživatel. Jinak piš „mluvčí A“, „mluvčí B“.
2. Přepis komolí jména, firmy, místa a čísla. Oprav je podle wiki (skill `osobni-wiki`) a souvislostí. Co nejde opravit s jistotou, označ otazníkem.
3. Zachovej, jak silně co zaznělo: „zkusím“ není „udělám“, „možná v pátek“ není „v pátek“, „zvážíme“ není rozhodnutí.
4. Úkol bez jasného vlastníka nebo termínu nedomýšlej. Napiš „kdo: ?“ nebo „termín: nezazněl“ a dej ho mezi otevřené otázky. Odhad vlastníka nebo termínu označ „(návrh)“.
5. Nápady, vtipy a zamítnuté možnosti nejsou rozhodnutí.
6. Napiš zápis podle šablony níže.

## Šablona zápisu

```markdown
# Zápis: <téma>

Datum: <datum> · Kde: <místo nebo nástroj> · Účastníci: <jen ti, o kterých víš>
Zdroj: <přepis, poznámky nebo nahrávka, délka>

## Shrnutí
<Tři až pět vět: o čem porada byla a k čemu došla.>

## Rozhodnutí
- <Co se rozhodlo.> (<čas v přepisu, pokud je>)

## Úkoly
| Kdo | Co | Do kdy | Čas v přepisu |
|---|---|---|---|
| <jméno> | <úkol> | <termín, nebo „nezazněl“> | <12:40> |

## Termíny a další schůzky
- <datum, čas, co>

## Otevřené otázky
- <co zůstalo nevyřešené, chybějící vlastníci a termíny>

## Nejistá místa
- <nesrozumitelné pasáže, nejistá jména a čísla, chybějící úsek přepisu>
```

Piš podle skillu `psani-bez-slopu`: krátké věty, bez vaty, jména a čísla přesně podle zdroje.

## Co se zápisem dál

1. Zápis ulož do osobní wiki jako zdroj (`zdroje/<datum>-porada-<tema>.md`), pokud uživatel nechce jinam.
2. Rozhodnutí a úkoly propiš na stránky projektů nebo zákazníků s odkazem na zápis. Mají jistotu „nízká, čeká na potvrzení“, dokud zápis nepotvrdí uživatel nebo jiný účastník porady.
3. Zápis nikomu neposílej a úkoly ani termíny nezakládej do kalendáře nebo úkolníku, dokud to uživatel neschválí. Nabídni to jako další krok.
4. Nahlas výsledek podle skillu `presne-hlaseni`: kde je zápis, kolik je rozhodnutí a úkolů, co zůstalo nejasné. Skonči oddílem „Co uděláš ty“, třeba „potvrď vlastníky úkolů 2 a 4“.

## Kontrola

- [ ] Zpracoval jsem celý přepis a chybějící úsek je přiznaný.
- [ ] Žádné jméno, termín ani vlastník úkolu není domyšlený bez označení.
- [ ] „Zkusím“ jsem nezměnil na „udělám“.
- [ ] Nic jsem neodeslal ani nezaložil bez souhlasu.
