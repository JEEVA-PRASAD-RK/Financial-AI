"""Small shared checks for what people type into forms.

Each one answers a wrong value with a sentence the page can show, instead of
letting the database refuse it (a 500 error).
"""

from __future__ import annotations

import math
from datetime import date
from typing import Annotated

from fastapi import HTTPException
from pydantic import AfterValidator

EARLIEST, LATEST = date(1950, 1, 1), date(2100, 12, 31)


def _words(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("This can't be blank.")
    return cleaned


def _sensible(value: date | None) -> date | None:
    if value is not None and not EARLIEST <= value <= LATEST:
        raise ValueError("Check the year of that date.")
    return value


Words = Annotated[str, AfterValidator(_words)]  # one line of text that isn't just spaces
Day = Annotated[date, AfterValidator(_sensible)]


def day(value, label: str) -> str | None:
    """An ISO date, or None when left empty."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = date.fromisoformat(text[:10])
    except ValueError:
        raise HTTPException(400, detail=f"{label} isn't a valid date.") from None
    if not EARLIEST <= parsed <= LATEST:
        raise HTTPException(400, detail=f"Check the year in {label.lower()}.")
    return parsed.isoformat()


def number(value, label: str, *, most: float, least: float = 0) -> float:
    """A finite number in range; empty counts as 0."""
    if value in (None, ""):
        return 0.0
    try:
        parsed = float(str(value).replace(",", ""))
    except ValueError:
        raise HTTPException(400, detail=f"{label} must be a number.") from None
    if not math.isfinite(parsed):
        raise HTTPException(400, detail=f"{label} must be a number.")
    if parsed < least:
        raise HTTPException(400, detail=f"{label} can't be {'negative' if least == 0 else 'that low'}.")
    if parsed > most:
        raise HTTPException(400, detail=f"{label} is too large.")
    return parsed


def friendly(error: dict) -> str:
    """One sentence for a failed field check."""
    kind = str(error.get("type", ""))
    where = [str(p) for p in error.get("loc", ()) if not isinstance(p, int)]
    field = where[-1].replace("_", " ").strip().capitalize() if len(where) > 1 else "That value"
    if kind == "value_error":
        return str(error.get("msg", "")).removeprefix("Value error, ") or f"{field} isn't valid."
    limits = error.get("ctx") or {}
    sentences = {
        "missing": "is missing",
        "string_too_short": "is too short",
        "string_too_long": "is too long",
        "less_than": "is too large",
        "less_than_equal": "is too large",
        "greater_than": f"must be more than {limits.get('gt', 0)}",
        "greater_than_equal": f"can't be less than {limits.get('ge', 0)}",
        "too_long": "has too many entries",
        "too_short": "has too few entries",
    }
    if kind in sentences:
        return f"{field} {sentences[kind]}."
    if "date" in kind:
        return f"{field} must be a date."
    if "float" in kind or "int" in kind or "number" in kind:
        return f"{field} must be a number."
    return f"{field} isn't valid."
