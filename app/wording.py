"""Small helpers for the sentences CRQ shows, so they read like a person wrote them: never "3 task(s)"."""


def count_of(number, one, many=None):
    """1, "problem" → "1 problem"; 3 → "3 problems"; 2, "weakness", "weaknesses" → "2 weaknesses"."""
    return f"{number} {one if number == 1 else (many or one + 's')}"
