"""Text post-processing for Parakeet live dictation: phrase-boundary casing and a replacement dictionary.

Used by server.py for everything it sends to a client (committed `lines[].text`, `buffer_transcription`, the final)
and for native Parakeet file transcripts; never for responses forwarded from an upstream server.

Casing: Parakeet capitalizes the first word of every freshly decoded window. When such a phrase continues a sentence
(the text before it is non-empty and does not end with . ? ! ... plus optional closing quotes/brackets), the first
letter of its first word is lowercased when the word is not a dictionary term (nor the first word of a multi-word
term), has no capital after its first letter (BIG, GitHub) and its lowercase form is a valid Czech word (hunspell
cs_CZ via spylls), so Windows, Google, Danovi, Praha stay. Without a working checker the casing fix is off.

Replacements: whole-word, case-insensitive, longest `from` first, one precompiled regex per dictionary version. A
lowercase `to` is capitalized when the match is capitalized at a sentence start. The JSON file is stat'ed at most
once per second; an unreadable or invalid file keeps the last good version (logged once, shown in /health).
No transcript text is ever logged.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional

LOG = logging.getLogger("hermes-parakeet-live")
# Defaults next to this file; the package's server.env names both paths explicitly (PARAKEET_DICT_PATH,
# PARAKEET_HUNSPELL). hunspell cs_CZ (GPL, LibreOffice dictionaries) is downloaded by the installer, not shipped.
_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DICT_PATH = os.path.join(_HERE, "dictionary.json")
DEFAULT_HUNSPELL = os.path.join(_HERE, "hunspell", "cs_CZ")  # cs_CZ.aff + cs_CZ.dic
SCHEMA = 1
RELOAD_INTERVAL_S = 1.0
MAX_DICT_BYTES = 2 * 1024 * 1024
_CACHE_MAX = 200_000
_CLOSERS = "\"'`\u2019\u201d\u201c\u00bb\u00ab\u203a\u2039)]}"
_OPENERS = "\"'`\u2018\u2019\u201c\u201d\u201e\u201a\u00ab\u00bb\u2039\u203a([{"
SENTENCE_END = re.compile("[.?!\u2026][" + re.escape(_CLOSERS) + r"]*\s*$")
_LEAD = re.compile(r"[\s" + re.escape(_OPENERS) + "]*")
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*")


def norm(text: str) -> str:
    """Matching key of a `from` phrase: single spaces, lowercase."""
    return " ".join(text.split()).lower()


def _inner(phrase: str) -> str:
    return r"\s+".join(re.escape(w) for w in phrase.split())


def phrase_pattern(phrase: str) -> str:
    """Whole-word regex for a phrase: Unicode word boundaries, a hyphen counts as part of a word."""
    return r"(?<![\w-])" + _inner(phrase) + r"(?![\w-])"


def ends_sentence(text: str) -> bool:
    return SENTENCE_END.search(text) is not None


def _sentence_start(before: str, start_ok: bool) -> bool:
    core = before.rstrip(" \t\r\n" + _OPENERS)
    return start_ok if not core else ends_sentence(core)


def first_word(text: str) -> Optional[tuple[int, str]]:
    """(offset, word) of the first word when the text starts with it (after spaces and opening quotes)."""
    m = _WORD.match(text, _LEAD.match(text).end())
    return (m.start(), m.group(0)) if m else None


def iso(ts: Optional[float]) -> Optional[str]:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate(data: Any) -> dict[str, Any]:
    """Normalized copy of a schema-1 dictionary; ValueError when the structure is invalid."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError("dictionary must be a JSON object with schema 1")
    terms, reps, blocked = data.get("terms", []), data.get("replacements", []), data.get("blocked", [])
    if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
        raise ValueError("terms must be a list of non-empty strings")
    if not isinstance(blocked, list) or not all(isinstance(b, str) and b.strip() for b in blocked):
        raise ValueError("blocked must be a list of non-empty strings")
    if not isinstance(reps, list):
        raise ValueError("replacements must be a list")
    out = []
    for r in reps:
        if not (isinstance(r, dict) and isinstance(r.get("from"), str) and isinstance(r.get("to"), str)
                and _WORD.search(r["from"]) and r["to"].strip()):
            raise ValueError("every replacement needs non-empty string 'from' and 'to'")
        out.append({"from": norm(r["from"]), "to": " ".join(r["to"].split())})
    return {"terms": [" ".join(t.split()) for t in terms], "replacements": out,
            "blocked": [norm(b) for b in blocked]}


