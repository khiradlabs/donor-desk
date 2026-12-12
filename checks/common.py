"""Shared by the fake-check generator and the reader: the check layout and the
amount-in-words helpers. No network code. The reader never opens labels.json.
"""
from __future__ import annotations

import difflib
import re

# Reference canvas. All boxes below are in these pixels and are scaled to the
# real image size at read time, so any image of the same layout works.
W, H = 1500, 700

# Everything below this fraction of the height is the bank-number strip.
# The reader throws it away before any text recognition runs.
STRIP_CUT = 0.82

# Field boxes the reader cuts out: (left, top, right, bottom).
FIELD_BOXES = {
    "payer": (30, 20, 720, 165),
    "check_number": (1200, 20, 1480, 95),
    "date": (1060, 105, 1480, 185),
    "payee": (250, 205, 1120, 290),
    "amount": (1170, 205, 1480, 290),
    "words": (30, 300, 1300, 385),
    "memo": (120, 465, 720, 545),
}

# Where the generator starts drawing each value (left, top).
DRAW_AT = {
    "payer": (50, 35),
    "check_number": (1300, 38),
    "date": (1090, 122),
    "payee": (275, 222),
    "amount": (1198, 224),
    "words": (50, 318),
    "memo": (145, 482),
}

_ONES = ("zero one two three four five six seven eight nine ten eleven twelve "
         "thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_VALUES = {w: i for i, w in enumerate(_ONES)}
_VALUES.update({w: i * 10 for i, w in enumerate(_TENS) if w != "_"})
_VOCAB = list(_VALUES) + ["hundred", "thousand"]


def _under_1000(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(f"{_ONES[n // 100]} hundred")
        n %= 100
    if n >= 20:
        parts.append(_TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else ""))
    elif n > 0 or not parts:
        parts.append(_ONES[n])
    return " ".join(parts)


def amount_to_words(amount: float, cents_style: str = "digits") -> str:
    """250.0 -> 'Two hundred fifty and 00/100'."""
    total = round(amount * 100)
    dollars, cents = divmod(total, 100)
    parts = []
    if dollars >= 1000:
        parts.append(f"{_under_1000(dollars // 1000)} thousand")
        dollars %= 1000
    if dollars or not parts:
        parts.append(_under_1000(dollars))
    frac = "no" if (cents == 0 and cents_style == "no") else f"{cents:02d}"
    return (" ".join(parts) + f" and {frac}/100").capitalize()


_FRACTION = re.compile(r"(\d{1,2}|no|xx|oo)\s*[/|l]\s*1?[0o]{2}\b", re.I)


def words_to_amount(text: str) -> float | None:
    """Parse 'Two hundred fifty and 00/100' (as read, with small spelling
    errors) into 250.0. Returns None when no number words are found."""
    if not text:
        return None
    t = text.lower()
    cents = 0
    m = _FRACTION.search(t)
    if m:
        raw = m.group(1)
        cents = int(raw) if raw.isdigit() else 0
        t = t[: m.start()]
    t = re.sub(r"\bdollars?\b", " ", t)
    tokens = [x for x in re.split(r"[^a-z]+", t) if x and x != "and"]
    total = current = 0
    seen = False
    for tok in tokens:
        if tok not in _VOCAB:
            close = difflib.get_close_matches(tok, _VOCAB, n=1, cutoff=0.74)
            if not close:
                continue
            tok = close[0]
        seen = True
        if tok == "hundred":
            current = max(current, 1) * 100
        elif tok == "thousand":
            total += max(current, 1) * 1000
            current = 0
        else:
            current += _VALUES[tok]
    if not seen:
        return None
    return round(total + current + cents / 100, 2)


def parse_amount_digits(text: str) -> float | None:
    """'$1,250.00' -> 1250.0. Returns None when no clear dollars.cents."""
    if not text:
        return None
    t = text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
    t = re.sub(r"[^\d.,\s]", "", t).strip()
    m = re.search(r"(\d[\d,.\s]*?)[.,\s]\s*(\d{2})\s*$", t)
    if m:
        dollars = re.sub(r"\D", "", m.group(1))
        if dollars:
            return round(int(dollars) + int(m.group(2)) / 100, 2)
    digits = re.sub(r"\D", "", t)
    if digits and re.fullmatch(r"\d+", t):
        return float(int(digits))  # whole dollars, no cents written
    return None


_MONTHS = {m: i + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}


def parse_date(text: str) -> str | None:
    """'12/3/26', '12-03-2026' or 'Dec 3, 2026' -> '2026-12-03'."""
    if not text:
        return None
    t = text.strip().lower().replace("o", "0") if re.fullmatch(r"[\do/\-. ]+", text.strip().lower()) else text.strip().lower()
    m = re.search(r"(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{4}|\d{2})\b", t)
    if m:
        mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r"([a-z]{3})[a-z]*\.?\s*(\d{1,2})\s*,?\s*(\d{4})", t)
        if not m or m.group(1) not in _MONTHS:
            return None
        mo, d, y = _MONTHS[m.group(1)], int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    if not (1 <= mo <= 12 and 1 <= d <= 31 and 2000 <= y <= 2099):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"
