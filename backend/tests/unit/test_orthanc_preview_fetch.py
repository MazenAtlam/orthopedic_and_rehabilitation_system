"""Orthanc preview fetch: keep-alive connection, one retry, error mapping."""

from __future__ import annotations

import pytest

import app.services.cdss_client as client
from app.errors import ApiError


class _Reply:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self._body = body

    def read(self) -> bytes:
        return self._body


def _fake_connection(script: list):
    """Each connection plays the next scripted outcome (a reply or an exception)."""
    calls: list[dict] = []

    class _Conn:
        def __init__(self, host, port, timeout):
            self.host, self.port = host, port

        def request(self, method, url, headers):
            calls.append({"url": url, "headers": headers})

        def getresponse(self):
            outcome = script.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        def close(self):
            pass

    return _Conn, calls


def test_retries_one_reset_connection(monkeypatch):
    conn, calls = _fake_connection([ConnectionResetError(), _Reply(200, b"png")])
    monkeypatch.setattr(client.http.client, "HTTPConnection", conn)
    body = client._orthanc_get(
        "http://orthanc.test:8042", "/x", {"Accept": "image/png"}, 5
    )
    assert body == b"png"
    assert len(calls) == 2
    assert "Connection" not in calls[0]["headers"]


def test_two_resets_mean_unavailable(monkeypatch):
    conn, _ = _fake_connection([ConnectionResetError(), ConnectionResetError()])
    monkeypatch.setattr(client.http.client, "HTTPConnection", conn)
    with pytest.raises(ApiError) as err:
        client._orthanc_get("http://orthanc.test:8042", "/x", {}, 5)
    assert err.value.status == 503


@pytest.mark.parametrize(("status", "expected"), [(404, 404), (500, 503)])
def test_maps_orthanc_errors(monkeypatch, status, expected):
    conn, _ = _fake_connection([_Reply(status, b"{}")])
    monkeypatch.setattr(client.http.client, "HTTPConnection", conn)
    with pytest.raises(ApiError) as err:
        client._orthanc_get("http://orthanc.test:8042", "/x", {}, 5)
    assert err.value.status == expected
