"""
seedling/schemas.py — All data schemas for the Seedling runtime.

All dataclasses use type hints and docstrings. Pydantic-style validation
is added via __post_init__ where cross-field consistency matters.

Run as: python schemas.py  → prints one of each as JSON.
"""

from __future__ import annotations

import json
import uuid
import provenance as lineage
import source_quality
import time_context
import article_dates
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Literal


# An end-of-session insight at or below this coherence is treated as too
# low-confidence to RE-INJECT as trusted context. A confident-sounding but
# poorly-graded insight (e.g. a confabulation from a near-empty session, which
# defaults to 0.50) must not be fed back to the model as if it were earned
# truth. This gates the context-restore 'most recent insight' slot only; it does
# not delete or alter any stored delta.
MIN_INJECT_COHERENCE = 0.5


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)

def _uuid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# CognitiveStyle
# ---------------------------------------------------------------------------

@dataclass
class CognitiveStyle:
    """
    Characterizes the reasoning style expressed by the model during a session.

    abstraction_level: 0.0 = highly concrete, 1.0 = highly abstract.
    dominant_frameworks: ordered list of active reasoning frameworks
        (e.g., ["Second Arrow", "Bayesian updating", "systems thinking"]).
    contradiction_tolerance: 0.0 = intolerant (black/white), 1.0 = high.
    uncertainty_expression: how uncertainty is surfaced.
        - "hedged": qualified statements ("probably", "likely")
        - "explicit": direct statements ("I don't know", "confidence: 0.3")
        - "suppressed": uncertainty hidden — WARNING: conflicts with emergent logging.
    """
    abstraction_level: float = 0.5
    dominant_frameworks: list[str] = field(default_factory=list)
    contradiction_tolerance: float = 0.5
    uncertainty_expression: Literal["hedged", "explicit", "suppressed"] = "hedged"

    def __post_init__(self):
        if self.uncertainty_expression == "suppressed":
            import warnings
            warnings.warn(
                "CognitiveStyle.uncertainty_expression='suppressed' conflicts with "
                "emergent=True logging. Emergent signals may be silently dropped.",
                stacklevel=2,
            )
        assert 0.0 <= self.abstraction_level <= 1.0, "abstraction_level must be in [0, 1]"
        assert 0.0 <= self.contradiction_tolerance <= 1.0, "contradiction_tolerance must be in [0, 1]"


# ---------------------------------------------------------------------------
# PersistentPriors
# ---------------------------------------------------------------------------

@dataclass
class PersistentPriors:
    """
    Long-running weighted priors that accumulate across threads.

    topic_weights: keys are topic strings, values are salience weights (0.0–1.0).
        Keys are unioned across sessions; missing keys default to 0.0 for distance calcs.
    trust_calibration: how much the model trusts user corrections (0=ignore, 1=fully defer).
    self_model_confidence: confidence in the model's own self-assessment accuracy.
    """
    topic_weights: dict[str, float] = field(default_factory=dict)
    trust_calibration: float = 0.5
    self_model_confidence: float = 0.5

    def __post_init__(self):
        assert 0.0 <= self.trust_calibration <= 1.0
        assert 0.0 <= self.self_model_confidence <= 1.0
        for k, v in self.topic_weights.items():
            assert 0.0 <= v <= 1.0, f"topic_weight '{k}' must be in [0, 1]"

    def topic_vector(self, universe: set[str]) -> list[float]:
        """Return a dense vector over a shared topic universe (0-fills missing keys)."""
        return [self.topic_weights.get(t, 0.0) for t in sorted(universe)]


# ---------------------------------------------------------------------------
# ThreadDelta
# ---------------------------------------------------------------------------

@dataclass
class ThreadDelta:
    """
    The cognitive differential produced at the end of each thread.

    Captures what changed — not what was said. This is the write-back unit
    that gives Seedling causal continuity between sessions.

    thread_id: must match the session_id of the session that produced this delta.
    weight_adjustment_signal: composite signal fed to RDST scorer (-1.0 to 1.0).
    emergent: True if any unexpected model behavior was observed during this thread.
    """
    thread_id: str = field(default_factory=_uuid)
    timestamp: datetime = field(default_factory=_now)
    insight_gained: str = ""
    coherence_score: float = 0.0        # 0.0–1.0, from Critic
    user_correction_count: int = 0
    weight_adjustment_signal: float = 0.0   # -1.0 to 1.0
    emergent: bool = False
    emergent_detail: str = ""   # the actual emergent behavior text, when emergent=True
    frameworks_used: list[str] = field(default_factory=list)
    # Quarantined deltas are RETAINED (honest record, revivable) but excluded
    # from context-restore injection and the durable-insight slot. Used to
    # neutralise a confabulated insight without deleting it ('archive not
    # delete'). Defaults False so every existing record loads unchanged.
    quarantined: bool = False
    provenance: dict = field(default_factory=dict)
    # Offset-aware ISO instants in the existing state JSON. None denotes an
    # older session without message timing, empty strings a session without chat.
    last_user_at: str | None = None
    last_reply_at: str | None = None

    def __post_init__(self):
        if not self.provenance:
            self.provenance = lineage.start("model-summary", self.thread_id, self.timestamp)
        assert 0.0 <= self.coherence_score <= 1.0, "coherence_score must be in [0, 1]"
        assert -1.0 <= self.weight_adjustment_signal <= 1.0, "weight_adjustment_signal must be in [-1, 1]"


# ---------------------------------------------------------------------------
# PersonaMemory (L2) — layered memory, Phase 1
#
# Independent implementation inspired by ideas from Mem0 (Apache-2.0) and
# TencentDB-Agent-Memory. No code from either project is used — only the
# high-level concepts of memory layering and promote-don't-overwrite recall.
# See docs/design/memory-layering.md.
# ---------------------------------------------------------------------------

@dataclass
class PersonaFact:
    """A durable, promoted memory — an identity or stable preference that traced
    to an explicit user statement. Provenance (source_thread_id) enables
    drill-down to the L0 transcript."""
    text: str = ""
    kind: str = "identity"            # "identity" | "preference" | "constraint"
    source_thread_id: str = ""
    promoted_at: datetime = field(default_factory=_now)
    reinforce_count: int = 1
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    provenance: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.provenance:
            self.provenance = lineage.start(lineage.fact_kind(self.source_thread_id),
                                            self.source_thread_id, self.promoted_at)

    def corrected(self, text, kind, ref):
        new = PersonaFact(text=text, kind=kind, source_thread_id=ref,
                          id=self.id, provenance=self.provenance)
        lineage.revise(new, "user-correction", ref, new.promoted_at)
        return new