class CzechChecker:
    """hunspell cs_CZ through spylls (pure Python); lookups are cached. Never raises after construction."""

    def __init__(self) -> None:
        self._dic: Any = None
        self._cache: dict[str, bool] = {}
        self.path: Optional[str] = None
        self.error: Optional[str] = "not loaded"
        self.load_s: Optional[float] = None
        self.engine = "spylls"

    @property
    def available(self) -> bool:
        return self._dic is not None

    def load(self, base: str) -> bool:
        """Load <base>.aff/.dic; on any failure the checker stays unavailable (casing fix disabled)."""
        t0 = time.perf_counter()
        self.path, self._dic, self._cache = base, None, {}
        try:
            from importlib.metadata import version
            from spylls.hunspell import Dictionary
            self.engine = f"spylls {version('spylls')}"
            dic = Dictionary.from_files(base)
            if not dic.lookup("potom") or dic.lookup("qxzvbnw"):
                raise ValueError("cs_CZ sanity check failed")
            self._dic, self.error = dic, None
        except Exception as exc:  # noqa: BLE001 - reported in /health; the server keeps running
            self.error = f"{type(exc).__name__}: {str(exc)[:200]}"
        self.load_s = round(time.perf_counter() - t0, 2)
        return self.available

    def _accepts(self, word: str) -> bool:
        hit = self._cache.get(word)
        if hit is None:
            try:
                hit = bool(self._dic.lookup(word))
            except Exception:  # noqa: BLE001
                hit = False
            if len(self._cache) >= _CACHE_MAX:
                self._cache.clear()
            self._cache[word] = hit
        return hit

    def is_common_word(self, word: str) -> bool:
        """The lowercase form is a valid Czech word (Potom, Mu: yes; Windows, Google, Danovi, Praha: no)."""
        return bool(word) and self.available and self._accepts(word.lower())

    def is_known_word(self, word: str) -> bool:
        """Accepted as written or in lowercase (brousu, faun, Praha: yes; tailescale: no)."""
        return bool(word) and self.available and (self._accepts(word) or self._accepts(word.lower()))

    def status(self) -> dict[str, Any]:
        return {"available": self.available, "casing_fix": self.available, "engine": self.engine,
                "path": self.path, "load_seconds": self.load_s, "error": self.error}


class Compiled:
    """One immutable dictionary version: terms, the replacement map and its single precompiled regex."""

    def __init__(self, data: Optional[dict[str, Any]] = None) -> None:
        data = data or {"terms": [], "replacements": [], "blocked": []}
        self.terms: list[str] = data["terms"]
        self.term_starts = set(self.terms) | {t.split()[0] for t in self.terms}
        blocked = set(data["blocked"])
        self.map: dict[str, str] = {}
        for r in data["replacements"]:
            if r["from"] not in blocked:
                self.map.setdefault(r["from"], r["to"])
        keys = sorted(self.map, key=lambda k: (-len(k), k))  # longest first
        self.regex = (re.compile(r"(?<![\w-])(?:" + "|".join(_inner(k) for k in keys) + r")(?![\w-])",
                                 re.IGNORECASE) if keys else None)

    def replace(self, text: str, prev: str = "") -> str:
        """Apply the replacements; `prev` is the text shown before `text` (sentence-start detection only)."""
        if self.regex is None or not text:
            return text
        start_ok = not prev.strip() or ends_sentence(prev)

        def sub(m: re.Match) -> str:
            src = m.group(0)
            to = self.map.get(norm(src), src)
            if src[:1].isupper() and to[:1].islower() and _sentence_start(text[:m.start()], start_ok):
                to = to[0].upper() + to[1:]
            return to

        return self.regex.sub(sub, text)


