#!/usr/bin/env python3
"""seedling/care.py — care cues: words that mark a message as needing care.

WHY
---
Length and reasoning words miss the short, high-stakes message ("is this
mole cancer?", "should I sign this?"). A care cue lifts such a turn out of
the plainly-easy band in routing.py, so its reply keeps thinking on and waits
for a critic grade. Care is chosen by STAKES, not just by difficulty.

TWO LISTS
---------
* care_cues.yaml beside this file: shipped defaults, tracked in git.
* <memory folder>/care_cues.yaml: this profile's own additions, each with who
  added it (user | aida), when and why, plus the shipped terms the user
  disabled. It travels with the memory (backups, profiles).

THE ONE-WAY RULE
----------------
A cue can only make Aida MORE careful. So Aida may add cues on her own (they
apply at once and are logged), but removing or disabling a cue is the user's
call alone. A self-check cannot see what its own map left out; it must not be
able to edit its own care down.

COST
----
Lists compile into one regex, rebuilt only when a file changes. Matching is
microseconds, like the rest of routing.
"""
from __future__ import annotations

import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

import yaml

SHIPPED = Path(__file__).resolve().parent / "care_cues.yaml"
CATEGORIES = ("health", "money", "legal", "safety", "other")
ADDERS = ("user", "aida")
_TERM_OK = re.compile(r"^[a-z0-9][a-z0-9 '\-]{0,38}[a-z0-9]$")

_lock = threading.Lock()
_cache: dict = {"key": None, "regex": None, "lookup": {}}


def personal_path() -> Path:
    """This profile's care list, inside the memory folder."""
    import storage
    return Path(storage._DB_PATH) / "care_cues.yaml"


def normalize(term: str) -> str:
    return " ".join((term or "").lower().split())


def _read(path: Path) -> dict:
    try:
        if path.is_file():
            return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        pass
    return {}


def _shipped(path: Path = SHIPPED) -> dict[str, str]:
    out = {}
    for category, terms in (_read(path) or {}).items():
        for t in terms or []:
            t = normalize(str(t))
            if t:
                out[t] = str(category)
    return out


def _personal(path: Path | None = None) -> dict:
    data = _read(path or personal_path())
    added = {}
    for e in data.get("added") or []:
        if isinstance(e, dict) and normalize(str(e.get("term", ""))):
            added[normalize(str(e["term"]))] = e
    disabled = {normalize(str(t)) for t in data.get("disabled") or []}
    return {"added": added, "disabled": disabled}


def cues(personal: Path | None = None, shipped: Path = SHIPPED) -> dict[str, dict]:
    """Every active cue: term -> {category, added_by, at, reason}."""
    own = _personal(personal)
    out = {t: {"category": c, "added_by": "shipped", "at": None, "reason": None}
           for t, c in _shipped(shipped).items() if t not in own["disabled"]}
    for t, e in own["added"].items():
        if t not in own["disabled"]:
            out[t] = {"category": e.get("category", "other"),
                      "added_by": e.get("added_by", "user"),
                      "at": e.get("at"), "reason": e.get("reason")}
    return out


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def _compiled(personal: Path | None, shipped: Path):
    personal = personal or personal_path()
    key = (str(personal), _mtime(personal), str(shipped), _mtime(shipped))
    with _lock:
        if _cache["key"] != key:
            active = cues(personal, shipped)
            parts = []
            for t in sorted(active, key=len, reverse=True):
                body = r"\s+".join(re.escape(w) for w in t.split())
                if " " not in t and t[-1:].isalpha():
                    body += r"(?:s|es)?"
                parts.append(body)
            _cache.update(key=key, lookup={t: v["category"] for t, v in active.items()},
                          regex=re.compile(r"(?<![\w-])(?:" + "|".join(parts) + r")(?![\w-])",
                                           re.IGNORECASE) if parts else None)
        return _cache["regex"], _cache["lookup"]


