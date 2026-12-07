# Startovní balík skills pro Hermes Agenta

Osm skills pro Hermes Agenta v češtině, pro majitele a týmy malých firem. Agent s nimi píše lidskou češtinou, poctivě hlásí, co udělal, hledá na webu se skutečnými zdroji, posílá jednoduchou práci levnějšímu modelu, učí se z vašich oprav, vede vaši osobní wiki a dělá zápisy z porad. Programovat nemusíte.

Skill je textový návod v souboru `SKILL.md`. Hermes má v seznamu jen krátký popis každého skillu a celý návod si přečte, až když se hodí k úkolu. Textové skills do počítače nic neinstalují, jen mění, jak agent pracuje. Výjimka je `diktovani`: to na Windows nainstaluje místní server s rozpoznáváním řeči. Všechny soubory jsou čitelný text, můžete si je prohlédnout ve složce [skills](skills/).

## Osm skills

| Skill | Co agent dělá |
| --- | --- |
| `psani-bez-slopu` | E-maily, nabídky a texty píše pravdivě a přirozenou češtinou, bez vaty a bez slibů, které jste nedali. |
| `presne-hlaseni` | Odliší, co udělal, co ověřil a co ne, a každou zprávu o práci zakončí oddílem „Co uděláš ty“. |
| `reserse-na-webu` | Aktuální fakta bere jen ze stránek, které opravdu otevřel, s odkazem u každého tvrzení a s přiznanými mezerami. |
| `delegovani` | Rutinu pošle levnějšímu modelu, velkou práci rozdělí mezi pomocníky a jejich výsledky si ověří. |
| `uceni-z-oprav` | Když ho opravíte, zapíše si pravidlo i s důvodem do skillu, kterého se týká, a chybu příště neopakuje. |
| `osobni-wiki` | Vede složku s poznámkami o firmě, lidech, zákaznících, projektech a postupech. „Poznamenej si“ jde do wiki a „nastuduj si nás“ z ní udělá první stránky z vašeho webu a dokumentů. |
| `zapis-z-porady` | Z přepisu nebo poznámek udělá zápis s rozhodnutími, úkoly (kdo, co, do kdy) a otevřenými otázkami. |
| `diktovani` | Místní diktování v češtině na Windows 10/11 x64: text naskakuje při mluvení v Hermes Desktopu a hlasovky z Telegramu se přepisují v počítači. Model je doladěný Parakeet, CC BY 4.0; připsání autora je v [NOTICE.md](skills/diktovani/NOTICE.md). |

## Instalace

> Nainstaluj si skills z ai.alesco.cz/skills a postupuj podle README.

Tuhle větu napište svému Hermesovi, v Hermes Desktopu nebo v Telegramu. Zbytek udělá agent podle kroků níže, trvá to pár minut. Git ani nic jiného instalovat nemusíte a přihlášení ke GitHubu není potřeba.

Místní diktování (jen Windows 10/11 x64) si přidáte samostatně, touto větou:

> Nainstaluj mi i místní diktování z balíku.

Agent pak postupuje podle skillu `diktovani`.

Pro agenta: kroky instalace jsou v oddílu Postup pro agenta hned pod tímto odstavcem. Když je z této stránky nevidíš celé (některé nástroje při převodu stránky vynechají text seznamů), přečti si tento README v surové podobě: https://raw.githubusercontent.com/acegraphx/hermes-start-skills/main/README.md

### Postup pro agenta

Uživatel tě sem poslal, aby sis nainstaloval tento balík. Postupuj po krocích 1 až 11 a žádný nevynechej. Nic neoznačuj za hotové, co jsi neudělal a neověřil.

**Krok 1.** Napiš uživateli jednou větou, co uděláš: stáhneš 8 skills z tohoto veřejného repozitáře, nakopíruješ je do svého profilu, založíš osobní wiki a položíš 2 až 3 otázky. Na souhlas nečekej, o instalaci tě požádal. S uživatelem mluv jeho jazykem, i v krátkých průběžných zprávách.

**Krok 2.** Stáhni balík do dočasné složky, třeba do té, kterou vytvoří `mktemp -d` (v terminálu Hermesu vznikne v jeho složce pro dočasné soubory). Když funguje `git --version`, stáhni ho příkazem `git clone --depth 1 https://github.com/acegraphx/hermes-start-skills.git <dočasná složka>/hermes-start-skills`. Na macOS spusť git, jen když `xcode-select -p` skončí bez chyby; jinak by git otevřel okno s instalací vývojářských nástrojů.

