"""Docker HEALTHCHECK (python -m app.healthcheck): exit 0 if /internal/health is 200."""

from __future__ import annotations

import os
import sys
import urllib.request


def main() -> int:
    port = os.environ.get("CDSS_PORT", "5001")
    req = urllib.request.Request(f"http://127.0.0.1:{port}/internal/health")
    req.add_header("X-Service-Key", os.environ.get("CDSS_SERVICE_KEY", ""))
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return 0 if resp.status == 200 else 1
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