def hits(text: str, personal: Path | None = None, shipped: Path = SHIPPED) -> list[tuple[str, str]]:
    """(term, category) for each distinct cue in text, in order of appearance."""
    regex, lookup = _compiled(personal, shipped)
    if regex is None or not text:
        return []
    found, seen = [], set()
    for m in regex.finditer(text):
        word = normalize(m.group(0))
        term = word if word in lookup else next(
            (t for t in (word[:-2], word[:-1]) if t in lookup), word)
        if term in lookup and term not in seen:
            seen.add(term)
            found.append((term, lookup[term]))
    return found


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ("# This profile's care cues (see care.py). Aida may add; only you remove.\n"
              "# Edit freely, or use :care add <term> [category] / :care remove <term>.\n")
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".care_cues.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(header)
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)
    os.replace(tmp, path)


def add(term: str, category: str = "other", *, added_by: str = "user", reason: str = "",
        personal: Path | None = None) -> tuple[bool, str]:
    """Add a cue to this profile. Applies at once. Returns (changed, message)."""
    path = personal or personal_path()
    term = normalize(term)
    category = (category or "other").lower()
    if added_by not in ADDERS:
        return False, f"Unknown adder '{added_by}'."
    if not _TERM_OK.match(term):
        return False, "A care cue is 2-40 letters, digits, spaces, hyphens or apostrophes."
    if category not in CATEGORIES:
        return False, f"Category must be one of: {', '.join(CATEGORIES)}."
    data = _read(path)
    disabled = [normalize(str(t)) for t in data.get("disabled") or []]
    if term in disabled:
        if added_by != "user":
            return False, f'You disabled "{term}". Only you can turn it back on.'
        disabled.remove(term)
    elif term in cues(path):
        return False, f'"{term}" is already a care cue.'
    added = [e for e in data.get("added") or [] if normalize(str(e.get("term", ""))) != term]
    if term not in _shipped():
        added.append({"term": term, "category": category, "added_by": added_by,
                      "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "reason": reason or None})
    data["added"], data["disabled"] = added, disabled
    _write(path, data)
    return True, f'Care cue added: "{term}" ({category}, by {added_by}).'


def remove(term: str, *, by: str = "user", personal: Path | None = None) -> tuple[bool, str]:
    """Remove or disable a cue. Only the user may do this (the one-way rule)."""
    if by != "user":
        return False, "Only you can remove a care cue. Aida can only add them."
    path = personal or personal_path()
    term = normalize(term)
    active = cues(path)
    if term not in active:
        return False, f'"{term}" is not an active care cue.'
    data = _read(path)
    added = [e for e in data.get("added") or [] if normalize(str(e.get("term", ""))) != term]
    disabled = [normalize(str(t)) for t in data.get("disabled") or []]
    if term in _shipped() and term not in disabled:
        disabled.append(term)
    data["added"], data["disabled"] = added, disabled
    _write(path, data)
    return True, f'Care cue removed: "{term}".'


def command(text: str, personal: Path | None = None) -> str | None:
    """Handle ':care ...' typed by the user. None if text is not a care command."""
    s = (text or "").strip()
    low = s.lower()
    if not (low == ":care" or low.startswith(":care ")):
        return None
    words = s.split()[1:]
    if not words or words[0].lower() in ("list", "ls"):
        active = cues(personal)
        by_cat: dict[str, list[str]] = {}
        for t, v in sorted(active.items()):
            mark = "" if v["added_by"] == "shipped" else f" ({v['added_by']})"
            by_cat.setdefault(v["category"], []).append(t + mark)
        lines = [f"[care: {len(active)} cues · :care add <term> [category] · :care remove <term>]"]
        lines += [f"{c}: " + ", ".join(ts) for c, ts in sorted(by_cat.items())]
        return "\n".join(lines)
    verb, rest = words[0].lower(), words[1:]
    if verb == "add" and rest:
        category = "other"
        if len(rest) > 1 and rest[-1].lower() in CATEGORIES:
            category = rest[-1].lower()
            rest = rest[:-1]
        return "[care: " + add(" ".join(rest), category, added_by="user", personal=personal)[1] + "]"
    if verb in ("remove", "rm", "disable") and rest:
        return "[care: " + remove(" ".join(rest), by="user", personal=personal)[1] + "]"
    return "[care: usage is :care · :care add <term> [health|money|legal|safety|other] · :care remove <term>]"
