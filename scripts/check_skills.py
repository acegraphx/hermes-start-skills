#!/usr/bin/env python3
"""Kontrola balíku skills: hlavičky SKILL.md, délka popisů, odkazy mezi skills a osobní údaje.

Spuštění z kořene repozitáře:  python3 scripts/check_skills.py   (Windows: py scripts\\check_skills.py)
Potřebuje jen Python 3.8+ bez dalších knihoven. Vrací 0, když je vše v pořádku, jinak 1.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")  # stejné pravidlo jako ve validátoru Hermesu
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
MAX_NAME = 64
MAX_DESCRIPTION = 60  # šířka rejstříku skills v Hermesu (skills.index_desc_limit)
MAX_LINES = 200

# Co nesmí být v žádném souboru balíku (osobní a tajné údaje).
PRIVATE_PATTERNS = [
    ("e-mailová adresa", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*[a-z]{2,}", re.I)),
    ("domovská složka na Linuxu", re.compile(r"/home/[a-z0-9_.-]+", re.I)),
    ("domovská složka na macOS", re.compile(r"/Users/(?!<)[A-Za-z0-9_.-]+")),
    ("domovská složka na Windows", re.compile(r"[A-Za-z]:\\+Users\\+(?!<)[^\\\s`'\"]+", re.I)),
    ("IP adresa", re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b")),  # loopback 127.0.0.1 je povolen
    ("token GitHubu", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("API klíč", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|\bxox[abpr]-[A-Za-z0-9-]{10,}")),
    ("telefonní číslo", re.compile(r"(?:\+420|\+421)\s?\d{3}\s?\d{3}\s?\d{3}")),
]
TEXT_SUFFIXES = {".md", ".py", ".txt", ".yaml", ".yml", ".json"}

errors: list[str] = []
warnings: list[str] = []


def error(msg: str) -> None:
    errors.append(msg)


def warn(msg: str) -> None:
    warnings.append(msg)


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def read_frontmatter(path: Path) -> tuple[dict, str] | None:
    """Hlavička SKILL.md jako slovník (jen jednoduché řádky klíč: hodnota) a text pod ní."""
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        warn(f"{path.relative_to(ROOT)}: soubor začíná znakem BOM, uložte ho jako UTF-8 bez BOM")
    if b"\r\n" in raw:
        warn(f"{path.relative_to(ROOT)}: konce řádků CRLF, v repozitáři mají být LF")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        error(f"{path.relative_to(ROOT)}: soubor není v UTF-8")
        return None
    text = text.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        error(f"{path.relative_to(ROOT)}: chybí hlavička začínající řádkem ---")
        return None
    end = text.find("\n---\n", 4)
    if end == -1:
        error(f"{path.relative_to(ROOT)}: hlavička není uzavřená řádkem ---")
        return None
    head, body = text[4:end], text[end + 5:]
    fields: dict[str, str] = {}
    for line in head.split("\n"):
        match = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if match:
            fields[match.group(1)] = unquote(match.group(2))
        related = re.match(r"^\s+related_skills:\s*\[(.*)\]\s*$", line)
        if related:
            fields["related_skills"] = related.group(1)
    return fields, body


def check_skill(folder: Path, all_names: set[str]) -> None:
    rel = folder.relative_to(ROOT)
    skill_md = folder / "SKILL.md"
    if not skill_md.is_file():
        error(f"{rel}: chybí SKILL.md")
        return
    parsed = read_frontmatter(skill_md)
    if parsed is None:
        return
    fields, body = parsed

    name = fields.get("name", "")
    if not name:
        error(f"{rel}: v hlavičce chybí name")
    elif name != folder.name:
        error(f"{rel}: name „{name}“ se neshoduje s názvem složky")
    elif len(name) > MAX_NAME or not NAME_RE.match(name):
        error(f"{rel}: name „{name}“ smí mít jen malá písmena, číslice, tečku, podtržítko a pomlčku (nejvýš {MAX_NAME} znaků)")

    description = fields.get("description", "")
    if not description:
        error(f"{rel}: v hlavičce chybí description")
    else:
        if len(description) > MAX_DESCRIPTION:
            error(f"{rel}: description má {len(description)} znaků, povoleno je nejvýš {MAX_DESCRIPTION}")
        if not description.endswith("."):
            warn(f"{rel}: description nekončí tečkou")

    version = fields.get("version", "")
    if not VERSION_RE.match(version):
        error(f"{rel}: version „{version}“ není ve tvaru 1.0.0")
    if fields.get("license") != "MIT":
        error(f"{rel}: license má být MIT")

    if not body.strip():
        error(f"{rel}: pod hlavičkou chybí text skillu")
    line_count = len(body.split("\n"))
    if line_count > MAX_LINES:
        error(f"{rel}: SKILL.md má {line_count} řádků textu, nejvýš {MAX_LINES}; podrobnosti patří do references/")

    for other in filter(None, (s.strip() for s in fields.get("related_skills", "").split(","))):
        if other not in all_names:
            warn(f"{rel}: related_skills uvádí skill „{other}“, který v balíku není")

    for mentioned in sorted(set(re.findall(r"skill(?:u|em|y)?\s+`([a-z0-9-]+)`", body))):
        if mentioned not in all_names:
            warn(f"{rel}: text odkazuje na skill „{mentioned}“, který v balíku není")


def check_private_data() -> None:
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or ".git" in path.parts or path.suffix.lower() not in TEXT_SUFFIXES | {""}:
            continue
        if path.resolve() == Path(__file__).resolve():
            continue  # vzory v tomto skriptu nejsou nález
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.split("\n"), start=1):
            for label, pattern in PRIVATE_PATTERNS:
                if pattern.search(line):
                    error(f"{path.relative_to(ROOT)}:{number}: {label}: {line.strip()[:120]}")


def check_readme(names: set[str]) -> None:
    readme = ROOT / "README.md"
    if not readme.is_file():
        error("README.md chybí")
        return
    text = readme.read_text(encoding="utf-8")
    for name in sorted(names):
        if f"| `{name}` |" not in text and f"**{name}**" not in text:
            error(f"README.md: v seznamu skills chybí {name}")
    sentence = "Nainstaluj si skills z ai.alesco.cz/skills a postupuj podle README."
    if sentence not in text:
        error("README.md: chybí instalační věta pro účastníky")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if not SKILLS.is_dir():
        print("CHYBA: složka skills/ neexistuje")
        return 1
    folders = sorted(p for p in SKILLS.iterdir() if p.is_dir() and not p.name.startswith((".", "_")))
    names = {p.name for p in folders}
    for folder in folders:
        check_skill(folder, names)
    check_readme(names)
    check_private_data()

    for msg in warnings:
        print(f"UPOZORNĚNÍ: {msg}")
    for msg in errors:
        print(f"CHYBA: {msg}")
    print(f"Zkontrolováno skills: {len(folders)} ({', '.join(sorted(names))})")
    if errors:
        n = len(errors)
        word = "chyba" if n == 1 else "chyby" if 2 <= n <= 4 else "chyb"
        print(f"Výsledek: {n} {word}, {len(warnings)} upozornění")
        return 1
    print(f"Výsledek: v pořádku, {len(warnings)} upozornění")
    return 0


if __name__ == "__main__":
    sys.exit(main())
