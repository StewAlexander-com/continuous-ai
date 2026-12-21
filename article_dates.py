"""Read explicitly labelled calendar dates. Never infer publication from file age."""
from datetime import date
import re

from time_context import relative

_MONTHS = "january february march april may june july august september october november december".split()
_NUMBERS = {alias: n for n, word in enumerate(_MONTHS, 1) for alias in (word, word[:3])}
_NUMBERS["sept"] = 9
_LABEL = re.compile(
    r"""(?im)^[ \t#*"'>_-]*(?:(?:originally|first|last) +)?"""
    r"""(published|publication date|date published|datePublished|updated|modified|dateModified|issued)\b"""
    r"""(?: +on)?[ \t:*="',_-]+([^\n\r]{1,64})""")
_ISO = re.compile(r"(\d{4}-\d\d-\d\d)(?!\d)")
_ENGLISH = re.compile(
    r"(?:(\d{1,2})(?:st|nd|rd|th)? +([a-z]+)|([a-z]+)\.? +(\d{1,2})(?:st|nd|rd|th)?)"
    r"\.?,? +(\d{4})\b", re.I)


def parse(value):
    try:
        if match := _ISO.match(value):
            return date.fromisoformat(match[1])
        if match := _ENGLISH.match(value):
            month = _NUMBERS[(match[2] or match[3]).lower()]
            return date(int(match[5]), month, int(match[1] or match[4]))
    except (ValueError, KeyError):
        pass
    return None


def extract(head, metadata=()):
    """Only validated dates cross into the persisted source profile."""
    dates = {"published": set(), "updated": set()}
    for key, value in metadata:
        if key in dates and (day := parse(value)):
            dates[key].add(day.isoformat())
    # A news byline often puts publication and modification on one line.
    for match in _LABEL.finditer(re.sub(r"[|·•]", "\n", head)):
        key = "updated" if match[1].lower() in ("updated", "modified", "datemodified") else "published"
        if day := parse(match[2]):
            dates[key].add(day.isoformat())
    return {key: next(iter(values)) if len(values) == 1 else "conflicting"
            for key, values in dates.items() if values}


def describe(profile, today=None):
    result = []
    for key in ("published", "updated"):
        value = profile.get(key)
        if value == "conflicting":
            result.append(f"conflicting {key} dates")
        elif isinstance(value, str) and (day := parse(value)):
            label = f"{key} {day.isoformat()}"
            if today:
                label += f" ({relative(day, today)})"
            result.append(label)
    return "Source reports " + ", ".join(result) + "." if result else ""
