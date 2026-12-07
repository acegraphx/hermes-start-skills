# Diktování: podrobnosti pro agenta

Návod krok za krokem je v `SKILL.md`. Tady jsou podrobnosti, které se hodí při potížích nebo při otázkách uživatele.

## Jak to funguje

1. Server (`assets/server/server.py`) běží na tomto počítači na adrese `127.0.0.1` (port 8017, nebo první volný do 8030) a mluví protokolem, který Hermes Desktop používá pro živý přepis. Dekóduje řeč modelem Parakeet TDT 0.6B v3 doladěným na češtinu, ve formátu ggml Q4_K, knihovnou `parakeet.dll` z whisper.cpp (vydání b5907). Používá jen procesor: 4 vlákna, snížená priorita, aby uživatelovy programy měly přednost.
2. Plugin Hermesu `parakeet-diktovani` (poskytovatel přepisu `parakeet_diktovani`) posílá:
   - živé diktování z Hermes Desktopu na server (text naskakuje během mluvení),
   - soubory, tedy hlasovky z Telegramu a záložní přepis Desktopu, na server jako soubor,
   - když server neběží nebo nic nepřepíše, pošle soubor beze změny dosavadnímu přepisu uživatele (`stt.parakeet_diktovani.file_provider`, výchozí `local`).
3. Úloha Windows `Hermes_Diktovani` spouští po přihlášení skrytě `supervisor.py`; ten server hlídá a při pádu ho spustí znovu (za 5 s, při opakovaných pádech až za 5 min). Zastavení úlohy zastaví i server.

## Soubory po instalaci (`%LOCALAPPDATA%\hermes-diktovani`)

| Cesta | Co to je |
| --- | --- |
| `server.env` | nastavení serveru (port, model, vlákna); po změně restart: `Stop-ScheduledTask Hermes_Diktovani`, `Start-ScheduledTask Hermes_Diktovani` |
| `model\parakeet-cs-q4_k.bin` | model (`model\model.json` říká, která verze) |
| `dictionary.json` | slovník oprav (jména a značky, které model píše špatně); server ho načte sám do sekundy, bez restartu |
| `runtime\Release` | whisper.cpp b5907 pro Windows x64 (stažený z GitHubu, ověřený SHA256) |
| `python`, `venv`, `tools\uv` | vlastní Python 3.12 a knihovny serveru; Hermes je nepoužívá |
| `hunspell` | český slovník pro opravu velkých písmen po pauze |
| `logs` | logy serveru a supervisoru (bez textu diktátu a bez zvuku) |
| `backup` | zálohy `config.yaml`, původní nastavení přepisu (`previous-stt.json`), staré verze pluginu |
| `install.json` | port, způsob spouštění a cesty, které čtou ostatní skripty |

V Hermesu: složka pluginu `plugins\parakeet-diktovani` v domovské složce Hermesu a klíče v `config.yaml`:

```yaml
stt:
  provider: parakeet_diktovani
  streaming: true
  parakeet_diktovani:
    base_url: http://127.0.0.1:8017
    file_provider: local        # dosavadní stt.provider uživatele
    language: cs
plugins:
  enabled:
    - parakeet-diktovani
```

Volitelně `stt.parakeet_diktovani.file_route: provider`: hlasovky z Telegramu půjdou rovnou dosavadnímu přepisu, živé diktování zůstane místní.

## Slovník oprav

`dictionary.json` má seznam `terms` (slova, která po pauze nemají dostat malé písmeno) a `replacements` (`from` → `to`, celé slovo, bez ohledu na velikost písmen). Přidávej jen tvary, které nejsou běžné české slovo: oprava, která sedí na skutečné slovo, by kazila správný text. Příklad: `{"from": "hermez", "to": "Hermes"}`.

## Naměřená čísla

| Co | Výsledek |
| --- | --- |
| Přesnost, obecná čeština (FLEURS cs, 100 vět, 1999 slov) | 10,8 % chybných slov (původní model NVIDIA ve stejném formátu 13,2 %) |
| Přesnost, veřejné projevy jiné mluvčí (8 projevů, 3090 slov) | 4,0 % (původní 5,2 %) |
| Rychlost, Ryzen 3 PRO 5450U, 4 vlákna | první text asi 1 s, aktualizace asi každou 1 s, konec do 1 s po domluvení, hlasovka 15 s za 1 s |
| Paměť serveru | asi 0,8 GB (pracovní sada), v klidu bez zátěže procesoru |
| Instalace | asi 1 minuta při rychlém připojení (bez stahování modelu), na disku asi 0,8 GB |

Při plynulém čtení bez pauz je živý přepis o něco horší než přepis celého souboru (okno 10 až 12 s se musí dělit uprostřed věty). Při přirozeném diktování s pauzami je rozdíl malý.

## Licence a původ

Viz `NOTICE.md`. Stručně: model je odvozený z `nvidia/parakeet-tdt-0.6b-v3` (CC BY 4.0) a šíří se pod CC BY 4.0. Runtime whisper.cpp (MIT), uv, Python, knihovny a český slovník hunspell (GPL) se stahují při instalaci přímo od jejich autorů. Zkušební nahrávka je z FLEURS (CC BY 4.0).

## Omezení

- Jen Windows 10/11 x64. macOS, Linux a Windows na ARM zatím ne.
- Server přijme jedno živé diktování najednou; druhé současné (jiné okno, jiný profil) přepíše Desktop po skončení nahrávání.
- Jednání s více mluvčími a velmi dlouhé nahrávky nejsou cílem tohoto balíku.
