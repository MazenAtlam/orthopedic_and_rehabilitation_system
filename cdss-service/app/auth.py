"""Service-to-service authentication with the X-Service-Key header (B4)."""

from __future__ import annotations

import hmac

SERVICE_KEY_HEADER = "X-Service-Key"


def is_valid_service_key(provided: str | None, expected: str) -> bool:
    """Constant-time comparison. Missing or empty keys are never valid."""
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
