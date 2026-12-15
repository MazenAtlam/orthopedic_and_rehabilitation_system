"""The local viewer gateway applies the Nginx rule before forwarding to Orthanc."""

from __future__ import annotations

import pytest
from flask import Flask

import app.api.local_viewer_gateway as gateway
from app.config import validate_config


class _Reply:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self._body = body

    def read(self, amt: int = -1) -> bytes:
        chunk, self._body = (
            (self._body, b"") if amt < 0 else (self._body[:amt], self._body[amt:])
        )
        return chunk

    def getheaders(self):
        return [
            ("Content-Type", "application/dicom+json"),
            ("Transfer-Encoding", "chunked"),
        ]


class _FakeConnection:
    sent: list[dict] = []

    def __init__(self, host, port, timeout):
        self.target = {"host": host, "port": port}

    def request(self, method, url, headers):
        self.target.update(method=method, url=url, headers=headers)
        _FakeConnection.sent.append(self.target)

    def getresponse(self):
        if "missing" in self.target["url"]:
            return _Reply(404, b"{}")
        return _Reply(200, b'[{"ok":1}]')

    def close(self):
        pass


@pytest.fixture()
def client(monkeypatch):
    app = Flask(__name__)
    app.config.update(
        ORTHANC_URL="http://orthanc.test:8042/", ORTHANC_USER="u", ORTHANC_PASSWORD="p"
    )
    app.register_blueprint(gateway.local_viewer_gateway)
    _FakeConnection.sent = []
    monkeypatch.setattr(gateway.http.client, "HTTPConnection", _FakeConnection)
    allowed = {"value": True}
    monkeypatch.setattr(
        gateway, "is_request_allowed", lambda uri, cookies: allowed["value"]
    )
    return app.test_client(), _FakeConnection.sent, allowed


def test_forwards_allowed_requests_with_orthanc_credentials(client):
    http, sent, _ = client
    reply = http.get(
        "/dicom-web/studies/1.2.3/series?includefield=all",
        headers={"Accept": "application/dicom+json"},
    )
    assert reply.status_code == 200
    assert reply.data == b'[{"ok":1}]'
    assert "Transfer-Encoding" not in reply.headers
    req = sent[0]
    assert (req["host"], req["port"]) == ("orthanc.test", 8042)
    assert req["url"] == "/dicom-web/studies/1.2.3/series?includefield=all"
    assert req["headers"]["Authorization"].startswith("Basic ")
    assert req["headers"]["Accept"] == "application/dicom+json"


def test_streams_large_replies_whole(client, monkeypatch):
    big = bytes(range(256)) * 60_000  # 15 MB, like the OHIF bundle
    monkeypatch.setattr(_FakeConnection, "getresponse", lambda self: _Reply(200, big))
    http, _, _ = client
    reply = http.get("/ohif/app.bundle.js")
    assert reply.status_code == 200
    assert reply.data == big


def test_keeps_the_upstream_connection_alive(client):
    """Orthanc for Windows resets large replies sent on "Connection: close"."""
    http, sent, _ = client
    http.get("/ohif/app.bundle.js")
    assert "Connection" not in sent[0]["headers"]


def test_refuses_without_a_viewer_cookie(client):
    http, sent, allowed = client
    allowed["value"] = False
    assert http.get("/ohif/viewer").status_code == 403
    assert sent == []


def test_passes_upstream_errors_through(client):
    http, _, _ = client
    assert http.get("/dicom-web/studies/missing").status_code == 404


def test_not_allowed_in_production():
    with pytest.raises(RuntimeError, match="LOCAL_VIEWER_GATEWAY"):
        validate_config(
            {
                "APP_ENV": "production",
                "JWT_SECRET_KEY": "x" * 40,
                "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://u:p@h/db",
                "LOCAL_VIEWER_GATEWAY": True,
            }
        )