Bez gitu stáhni ZIP `https://github.com/acegraphx/hermes-start-skills/archive/refs/heads/main.zip` (například `curl -L -o <soubor.zip> <adresa>`) a rozbal ho: na macOS a Linuxu `unzip -q <soubor.zip> -d <dočasná složka>`, na Windows `powershell.exe -NoProfile -Command "Expand-Archive -Path '<soubor.zip>' -DestinationPath '<dočasná složka>'"`. Stejně dobře poslouží Python v nástroji `execute_code` (`urllib.request` a `zipfile`). Rozbalená složka se jmenuje `hermes-start-skills-main`.

Nepoužívej `hermes skills install` ani `hermes skills tap`. Chodí přes API GitHubu, které má bez přihlášení limit 60 požadavků za hodinu na jednu IP adresu, a v učebně, kde je hodně lidí na jedné síti, se limit rychle vyčerpá.

**Krok 3.** Zkontroluj stažený balík. Ve složce `skills/` musí být 8 podsložek a v každé soubor `SKILL.md`: `psani-bez-slopu`, `presne-hlaseni`, `reserse-na-webu`, `delegovani`, `uceni-z-oprav`, `osobni-wiki`, `zapis-z-porady` a `diktovani`. Přečti si celý tento README a každý `SKILL.md`. Jsou to jen texty, žádný skript se při instalaci nespouští.

**Krok 4.** Zjisti složku skills svého profilu. Je to podsložka `skills` v domovské složce Hermesu, kterou v terminálu ukáže `echo $HERMES_HOME`. Na Windows to bývá `C:\Users\<jméno>\AppData\Local\hermes`, na macOS `~/.hermes` a u pojmenovaného profilu `…/profiles/<jméno profilu>`. Když je proměnná prázdná, `hermes config path` vypíše cestu k souboru `config.yaml` a složka `skills` leží vedle něj.

**Krok 5.** Nakopíruj osm složek ze `skills/` do `<složka skills>/hermes-start/` (složku `hermes-start` vytvoř). Když tam skill se stejným jménem už je, nepřepisuj ho potichu: porovnej soubory, a když se liší, postupuj podle oddílu Aktualizace. Když má uživatel zapnuté schvalování zápisů skills (`hermes config get skills.write_approval` vrátí `true`), soubory nekopíruj, ale vytvoř každý skill nástrojem `skill_manage` (kategorie `hermes-start`), aby zápis prošel jeho schválením. Výjimka je `diktovani`: obsahuje binární soubory (zvukový test), které `skill_manage` nepřenese. Napiš uživateli, že tuhle jednu složku zkopíruješ celou běžným kopírováním, a udělej to až po jeho souhlasu v chatu.

**Krok 6.** Ověř instalaci: nástroj `skills_list` (nebo příkaz `hermes skills list`) musí ukázat všech osm skills a `skill_view` musí načíst `osobni-wiki`. Když některý chybí, zjisti proč a oprav to, než budeš pokračovat.

**Krok 7.** Založ osobní wiki podle skillu `osobni-wiki`, oddíl Založení: složka, podsložky, `index.md`, `log.md` a řádek v paměti s cestou k wiki a pravidlem „poznamenej si = zápis do wiki“.

**Krok 8.** Smaž dočasnou složku se staženým balíkem. Když Hermes mazání bez schválení nepustí a uživatel ho neschválí, nech ji být a řekni to: leží ve složce Hermesu pro dočasné soubory a Hermes ji sám smaže po 24 hodinách.

**Krok 9.** Polož uživateli v jedné zprávě tři otázky a počkej na odpověď: „Jak se jmenuje vaše firma, čím se zabývá a jakou má webovou adresu?“, „Tykáte, nebo vykáte zákazníkům v e-mailech, a jak se podepisujete?“ a „Které dokumenty nebo složky mám projít, až mi napíšete ‚nastuduj si nás‘? (Můžete odpovědět i později.)“

**Krok 10.** Odpovědi ulož: firmu a web do stránky `firma.md` ve wiki (zdroj „řekl uživatel“ s datem, stránku zapiš do `index.md` a změnu do `log.md`), tykání a podpis do paměti a dokumenty ke studiu do `firma.md` pod nadpis „Zdroje k nastudování“. Když na některou otázku neodpoví, nic si nedomýšlej.