class DictionaryStore:
    """Hot-reloaded replacement dictionary: stat at most once per RELOAD_INTERVAL_S; an unreadable or invalid file
    keeps the last good version (logged once per file version, shown in /health)."""

    def __init__(self, path: str, clock: Callable[[], float] = time.monotonic) -> None:
        self.path = path
        self._clock = clock
        self._compiled = Compiled()
        self._sig: Any = None
        self._next = -math.inf
        self.loaded_at: Optional[float] = None
        self.mtime: Optional[float] = None
        self.error: Optional[str] = None

    def current(self) -> Compiled:
        now = self._clock()
        if now >= self._next:
            self._next = now + RELOAD_INTERVAL_S
            self._check()
        return self._compiled

    def refresh(self) -> Compiled:
        """Check the file now (startup, tests)."""
        self._next = self._clock() + RELOAD_INTERVAL_S
        self._check()
        return self._compiled

    def _check(self) -> None:
        try:
            st = os.stat(self.path)
        except OSError as exc:
            sig = "missing" if isinstance(exc, FileNotFoundError) else f"unreadable ({type(exc).__name__})"
            if sig != self._sig:
                self._sig = sig
                self._failed(f"dictionary file {sig}")
            return
        sig = (st.st_mtime_ns, st.st_size, st.st_ino)
        if sig == self._sig:
            return
        self._sig = sig
        try:
            with open(self.path, "rb") as f:
                raw = f.read(MAX_DICT_BYTES + 1)
            if len(raw) > MAX_DICT_BYTES:
                raise ValueError("dictionary file is larger than 2 MiB")
            compiled = Compiled(validate(json.loads(raw.decode("utf-8"))))
        except Exception as exc:  # noqa: BLE001 - keep serving the last good version
            self._failed(f"{type(exc).__name__}: {str(exc)[:200]}")
            return
        self._compiled, self.loaded_at, self.mtime, self.error = compiled, time.time(), st.st_mtime, None

    def _failed(self, message: str) -> None:
        if self.loaded_at is not None:
            message += "; serving the last good version"
        self.error = message
        LOG.warning("replacement dictionary: %s", message)


class TextFix:
    """Casing fix + replacements as used by server.py (one instance per process)."""

    def __init__(self, dict_path: str = DEFAULT_DICT_PATH, hunspell: str = DEFAULT_HUNSPELL,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.hunspell = hunspell
        self.checker = CzechChecker()
        self.store = DictionaryStore(dict_path, clock)
        self._rendered: Optional[tuple[Compiled, str, str]] = None

    def load(self) -> None:
        """Server startup: Czech checker and dictionary. Never raises."""
        try:
            self.checker.load(self.hunspell)
            self.store.refresh()
        except Exception as exc:  # noqa: BLE001
            LOG.warning("text post-processing setup failed: %s", type(exc).__name__)

    def lower_at(self, prev: str, new: str) -> Optional[int]:
        """Offset of the one character to lowercase in `new` (a fresh phrase shown after `prev`), or None."""
        if not self.checker.available or not prev.strip() or ends_sentence(prev):
            return None
        found = first_word(new)
        if found is None:
            return None
        i, word = found
        if not word[0].isupper() or any(c.isupper() for c in word[1:]) or len(word[0].lower()) != 1:
            return None
        if word in self.store.current().term_starts or not self.checker.is_common_word(word):
            return None
        return i

    def fix_boundary(self, prev: str, new: str) -> str:
        i = self.lower_at(prev, new)
        return new if i is None else new[:i] + new[i].lower() + new[i + 1:]

    def fix_tokens(self, prev_tokens: list[str], toks: list[str]) -> list[str]:
        """Tokens of a newly decoded window appended after `prev_tokens`: at most one character changes."""
        if not toks or not self.checker.available:
            return toks
        prev = "".join(prev_tokens[-8:])
        if not prev.strip():
            prev = "".join(prev_tokens)
        i = self.lower_at(prev, "".join(toks))
        if i is None:
            return toks
        out = list(toks)
        for k, tok in enumerate(out):
            if i < len(tok):
                out[k] = tok[:i] + tok[i].lower() + tok[i + 1:]
                return out
            i -= len(tok)
        return toks

    def replace(self, text: str, prev: str = "") -> str:
        return self.store.current().replace(text, prev)

    def render(self, committed: str, pending: str) -> tuple[str, str]:
        """Replacements for one snapshot, committed and pending separately (committed result cached)."""
        comp = self.store.current()
        cached = self._rendered
        if cached is not None and cached[0] is comp and cached[1] == committed:
            out = cached[2]
        else:
            out = comp.replace(committed)
            self._rendered = (comp, committed, out)
        return out, comp.replace(pending, prev=committed)

    def health(self) -> dict[str, Any]:
        comp = self.store.current()
        return {"terms": len(comp.terms), "replacements": len(comp.map), "loaded_at": iso(self.store.loaded_at),
                "mtime": iso(self.store.mtime), "error": self.store.error, "path": self.store.path,
                "czech_checker": self.checker.status()}