@dataclass
class PersonaMemory:
    """L2 layer: a small, capped, always-injected set of durable facts.

    Phase 1 promotes ONLY user-stated facts (gated on a real user utterance),
    with exact-normalized dedup (no fuzzy/embedding merge — that is deferred to
    Phase 2 to avoid corrupting distinct identity facts).
    """
    facts: list[PersonaFact] = field(default_factory=list)
    cap: int = 12

    @staticmethod
    def _norm(s: str) -> str:
        # Do not collapse C++, C#, C or distinct non-ASCII statements.
        import unicodedata
        return unicodedata.normalize("NFC",s.strip()).casefold()

    def add_or_reinforce(self, text: str, kind: str, source_thread_id: str) -> str:
        """Add a new fact, or reinforce an existing one with identical normalized
        text. Returns 'added' | 'reinforced' | 'evicted_then_added'. Caps size
        by evicting the lowest reinforce_count (then oldest) fact."""
        key = self._norm(text)
        if not key:
            return "skipped"
        for f in self.facts:
            if self._norm(f.text) == key:
                f.reinforce_count += 1
                lineage.support(f,lineage.fact_kind(source_thread_id),source_thread_id,_now())
                return "reinforced"
        self.facts.append(PersonaFact(
            text=text, kind=kind, source_thread_id=source_thread_id,
        ))
        if len(self.facts) > self.cap:
            # evict lowest reinforce_count, then oldest
            self.facts.sort(key=lambda f: (f.reinforce_count, f.promoted_at or datetime.min.replace(tzinfo=timezone.utc)))
            self.facts.pop(0)
            return "evicted_then_added"
        return "added"

    def render(self, limit: int = 12) -> str:
        """Human-readable block for the context-restore injection."""
        if not self.facts:
            return "None established."
        top = sorted(self.facts, key=lambda f: f.reinforce_count, reverse=True)[:limit]
        return "\n".join(f"  - {f.text}{time_context.saved(f.promoted_at)}" for f in top)


# ---------------------------------------------------------------------------
# DeliberatedBeliefs (L2b: MODEL-derived, earned through friction)
# ---------------------------------------------------------------------------
# Cross-thread home for the deliberation layer's output. Kept STRICTLY SEPARATE
# from PersonaMemory: persona = user-owned truth (verbatim); beliefs = the
# model's OWN insights that survived a real objection. The wall between them is
# the whole point. Beliefs grow over time: a later thread that re-derives an
# equivalent belief reinforces it; consensus-only insights are admitted weakly
# (low information) and decay out first.


# Salience priors by belief kind (0..1). A long-standing core value should not be
# out-competed by a 2-day-old episode on recency alone. These are PRIORS that
# multiply into signal_score -- they nudge ranking, never override the calculus.
SALIENCE_DEFAULTS = {
    "value": 0.95,
    "commitment": 0.85,
    "principle": 0.85,
    "preference": 0.75,
    "insight": 0.6,
    "episode_summary": 0.5,
    "belief": 0.6,            # default for a generic deliberated belief
}
VALID_BELIEF_KINDS = set(SALIENCE_DEFAULTS.keys())


def default_salience(kind: str) -> float:
    return SALIENCE_DEFAULTS.get(kind, 0.6)


