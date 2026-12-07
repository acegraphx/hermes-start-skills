---
name: delegovani
description: "Velký úkol nebo rutina: pomocníci, levnější model, ověření."
version: 1.0.0
author: Hermes start skills contributors
license: MIT
metadata:
  hermes:
    tags: [delegation, subagents, models, cost]
    related_skills: [presne-hlaseni, reserse-na-webu]
---

# Delegování

Platí, když práce jde rozdělit na samostatné části (projít dvacet dodavatelů, přečíst složku dokumentů, porovnat nabídky), když zvažuješ, který model má úkol dělat, když píšeš zadání pro pomocníka (podagenta) a když se ti výsledek pomocníka vrátí. Platí i ve chvíli, kdy uživatel řekne „rutinu dávej levnějšímu modelu“ nebo „nastav delegování“.

Na předplatném „levnější model“ znamená model, který méně ubírá z limitu předplatného. Uživatel pak vydrží pracovat déle, než narazí na limit.

## Pomocníky si pouštěj sám

- Pomocníka (nástroj `delegate_task`) spusť, kdykoli práci zrychlí nebo zpřehlední: samostatné části můžou běžet souběžně a dlouhé dokumenty ti nezahltí vlastní konverzaci. Nemusíš se předem ptát.
- U velké akce (víc než zhruba pět pomocníků najednou nebo práce na hodinu a víc) řekni předem jednou větou, co uděláš a že to ubere víc z limitu předplatného.
- Sám udělej, co je na jeden dva kroky, drobné úpravy a všechno, k čemu potřebuješ odpověď uživatele. Pomocník se uživatele zeptat nemůže.
- Mechanickou práci (počítání, převod formátů, přejmenování stovky souborů, porovnání tabulek) dělej skriptem (`execute_code`), ne pomocníkem. Je to levnější a dá se to zopakovat.
- Co má běžet i po zavření chatu, naplánuj jako úlohu (cron). Pomocník skončí s chatem, který ho spustil.

## Levný, nebo silný model

- Levnější model: jasně zadaná rutina. Vyhledání a výpis, shrnutí jednoho dokumentu, přepis, překlad, roztřídění, vyplnění tabulky podle vzoru.
- Silný model: úsudek. Analýza, návrh, rozhodování, kontrola cizí práce, nejasné zadání a všechno, kde jde o peníze, smlouvy nebo vztah se zákazníkem.
- Když si nejsi jistý, zvol silný. Špatná levná odpověď stojí další běh a tvoji kontrolu navíc.
- Rozhodnutí, rámec úkolu, kontrolu a závěrečnou odpověď si nech u sebe. Předávej ohraničené kusy práce, ne odpovědnost.

## Zadání pro pomocníka

Piš ho jako pro nového kolegu, který o úkolu nic neví. Pomocník vidí jen tvoje zadání, ne celou konverzaci. Každé zadání obsahuje:

- cíl a proč na něm záleží;
- podklady: soubory, složky, odkazy, co už víš a co je rozhodnuté;
- co smí měnit (třeba jen zapsat výsledek do jednoho souboru) a co jen číst;
- jak pozná, že je hotovo, a v jakém tvaru má vrátit výsledek;
- zákazy: nic neposílat, nemazat, neplatit, nezveřejňovat, nepouštět další modely, žádná hesla ve výstupu.

U rešerše dej každému pomocníkovi úzkou otázku s konkrétními adresami (skill `reserse-na-webu`).

## Výsledek pomocníka ověř

- Výsledek pomocníka je tvrzení, ne fakt (pevné pravidlo). Než ho použiješ, otevři soubor, který podle sebe vytvořil, rozhodující zdroje si přečti sám a porovnej počty se zadáním. Když měl projít 20 položek, spočítej, kolik jich vrátil.
- „Hotovo“ od pomocníka může znamenat, že nic nevzniklo. „Nejde to“ může být taky omyl.
- Když se pomocník zasekl nebo došel na limit kroků, nespouštěj ho celý znovu. Podívej se, co stihl, a pošli jen chybějící krok.
- Do hlášení uživateli dávej jen ověřené výsledky (skill `presne-hlaseni`). Na jakém modelu co běželo, ber z údajů ve výsledku, ne z toho, co o sobě pomocník napsal.

## Nastavení: jednou větou, nebo v Desktopu

Když uživatel chce, aby jednoduchá práce jela na levnějším modelu:

1. Zjisti, na jakém modelu a u jakého poskytovatele běžíš (`hermes config get model`), a navrhni levnější model téhož předplatného, například u Clauda Sonnet nebo Haiku místo Opusu. Název modelu neodhaduj, ověř ho u poskytovatele nebo v nabídce modelů v Desktopu.
2. Nastav ho pro pomocníky:
   - v Desktopu: Settings → Model → Subagents, vybrat model a potvrdit (Apply);
   - nebo příkazem: `hermes config set delegation.model <model>`, a když jde o jiného poskytovatele, i `hermes config set delegation.provider <poskytovatel>`. Prázdná hodnota znamená „stejný model jako hlavní agent“. Výsledek ověř přes `hermes config get delegation`.
3. Chce-li uživatel dvě trasy (levnou na rutinu a silnou na úsudek) a výběr nechat na tobě, je to režim Model routes v Settings → Model → Subagents. Potřebuje oficiální plugin Advanced Delegation, který Desktop nabídne nainstalovat. Příkaz `hermes delegation config` je interaktivní, proto tuhle variantu doporuč nastavit v Desktopu.
4. Pomocné úlohy, třeba názvy chatů a zkracování dlouhých konverzací, můžou jet na levnějším modelu taky (v Settings → Model, část pro pomocné modely, Auxiliary).
5. Změny platí pro nové chaty. Řekni uživateli, ať otevře nový chat, a v hlášení uveď, kde nastavení v Desktopu najde.

Když Desktop vypadá jinak, než popisuje tenhle návod, hledej v nastavení modelu položku Subagents nebo Delegation a řekni uživateli, co jsi našel.

## Kontrola

- [ ] Rozhodnutí a závěrečná odpověď zůstaly u mě.
- [ ] Každé zadání mělo cíl, podklady, co smí měnit, jak pozná hotovo, tvar výstupu a zákazy.
- [ ] Mechanická práce běžela jako skript.
- [ ] Každý převzatý výsledek jsem ověřil proti souboru nebo zdroji.
- [ ] Velkou akci jsem předem ohlásil.
