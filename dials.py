#!/usr/bin/env python3
"""seedling/dials.py — when and how to split one judgment into two dials.

WHY
---
A map compresses. The compression that hurts most is quiet: one word ("good",
"safe", "worked", "right") carrying two judgments that can move separately.
Collapse them into one knob and the information needed to correct either is
gone (AI-Human-Mutualism, docs/argument.md: "keep separate judgments
separate"). Aida cannot catch this by trying harder inside her map. She has
to ask what the map left out:

    What part of the territory might my map not be seeing?

The dial she is missing is usually the distinction her map dropped.

WHEN (three levels, chosen model-free from the message)
-------------------------------------------------------
* plainly easy turn, no cue  -> nothing. Greetings and lookups are not split.
* careful turn, no dial cue  -> one line: the territory question only.
* dial cue                   -> the territory question plus the split test.

HOW (what the split test asks of her)
-------------------------------------
1. Ask the territory question.
2. Name two judgments the one word may hold. A matched pair is offered as a
   seed to test, not as the answer.
3. Independence test: find one concrete case where they come apart. No case,
   no split. This is the guard against manufactured dichotomies.
4. If they come apart, answer each separately, then how they combine.
5. Hand off: say what she cannot see from here and ask the user for the one
   fact only they hold, while still answering. A self-check cannot see what
   its own map left out.

CONTRACT
--------
* Pure and model-free: one compiled regex, rebuilt only when a file changes.
* Appended to a COPY of the system message (session._dials_inject). Stored
  history is never touched. No cue and no care: byte for byte unchanged.
* Advice, not a gate: it never holds a reply and never changes a belief.
* A broken list logs an error and injects nothing. Unlike care cues, a missed
  dial costs depth, not safety, so it fails quiet rather than loud.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

import yaml

SHIPPED = Path(__file__).resolve().parent / "dial_cues.yaml"
MAX_SEEDS = 2

TERRITORY_QUESTION = "What part of the territory might my map not be seeing?"

_lock = threading.Lock()
_cache: dict = {"key": None, "regex": None, "lookup": {}, "pairs": {}}


def personal_path() -> Path:
    """This profile's dial list, inside the memory folder."""
    import storage
    return Path(storage._DB_PATH) / "dial_cues.yaml"


def _norm(term: str) -> str:
    return " ".join((term or "").lower().replace("’", "'").split())


def _read(path: Path) -> dict:
    try:
        if path.is_file():
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except (OSError, yaml.YAMLError):
        pass
    return {}


def pairs(personal: Path | None = None, shipped: Path = SHIPPED) -> dict[str, dict]:
    """Every active pair: id -> {a, b, cues}. Personal replaces shipped by id."""
    own = _read(personal) if personal else {}
    disabled = {str(i) for i in own.get("disabled") or []}
    out: dict[str, dict] = {}
    for source in (_read(shipped), own):
        for p in source.get("pairs") or []:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            cues = [c for c in (_norm(str(c)) for c in p.get("cues") or []) if c]
            if cues:
                out[str(p["id"])] = {"a": str(p.get("a") or "").strip(),
                                     "b": str(p.get("b") or "").strip(), "cues": cues}
    return {i: p for i, p in out.items() if i not in disabled}


def _mtime(p: Path | None) -> float:
    try:
        return p.stat().st_mtime_ns if p else 0
    except OSError:
        return 0


def _compiled(personal: Path | None, shipped: Path):
    key = (str(personal), _mtime(personal), str(shipped), _mtime(shipped))
    with _lock:
        if _cache["key"] != key:
            active = pairs(personal, shipped)
            lookup = {c: i for i, p in active.items() for c in p["cues"]}
            parts = [r"\s+".join(re.escape(w) for w in c.split())
                     for c in sorted(lookup, key=len, reverse=True)]
            _cache.update(key=key, lookup=lookup, pairs=active,
                          regex=re.compile(r"(?<![\w-])(?:" + "|".join(parts) + r")(?![\w-])",
                                           re.IGNORECASE) if parts else None)
        return _cache["regex"], _cache["lookup"], _cache["pairs"]


def _default_personal() -> Path | None:
    try:
        return personal_path()
    except Exception:
        return None


def hits(text: str, personal: Path | None = None, shipped: Path = SHIPPED) -> list[dict]:
    """One {id, a, b, cue} per distinct pair cued in text, in order of appearance."""
    if not text:
        return []
    regex, lookup, active = _compiled(personal or _default_personal(), shipped)
    if regex is None:
        return []
    found, seen = [], set()
    for m in regex.finditer(text.replace("’", "'")):
        pid = lookup.get(_norm(m.group(0)))
        if pid and pid not in seen:
            seen.add(pid)
            found.append({"id": pid, "a": active[pid]["a"], "b": active[pid]["b"],
                          "cue": _norm(m.group(0))})
    return found


def level(dial_hits: list[dict], careful: bool) -> str:
    """'split' on a dial cue, 'ask' on a careful turn without one, else 'none'."""
    if dial_hits:
        return "split"
    return "ask" if careful else "none"


_ASK = (
    "BEFORE YOU ANSWER, ask yourself once, silently: " + TERRITORY_QUESTION + " "
    "If a missing fact could change your answer, name it in one line and ask the "
    "user for it, then still answer with what you have. If nothing is missing, "
    "answer normally and do not mention this check."
)

_SPLIT = (
    "ONE WORD MAY BE CARRYING TWO JUDGMENTS. This message may ask for a single "
    "verdict on something that holds two separate judgments. Before you answer, "
    "silently:\n"
    "1. Ask: " + TERRITORY_QUESTION + " What did the single word leave out?\n"
    "2. Name two judgments that may be hiding in it.{seeds}\n"
    "3. Test them: find one concrete case where the first is high and the second "
    "low, or the reverse. If you cannot find one, they are one judgment: do not "
    "split, answer normally.\n"
    "4. If they come apart, answer each one separately in plain sentences, then "
    "say how they combine for this user's decision.\n"
    "5. Say which part you cannot see from here and ask the user for the one fact "
    "only they hold. Still answer.\n"
    "Use plain words. Say \"dial\" or \"map\" only if the user does. Never split "
    "just to look thorough."
)


def guidance(dial_hits: list[dict], careful: bool = False) -> str:
    """The block to append to the system copy for this turn ('' for none)."""
    lv = level(dial_hits, careful)
    if lv == "none":
        return ""
    if lv == "ask":
        return _ASK
    seeds = [f"{h['a']} / {h['b']}" for h in dial_hits if h["a"] and h["b"]][:MAX_SEEDS]
    seed_text = ""
    if seeds:
        seed_text = (" A possible pair here, a seed to test and not the answer: "
                     + "; or ".join(seeds) + ".")
    return _SPLIT.format(seeds=seed_text)