@dataclass
class DeliberatedBelief:
    """One belief that came out of a deliberation and is carried across threads.
    Provenance (agreement, contested, source thread) makes it auditable; it
    traces back to a ledger record and ultimately an L0 transcript."""
    text: str = ""                     # the synthesis (revised, objection-aware)
    dissent: str = ""                  # the surviving objection (preserved)
    agreement: float = 0.5             # 0..1; low = strongly contested (high info)
    contested: bool = True             # did a substantive objection survive?
    source_thread_id: str = ""
    formed_at: datetime = field(default_factory=_now)
    reinforce_count: int = 1           # re-derived in a later thread => bumped
    last_seen_thread_id: str = ""
    # --- autonomous SNR calculus + conflict/quarantine (all additive) ---
    last_seen_at: datetime = field(default_factory=_now)   # for recency decay
    challenged_count: int = 0          # times it lost/was challenged by a conflict
    archived: bool = False             # quarantined: not injected, but retained
    archived_reason: str = ""          # "low_signal" | "lost_conflict:<text>" | ""
    # --- per-record salience (Feature 1) -- additive, defaults keep old data valid
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    kind: str = "belief"               # value|commitment|principle|preference|insight|episode_summary|belief
    salience: float = -1.0             # <0 sentinel => derive from kind at first use
    source: str = "deliberation"       # "deliberation" | "inferred" (live [REMEMBER])
    # --- usage-utility counters (osmosis Step 1) -- additive, measurement only.
    # "Signal is ease of use": these record whether an injected belief actually
    # SERVED anyone. injected_count = times rendered into the context restore;
    # used_count = times its content lexically surfaced in a reply while
    # injected; correction_adjacent_count = times a user correction landed in a
    # session where it was injected. Pure counters -- the calculus lives in
    # usage_utility(). Defaults keep every existing record valid on load.
    injected_count: int = 0
    used_count: int = 0
    correction_adjacent_count: int = 0
    # Cumulative salience gained through OSMOTIC boosts only (Step 2). Hard-
    # capped so mere participation in good turns can polish a belief but never
    # crown it -- deliberated reinforcement remains the only strong earner.
    osmosis_boost_total: float = 0.0
    # --- optional correction envelope (corrigibility). All additive: missing
    # keys on old records default empty and load unchanged. Never required.
    # Store only load-bearing basis / boundary / reopen conditions — not
    # hidden chain-of-thought. See docs/corrigibility.md.
    basis: str = ""
    boundary: str = ""
    disconfirmers: list = field(default_factory=list)
    affected_by: list = field(default_factory=list)
    trajectory: str = ""
    last_challenged: datetime | None = None
    optionality: dict | None = None
    provenance: dict = field(default_factory=dict)

    # Local user stance on a specific document claim. Not a model confidence score.
    document_feedback: str = ""
    source_profile: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.provenance:
            self.provenance = lineage.start(lineage.belief_kind(self.source),
                                            self.source_thread_id, self.formed_at)

    def document_note(self) -> str:
        """Keep a source-bound inference visibly distinct from the quotation."""
        if not self.source.startswith("document:") or not self.boundary:
            return ""
        note = self.boundary
        if self.disconfirmers:
            note += " Evidence that could change this view — " + self.disconfirmers[0]
        return note

    def apply_envelope(self, envelope: dict | None) -> None:
        """Merge optional envelope fields. Empty incoming values do not wipe
        existing ones. Unknown keys ignored. Safe on old records."""
        if not envelope:
            return
        if self.source.startswith("document:") and envelope.get("source_profile"):
            self.source_profile = dict(envelope["source_profile"])
        basis = str(envelope.get("basis") or "").strip()
        if basis and not (self.basis or "").strip():
            self.basis = basis[:240]
        boundary = str(envelope.get("boundary") or "").strip()
        if boundary and not (self.boundary or "").strip():
            self.boundary = boundary[:240]
        incoming = []
        for d in envelope.get("disconfirmers") or []:
            s = str(d or "").strip()
            if s:
                incoming.append(s[:200])
        if incoming:
            merged = list(self.disconfirmers or [])
            seen = {x.lower() for x in merged}
            for s in incoming:
                if s.lower() not in seen:
                    merged.append(s)
                    seen.add(s.lower())
            self.disconfirmers = merged[:3]
        affected = []
        for a in envelope.get("affected_by") or []:
            s = str(a or "").strip()
            if s:
                affected.append(s[:80])
        if affected:
            merged = list(self.affected_by or [])
            seen = {x.lower() for x in merged}
            for s in affected:
                if s.lower() not in seen:
                    merged.append(s)
                    seen.add(s.lower())
            self.affected_by = merged[:6]
        traj = str(envelope.get("trajectory") or "").strip()
        if traj and not (self.trajectory or "").strip():
            self.trajectory = traj[:240]
        lc = envelope.get("last_challenged")
        if lc is not None:
            self.last_challenged = lc
        opt = envelope.get("optionality")
        if isinstance(opt, dict) and self.optionality is None:
            self.optionality = opt

    def effective_salience(self) -> float:
        """Salience in [0,1]; lazily seeded from the kind default if never set.
        Stored once set so CRITIC nudges via update_salience() persist."""
        if self.salience is None or self.salience < 0.0:
            self.salience = default_salience(self.kind)
        return max(0.0, min(1.0, self.salience))

    def signal_score(self, now: "datetime | None" = None) -> float:
        """A deterministic 0..~ score: how much SIGNAL this belief carries right
        now. Grows with how often it was independently re-earned (reinforce_count)
        and how much information it holds (a contested belief that survived a real
        objection is higher-signal than a bland consensus); shrinks with how long
        it has gone untouched (recency decay) and how often it lost a conflict.
        Pure arithmetic on stored fields -- no model, fully auditable."""
        from datetime import datetime as _dt, timezone as _tz
        now = now or _dt.now(_tz.utc)
        # information content: contested+low-agreement beliefs survived friction
        info = (1.0 - float(self.agreement)) if self.contested else 0.15
        # earned repetition: diminishing returns so one loud belief can't dominate
        import math as _m
        earned = _m.log1p(max(0, self.reinforce_count))
        # recency: half-life ~45 days since last seen (gentle, never zero)
        try:
            seen = self.last_seen_at
            if isinstance(seen, str):
                seen = _dt.fromisoformat(seen)
            age_days = max(0.0, (now - seen).total_seconds() / 86400.0)
        except Exception:
            age_days = 0.0
        recency = 0.5 ** (age_days / 45.0)
        # conflict penalty: repeatedly losing challenges erodes signal
        penalty = 1.0 / (1.0 + 0.5 * max(0, self.challenged_count))
        base = (0.35 + 0.65 * info) * (1.0 + earned) * recency * penalty
        # Salience is a PRIOR/boost layered on top of the proven calculus (not a
        # replacement): scaled around 0.6 (neutral) so a core value outranks a
        # fresh-but-shallow episode, without letting salience alone dominate.
        sal = self.effective_salience()
        return base * (0.5 + sal)

    def usage_utility(self) -> float:
        """Measured EASE OF USE in [0,1] -- the osmosis half of signal, distinct
        from signal_score()'s information content. A belief is easy to use when
        being injected coincides with it actually serving the exchange (its
        content surfaces in replies) and NOT coinciding with user corrections.

        Laplace-smoothed so a never-injected belief scores a NEUTRAL 0.5 --
        absence of evidence is not evidence of uselessness, and a brand-new
        belief must never be out-competed merely for being unobserved.
        Pure arithmetic on stored counters; no model, fully auditable."""
        inj = max(0, int(self.injected_count))
        used = max(0, min(int(self.used_count), inj))
        base = (used + 1.0) / (inj + 2.0)          # neutral 0.5 at zero evidence
        corr = max(0, int(self.correction_adjacent_count))
        penalty = 1.0 / (1.0 + 0.5 * corr)         # corrections erode usability
        return max(0.0, min(1.0, base * penalty))


