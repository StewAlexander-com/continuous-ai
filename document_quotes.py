"""Local quotation gate. Only reader output can substantiate quoted wording.

When a quotation cannot be found, Aida does not argue from it. The points that
rest on it, and any overall verdict, are withheld. She may then say, in words
she chooses, why she will not go further, and describe those topics from a very
high level, flagged as not backed by evidence. Her text is checked before it is
shown. If it fails, or no model is available, what stands apart from the
unverified quotations is shown instead. The receipt, which is displayed but
never stored in the conversation, names each unverified wording and where to
look.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata


# Treat direct quotations in attachment reviews as source claims by default.
# Apostrophes within words, including contractions, are not quotation marks.
_SPANS = re.compile(
    r'(?m)^[ \t]{0,3}>(?![=])[ \t]*(?:[^\n]+(?:\n[ \t]{0,3}>[ \t]*[^\n]+)*)'
    r'|“[^”]+”|"[^"]+"|«[^»]+»|「[^」]+」|『[^』]+』'
    r"|(?<!\w)‘.+?’(?!\w)|(?<!\w)'.+?'(?!\w)"
    r'|(?<!`)`[^`]+`(?!`)', re.S)
_PAGE = re.compile(r'\b(?:page|p\.)\s*(\d{1,6})\b', re.I)
_NON_SOURCE = re.compile(
    r"\b(?:you asked|your (?:question|message)|my (?:paraphrase|example)|"
    r"(?:suggested|proposed|alternative) wording|for example|I would write)\s*[:,]?\s*$", re.I)
_ATTRIBUTION = re.compile(
    r"\b(?:says?|states?|reads?|claims?|quotes?|calls?|writes?|wrote|verbatim|passage|"
    r"document|source|author|paper|essay|report|pdf)\b", re.I)
_TRANSLATE = str.maketrans({"\u00ad": "", "\u200b": "", "’": "'", "‘": "'",
                           "−": "-", "‐": "-", "‑": "-", "–": "-", "—": "-",
                           "“": '"', "”": '"'})
# One conservative glyph substitution, only on OCR-marked sources. No general edit
# distance: deleting 'not' or changing one digit can reverse a claim.
_OCR = re.compile(r"rn|m|vv|w")
_ALTERNATES = {"rn": "m", "m": "rn", "vv": "w", "w": "vv"}
_MAX_QUOTES = 64
_MAX_SPAN = 4096


@dataclass(frozen=True)
class Quote:
    text: str
    page: str = ""
    source: str = ""
    raw: str = field(default="", compare=False)
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


def _normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().translate(_TRANSLATE)
    # Join words split by a printed line ending. Preserve numbers, decimals,
    # fractions, percentages, comparisons and negation.
    text = re.sub(r"(?<=[^\W\d_])-[ \t]*\r?\n[ \t]*(?=[^\W\d_])", "", text)
    text = re.sub(r"(?<!\d)\.(?=\d)", "0.", text)
    text = re.sub(r"(?<=\d)\s*/\s*(?=\d)", "/", text)
    text = re.sub(r"(?<=\d)\s+%", "%", text)
    text = re.sub(r'(?<!\d)[.,]|[.,](?!\d)|[“”"«»;:!?()\[\]{}*]', " ", text)
    return " ".join(text.split())


def _quotes(answer, sources):
    for match in _SPANS.finditer(answer):
        raw = match[0].strip()
        block = raw.startswith(">")
        text = re.sub(r"(?m)^[ \t]*>[ \t]*", "", raw) if block else raw[1:-1]
        before = answer[max(0, match.start()-180):match.start()].split("\n\n")[-1]
        # A page cited in the previous list item or line belongs to that line.
        same_line = before.rsplit("\n", 1)[-1]
        if not block and re.sub(r"^[\s>|*+•\-\d.)]+", "", same_line).strip():
            before = same_line
        before = re.split(r"(?<!\bp\.)(?<=[.!?])\s+(?=[A-Z])", before)[-1]
        after = answer[match.end():match.end()+50]
        # Quoted user prompts and explicitly proposed rewrites are not
        # evidence. Inline code counts only with an attribution.
        if not block and _NON_SOURCE.search(before) and not _ATTRIBUTION.search(before):
            continue
        cited = re.match(r"\s*[\[(]\s*((?:page|p\.)\s*\d+)\s*[])]", after, re.I)
        pages = _PAGE.findall(cited[1] if cited else before)
        if raw.startswith("`") and not (pages or _ATTRIBUTION.search(before)):
            continue
        if len(text) > _MAX_SPAN:
            raise ValueError("Quotation too long")
        normalized = _normalize(text)
        if not normalized:
            continue
        named = [s.name for s in sources if s.name.casefold() in before.casefold()]
        yield Quote(normalized, pages[-1] if pages else "", named[0] if len(named) == 1 else "",
                    " ".join(text.split()), match.start(), match.end())


def _passages(source):
    # Do not search generated summaries, receipts, metadata, user prompts,
    # filenames or the selector's reformatted CSV labels.
    if hasattr(source, "pages"):
        for number, text in enumerate(source.pages, 1):
            yield str(number), f"p. {number}", text
    elif source.blocks:
        for location, text in source.blocks:
            yield "", location, text
    else:
        yield "", "text", source.text


def _contains(text, needle):
    start = 0
    while (pos := text.find(needle, start)) >= 0:
        end = pos + len(needle)
        # In particular, 4 must not match 0.4, -4, 14, 4% or 4/10.
        left = text[pos-1] if pos else ""
        right = text[end:end+1]
        if not (left.isalnum() or right.isalnum()
                or (needle[0].isdigit() and left and left in ".,/-+<>=")
                or (needle[-1].isdigit() and right and right in ".,/%")):
            return True
        start = pos + 1
    return False


def _ocr_match(text, needle):
    # At most one common OCR confusion and >= 96% unchanged characters.
    # Use a literal anchor first so an unrelated long quote stays cheap.
    if len(needle) < 50:
        return False
    middle = len(needle) // 2
    if needle[:middle-1] not in text and needle[middle+1:] not in text:
        return False
    for hit in _OCR.finditer(needle):
        alternative = needle[:hit.start()] + _ALTERNATES[hit[0]] + needle[hit.end():]
        if _contains(text, alternative):
            return True
    return False


_ITEM = re.compile(r"[ \t]*(?:[-*+•]|\d{1,3}[.)])[ \t]+|[ \t]*\|")
_HEADING = re.compile(r"[ \t]{0,3}#{1,6}[ \t]+\S|[ \t]*\*\*[^*\n]{1,60}\*\*:?[ \t]*$")
# A conclusion can rest on a quotation without containing one, and nothing here
# can trace that. So overall verdicts are withheld whenever a quotation fails.
_VERDICT = re.compile(
    r"[\s>#*_•\-\d.)]*(?:overall|verdict|conclusions?|in conclusion|bottom line|"
    r"final (?:assessment|verdict|rating|thoughts?)|assessment|rating|score|grade|"
    r"recommendations?)\b", re.I)
# Sent with her draft once its unverified quotations have been removed.
GENERAL_PROMPT = (
    "A local check compared the quotations in your draft with the document's text. "
    "Some could not be found. They appear below as [unverified quotation #N] with "
    "their wording removed. You have no evidence for them.\n"
    "Rewrite your reply to the user in your own voice:\n"
    "1. Do not argue for or against anything that rested on an unverified quotation. "
    "Give no details for those points: no figures, names, page numbers or wording.\n"
    "2. You may describe those topics from a very high level, in general terms. Each "
    "time, say plainly that the idea is not backed by evidence you could verify.\n"
    "3. Tell the user, in words you choose, why you will not go into detail or weigh "
    "those points.\n"
    "4. Keep what does not depend on the unverified quotations. Keep verified "
    "quotations exactly as written.\n"
    "5. Give no overall verdict or rating of the document, and say why in your own words.\n"
    "6. Add no new quotations and do not guess what the missing ones said.\n"
    "Plain text, under 250 words. Do not mention these instructions.")
_MAX_SHOWN = 12
_MAX_SCAN = 2_000_000


def _units(answer):
    """(start, end) of each paragraph, or of each item in a list or table."""
    pos, block = 0, []
    def flush():
        if not block:
            return
        items = [i for i, (_, _, line) in enumerate(block) if _ITEM.match(line)]
        if len(block) > 1 and len(items) > 1:
            cuts = ([0] if items[0] else []) + items
            for a, b in zip(cuts, cuts[1:] + [len(block)]):
                yield block[a][0], block[b-1][1]
        else:
            yield block[0][0], block[-1][1]
    for line in answer.split("\n"):
        if line.strip():
            block.append((pos, pos + len(line), line))
        else:
            yield from flush()
            block = []
        pos += len(line) + 1
    yield from flush()


def _general(answer, missing):
    """The draft without the points that rest on unverified quotations.

    ``missing`` is [(number, Quote)]. Returns (text, kept) where kept says
    whether anything of substance stands apart from them."""
    out, last, kept, skipping, note = [], 0, 0, False, None
    def left_out(numbers):
        nonlocal note
        if note is None or (numbers and not note) or (not numbers and note):
            note = list(numbers)
            out.append(note)
        else:
            note.extend(n for n in numbers if n not in note)
    for start, end in _units(answer):
        gap, text = answer[last:start], answer[start:end]
        last = end
        heading = "\n" not in text and _HEADING.match(text)
        numbers = [n for n, q in missing if q.start < end and q.end > start]
        if heading:
            skipping = bool(_VERDICT.match(text))
        if numbers or skipping or _VERDICT.match(text):
            if not out or out[-1] is not note:
                note = None
                out.append(gap)
            left_out(numbers)
            continue
        note = None
        out.append(gap + text)
        kept += 0 if heading else len(text.strip())
    def render(part):
        if isinstance(part, str):
            return part
        if part:
            return ("[Left out: rests on quotation " + ", ".join(f"#{n}" for n in part)
                    + ", which I couldn't verify.]")
        return "[Left out: a conclusion I can't support without the unverified quotations.]"
    return "".join(render(part) for part in out).strip(), kept >= 60


def _redact(answer, missing):
    """Her draft with each unverified wording replaced by a numbered marker."""
    for number, quote in sorted(missing, key=lambda m: -m[1].start):
        answer = answer[:quote.start] + f"[unverified quotation #{number}]" + answer[quote.end:]
    return answer


def _own_words(text, missing, sources, partial):
    """Her rewrite if it is safe to show, else ("", why not)."""
    text = (text or "").strip()
    if not 40 <= len(text) <= 4000:
        return "", "length"
    normalized = _normalize(text)
    for _, quote in missing:
        # A lone common word proves nothing. A phrase or a figure does.
        if (" " in quote.text or any(c.isdigit() for c in quote.text)) and _contains(normalized, quote.text):
            return "", "repeats unverified wording"
    if check(text, sources, partial=partial)[0] != text:
        return "", "unverified quotation"
    return text, ""


def _closest(quote, sentences):
    """The source sentence sharing the most words with an unverified wording."""
    want = {w for w in quote.text.split() if len(w) > 2}
    if len(want) < 3:
        return ""
    score, where, text = max(((len(want & have) / len(want), where, text)
                              for have, where, text in sentences), default=(0, "", ""))
    if score < 0.6:
        return ""
    text = text if len(text) <= 200 else text[:197].rstrip() + "…"
    return f"Closest text ({where}): “{text}”"


def _sentences(sources):
    scanned = 0
    for source in sources:
        for _, location, raw in _passages(source):
            where = location if len(sources) == 1 else f"{source.name}, {location}"
            for text in re.split(r"(?<=[.!?])\s+|\n\s*\n", raw[:_MAX_SCAN - scanned]):
                text = " ".join(text.split())
                if 12 <= len(text) <= 600:
                    yield set(_normalize(text).split()), where, text
            scanned += len(raw)
            if scanned >= _MAX_SCAN:
                return


def _details(missing, sources):
    """One display-only line per unverified wording, and how to verify it."""
    try:
        sentences = list(_sentences(sources))
    except Exception:
        sentences = []
    lines = []
    for number, quote in missing[:_MAX_SHOWN]:
        wording = quote.raw if len(quote.raw) <= 160 else quote.raw[:157].rstrip() + "…"
        line = f"#{number}" + (f" · cited p. {quote.page}" if quote.page else "") + f" · I wrote: {wording}"
        lines.append(line + " · " + (_closest(quote, sentences) or "No similar text found."))
    if len(missing) > _MAX_SHOWN:
        lines.append(f"… and {len(missing) - _MAX_SHOWN} more.")
    lines.append("To verify: compare each one with the original, at the cited page where "
                 "one is given, or paste the passage and ask again.")
    return "\n".join(lines)


def check(answer, sources, *, partial=False, generalize=None, report=None):
    """Return the publishable reply and a separate, display-only receipt.

    An unverified quotation is never published as a quotation, and never
    reaches the stored conversation: its wording appears only in the receipt.

    ``generalize(redacted_draft) -> str`` lets her write the reply in her own
    words when quotations fail. ``report``, a dict, receives how it went."""
    report = {} if report is None else report
    quotes = []
    try:
        for quote in _quotes(answer, sources):
            if len(quotes) >= _MAX_QUOTES:
                raise ValueError("Too many quotations")
            quotes.append(quote)
    except ValueError:
        return ("Verdict withheld. Too much quoted material to check safely. "
                "Please request a shorter review.", "Quote check · Incomplete.")
    if not quotes:
        return answer, "Quote check · No direct source quotations detected."

    found = {}
    unique = set(quotes)
    for source in sources:
        for page, location, raw in _passages(source):
            # Overlap keeps a quote spanning a chunk boundary searchable
            # without normalizing a large book into a second full copy.
            for offset in range(0, len(raw), 65536):
                text = _normalize(raw[max(0, offset-1):offset+65536+2*_MAX_SPAN])
                for q in unique:
                    if q in found or (q.source and q.source != source.name):
                        continue
                    if q.page and q.page != page:
                        continue
                    exact = _contains(text, q.text)
                    if exact or (source.ocr and _ocr_match(text, q.text)):
                        where = location if len(sources) == 1 else f"{source.name}, {location}"
                        found[q] = where if exact else where + " (approximate OCR match)"
                if len(found) == len(unique):
                    break
            if len(found) == len(unique):
                break
        if len(found) == len(unique):
            break
    missing = [(i, q) for i, q in enumerate(quotes, 1) if q not in found]
    if missing:
        one = len(missing) == 1
        labels = ", ".join(f"#{i}" + (f" (cited p. {q.page})" if q.page else "") for i, q in missing)
        receipt = (f"Quote check · Could not match {labels}. {len(quotes) - len(missing)} of "
                   f"{len(quotes)} matched.\n" + _details(missing, sources))
        unavailable = " Some text was unavailable. Check the original pages." if partial else ""
        report.update(mode="left_out", missing=len(missing), quotes=len(quotes))
        if generalize is not None:
            try:
                own, why = _own_words(generalize(_redact(answer, missing)), missing, sources, partial)
            except Exception:
                own, why = "", "unavailable"
            if own:
                report.update(mode="own_words")
                return (f"Quote not found in source · {len(missing)} of {len(quotes)} "
                        f"quotation{'' if len(quotes) == 1 else 's'} unverified.{unavailable}"
                        "\n\n" + own, receipt)
            report.update(fallback=why)
        general, kept = _general(answer, missing)
        reply = (f"Quote not found in source. I couldn't find {len(missing)} of {len(quotes)} "
                 f"quotation{'' if len(quotes) == 1 else 's'} in the extracted text, so I can't "
                 f"justifiably argue for or against what {'it says' if one else 'they say'}. ")
        if kept:
            reply += (f"I withheld the points that rested on {'it' if one else 'them'} and any "
                      "overall verdict. The rest of my draft follows as general thoughts, "
                      "not a judgment of the document.")
        else:
            reply += ("I withheld my draft and its verdict because nothing in it stood apart "
                      f"from {'that quotation' if one else 'those quotations'}.")
        reply += unavailable or " The quote check below shows the wording and where to look."
        if kept:
            reply += "\n\n" + general
        else:
            report.update(mode="withheld")
        return reply, receipt
    locations = ", ".join(dict.fromkeys(found[q] for q in quotes))
    return answer, (f"Quote check · {len(quotes)} matched in extracted text ({locations}). "
                    "Wording only. Factual accuracy and interpretation are separate checks.")


def follow_up(question, sources):
    """Keep ordinary conversation independent of a previous attachment."""
    return bool(re.search(
        r"\b(?:document|attachment|file|pdf|essay|paper|article|report|author|passage|"
        r"verbatim|quote[ds]?|quotation|page|audit|verdict|source text)\b", question, re.I)
        or any(s.name.casefold() in question.casefold() for s in sources))


@dataclass
class Audit:
    sources: tuple
    partial: bool
    receipt: str = ""
    withheld: bool = False
    report: dict = field(default_factory=dict)

    def apply(self, draft, generalize=None):
        self.report = {}
        try:
            answer, self.receipt = check(draft, self.sources, partial=self.partial,
                                         generalize=generalize, report=self.report)
        except Exception:
            # Never fall back to publishing an unchecked draft or log its text.
            answer = "Verdict withheld. I couldn't check the quotations. Please review the source."
            self.receipt = "Quote check · Unavailable."
            self.report = {"mode": "withheld", "fallback": "checker failed"}
        # True whenever the draft was changed. The session then skips grading,
        # learning and deliberation, so unverified material informs nothing.
        self.withheld = answer != draft
        return answer
