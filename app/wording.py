"""Small helpers for the sentences CRQ shows, so they read like a person wrote them: never "3 task(s)"."""
from datetime import date


def count_of(number, one, many=None):
    """1, "problem" → "1 problem"; 3 → "3 problems"; 2, "weakness", "weaknesses" → "2 weaknesses"."""
    return f"{number} {one if number == 1 else (many or one + 's')}"


def plain_day(iso):
    """2026-12-31 → 31 Dec 2026."""
    day = date.fromisoformat(str(iso)[:10])
    return f"{day.day} {day:%b %Y}"