**Krok 11.** Napiš závěrečné hlášení podle skillu `presne-hlaseni`: co jsi nainstaloval a kam, jak jsi to ověřil, kde je wiki a co se nepovedlo. Skonči oddílem „Co uděláš ty“: otevřít nový chat (v Desktopu Ctrl+N, na Macu Cmd+N, v Telegramu `/new`), protože seznam skills se načítá na začátku chatu. V novém chatu pak stačí napsat „Nastuduj si nás“.

## Co se kam uložilo

| Co | Kde |
| --- | --- |
| Osm skills | `skills/hermes-start/` v domovské složce Hermesu; v Desktopu je uvidíte v Capabilities → Skills |
| Osobní wiki | složka `Wiki` v Dokumentech (podsložky `lide`, `zakaznici`, `projekty`, `postupy`, `zdroje`, soubory `index.md` a `log.md`) |
| Paměť agenta | cesta k wiki, pravidlo „poznamenej si = zápis do wiki“, tykání a podpis |

Wiki je obyčejná složka s textovými soubory. Otevřete ji v jakémkoli editoru, třeba v Poznámkovém bloku, nebo v aplikaci Obsidian. Zálohujete ji jako jakoukoli jinou složku.

## Co agentovi napsat

| Věta | Skill |
| --- | --- |
| „Napiš odpověď zákazníkovi na tenhle e-mail.“ | `psani-bez-slopu` |
| „Zjisti, kolik stojí … u tří dodavatelů v našem kraji.“ | `reserse-na-webu` |
| „Poznamenej si, že Novákovi chtějí fakturu vždycky do 5. v měsíci.“ | `osobni-wiki` |
| „Co víš o firmě Novák stavby?“ | `osobni-wiki` |
| „Nastuduj si nás.“ | `osobni-wiki` (úvodní nastudování webu a dokumentů) |
| „Udělej zápis z porady.“ a k tomu přepis porady | `zapis-z-porady` |
| „Rutinu dávej levnějšímu modelu.“ | `delegovani` |
| „Tohle příště dělej jinak: …“ | `uceni-z-oprav` |

Jména v příkladech jsou smyšlená.

## Aktualizace

Napište agentovi:

> Aktualizuj startovní balík skills z ai.alesco.cz/skills podle README.

Postup pro agenta: stáhni novou verzi stejně jako v kroku 2 instalace a přečti si `CHANGELOG.md`. Každý skill porovnej se svou kopií v `<složka skills>/hermes-start/`. Pravidla, která jsi do své kopie mezitím dopsal podle skillu `uceni-z-oprav`, přenes do nové verze. Než cokoli přepíšeš, ukaž uživateli krátce, co se změní, a počkej na souhlas. Pak ověř instalaci jako v kroku 6, smaž stažené soubory a nahlas výsledek s doporučením otevřít nový chat.

## Odinstalace

Napište agentovi „Odinstaluj startovní balík skills.“ Agent smaže složku `skills/hermes-start/` ve své domovské složce. Wiki i paměť zůstanou, dokud je nebudete chtít smazat.

## Pro správce balíku

| Cesta | Obsah |
| --- | --- |
| `skills/` | 8 skills, každý ve vlastní složce se souborem `SKILL.md` |
| `scripts/check_skills.py` | kontrola hlaviček, délky popisů, odkazů mezi skills a osobních údajů |
| `CHANGELOG.md` | změny podle verzí |
| `LICENSE` | licence MIT |

Před každou změnou spusťte kontrolu `python3 scripts/check_skills.py` (na Windows `py scripts\check_skills.py`). Stačí Python 3, nic dalšího. Každá změna skillu zvýší jeho `version` a dostane řádek v `CHANGELOG.md`.

Balík pro vývojářské týmy (plánování změn v kódu, nezávislá kontrola kódu, firemní mozek v Gitu) je samostatně v [acegraphx/hermes-team-skills](https://github.com/acegraphx/hermes-team-skills). Hermes má i vlastní volitelný skill `llm-wiki`, laděný na výzkum; `osobni-wiki` je jednodušší verze pro malou firmu.

## Licence

MIT, viz [LICENSE](LICENSE).

Model skillu `diktovani` je odvozený z modelu NVIDIA a šíří se pod CC BY 4.0. Připsání:

> This model is a derivative of "parakeet-tdt-0.6b-v3" by NVIDIA Corporation, https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3 (revision 541d1f99c6b0c3cd0b11a95167540bb8edefd82b), used under the Creative Commons Attribution 4.0 International license (CC BY 4.0), https://creativecommons.org/licenses/by/4.0/.

Úplné znění a licenční kontrola: [skills/diktovani/NOTICE.md](skills/diktovani/NOTICE.md).