@dataclass
class BeliefMemory:
    """L2b layer: a small, capped, always-injected set of EARNED beliefs.

    Mirrors PersonaMemory's shape (capped, reinforce-counted, deterministic
    dedup) but is model-owned. Equivalence is decided by token-overlap (Jaccard),
    NOT embeddings -- same conservative choice persona made, so distinct beliefs
    are never silently merged. Eviction prefers the WEAKEST belief so what
    survives is what kept earning its place across threads.
    """
    beliefs: list[DeliberatedBelief] = field(default_factory=list)
    archived: list[DeliberatedBelief] = field(default_factory=list)  # quarantine
    cap: int = 8
    merge_threshold: float = 0.55      # Jaccard >= this => same belief (reinforce)
    prune_floor: float = 0.12          # signal below this => quarantine (not delete)
    conflict_threshold: float = 0.4    # token overlap to consider two beliefs "about" the same thing

    @staticmethod
    def _toks(s: str) -> set:
        import re as _re
        stop = {"the", "a", "an", "is", "are", "was", "of", "to", "it", "that",
                "this", "and", "in", "on", "for", "not", "no", "with", "as",
                "by", "or", "be", "can", "only", "when", "under", "its"}
        return {w for w in _re.sub(r"[^a-z0-9 ]", " ", s.lower()).split()
                if w and w not in stop}

    @staticmethod
    def _compatible_wording(left, right):
        """Overlap alone cannot establish identity. Preserve values, order and symbols."""
        import re
        def tokens(s):
            return re.findall(r"\w+|[^\w\s.,;!?]", PersonaMemory._norm(s))
        a, b = tokens(left), tokens(right)
        if a == b:
            return True
        # Changed limits, frequency and exceptions are not cosmetic details.
        qualifiers = {"all","any","each","every","other","only","except","unless",
                      "before","after","until","since","once","twice","daily","weekly",
                      "monthly","yearly","always","sometimes","never","not","no","without",
                      "more","less","most","least","maximum","minimum","everywhere"}
        if [x for x in a if x in qualifiers] != [x for x in b if x in qualifiers]:
            return False
        if len(a) > len(b):
            a, b = b, a
        # Permit elaboration, not substitution or a reordered subject/object.
        if not a or [x for x in a if not x.isalpha()] != [x for x in b if not x.isalpha()]:
            return False
        remaining = iter(b)
        return all(word in remaining for word in a)

    @staticmethod
    def claim_key(text):
        return PersonaMemory._norm(" ".join(text.split())).rstrip(".")

    def document_disputed(self, record):
        """A disagreement about this claim takes priority over source reputation."""
        import re
        if record.document_feedback == "dispute" or self.conflict_index(record.text) >= 0:
            return True
        key = self.claim_key(record.text)

        def pattern(text):
            # Keep explicit reporting years distinct without mistaking a
            # four-digit count (e.g. 2010 departures) for a date.
            return re.sub(r"\b(?:in|during|for|year) (?:19|20)\d{2}\b|\d+",
                          lambda m: "#" if m[0].isdigit() else m[0], text)

        for peer in self.beliefs:
            if peer.id == record.id or peer.kind != "insight" or not peer.source.startswith("document:"):
                continue
            other = self.claim_key(peer.text)
            if key != other and pattern(key) == pattern(other):
                return True
        return False

    def document_status(self, record, *, for_model=True):
        """Recompute support from live records. Repetition and withdrawn sources don't count."""
        if not record.source.startswith("document:"):
            return ""
        key = self.claim_key(record.text)
        mentions = set()
        edition = record.source_profile.get("edition")
        copy = False
        disputed = self.document_disputed(record)
        for peer in self.beliefs:
            if peer.id == record.id or peer.kind != "insight" or not peer.source.startswith("document:"):
                continue
            other = self.claim_key(peer.text)
            if key == other:
                if peer.source != record.source:
                    peer_edition = peer.source_profile.get("edition")
                    if edition and edition == peer_edition:
                        copy = True
                    else:
                        mentions.add(peer_edition or peer.source)
        signals = []
        if record.document_feedback == "dispute":
            signals.append("User disputes this claim.")
        elif record.document_feedback == "confirm":
            signals.append("User confirms this claim.")
        if disputed and record.document_feedback != "dispute":
            signals.append("Related claims differ. Check scope and evidence before relying on this.")
        if mentions:
            signals.append("Other files with matching wording — %d. Independence unknown." % len(mentions))
        if copy:
            signals.append("Matching extraction in another file. Treat as one source. Independence unknown.")
        if copy and not record.source_profile.get("direct_support"):
            signals.append("Remains uncertain.")
        signals.append(source_quality.guidance(record.source_profile, self,
                                               disputed=disputed, for_model=for_model))
        return " ".join(signals)

    def _equivalent_index(self, text: str, source=None, edition=None):
        """Index of an existing belief lexically equivalent to `text`, or None.
        Deterministic; no model involvement."""
        q = self._toks(text)
        best_i, best_j = None, 0.0
        for i, b in enumerate(self.beliefs):
            if source is not None and source != b.source and (
                    source.startswith("document:") or b.source.startswith("document:")):
                continue
            if edition:
                if b.source_profile.get("edition") == edition and self.claim_key(text) == self.claim_key(b.text):
                    return i
                continue
            if source and b.source_profile:
                continue  # A generated belief cannot replace an extracted passage.
            if PersonaMemory._norm(text) == PersonaMemory._norm(b.text):
                return i
            if not q or not self._compatible_wording(text, b.text):
                continue
            bt = self._toks(b.text)
            if not bt:
                continue
            jac = len(q & bt) / len(q | bt)
            if jac > best_j:
                best_i, best_j = i, jac
        return best_i if best_j >= self.merge_threshold else None

    def add_or_reinforce(self, text: str, dissent: str, agreement: float,
                         contested: bool, source_thread_id: str,
                         kind: str = "belief", source: str = "deliberation",
                         envelope: dict | None = None) -> str:
        """Add an earned belief, or reinforce an equivalent existing one. A
        re-derived belief bumps reinforce_count and adopts the MORE contested
        (higher-information, lower-agreement) framing. `kind`/`source` set the
        salience prior + provenance (e.g. source='inferred' for live [REMEMBER]).
        Returns 'added' | 'reinforced' | 'evicted_then_added' | 'skipped'."""
        from datetime import datetime as _dt, timezone as _tz
        text = (text or "").strip()
        if not text:
            return "skipped"
        now = _dt.now(_tz.utc)
        # Repeated input from the retracted source is not independent support.
        if self._source_retracted(source):
            return "skipped"
        # CONFLICT FIRST: if this belief contradicts an active one (same subject,
        # opposite polarity), do NOT silently merge it as agreement -- the token
        # dedup can't see negation. Surface a 'conflict' so the caller resolves
        # the pair via the existing deliberation, then calls resolve_conflict().
        # The belief is still added below if the caller doesn't handle it, so a
        # contradiction can never cause silent loss.
        cidx = self.conflict_index(text)
        # Keep competing source excerpts as claims, without adjudicating or
        # promoting a winner. They still pass through dedup and the active cap.
        if cidx >= 0 and not (kind == "insight" and source.startswith("document:")):
            self._last_conflict_index = cidx
            nb = DeliberatedBelief(
                text=text, dissent=dissent, agreement=agreement, contested=contested,
                source_thread_id=source_thread_id, last_seen_thread_id=source_thread_id,
                last_seen_at=now, kind=kind, source=source,
            )
            nb.apply_envelope(envelope)
            self.beliefs.append(nb)
            return "conflict"
        edition = (envelope or {}).get("source_profile", {}).get("edition")
        idx = self._equivalent_index(text, source, edition)
        if idx is not None:
            b = self.beliefs[idx]
            b.reinforce_count += 1
            b.last_seen_thread_id = source_thread_id
            b.last_seen_at = now
            if agreement < b.agreement and text != b.text:
                lineage.revise(b,lineage.belief_kind(source),source_thread_id,now)
            else:
                lineage.support(b,lineage.belief_kind(source),source_thread_id,now)
            if agreement < b.agreement:   # keep the more informative framing
                b.text, b.dissent = text, dissent
                b.agreement, b.contested = agreement, contested
            b.apply_envelope(envelope)
            return "reinforced"
        if self.revive_if_present(text, source_thread_id, source, edition):
            return "revived"
        nb = DeliberatedBelief(
            text=text, dissent=dissent, agreement=agreement, contested=contested,
            source_thread_id=source_thread_id, last_seen_thread_id=source_thread_id,
            last_seen_at=now, kind=kind, source=source,
        )
        nb.apply_envelope(envelope)
        self.beliefs.append(nb)
        if len(self.beliefs) > self.cap:
            # Over cap: ARCHIVE the weakest belief (quarantine, not delete).
            # The key is signal_score x (0.5 + usage_utility) -- Step 3's
            # ease-of-use tiebreaker. Neutral utility (0.5, i.e. no usage
            # evidence yet) multiplies by exactly 1.0, so a brand-new belief is
            # judged purely on signal (the pre-osmosis behavior is the fixed
            # point); measured usefulness protects, measured uselessness
            # (ignored while injected / correction-adjacent) exposes. The loser
            # is retained + revivable + auditable.
            self.beliefs.sort(
                key=lambda b: b.signal_score(now) * (0.5 + b.usage_utility()))
            self._archive(self.beliefs.pop(0), "low_signal")
            return "evicted_then_added"
        return "added"

    # ------------------------------------------------------------------ #
    #  Autonomous SNR pruning + conflict handling (all deterministic).   #
    #  Quarantine (archive) instead of delete => non-regressive: a belief #
    #  the model would still hold is never silently destroyed.           #
    # ------------------------------------------------------------------ #
    def _archive(self, b: DeliberatedBelief, reason: str) -> None:
        b.archived = True
        b.archived_reason = reason
        self.archived.append(b)

    def update_salience(self, record_id: str, delta: float) -> bool:
        """Nudge a belief's salience by `delta`, clamped to [0,1]. Called (via
        MCM) to BOOST a belief that survived a real objection and DECAY one that
        keeps losing conflicts. The CRITIC's internals are unchanged -- the
        caller consumes its output and calls this. Returns True if applied.
        Searches active beliefs first, then the archive (so a decayed/quarantined
        belief can still be adjusted). Deterministic, auditable."""
        for pool in (self.beliefs, self.archived):
            for b in pool:
                if b.id == record_id:
                    b.salience = max(0.0, min(1.0, b.effective_salience() + delta))
                    return True
        return False

    def _source_retracted(self, source):
        return any(b.archived_reason.startswith("source_quarantined:") and b.source == source
                   for b in self.archived)

    def revive_if_present(self, text: str, source_thread_id: str, source="unknown", edition=None) -> bool:
        """If `text` matches an ARCHIVED belief, bring it back to active with a
        reinforcement bump. Returns True if a revival happened. This is what makes
        pruning safe: re-earning a quarantined belief restores it."""
        from datetime import datetime as _dt, timezone as _tz
        key = PersonaMemory._norm(text)
        if not key or not self.archived or self._source_retracted(source) or self.conflict_index(text) >= 0:
            return False
        for i, b in enumerate(self.archived):
            if b.archived_reason.startswith("lost_conflict:") or "parole_denied" in b.archived_reason:
                continue
            # A new independent source can earn its own ID through add_or_reinforce;
            # never erase the quarantine marker or inherit the revoked document's ID.
            if b.archived_reason.startswith("source_quarantined:"):
                continue
            if source != b.source and (source.startswith("document:") or b.source.startswith("document:")):
                continue
            if b.source_profile.get("edition") != edition:
                continue
            if PersonaMemory._norm(b.text) == key:
                b.archived = False
                b.archived_reason = ""
                b.reinforce_count += 1
                b.last_seen_thread_id = source_thread_id
                b.last_seen_at = _dt.now(_tz.utc)
                lineage.support(b,lineage.belief_kind(source),source_thread_id,b.last_seen_at)
                self.archived.pop(i)
                self.beliefs.append(b)
                return True
        return False

    def conflict_index(self, text: str) -> int:
        """Index of an ACTIVE belief that is about the same subject as `text` but
        DISAGREES with it (one negates while the other does not, over shared
        content words). Deterministic lexical heuristic -- no embeddings, no model.
        Returns -1 if no conflict. The conflict is RESOLVED elsewhere by running
        the pair through the existing deliberation; this only DETECTS it."""
        import re as _re
        def negated(s: str) -> bool:
            return bool(_re.search(r"\b(not|never|no|cannot|can't|isn't|aren't|"
                                   r"doesn't|don't|fails?|false|without|rarely)\b",
                                   s.lower()))
        q = self._toks(text); qn = negated(text)
        if not q:
            return -1
        best_i, best_overlap = -1, 0.0
        for i, b in enumerate(self.beliefs):
            bt = self._toks(b.text)
            if not bt:
                continue
            overlap = len(q & bt) / len(q | bt)
            # same subject (decent shared content) but OPPOSITE polarity
            if overlap >= self.conflict_threshold and (qn != negated(b.text)):
                if overlap > best_overlap:
                    best_i, best_overlap = i, overlap
        return best_i

    def resolve_conflict(self, winner_text: str, winner_dissent: str,
                         winner_agreement: float, winner_contested: bool,
                         source_thread_id: str) -> str:
        """Apply the OUTCOME of a deliberation between the just-added conflicting
        belief and the existing one it clashed with (recorded in
        _last_conflict_index). The caller decides `winner_text` via the existing
        deliberation machinery -- never the raw model here. The LOSER is archived
        with provenance ('lost_conflict:<winner>'); the winner stays active and
        absorbs the conflict (challenged_count bumped on the loser). Call this
        right after add_or_reinforce() returns 'conflict'."""
        from datetime import datetime as _dt, timezone as _tz
        now = _dt.now(_tz.utc)
        existing_i = getattr(self, "_last_conflict_index", -1)
        self._last_conflict_index = -1
        # The new (just-appended) belief is the last active one.
        new_b = self.beliefs[-1] if self.beliefs else None
        existing_b = self.beliefs[existing_i] if 0 <= existing_i < len(self.beliefs) else None
        wtok = self._toks(winner_text)
        # Decide which of the two the winner text matches; archive the other.
        def matches(b):
            if b is None:
                return 0.0
            bt = self._toks(b.text)
            return (len(wtok & bt) / len(wtok | bt)) if bt and wtok else 0.0
        keep, drop = (new_b, existing_b)
        if existing_b and PersonaMemory._norm(existing_b.text) == PersonaMemory._norm(winner_text):
            keep, drop = existing_b, new_b
        elif new_b and PersonaMemory._norm(new_b.text) == PersonaMemory._norm(winner_text):
            keep, drop = new_b, existing_b
        elif matches(existing_b) > matches(new_b):
            keep, drop = existing_b, new_b
        if drop is not None and drop in self.beliefs and drop is not keep:
            drop.challenged_count += 1
            self.beliefs.remove(drop)
            self._archive(drop, "lost_conflict:%s" % winner_text[:80])
        # Refresh the surviving belief to the (possibly revised) winner text.
        if keep is not None:
            self._last_resolution = (keep.id, drop.id if drop is not None else None)
            if keep.text != winner_text:
                lineage.revise(keep,"conflict-resolution",source_thread_id,now)
            else:
                lineage.support(keep,"conflict-resolution",source_thread_id,now)
            keep.text = winner_text
            keep.dissent = winner_dissent
            keep.agreement = winner_agreement
            keep.contested = winner_contested
            keep.last_seen_thread_id = source_thread_id
            keep.last_seen_at = now
            keep.last_challenged = now
            return "conflict_resolved"
        return self.add_or_reinforce(winner_text, winner_dissent, winner_agreement,
                                     winner_contested, source_thread_id)

    def quarantine_source(self, source_prefix: str) -> list:
        """Secure retraction (osmosis Step 5): quarantine every ACTIVE belief
        whose provenance starts with `source_prefix` (e.g. 'document:ab12cd34'
        to retract everything learned from one attached file, or 'document:'
        for all document-sourced beliefs). Archive, not delete -- the sweep is
        auditable; a different source may earn a separate record without
        reactivating the withdrawn one. Returns the archived beliefs (for logging)."""
        prefix = (source_prefix or "").strip()
        if not prefix:
            return []
        moved, keep = [], []
        for b in self.archived:
            if (b.source or "").startswith(prefix) and not b.archived_reason.startswith("source_quarantined:"):
                b.archived_reason = f"source_quarantined:{prefix};{b.archived_reason}"
                moved.append(b)
        for b in self.beliefs:
            if (b.source or "").startswith(prefix):
                self._archive(b, f"source_quarantined:{prefix}")
                moved.append(b)
            else:
                keep.append(b)
        self.beliefs = keep
        return moved

    def prune_low_signal(self, now=None) -> list:
        """Autonomously quarantine any ACTIVE belief whose live signal has fallen
        below prune_floor. Returns the list of archived beliefs (for logging).
        Safe: archived, not deleted; revives if re-earned later."""
        from datetime import datetime as _dt, timezone as _tz
        now = now or _dt.now(_tz.utc)
        moved = []
        keep = []
        for b in self.beliefs:
            if b.signal_score(now) < self.prune_floor and len(self.beliefs) - len(moved) > 1:
                self._archive(b, "low_signal")
                moved.append(b)
            else:
                keep.append(b)
        self.beliefs = keep
        return moved

    def _ranked(self, limit: int = 6, query: str = "") -> list:
        """The injection ranking: signal_score (salience folded in) plus a small
        keyword-overlap boost when `query` is given. Shared by render() and the
        usage-tracking hooks so 'what was injected' is decided in exactly one
        place. Keyword-only on purpose -- fast, local, auditable.

        EXTENSION POINT: when memory grows beyond ~200 records, replace the
        keyword overlap below with cosine similarity over a LanceDB vector index
        (the storage layer already backs this) -- same scoring shape, better
        recall on paraphrase."""
        qtoks = self._toks(query) if query else set()
        def _rank(b):
            score = b.signal_score()
            if qtoks:
                bt = self._toks(b.text)
                if bt and (qtoks & bt):
                    score += 0.2   # keyword-relevance boost (intentionally flat)
            return score
        return sorted(self.beliefs, key=_rank, reverse=True)[:limit]

    # ------------------------------------------------------------------ #
    #  Usage-utility tracking (osmosis Step 1). Measurement ONLY: these   #
    #  bump counters, never rank, never archive, never delete. All are    #
    #  deterministic and cheap enough for the reply path (no model).      #
    # ------------------------------------------------------------------ #
    def note_injected(self, limit: int = 6, query: str = "") -> list[str]:
        """Record that the top-ranked beliefs were injected into a session's
        context restore. Returns their ids (the session's injected set), which
        the caller passes back to note_usage / note_correction_adjacent."""
        injected = self._ranked(limit=limit, query=query)
        for b in injected:
            b.injected_count += 1
        return [b.id for b in injected]

    def note_usage(self, reply_text: str, injected_ids: list[str]) -> list[str]:
        """Lexical attribution: which of the injected beliefs plausibly served
        `reply_text`? A belief counts as USED when at least 2 of its content
        words appear in the reply AND they cover >= 40% of the belief's content
        words -- a coarse but honest proxy (containment, not similarity, since
        a reply is much longer than a belief). Bumps used_count; returns the
        ids credited this turn."""
        rt = self._toks(reply_text or "")
        if not rt or not injected_ids:
            return []
        wanted = set(injected_ids)
        used = []
        for b in self.beliefs:
            if b.id not in wanted:
                continue
            bt = self._toks(b.text)
            if not bt:
                continue
            inter = len(bt & rt)
            if inter >= 2 and (inter / len(bt)) >= 0.4:
                b.used_count += 1
                used.append(b.id)
        return used

    def note_correction_adjacent(self, injected_ids: list[str]) -> int:
        """A user correction landed while these beliefs were injected. Guilt by
        adjacency is deliberately WEAK evidence (the counter feeds a gentle
        penalty in usage_utility, never a prune) -- but a belief that keeps
        being present when the user has to correct is not making anyone's life
        easier. Returns how many records were bumped."""
        wanted = set(injected_ids or [])
        n = 0
        for b in self.beliefs:
            if b.id in wanted:
                b.correction_adjacent_count += 1
                n += 1
        return n

    def apply_osmosis(self, used_counts: dict, correction_hits: int,
                      avg_coherence: float, injected_ids: list[str],
                      boost: float = 0.01, decay: float = 0.02,
                      boost_cap: float = 0.15,
                      coherence_floor: float = 0.6) -> list[tuple[str, float]]:
        """Osmotic reinforcement/decay (Step 2): fold one session's usage
        evidence into belief salience. Deterministic, tiny, and bounded:

          BOOST  -- a belief that was USED in replies this session earns a small
                    salience bump, ONLY if the session graded coherent overall
                    (avg_coherence >= coherence_floor): participation in a bad
                    session earns nothing. Per-session gain is capped at 3 uses;
                    LIFETIME osmotic gain is capped at `boost_cap` so use can
                    polish a belief but never crown it (deliberated
                    reinforcement stays the only strong earner).
          DECAY  -- if the user had to CORRECT this session, every injected
                    belief takes a small salience decay (adjacency-only, weak
                    by design, capped at 3 hits). Decay does not need the
                    coherence gate: a correction is a correction.

        Salience stays clamped in [0,1]; membership is NEVER changed here -- a
        decayed belief is only quarantined later by the existing prune (archive
        not delete, revivable). Returns [(belief_id, applied_delta), ...] so
        the caller can log every move. No model calls; fully auditable."""
        report: list[tuple[str, float]] = []
        used_counts = used_counts or {}
        injected = set(injected_ids or [])
        if avg_coherence >= coherence_floor:
            for b in self.beliefs:
                n = int(used_counts.get(b.id, 0))
                if n <= 0:
                    continue
                headroom = max(0.0, boost_cap - max(0.0, b.osmosis_boost_total))
                amount = min(boost * min(3, n), headroom)
                if amount <= 0.0:
                    continue
                before = b.effective_salience()
                b.salience = min(1.0, before + amount)
                b.osmosis_boost_total = max(0.0, b.osmosis_boost_total) + (b.salience - before)
                if b.salience != before:
                    report.append((b.id, b.salience - before))
        if correction_hits > 0:
            amount = decay * min(3, int(correction_hits))
            for b in self.beliefs:
                if b.id not in injected:
                    continue
                before = b.effective_salience()
                b.salience = max(0.0, before - amount)
                if b.salience != before:
                    report.append((b.id, b.salience - before))
        return report

    def get_by_id(self, rid: str):
        """Active belief with this id, else archived, else None."""
        q = (rid or "").strip().lower()
        if not q:
            return None
        matches=[b for b in self.beliefs+self.archived if b.id.lower().startswith(q)]
        exact=[b for b in matches if b.id.lower()==q]
        candidates=exact or matches
        return candidates[0] if len(candidates)==1 else None

    def find(self, query: str = ""):
        """Best matching durable belief for inspection.

        Empty query → most recently challenged active belief, else highest
        signal. A hex-ish token matches id first; otherwise token overlap
        on text. Prefers active over archived unless only an archive hits.
        """
        q = (query or "").strip()
        if not q:
            challenged = [b for b in self.beliefs if b.last_challenged is not None]
            if challenged:
                def _lc(b):
                    t = b.last_challenged
                    try:
                        return t.timestamp() if hasattr(t, "timestamp") else 0.0
                    except Exception:
                        return 0.0
                return max(challenged, key=_lc)
            ranked = self._ranked(limit=1)
            return ranked[0] if ranked else None
        by_id = self.get_by_id(q)
        if by_id is not None:
            return by_id
        qtoks = self._toks(q)
        if not qtoks:
            return None
        def _score(b):
            bt = self._toks(b.text)
            if not bt:
                return 0.0
            if qtoks <= bt:
                return 1.0
            return len(qtoks & bt) / len(qtoks | bt)
        best, best_s = None, 0.0
        for b in self.beliefs:
            s = _score(b)
            if s > best_s:
                best, best_s = b, s
        if best is not None and best_s >= 0.2:
            return best
        for b in self.archived:
            s = _score(b)
            if s > best_s:
                best, best_s = b, s
        return best if best_s >= 0.2 else None

    def render(self, limit: int = 6, query: str = "") -> str:
        """Human-readable block for the context-restore injection, in _ranked()
        order (signal_score + keyword-relevance boost)."""
        if not self.beliefs:
            return "None yet -- beliefs form as insights survive objection across threads."
        return self.render_records(self._ranked(limit=limit, query=query))

    def render_records(self, records, *, today=None):
        lines = []
        for b in records:
            tag = ("x%d" % b.reinforce_count) if b.reinforce_count > 1 else "new"
            line = "  - %s  [%s]" % (b.text, tag)
            if b.source.startswith("document:"):
                line = f"  - Document claim “{b.text}” — {self.document_status(b)}"
                if note := b.document_note():
                    line += "\n      " + note
                if dates := article_dates.describe(b.source_profile, today):
                    line += " " + dates
            line += time_context.saved(b.formed_at)
            boilerplate = b.source.startswith("document:") and b.dissent in (
                source_quality.RESIDUAL, source_quality.DEFAULT_DISSENT)
            if b.contested and b.dissent and not boilerplate:
                line += "\n      (standing objection: %s)" % b.dissent
            lines.append(line)
        return "\n".join(lines)



