from __future__ import annotations

from datetime import datetime, timezone

from app.health.errors import shorten

_BYTE_UNITS = ("B", "KB", "MB", "GB", "TB", "PB")


def format_bytes(value: float | int | None) -> str:
    if value is None:
        return "Unknown"
    size = float(value)
    if size < 1024:
        return f"{int(size)} B"
    for unit in _BYTE_UNITS[1:]:
        size /= 1024
        if size < 1024 or unit == _BYTE_UNITS[-1]:
            return f"{size:.1f} {unit}"
    return f"{size:.1f} PB"


def format_seconds(value: float | None) -> str:
    if value is None:
        return "Unknown"
    if abs(value) >= 60:
        minutes, seconds = divmod(value, 60)
        if minutes >= 60:
            hours, minutes = divmod(minutes, 60)
            return f"{int(hours)}h {int(minutes)}m {int(seconds)}s"
        return f"{int(minutes)}m {seconds:.1f}s"
    return f"{value:.1f}s"


def iso_timestamp(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, str):
        return value
    return str(value)


def as_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def as_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def clamp_text(value: object, *, limit: int) -> str | None:
    if value is None:
        return None
    return shorten(str(value), limit)
