#!/usr/bin/env python3
"""seedling/routing.py — two-tier model routing: fast by default, deep when needed.

WHY
---
One model is always a compromise. A large dense model reasons better but is
slow on consumer hardware (measured on a 32 GB M1 Max: qwen3:30b-a3b answers
in ~30 s, qwen3.8:27b in ~70-170 s). Most turns do not need the slow one.

So routing keeps two dials apart:

* WHERE TO START (this module, model-free): a transparent difficulty score
  from the message itself. Cheap, predictable, and sometimes wrong.
* WHETHER THAT WAS ENOUGH (session.py): after a fast reply, the critic grades
  it. A low grade triggers a "second look" from the deep model. That uses
  evidence about the actual answer instead of a guess about the question.

The score is deliberately conservative toward the fast tier, because the
second look exists to catch what the score misses. A wrong guess costs time,
never silently costs quality: the deep model is one grade away.

CONTRACT
--------
* Pure: no model calls, no I/O. Same input, same Route.
* Every deep decision carries human-readable reasons, logged with the turn.
* ``:deep <question>`` forces the deep tier for one turn.
* Care cues (care.py) add stakes to the score: "is this mole cancer?" is
  short but not easy.
* Cost: microseconds per decision (measured 2-7 µs; 0.4 ms for a 6k paste).
  The expensive part is the critic check, so session.py only waits for it on
  uncertain turns (score >= routing.check_above).
* Routing is OFF unless a deep model is configured (routing.deep_model) and
  differs from model_name. Off means today's behavior, byte for byte.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MANUAL_PREFIX = ":deep"

# Words that usually mean "reason about this", not "look this up".
_DEPTH_CUES = re.compile(
    r"\b(why|prove|proof|derive|compare|trade-?offs?|analy[sz]e|evaluate|critique|"
    r"step[- ]by[- ]step|implications?|what if|is it (?:true|possible)|"
    r"counter-?arguments?|assumptions?|root cause|design|architecture|debug)\b",
    re.IGNORECASE,
)
_CODE = re.compile(r"```|^\s*(?:def|class|import|SELECT|#include)\b", re.MULTILINE)

LONG_CHARS = 1500
MEDIUM_CHARS = 600


@dataclass(frozen=True)
class Route:
    tier: str                 # "fast" | "deep"
    model: str
    score: float              # 0..1 difficulty estimate (1.0 when forced)
    reasons: tuple[str, ...]
    trigger: str              # "default" | "score" | "attachment" | "manual"

    def as_event(self) -> dict:
        return {"tier": self.tier, "model": self.model, "score": round(self.score, 2),
                "reasons": list(self.reasons), "trigger": self.trigger}


def split_manual(text: str) -> tuple[str, bool]:
    """Strip a leading ``:deep``. Returns (question, forced)."""
    s = (text or "").lstrip()
    low = s.lower()
    if low == MANUAL_PREFIX:
        return "", True
    if low.startswith(MANUAL_PREFIX) and s[len(MANUAL_PREFIX):][:1].isspace():
        return s[len(MANUAL_PREFIX):].strip(), True
    return text, False


def difficulty(text: str, care: list[tuple[str, str]] | None = None,
               dials: list[dict] | None = None) -> tuple[float, tuple[str, ...]]:
    """Transparent 0..1 difficulty estimate with the reasons that produced it.

    ``care`` is care.hits(text): each distinct care category adds 0.2, so a
    short high-stakes message leaves the plainly-easy band (see care.py).
    ``dials`` is dials.hits(text): any hit adds 0.2 once, because testing
    whether two judgments come apart needs the thinking phase (see dials.py)."""
    text = text or ""
    score = 0.0
    reasons: list[str] = []
    by_cat: dict[str, list[str]] = {}
    for term, category in care or []:
        by_cat.setdefault(category, []).append(term)
    for category, terms in by_cat.items():
        score += 0.2
        reasons.append(f"care · {category}: " + ", ".join(terms[:3]))
    if dials:
        score += 0.2
        reasons.append("two judgments: " + ", ".join(h["id"] for h in dials[:2]))
    n = len(text)
    if n >= LONG_CHARS:
        score += 0.4
        reasons.append(f"long message ({n} chars)")
    elif n >= MEDIUM_CHARS:
        score += 0.2
        reasons.append(f"medium-length message ({n} chars)")
    cues = sorted({m.group(0).lower() for m in _DEPTH_CUES.finditer(text)})
    if cues:
        score += min(0.6, 0.2 * len(cues))
        reasons.append("reasoning cues: " + ", ".join(cues[:4]))
    if text.count("?") >= 3:
        score += 0.2
        reasons.append("several questions")
    if _CODE.search(text):
        score += 0.2
        reasons.append("code")
    return min(1.0, score), tuple(reasons)


def choose(text: str, *, fast_model: str, deep_model: str, threshold: float = 0.6,
           attached: bool = False, manual: bool = False,
           care: list[tuple[str, str]] | None = None,
           dials: list[dict] | None = None) -> Route:
    """Pick the tier for one turn. Never raises."""
    if manual:
        return Route("deep", deep_model, 1.0, ("you asked with :deep",), "manual")
    if attached:
        return Route("deep", deep_model, 1.0, ("attached document",), "attachment")
    score, reasons = difficulty(text, care, dials)
    if score >= threshold:
        return Route("deep", deep_model, score, reasons, "score")
    return Route("fast", fast_model, score, reasons, "default")


def deep_note(route: Route) -> str:
    """One-line receipt shown under a reply the deep model wrote."""
    why = "; ".join(route.reasons) if route.reasons else route.trigger
    return f"[route: deep model {route.model} · {why}]"


def easy_note(model: str) -> str:
    """One-line receipt under a plainly easy reply from the easy model."""
    return f"[route: quick reply · {model}]"


def second_look_header(model: str, score: float) -> str:
    return (f"[route: second look by {model} · the self-check scored the "
            f"quick reply {score:.2f}]")
