"""Local source checks. A source's track record measures user agreement only."""
import article_dates
import hashlib
import math
import re

RESIDUAL = "Revisit if stronger evidence changes the conclusion."
DEFAULT_DISSENT = ("This document may be mistaken, incomplete or outdated. "
                   "Reassess when stronger evidence appears.")

# Look for evidence a reader can follow up, without treating a named institution,
# a citation or a well-formatted article as authentication.
_BYLINE = re.compile(
    r'(?im)^[ \t#*"]*(?:publisher|published by|author|issued by|source|prepared by)'
    r'["* ]*[:=,][ "*\t]*([^"\n\r|]{2,100})')
_METHOD = re.compile(r"(?im)^[ \t#]*(?:methods?|methodology|data collection|sampling)\b")
_REFERENCE = re.compile(r"(?im)^[ \t#]*(?:references|bibliography|works cited)\b|\b(?:doi:|doi\.org/)\s*10\.\d{4,9}/")
_WARNING = re.compile(r"(?im)^[# *\t]*(?:(?:working|early|unpublished) )?(?:draft|preliminary|retracted|withdrawn|not for citation)\b")


def inspect(doc, clues=None):
    """Fingerprint the extraction, with bounded samples for source cues."""
    pieces = getattr(doc, "pages", None)
    if pieces is None:
        pieces = (block for _, block in doc.blocks) if doc.blocks else (doc.text,)
    digest = hashlib.sha256()
    head = tail = ""
    for part in pieces:
        digest.update(len(part).to_bytes(8, "big"))
        for start in range(0, len(part), 65536):
            digest.update(part[start:start+65536].encode("utf-8"))
        if len(head) < 8192:
            head += part[:8192-len(head)] + "\n"
        tail = (tail + part[-8192:] + "\n")[-8192:]
    sample = head if head == tail else head + "\n" + tail
    byline = _BYLINE.search(head)
    issuer = byline[1].strip() if byline else getattr(doc, "author", "").strip()
    # Transient leads for the model's data message. Never put raw metadata
    # into a restored system prompt or persist it in the source profile.
    if clues is not None:
        if issuer:
            clues.append("Declared attribution — " + issuer[:100])
        for pattern in (_METHOD, _REFERENCE, _WARNING):
            match = pattern.search(sample)
            if match:
                clues.append(" ".join(sample[match.start():match.start()+200].split()))

    pages = getattr(doc, "pages", None)
    partial = getattr(doc, "partial", False) or (
        pages is not None and (len(pages) < doc.total or "" in pages))
    profile = dict(edition=digest.hexdigest(), attributed=bool(issuer),
                   methods=bool(_METHOD.search(sample)), references=bool(_REFERENCE.search(sample)),
                   warning=bool(_WARNING.search(head)), partial=partial,
                   ocr=bool(getattr(doc, "ocr", False)))
    profile.update(article_dates.extract(head, getattr(doc, "date_metadata", ())))
    return profile


def summary(profile):
    if not profile:
        return "Source details unavailable."
    details = []
    if profile.get("attributed"):
        details.append("attribution")
    if profile.get("methods"):
        details.append("methods heading")
    if profile.get("references"):
        details.append("reference markers")
    risks = []
    if profile.get("warning"):
        risks.append("possible draft or withdrawal")
    if profile.get("partial"):
        risks.append("incomplete extraction")
    if profile.get("ocr"):
        risks.append("OCR used")
    parts = ["Detected " + ", ".join(details) + "." if details else "Few source clues detected."]
    if risks:
        parts.append("Check the original for " + ", ".join(risks) + ".")
        parts.append("Origin unverified.")
    return " ".join(parts)


def wilson(positive, total):
    """Nominal 95% Wilson score bounds for a binary proportion, in percent."""
    if total == 0:
        return None
    z = 1.959963984540054
    center = positive + z*z/2
    margin = z * math.sqrt(positive * (1 - positive/total) + z*z/4)
    return [round(100 * x / (total + z*z)) for x in (center - margin, center + margin)]


def support_candidates(profile, lines):
    """Give the model actual evidence to assess, never a byline or heading alone."""
    if not profile.get("attributed") or profile.get("warning"):
        return []
    if not any(s.startswith("Declared attribution") for s in lines):
        return []
    candidates = []
    for line in lines:
        heading = _METHOD.match(line) or _REFERENCE.match(line)
        if heading and len(line[heading.end():].split()) >= 5:
            candidates.append(line)
    return candidates


def report(profile, pool, *, disputed=False):
    """Count distinct active claims once, across identical copies of one extraction."""
    edition = profile.get("edition")
    votes = {}
    if edition:
        for b in pool.beliefs:
            if (b.kind != "insight" or not b.source.startswith("document:")
                    or b.source_profile.get("edition") != edition):
                continue
            key = pool.claim_key(b.text)
            if b.document_feedback in ("confirm", "dispute"):
                votes.setdefault(key, set()).add(b.document_feedback)
    # Inconsistent feedback on copies cannot be interpreted as a vote.
    answered = [v for v in votes.values() if len(v) == 1]
    count = len(answered)
    positive = answered.count({"confirm"})
    if not profile:
        rating = "Unknown source"
    elif disputed or profile.get("warning"):
        rating = "Check the original"
    elif profile.get("direct_support"):
        rating = "Well supported within scope"
    elif profile.get("attributed") and (profile.get("methods") or profile.get("references")):
        rating = "Sourcing details present"
    else:
        rating = "Limited sourcing details"
    return dict(summary=summary(profile), label=rating, confirmed=positive, reviewed=count,
                interval=wilson(positive, count))


def guidance(profile, pool, *, disputed=False, for_model=True):
    """Model context about sourcing, separate from the truth of a specific claim."""
    info = report(profile, pool, disputed=disputed)
    text = info["label"] + ". " + info["summary"]
    if for_model and disputed:
        text += " Address this specific disagreement before relying on the claim."
    elif for_model and profile.get("direct_support") and not profile.get("warning"):
        text += (" Answer directly within the documented scope. Remain open to correction "
                 "without adding a generic caveat.")
    if info["reviewed"]:
        lo, hi = info["interval"]
        text += (f" User confirmed {info['confirmed']}/{info['reviewed']} reviewed claims "
                 f"from this text (illustrative 95% Wilson range {lo}–{hi}% for agreement). "
                 "Self-selected feedback may include this claim. Do not infer accuracy.")
    return text
