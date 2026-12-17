"""Run the EMR's HL7 v2 interface: MLLP listener + outbox retry loop.

The listener accepts messages from other systems (for example QBP^Q21
patient queries or ORU^R01 results from the hl7-gateway RIS/LIS), validates
them and answers with an ACK or RSP^K21. Every 30 seconds the loop delivers
due outbox messages (retries with backoff).

Usage (from backend/, with the backend's .env):
    python -m scripts.hl7_listener            # port HL7_LISTEN_PORT (2576)
    python -m scripts.hl7_listener --port 2576 --host 127.0.0.1
"""

from __future__ import annotations

import argparse
import time

from sqlalchemy.exc import OperationalError

from app import create_app
from app.extensions import db
from app.hl7 import outbox
from app.hl7.mllp import MllpServer


def main() -> None:
    app = create_app()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument(
        "--port", type=int, default=int(app.config.get("HL7_LISTEN_PORT") or 2576)
    )
    parser.add_argument(
        "--interval", type=int, default=30, help="seconds between retry passes"
    )
    args = parser.parse_args()

    def handle(raw: str) -> str:
        with app.app_context():
            try:
                return outbox.handle_inbound(db.session, raw)
            finally:
                db.session.remove()

    server = MllpServer(args.host, args.port, handle).start()
    print(
        (
            f"HL7 MLLP listener on {args.host}:{server.port}; receiver: "
            f"{app.config.get('HL7_GATEWAY_HOST') or 'not set'}"
        )
    )
    waiting = False
    try:
        while True:
            with app.app_context():
                try:
                    sent = outbox.dispatch_pending(db.session, limit=50)
                    if sent:
                        print(f"Delivered/retried {sent} queued message(s)")
                    if waiting:
                        print("Database is back; outbox retries resumed.")
                    waiting = False
                except OperationalError:
                    # The database is starting or restarting: try again later.
                    if not waiting:
                        print("Waiting for the database; outbox retries paused.")
                    waiting = True
                finally:
                    db.session.remove()
            time.sleep(5 if waiting else args.interval)
    except KeyboardInterrupt:
        server.stop()
        print("HL7 listener stopped.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:  # stopped while starting
        pass
