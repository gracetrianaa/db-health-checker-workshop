from __future__ import annotations

import re

# Order matters: quoted literals are replaced before numeric literals so digits
# inside strings are never treated as standalone numbers.
_DOLLAR_TAGGED = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)\$.*?\$\1\$", re.DOTALL)
_DOLLAR_ANONYMOUS = re.compile(r"\$\$.*?\$\$", re.DOTALL)
_STRING_LITERAL = re.compile(r"(?:[eE])?'(?:''|\\.|[^'])*'")
_NUMERIC_LITERAL = re.compile(r"(?<![\w$])\d+(?:\.\d+)?(?![\w])")


def mask_query_literals(query: str) -> str:
    """Replace string, dollar-quoted, and numeric literals with placeholders."""

    masked = _DOLLAR_TAGGED.sub("'?'", query)
    masked = _DOLLAR_ANONYMOUS.sub("'?'", masked)
    masked = _STRING_LITERAL.sub("'?'", masked)
    masked = _NUMERIC_LITERAL.sub("?", masked)
    return masked


def build_query_preview(query: str | None, *, max_length: int = 200) -> tuple[str | None, bool]:
    """Return a masked, length-bounded preview and whether it was truncated."""

    if query is None:
        return None, False
    masked = " ".join(mask_query_literals(query).split())
    if len(masked) <= max_length:
        return masked, False
    return masked[: max_length - 1] + "\u2026", True
