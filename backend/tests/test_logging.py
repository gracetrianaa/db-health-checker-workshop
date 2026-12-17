from __future__ import annotations

import json
import logging
import sys

from app.core.logging import JsonFormatter


def test_json_formatter_includes_context_and_exception() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        exc_info = sys.exc_info()

    record = logging.LogRecord(
        name="app.test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="request.failed",
        args=(),
        exc_info=exc_info,
    )
    record.event = "request.failed"
    record.requestId = "abc123"
    record.statusCode = 500

    payload = json.loads(JsonFormatter().format(record))

    assert payload["level"] == "ERROR"
    assert payload["logger"] == "app.test"
    assert payload["message"] == "request.failed"
    assert payload["event"] == "request.failed"
    assert payload["requestId"] == "abc123"
    assert payload["statusCode"] == 500
    assert "ValueError: boom" in payload["exception"]
    assert payload["timestamp"].endswith("Z")
