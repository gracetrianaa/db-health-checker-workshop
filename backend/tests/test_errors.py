from __future__ import annotations

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.main import create_app


class _EchoPayload(BaseModel):
    count: int


def _problem(response) -> dict:
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    for key in ("type", "title", "status", "detail", "code", "instance", "requestId"):
        assert key in body
    assert body["status"] == response.status_code
    return body


def test_unknown_route_returns_problem_details() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/does-not-exist")

    body = _problem(response)
    assert response.status_code == 404
    assert body["code"] == "not_found"


def test_validation_errors_return_problem_details() -> None:
    app = create_app()

    @app.post("/api/_test/validate")
    def validate(payload: _EchoPayload) -> dict[str, int]:
        return {"count": payload.count}

    with TestClient(app) as client:
        response = client.post("/api/_test/validate", json={"count": "not-a-number"})

    body = _problem(response)
    assert response.status_code == 422
    assert body["code"] == "validation_error"
    assert body["errors"][0]["field"] == "body.count"


def test_unhandled_errors_return_safe_problem_details() -> None:
    app = create_app()

    @app.get("/api/_test/boom")
    def boom() -> None:
        raise RuntimeError("sensitive internal detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/_test/boom")

    body = _problem(response)
    assert response.status_code == 500
    assert body["code"] == "internal_error"
    assert "sensitive internal detail" not in response.text
