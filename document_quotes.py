"""Local quotation gate. Only reader output can substantiate quoted wording."""
from __future__ import annotations

from dataclasses import dataclass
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
        yield Quote(normalized, pages[-1] if pages else "", named[0] if len(named) == 1 else "")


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


def check(answer, sources, *, partial=False):
    """Return safe reply and a separate receipt. Never publish a failed draft."""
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
    missing = [f"#{i}" + (f" (cited p. {q.page})" if q.page else "")
               for i, q in enumerate(quotes, 1) if q not in found]
    if missing:
        reason = ("Some text was unavailable. Check the original pages." if partial else
                  "Please check the original wording or share the relevant passage.")
        return ("Quote not found in source. I withheld my draft and its verdict because "
                "I couldn't match every quotation to the extracted text. " + reason,
                "Quote check · Could not match " + ", ".join(missing) + ".")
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

    def apply(self, draft):
        try:
            answer, self.receipt = check(draft, self.sources, partial=self.partial)
        except Exception:
            # Never fall back to publishing an unchecked draft or log its text.
            answer = "Verdict withheld. I couldn't check the quotations. Please review the source."
            self.receipt = "Quote check · Unavailable."
        self.withheld = answer != draft
        return answer