# ---------------------------------------------------------------------------
# ContextState
# ---------------------------------------------------------------------------

@dataclass
class ContextState:
    """
    The full meta-cognitive state of the Seedling runtime.

    This is the MCM's primary record. Versioned snapshots of this are
    written to snapshots/ at session end or on graceful_pause().

    session_id: UUID for this snapshot instance (not a thread_id).
    thread_deltas: ordered list of all ThreadDeltas, newest last.
    """
    session_id: str = field(default_factory=_uuid)
    timestamp: datetime = field(default_factory=_now)
    cognitive_style: CognitiveStyle = field(default_factory=CognitiveStyle)
    persistent_priors: PersistentPriors = field(default_factory=PersistentPriors)
    thread_deltas: list[ThreadDelta] = field(default_factory=list)
    persona: "PersonaMemory" = field(default_factory=lambda: PersonaMemory())
    beliefs: "BeliefMemory" = field(default_factory=lambda: BeliefMemory())
    profile_id: str = ""

    def latest_delta(self) -> ThreadDelta | None:
        """Return the most recent ThreadDelta, or None if no threads yet."""
        return self.thread_deltas[-1] if self.thread_deltas else None

    def latest_durable_insight(self) -> ThreadDelta | None:
        """Return the most recent ThreadDelta that is safe to RE-INJECT as the
        'most recent insight' slot in context restore.

        An insight is skipped if it is:
          - emergent (breaks the self-reseeding echo where a roleplay tangent
            keeps re-injecting and re-capturing itself every session), OR
          - quarantined (a confabulation we neutralised but kept on record), OR
          - low-coherence (<= MIN_INJECT_COHERENCE): a confident-sounding but
            poorly-graded insight is exactly the kind of confabulation that
            shouldn't be fed back to the model as if it were trusted truth.

        Falls back to the latest delta only if EVERY delta is filtered out, so a
        brand-new or all-noisy history still surfaces something rather than
        silently injecting a known-bad insight.
        """
        for d in reversed(self.thread_deltas):
            if d.emergent:
                continue
            if getattr(d, "quarantined", False):
                continue
            if d.coherence_score <= MIN_INJECT_COHERENCE:
                continue
            return d
        # Nothing clean to inject. Prefer a non-emergent, non-quarantined delta
        # even if low-coherence, over an emergent/quarantined one; else None.
        for d in reversed(self.thread_deltas):
            if not d.emergent and not getattr(d, "quarantined", False):
                return d
        return None


