"""Command line for the RIS/LIS gateway.

    python -m hl7gw serve                      # listen on 2575 (MLLP)
    python -m hl7gw worklist                   # show orders received (ORM^O01)
    python -m hl7gw messages                   # show the message log with ACK codes
    python -m hl7gw query P000001              # QBP^Q21 to the EMR → RSP^K21
    python -m hl7gw result ORD-1 "No fracture" # ORU^R01 back to the EMR
"""

from __future__ import annotations

import argparse
import os
import time

from hl7gw.app import Gateway, Listener
from hl7gw.hl7 import Hl7, esc, mllp_send, msh, now
from hl7gw.store import Store


def main() -> None:
    parser = argparse.ArgumentParser(prog="hl7gw", description="HCIS RIS/LIS HL7 v2.5 gateway")
    parser.add_argument("--db", default=os.environ.get("HL7GW_DB", "hl7gw.sqlite3"))
    parser.add_argument("--emr-host", default=os.environ.get("HL7_EMR_HOST", "127.0.0.1"))
    parser.add_argument("--emr-port", type=int, default=int(os.environ.get("HL7_EMR_PORT", "2576")))
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=int(os.environ.get("HL7GW_PORT", "2575")))
    sub.add_parser("worklist")
    sub.add_parser("messages")
    query = sub.add_parser("query")
    query.add_argument("patient_id")
    result = sub.add_parser("result")
    result.add_argument("placer_order")
    result.add_argument("findings")
    result.add_argument("--impression", default="")
    args = parser.parse_args()

    store = Store(args.db)
    if args.command == "serve":
        listener = Listener(Gateway(store), args.host, args.port).start()
        print(f"RIS/LIS gateway listening on {args.host}:{listener.port} (MLLP); store {args.db}")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            listener.stop()
            print("RIS/LIS gateway stopped.")
    elif args.command in ("worklist", "messages"):
        rows = store.rows("worklist" if args.command == "worklist" else "message")
        for row in rows:
            row.pop("raw", None)
            row.pop("ack", None)
            print(row)
        if not rows:
            print("(empty)")
    elif args.command == "query":
        message = "\r".join(
            [
                msh("QBP^Q21", "QBP_Q21"),
                f"QPD|IHE PDQ Query^IHE PDQ Query^IHETF|Q{now()}|@PID.3.1^{esc(args.patient_id)}",
                "RCP|I|1^RD",
            ]
        ) + "\r"
        reply = Hl7(mllp_send(args.emr_host, args.emr_port, message))
        print("Reply:", reply.type, "MSA", reply.get("MSA", 1), "QAK", reply.get("QAK", 2))
        for pid in reply.all("PID"):
            print("PID:", "|".join(pid[:9]))
    elif args.command == "result":
        order = next((r for r in store.rows("worklist") if r["placer_order"] == args.placer_order), None)
        if order is None:
            raise SystemExit("Unknown order in the worklist.")
        message = "\r".join(
            [
                msh("ORU^R01", "ORU_R01"),
                f"PID|1||{order['patient_id']}^^^HCIS^MR||{esc(order['patient_name'])}",
                f"OBR|1|{order['placer_order']}^HCIS_EMR|{order['accession'] or ''}^HCIS_RIS_LIS|{order['service_code']}^{esc(order['service_name'])}^L|||{now()}|||||||||||{order['accession'] or ''}||||||{order['section'] or 'RAD'}|F",
                f"OBX|1|TX|59776-5^Procedure findings^LN||{esc(args.findings)}||||||F|||{now()}",
                f"OBX|2|TX|19005-8^Impression^LN||{esc(args.impression or args.findings)}||||||F|||{now()}",
            ]
        ) + "\r"
        reply = Hl7(mllp_send(args.emr_host, args.emr_port, message))
        print("EMR answered", reply.get("MSA", 1), reply.get("MSA", 3))


if __name__ == "__main__":
    main()
