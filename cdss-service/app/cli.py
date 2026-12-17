"""Manual testing client for the internal API (the service has no public port).

Run inside the cdss container, where CDSS_SERVICE_KEY is already set:
    docker compose exec cdss-service python -m app.cli health
    docker compose exec cdss-service python -m app.cli analyze --scan-id 12 \
        --orthanc-id 6e67da51-d119d6ae-c5667437-87b9a8a5-0f07c49f
Exit code 0 on HTTP 2xx, 1 otherwise. Prints status and JSON body.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:5001"


def call(method: str, url: str, key: str, body: dict[str, object] | None) -> int:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("X-Service-Key", key)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            status, payload = resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        status, payload = exc.code, exc.read()
    print(status)
    try:
        print(json.dumps(json.loads(payload), indent=2))
    except ValueError:
        print(payload.decode(errors="replace"))
    return 0 if 200 <= status < 300 else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    p.add_argument("--url", default=os.environ.get("CDSS_URL", DEFAULT_URL))
    p.add_argument("--key", default=os.environ.get("CDSS_SERVICE_KEY", ""))
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health")
    a = sub.add_parser("analyze")
    a.add_argument("--scan-id", type=int, required=True)
    a.add_argument("--orthanc-id", required=True)
    args = p.parse_args(argv)

    if args.cmd == "health":
        return call("GET", f"{args.url}/internal/health", args.key, None)
    body: dict[str, object] = {"scan_id": args.scan_id, "orthanc_id": args.orthanc_id}
    return call("POST", f"{args.url}/internal/analyze", args.key, body)


if __name__ == "__main__":
    sys.exit(main())