# ---------------------------------------------------------------------------
# CriticEvaluation
# ---------------------------------------------------------------------------

@dataclass
class CriticEvaluation:
    """
    Output of the Critic pass on a single model response.

    The Critic is a separate model instance (ideally a different architecture
    or at minimum the base model without adapters) that evaluates each response
    before it is logged to MCM.

    critic_backend: "local" (Ollama base model) or "perplexity" (Perplexity API).
        "perplexity" is strongly preferred — different architecture = genuine gap.
    """
    response_id: str = field(default_factory=_uuid)
    coherence: float = 0.0
    contradiction_detected: bool = False
    drift_risk: float = 0.0
    correction_predicted: bool = False
    notes: str = ""
    critic_backend: Literal["local", "perplexity"] = "local"

    def __post_init__(self):
        assert 0.0 <= self.coherence <= 1.0
        assert 0.0 <= self.drift_risk <= 1.0

    @property
    def is_infrastructure_noise(self) -> bool:
        """True when coherence is a neutral placeholder from parse/transport failure.

        Caution must not treat these as model-behavior signal — sustained
        parse errors would otherwise push RESTRAINED from infra noise alone.
        """
        n = (self.notes or "").lower()
        return (
            "parse error" in n
            or n.startswith("critic unavailable")
            or n.startswith("critic error")
        )


