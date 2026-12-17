"""Small authenticated envelope for the isolated synthetic-data demo."""

import http.client
import json
import os
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def seal(key, purpose, meta, body):
    nonce = os.urandom(12)
    data = json.dumps(meta, separators=(",", ":")).encode() + b"\n" + body
    return nonce + AESGCM(key).encrypt(nonce, data, purpose)


def unpack(key, purpose, data):
    raw = AESGCM(key).decrypt(data[:12], data[12:], purpose)
    meta, body = raw.split(b"\n", 1)
    return json.loads(meta), body


def exchange(key, endpoint, purpose, operation, body=b"", **options):
    url = urlsplit(endpoint)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.fragment
        or url.query
    ):
        raise ValueError("Expected HTTPS endpoint")
    packet = seal(
        key, purpose, dict(op=operation, ts=int(time.time()), **options), body
    )
    conn = http.client.HTTPSConnection(url.hostname, url.port, timeout=95)
    try:
        conn.request(
            "POST",
            url.path,
            body=packet,
            headers={"Content-Type": "application/octet-stream"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ConnectionError("Demo service unavailable")
        return unpack(key, purpose + packet[:12], response.read())
    finally:
        conn.close()
