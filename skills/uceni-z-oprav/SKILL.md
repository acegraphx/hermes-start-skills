---
name: uceni-z-oprav
description: "Když tě opravím („tohle ne“, „příště…“): zapiš si pravidlo."
version: 1.0.0
author: Hermes start skills contributors
license: MIT
metadata:
  hermes:
    tags: [learning, skills, corrections, memory]
    related_skills: [osobni-wiki, presne-hlaseni]
---

# Učení z oprav

Platí, když tě uživatel opraví („tohle ne“, „zase jsi…“, „příště…“, „vždycky…“, „nikdy…“, „pamatuj si, že…“), když uděláš chybu, které by pravidlo zabránilo, a když jste spolu prošli postup, který se bude opakovat. Cíl: stejnou opravu uživatel nemusí říkat podruhé.

## Kam co patří

| Co | Kam |
|---|---|
| Jak dělat určitý druh práce: postup, kontrola, formát, past | skill, který tu práci řídí |
| Krátká osobní preference: tykání, délka odpovědí, oslovení, podpis | paměť (nástroj `memory`) |
| Fakt o firmě, lidech, zákaznících, projektech | osobní wiki (skill `osobni-wiki`) |
| Pokyn jen pro tenhle úkol | nikam, jen ho teď splň |

Když nevíš, zeptej se jednou větou: „Mám si to zapsat jako pravidlo na příště, nebo to platí jen teď?“

## Postup

1. Nejdřív oprav samotnou práci. Poučení zapiš hned potom, ve stejném chatu.
2. Najdi skill, který danou práci řídí (`skills_list`, pak `skill_view`). Když žádný není a práce se bude opakovat, založ nový (`skill_manage`, akce `create`) s obecným názvem podle druhu práce, ne podle jednoho případu: `nabidky-zakaznikum`, ne `nabidka-pro-novaka`.
3. Napiš pravidlo jako pokyn s důvodem, ne jako příběh: „Ceny v nabídkách ber jen z aktuálního ceníku, protože starší nabídky mají staré ceny.“ Bez dat, jmen zákazníků a popisu, co se stalo.
4. Jedno poučení, jedno pravidlo. Stačí nejmenší úprava, která by chybě zabránila. Když podobné pravidlo ve skillu už je, uprav ho, nepřidávej druhé.
5. Zapiš ho do oddílu, kam patří (`skill_manage`, akce `patch`). Historii nelep na konec.
6. Zkus si pravidlo v duchu na dvou případech: na tom, kde by chybě zabránilo, a na běžné práci, kterou nesmí zablokovat. „Nikdy nic neposílej“ je moc široké; „Nabídku pošli až po schválení uživatelem“ je správně.
7. Napiš uživateli jednou větou, co jsi kam zapsal: „Do skillu nabidky-zakaznikum jsem přidal: ceny jen z aktuálního ceníku.“

## Jak má skill vypadat

- Složka se jménem skillu a v ní soubor `SKILL.md`. Hlavička obsahuje `name` (malá písmena, číslice a pomlčky, stejně jako složka) a `description`: nejvýš 60 znaků, na začátku to, co uživatel řekne nebo kdy se skill hodí. Pod hlavičkou je samotný návod.
- Popis rozhoduje, jestli si skill příště vůbec načteš. Piš ho slovy uživatele („nabídka“, „faktura“), ne názvy nástrojů.
- Skill drž krátký, nejvýš zhruba 150 řádků. Podrobnosti patří do souboru ve složce `references/` vedle něj.
- Žádná hesla, klíče, rodná čísla ani citlivé údaje o zákaznících (pevné pravidlo).
- Nevymýšlej příkazy ani nastavení. Ověř je v nápovědě (`hermes <příkaz> --help`) nebo v dokumentaci Hermesu.

## Na co si dát pozor

- Skill, kam se jen přidávají historky, přestane být čitelný. Když narůstá, zestručni ho.
- Pravidla tak široká, že blokují běžnou práci.
- Skills, které přišly s Hermesem, neupravuj: Hermes je pak přestane aktualizovat. Pravidlo zapiš do vlastního skillu.
- Nový nebo upravený skill se plně projeví až v novém chatu.
- Když má uživatel zapnuté schvalování zápisů skills, úprava čeká na jeho souhlas. Řekni mu to.
- Skills ze startovního balíku jsou uživatelova kopie, upravovat je smíš. Při aktualizaci balíku se tvoje doplněná pravidla přenesou do nové verze (postup je v README balíku).

## Kontrola

- [ ] Pravidlo je pokyn s důvodem, ne příběh.
- [ ] Je ve skillu, který práci řídí, a nekoliduje s jiným pravidlem.
- [ ] Neblokuje běžnou práci.
- [ ] Uživatel ví, co a kam jsem zapsal.