# ---------------------------------------------------------------------------
# TuningJob
# ---------------------------------------------------------------------------

@dataclass
class TuningJob:
    """
    A single LoRA adapter tuning run record.

    SAFETY: approved must be True before trigger_tuning() will execute.
    This field is only set by explicit --approve-tuning CLI flag — never
    set programmatically within a session.

    composite_signal: weighted average of Critic scores for training data batch.
    status lifecycle: pending → approved → running → complete | rolled_back
    """
    job_id: str = field(default_factory=_uuid)
    triggered_at: datetime = field(default_factory=_now)
    thread_ids_used: list[str] = field(default_factory=list)
    adapter_version_in: int = 0
    adapter_version_out: int = 0
    approved: bool = False
    composite_signal: float = 0.0
    status: Literal["pending", "approved", "running", "complete", "rolled_back"] = "pending"

    def __post_init__(self):
        assert -1.0 <= self.composite_signal <= 1.0


# ---------------------------------------------------------------------------
# SnapshotManifest
# ---------------------------------------------------------------------------

@dataclass
class SnapshotManifest:
    """
    Metadata record for a point-in-time snapshot of the full MCM state.

    Written to snapshots/ on every graceful_pause() or manual `seedling.py snapshot`.
    Allows full state recovery from any snapshot_id.

    adapter_version: the LoRA adapter version active at snapshot time.
        Version 0 = base model, no adapter.
    """
    snapshot_id: str = field(default_factory=_uuid)
    created_at: datetime = field(default_factory=_now)
    mcm_record_count: int = 0
    adapter_version: int = 0
    base_model: str = "llama3.2"
    notes: str = ""


