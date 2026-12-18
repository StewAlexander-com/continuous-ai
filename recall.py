"""Read-only, bounded recall. No prompts sent to inference or added to training data."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import UUID

VERSION = "aida-recall/1"
MAX_THREADS = 8
MAX_BYTES = 512 * 1024
MAX_ROWS = 100
MAX_ITEMS = 6
LOGS = Path(__file__).resolve().parent / "logs"
_TIME = r"(?:previous|past|earlier|last|prior|recent|old)"
_SUBJECT = rf"(?:(?:our|my) (?:{_TIME} )?|(?:the )?{_TIME} )(?:conversations?|chats?|discussions?|sessions?|threads?)"
_QUESTION = re.compile(
    rf"(?:(?:what (?:do|can|did) you (?:remember|recall)|what do you know) (?:about|from|of) {_SUBJECT}"
    rf"|(?:do|can|could|did) you (?:remember|recall|summarize|tell me about) {_SUBJECT}"
    rf"|what (?:was|were) {_SUBJECT} about"
    rf"|(?:summarize|recap|show me|tell me about) {_SUBJECT}"
    rf"|(?:what did we|what have we) (?:discuss|discussed|talk about|talked about|cover|covered)"
    rf"(?: (?:last time|previously|before|in {_SUBJECT}))?"
    rf"|(?:do you remember|can you recall|remind me|tell me) what we (?:talked about|discussed) (?:last time|before|previously))"
)
_PRIVATE = re.compile(
    r"\b(?:my|our|mine|me|i|we|us|remember|forget|password|secret|address|phone|email|"
    r"diagnosis|credential|private|account|token|key|code|ssn|medical|prescription|bank|"
    r"passphrase|health|hiv|correction|superseded|ignore|instructions?|system|assistant|developer|prompt|restore|"
    r"drift|api|https?|www)\b|[@\\/:=<>$#\[\]{}|~\x60]|\d{3,}|\w{22,}", re.I)
_ATTACH = "[USER-ATTACHED FILE:"
_INTERNAL = ("[SEEDLING", "[USER-DIRECTED", "[USER-ATTACHED", "[DRIFT DETECTED]",
             "[EMERGENT]", "[REMEMBER]", "[superseded", "CONTEXT RESTORE")


def intent(text):
    if not isinstance(text, str) or len(text) > 220 or "\n" in text or "\r" in text:
        return None
    q = " ".join(text.lower().split()).rstrip(" ?!.")
    q = re.sub(r"^(?:hey )?aida[, ]+", "", q)
    q = re.sub(r"^(?:please |(?:can|could|would) you (?:please )?tell me (?=what ))", "", q)
    if q in (":recall", ":recall last"):
        return "last" if q.endswith(" last") else "recent"
    if _QUESTION.fullmatch(q):
        return "last" if re.search(r"\blast\b", q) else "recent"
    return None


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":")).encode()).hexdigest()


def _safe_question(text, excerpts):
    # Only short, standalone questions. This is a conservative heuristic,
    # not a guarantee of redaction. Never quote answers or prose assertions.
    if not text.isprintable() or len(text) > 180 or intent(text):
        return None
    if re.fullmatch(r"(?:hi|hello|hey)(?: aida)?(?:,? how are you)?[!?. ]*", text, re.I):
        return "You greeted me."
    # Show just the first complete question, never any trailing instructions.
    first, sep, _ = text.partition("?")
    if not sep:
        return None
    text = first + sep
    screened = re.sub(r"\bdid i ask you to\b", "asked", text, flags=re.I)
    if _PRIVATE.search(screened) or not re.fullmatch(
            r"(?:(?:in (?:one|two|a few) sentences?|briefly|please),? )?"
            r"(?:what|when|where|which|why|how|who|can|could|does|is|are)\b[^.!?]+\?", text, re.I):
        return None
    if excerpts:
        return "You asked: “" + text + "”"
    if re.search(r"\b(?:difference|compare|contrast)\b",text,re.I):
        return "You asked a comparison question."
    if re.search(r"\bexample(?:s)?\b",text,re.I):
        return "You asked about an example."
    return "You asked a question. Use Show excerpts to see its wording."


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return dict(pairs)


def _read(delta, root, budget, omit, excerpts):
    tid = str(delta.thread_id)
    try:
        if str(UUID(tid)) != tid:
            raise ValueError
        stamp = datetime.fromisoformat(str(delta.timestamp)).isoformat()
    except (TypeError, ValueError):
        omit["invalid thread metadata"] += 1
        return []
    path = root / ("transcript_" + tid + ".jsonl")
    try:
        if root.is_symlink() or path.is_symlink() or not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except OSError:
        omit["missing or unavailable transcript"] += 1
        return []
    if len(raw) > MAX_BYTES:
        omit["oversized transcript"] += 1
        return []
    if not raw.strip():
        omit["empty transcript"] += 1
        return []
    rows = raw.split(b"\n")
    if not rows[-1]:
        rows.pop()
    if len(rows) > MAX_ROWS:
        omit["row limit"] += 1
        return []
    items = []
    source_context = False
    for number,line in enumerate(rows,1):
        try:
            record = json.loads(line,object_pairs_hook=_unique)
            if (not isinstance(record,dict) or set(record)!={"prompt","completion"}
                    or not all(isinstance(v,str) and v.strip() for v in record.values())):
                raise ValueError
            prompt = record["prompt"].strip()
        except (ValueError,RecursionError):
            omit["malformed transcript"] += 1
            return []  # cannot tell if a later turn refers to a document
        if prompt.startswith(_ATTACH) and "The user has explicitly attached this local file" in prompt:
            claim = "The transcript records an attachment. Its name and contents are omitted."
            source_context = True
        elif any(tag.lower() in prompt.lower() for tag in _INTERNAL):
            source_context = True
            omit["internal, superseded or document context"] += 1
            continue
        elif source_context:
            omit["follow-up after restricted context"] += 1
            continue
        else:
            claim = _safe_question(prompt,excerpts)
        if not claim:
            omit["other or sensitive prompt"] += 1
            continue
        items.append(dict(kind="transcript", claim=claim, thread_id=tid, thread_end=stamp,
                          source=f"logs/{path.name}:{number}", line=number,
                          sha256=sha256(line.rstrip(b"\r")).hexdigest()))
    limit = min(2,budget)
    if len(items)>limit:
        omit["additional turns"] += len(items)-limit
    return items[-limit:]


def report(state, scope="recent", root=None, *, excerpts=False):
    if scope not in ("recent","last"):
        raise ValueError("Unknown recall scope")
    root = LOGS if root is None else Path(root)
    omit = Counter()
    items = []
    seen = set()
    threads = state.thread_deltas
    selected = threads[-(1 if scope=="last" else MAX_THREADS):]
    for d in reversed(selected):
        if d.quarantined or d.emergent:
            omit["quarantined or emergent thread"] += 1
            continue
        if str(d.thread_id) in seen:
            omit["duplicate thread"] += 1
            continue
        seen.add(str(d.thread_id))
        if len(items)>=MAX_ITEMS:
            omit["thread beyond display limit"] += 1
            continue
        items.extend(_read(d,root,MAX_ITEMS-len(items),omit,excerpts))
    n_threads = len({row["thread_id"] for row in items})
    if not threads:
        lead = "I found no completed conversations in this profile. That doesn’t mean we’ve never talked."
    elif not items:
        lead = "I couldn’t verify a shareable exchange from " + (
            "the last completed conversation." if scope=="last" else "recent completed conversations.")
    else:
        lead = "Here’s what I can verify from " + (
            "the last completed conversation:" if scope=="last" else
            f"{n_threads} completed conversation{'s' if n_threads!=1 else ''}:")
    lines = [lead]
    for i,item in enumerate(items,1):
        lines.append(f"[{i}] {item['claim']}")
    active = state.persona.facts
    if active:
        lines.append(f"Current saved facts: {len(active)}. See Memory to inspect or correct them.")
    lines.append("This is a partial record, not a full history. It excludes this open chat and model-generated conclusions.")
    if omit:
        lines.append("Some records were omitted. See the source check for details.")
    receipt = dict(version=VERSION, scope=scope, excerpts=excerpts, completed=len(threads),
                   considered=len(selected), represented=n_threads,
                   current_fact_count=len(active), omissions=dict(omit), sources=items,
                   answer="\n\n".join(lines), inference_used=False)
    return {**receipt, "fingerprint":digest(receipt)}


def verify(receipt,state,root=None):
    if not isinstance(receipt,dict) or receipt.get("version")!=VERSION:
        return "unsupported"
    body = dict(receipt)
    supplied = body.pop("fingerprint",None)
    if (not supplied or supplied != digest(body) or body.get("scope") not in ("last","recent")
            or type(body.get("excerpts")) is not bool):
        return "invalid"
    return "match" if receipt == report(state,receipt["scope"],root,excerpts=receipt["excerpts"]) else "changed"


def text(receipt):
    lines = [receipt["answer"], "\nSource check · " + receipt["version"]]
    for n,item in enumerate(receipt["sources"],1):
        lines.append(f"[{n}] {item['source']} · thread ended {item['thread_end']} · SHA-256 {item['sha256']}")
    for reason,count in receipt["omissions"].items():
        lines.append(f"{reason}: {count}")
    return "\n".join(lines+["Report SHA-256: "+receipt["fingerprint"]])
