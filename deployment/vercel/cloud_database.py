"""Resolve the connection strings supplied by the hosted database integration."""
import os


def database_url(*, direct=False):
    keys = ("DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING") if direct else ()
    for key in (*keys, "DATABASE_URL", "POSTGRES_URL"):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    return None

