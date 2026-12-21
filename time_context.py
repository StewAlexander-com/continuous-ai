"""Local time evidence for chat. Keep timing metadata outside transcript text."""
from datetime import datetime, timezone
import re


def now():
    return datetime.now().astimezone()


def local(value):
    """A legacy timestamp with no offset is not a reliable instant."""
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        if isinstance(value, datetime) and value.utcoffset() is not None:
            return value.astimezone()
    except (OverflowError, OSError, ValueError):
        pass
    return None


def stamp(value):
    return value.isoformat(sep=" ", timespec="seconds")


def saved(value):
    instant = local(value)
    return f" [saved {stamp(instant)}]" if instant else " [save time unknown]"


def duration(start, end):
    # Use elapsed seconds even across midnight, offset changes and repeated hours.
    seconds = (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds()
    if seconds < 0:
        return "unknown (clock moved backwards)"
    if seconds < 1:
        return "under a second"
    parts = []
    rest = int(seconds)
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute"), (1, "second")):
        count, rest = divmod(rest, size)
        if count:
            parts.append(f"{count} {unit}" + ("s" if count != 1 else ""))
        if len(parts) == 2:
            break
    return ("about " if rest else "") + " ".join(parts)


def relative(day, today):
    days = (today - day).days
    if -1 <= days <= 1:
        return {0: "today", 1: "yesterday", -1: "tomorrow"}[days]
    return f"{days} days ago" if days > 0 else f"in {-days} days"


def describe(instant, at):
    age = duration(instant, at)
    if age.startswith("unknown"):
        return f"{stamp(instant)} (elapsed time {age})"
    calendar = relative(instant.date(), at.date())
    if calendar == age + " ago":
        return f"{stamp(instant)} ({calendar})"
    return f"{stamp(instant)} ({calendar}, {age} elapsed)"


def prior_exchange(state):
    """Skip empty new sessions. Legacy sessions have an end time only."""
    for delta in reversed(state.thread_deltas):
        if delta.quarantined or delta.emergent:
            continue
        if delta.last_user_at == "" and delta.last_reply_at == "":
            continue
        return (local(delta.last_user_at), local(delta.last_reply_at), local(delta.timestamp))
    return None


_TIME_QUESTION = re.compile(
    r"\b(when|how (?:long|old|recent|much time)|last time|earlier|since|before|after|"
    r"between|ago|yesterday|today|recent|dates?|time|timeline|memories|minutes?|hours?|days?|"
    r"weeks?|months?|years?)\b", re.I)


def conversation(previous, exchanges, received, question):
    lines = ["[Message timing · local]", "Current user message received " + stamp(received)]
    if exchanges:
        user, reply = exchanges[-1]
        lines.append("Previous user message " + describe(user, received))
        lines.append("Your previous reply " + describe(reply, received))
        if len(exchanges) > 1 and _TIME_QUESTION.search(question):
            older, _ = exchanges[-2]
            lines.append("User message before that " + stamp(older)
                         + ". Gap between those two user messages " + duration(older, user))
    if previous and (not exchanges or _TIME_QUESTION.search(question)):
        user, reply, ended = previous
        if user:
            lines.append("Previous chat's last user message " + describe(user, received))
        if reply:
            lines.append("Previous chat's last reply " + describe(reply, received))
        if not user and not reply and ended:
            lines.append("Previous session ended " + describe(ended, received)
                         + ". Exact message times unknown.")
    return "\n".join(lines)


def memory_intervals(state, question, context, at):
    """Compare only active memories already in this prompt. Never add their text."""
    if not _TIME_QUESTION.search(question):
        return ""
    words = set(re.findall(r"\w{4,}", question.casefold()))
    candidates = []
    for item in [*state.persona.facts, *state.beliefs.beliefs]:
        instant = local(getattr(item, "promoted_at", None) or getattr(item, "formed_at", None))
        if not instant or saved(instant) not in context or item.text not in context:
            continue
        score = len(words.intersection(re.findall(r"\w{4,}", item.text.casefold())))
        candidates.append((score, instant))
    # When specific memories were named, avoid confusing their gap with
    # unrelated intervening saves. Fall back to recent dates for broad asks.
    matches = [pair for pair in candidates if pair[0]]
    selected = sorted(matches or candidates, reverse=True)[:4]
    lines = []
    previous = None
    for instant in sorted(t for _, t in selected):
        line = "Memory saved " + describe(instant, at)
        if previous:
            line += ". Gap from preceding listed save " + duration(previous, instant)
        lines.append(line)
        previous = instant
    return "\n".join(lines)
