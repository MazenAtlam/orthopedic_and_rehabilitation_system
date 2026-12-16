"""Short-lived encrypted job exchange for the educational demo only."""

import hashlib
import hmac
import json
import os
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.hashes import SHA256
from sqlalchemy import text
from envelope import seal, unpack


def shared(private, peer):
    secret = private.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(peer)))
    return HKDF(
        algorithm=SHA256(), length=32, salt=None, info=b"hcis-demo-jobs-1"
    ).derive(secret)


def setup(app):
    from app.extensions import db

    config = json.loads(Path(__file__).with_name("demo_public.json").read_text())
    private = X25519PrivateKey.from_private_bytes(
        hmac.digest(app.config["SECRET_KEY"].encode(), b"hcis-demo-x25519-v1", "sha256")
    )
    public = private.public_key().public_bytes_raw().hex()
    key = shared(private, config["public"])
    channel = hashlib.sha256(key).hexdigest()[:24]
    with app.app_context():
        engine = db.engine

    def jobs(operation, payload=b"", **options):
        data = seal(
            key, b"clinic", dict(op=operation, ts=int(time.time()), **options), payload
        )
        ticket = data[:12].hex()
        args = dict(channel=channel, ticket=ticket)
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO hcis_demo.jobs (channel,id,payload) VALUES (:channel,:ticket,:data)"
                ),
                dict(args, data=data),
            )
        deadline = time.monotonic() + (84 if operation == "cdss" else 35)
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            while time.monotonic() < deadline:
                time.sleep(0.45)
                response = conn.scalar(
                    text(
                        "DELETE FROM hcis_demo.jobs WHERE channel=:channel AND id=:ticket AND reply IS NOT NULL RETURNING reply"
                    ),
                    args,
                )
                if response:
                    return unpack(key, b"clinic" + data[:12], bytes(response))
            conn.execute(
                text(
                    "DELETE FROM hcis_demo.jobs WHERE channel=:channel AND id=:ticket"
                ),
                args,
            )
        raise TimeoutError()

    def handle(meta, body):
        action = meta["op"]
        with engine.begin() as conn:
            if action == "hello":
                conn.execute(text("CREATE SCHEMA IF NOT EXISTS hcis_demo"))
                conn.execute(
                    text(
                        """CREATE TABLE IF NOT EXISTS hcis_demo.jobs (
                    channel varchar(24) NOT NULL, id varchar(24) PRIMARY KEY, payload bytea NOT NULL,
                    created timestamptz NOT NULL DEFAULT now(), claimed boolean NOT NULL DEFAULT false, reply bytea)"""
                    )
                )
                return {}, b""
            if action == "fetch":
                conn.execute(
                    text(
                        "DELETE FROM hcis_demo.jobs WHERE created < now() - interval '120 seconds'"
                    )
                )
                rows = conn.execute(
                    text("""WITH candidates AS (
                    SELECT id, sum(octet_length(payload)) OVER (ORDER BY created,id) AS total
                    FROM hcis_demo.jobs WHERE channel=:channel AND NOT claimed
                    ORDER BY created,id LIMIT 20)
                    UPDATE hcis_demo.jobs SET claimed=true WHERE id IN (SELECT id FROM candidates WHERE total<4350000)
                    AND NOT claimed RETURNING payload"""),
                    dict(channel=channel),
                )
                return {}, b"".join(
                    len(r[0]).to_bytes(4, "big") + bytes(r[0]) for r in rows
                )
            if action == "return":
                conn.execute(
                    text(
                        "UPDATE hcis_demo.jobs SET reply=:body WHERE channel=:channel AND id=:ticket AND claimed AND reply IS NULL"
                    ),
                    dict(channel=channel, ticket=meta["ticket"], body=body),
                )
                return {}, b""
        raise ValueError()

    return key, public, config["expires"], jobs, handle
