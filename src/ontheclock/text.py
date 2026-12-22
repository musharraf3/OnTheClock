"""Small, deterministic text helpers: normalizing, sentences, durations, cues."""

from __future__ import annotations

import re
import unicodedata

_TRANSLATE = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "–": "-",
        "—": "-",
        "−": "-",
        " ": " ",
    }
)


def normalize(text: str) -> str:
    """NFKC, straight quotes and hyphens, single spaces, trimmed.

    Case is kept: a quote has to match the note's own words.
    """
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE)
    return re.sub(r"\s+", " ", text).strip()


_SENTENCE_END = re.compile(r"(?<=[.;!?])\s+|\n+")


def sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_END.split(normalize(text))]
    return [p.rstrip(".;") for p in parts if p]


WORD_NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
}

# The leading \b keeps "often weeks" from reading as "ten weeks".
_NUM = r"\b(\d+(?:\.\d+)?|" + "|".join(WORD_NUMBERS) + r")"
_DURATION = re.compile(
    _NUM + r"[\s-]*(weeks?|wks?|months?|mos?|days?|years?|yrs?)\b", re.IGNORECASE
)
_UNIT_WEEKS = {"w": 1.0, "m": 52 / 12, "d": 1 / 7, "y": 52.0}


def to_number(token: str) -> float:
    token = token.lower()
    if token in WORD_NUMBERS:
        return float(WORD_NUMBERS[token])
    return float(token)


def durations_in_weeks(text: str) -> list[float]:
    """Every duration in the text, in weeks (months = 52/12 weeks, years = 52)."""
    out = []
    for num, unit in _DURATION.findall(text):
        out.append(round(to_number(num) * _UNIT_WEEKS[unit[0].lower()], 2))
    return out


NEGATION = re.compile(
    r"\b(no|not|denies|denied|without|never|declines|declined|refused|"
    r"has not|have not|did not|didn't|hasn't|haven't)\b",
    re.IGNORECASE,
)

FUTURE = re.compile(
    r"\b(will|plan(?:s|ned)? to|plan to|scheduled to|to begin|to start|"
    r"referral placed|referred for)\b",
    re.IGNORECASE,
)

ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}


def has_negation(text: str) -> bool:
    return bool(NEGATION.search(text))


def is_future(text: str) -> bool:
    return bool(FUTURE.search(text))


def _keyword_positions(text: str, keywords: tuple[str, ...]) -> list[int]:
    pos = []
    for k in keywords:
        for m in re.finditer(
            r"(?<![A-Za-z])" + re.escape(k) + r"(?![A-Za-z])", text, re.IGNORECASE
        ):
            pos.append(m.start())
    return sorted(pos)


def negates_keyword(text: str, keywords: tuple[str, ...], window_words: int = 6) -> bool:
    """True when a negation cue comes shortly before a criterion keyword.

    "has not done physical therapy" is negated. "physical therapy without
    relief" is not, because the cue comes after the keyword. With no
    keywords to anchor on, any cue counts.
    """
    if not keywords:
        return has_negation(text)
    for kpos in _keyword_positions(text, keywords):
        clause = re.split(r"[.;:]", text[:kpos])[-1]
        before = clause.split()[-window_words:]
        if NEGATION.search(" ".join(before)):
            return True
    return False


def labeled_value(text: str, label_pattern: str) -> float | None:
    """First number after a label such as "AHI" or "KL grade"; I-IV read as 1-4."""
    m = re.search(
        label_pattern + r"\s*(?:of|=|:|is)?\s*(\d+(?:\.\d+)?|IV|III|II|I)\b",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None
    raw = m.group(1)
    return float(ROMAN[raw.lower()]) if raw.lower() in ROMAN else float(raw)


def mentions_any(text: str, keywords: tuple[str, ...]) -> bool:
    return bool(_keyword_positions(text, keywords))


def duration_for_keyword(text: str, keywords: tuple[str, ...]) -> float | None:
    """The duration closest to a criterion keyword, in weeks.

    "pain for 9 weeks despite 2 weeks of physical therapy" gives 2 for therapy
    and 9 for pain. Falls back to the longest duration when no keyword is found.
    """
    found = [
        (m.start(), m.end(), round(to_number(m.group(1)) * _UNIT_WEEKS[m.group(2)[0].lower()], 2))
        for m in _DURATION.finditer(text)
    ]
    if not found:
        return None
    kws = _keyword_positions(text, keywords)
    if not kws:
        return max(w for _, _, w in found)

    def distance(item: tuple[int, int, float]) -> int:
        start, end, _ = item
        return min(min(abs(k - start), abs(k - end)) for k in kws)

    return min(found, key=distance)[2]
