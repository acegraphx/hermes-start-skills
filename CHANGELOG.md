# Změny

Každá verze uvádí, které skills se změnily. Při aktualizaci postupuje agent podle oddílu Aktualizace v README.

## 1.1.1 – 2026-12-08

- `diktovani`: nový model Parakeet `cs-a3` (GitHub Release `diktovani-model-cs-a3`, CC BY 4.0), trénovaný na 109 min diktátů (`cs-a2` na 35 min). Proti `cs-a2` na kontrolních nahrávkách obecná čeština (FLEURS) 10,81 → 10,66 % a diktáty 8,1 → 7,94 % chybovosti slov; rozdíly jsou malé. Kdo má diktování nainstalované, přejde spuštěním `scripts\swap-model.ps1` (návrat `-Revert`); nová instalace stáhne `cs-a3` sama.

## 1.1.0 – 2026-12-07

- Nový skill `diktovani`: místní diktování v češtině pro Windows 10/11 x64 (živý text v Hermes Desktopu, hlasovky z Telegramu). Model Parakeet doladěný na češtinu je ke stažení z GitHub Release `diktovani-model-cs-a2` (CC BY 4.0, připsání v `skills/diktovani/NOTICE.md`).
- README: osm skills, věta pro instalaci místního diktování.
- `scripts/check_skills.py`: IP kontrola povoluje loopback 127.0.0.1.
- `.gitattributes`: skripty `.ps1` se ukládají beze změny (UTF-8 s BOM, CRLF), `.wav` a `.bin` jako binární soubory.

## 1.0.0 – 2026-12-07

- První verze: psani-bez-slopu, presne-hlaseni, reserse-na-webu, delegovani, uceni-z-oprav, osobni-wiki, zapis-z-porady.
- Instalace jednou větou („Nainstaluj si skills z ai.alesco.cz/skills a postupuj podle README.“) bez Gitu a bez přihlášení ke GitHubu: skills se kopírují do profilu agenta, wiki se zakládá v Dokumentech.
- Kontrolní skript `scripts/check_skills.py`.