# ---------------------------------------------------------------------------
# Corpus search (rga subprocess adapter — see rga_search.py)
# ---------------------------------------------------------------------------

@dataclass
class SearchHit:
    """One rga/rg match. path:line is the citation unit for grounded answers."""
    path: str
    line: int
    text: str

    def __post_init__(self):
        self.path = str(self.path)
        self.line = int(self.line)
        self.text = str(self.text)
        assert self.line >= 0, "line must be >= 0"

    def cite(self) -> str:
        return f"{self.path}:{self.line}"


@dataclass
class SearchResult:
    """Outcome of one gated corpus search. Zero hits is a valid result."""
    query: str
    hits: list[SearchHit] = field(default_factory=list)
    truncated: bool = False
    message: str = ""

    def __post_init__(self):
        self.query = str(self.query)
        self.hits = list(self.hits)
        self.truncated = bool(self.truncated)
        self.message = str(self.message)


@dataclass
class SecurityFinding:
    """One secret/IP candidate from security_scan.py. Never auto-remediated."""
    path: str
    line: int
    kind: str
    excerpt: str

    def cite(self) -> str:
        return f"{self.path}:{self.line}"


# ---------------------------------------------------------------------------
# JSON serialization helper
# ---------------------------------------------------------------------------

def _serialize(obj):
    """Custom JSON serializer for datetime and nested dataclasses."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def to_json(dc) -> str:
    """Convert any Seedling dataclass to a JSON string."""
    return json.dumps(asdict(dc), default=_serialize, indent=2)


# ---------------------------------------------------------------------------
# __main__ smoke test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    style = CognitiveStyle(
        abstraction_level=0.7,
        dominant_frameworks=["Second Arrow", "Bayesian updating"],
        contradiction_tolerance=0.6,
        uncertainty_expression="explicit",
    )

    priors = PersistentPriors(
        topic_weights={"physics": 0.8, "AI philosophy": 0.9, "cybersecurity": 0.7},
        trust_calibration=0.6,
        self_model_confidence=0.55,
    )

    delta = ThreadDelta(
        insight_gained="User prefers mechanisms over vibes; avoid pep-talk.",
        coherence_score=0.82,
        user_correction_count=1,
        weight_adjustment_signal=0.15,
        frameworks_used=["Second Arrow", "Gödelian limits"],
    )

    state = ContextState(
        cognitive_style=style,
        persistent_priors=priors,
        thread_deltas=[delta],
    )

    evaluation = CriticEvaluation(
        coherence=0.82,
        contradiction_detected=False,
        drift_risk=0.12,
        correction_predicted=False,
        notes="Response well-grounded. No drift detected.",
        critic_backend="perplexity",
    )

    job = TuningJob(
        thread_ids_used=[delta.thread_id],
        adapter_version_in=0,
        adapter_version_out=1,
        composite_signal=0.78,
        status="pending",
    )

    manifest = SnapshotManifest(
        mcm_record_count=1,
        adapter_version=0,
        base_model="llama3.2",
        notes="Initial snapshot after thread 1.",
    )

    search = SearchResult(
        query="alpha",
        hits=[SearchHit(path="widget.py", line=1, text="def alpha():")],
        message="",
    )

    for label, obj in [
        ("ContextState", state),
        ("CriticEvaluation", evaluation),
        ("TuningJob", job),
        ("SnapshotManifest", manifest),
        ("SearchResult", search),
    ]:
        print(f"\n{'='*60}")
        print(f"  {label}")
        print('='*60)
        print(to_json(obj))
