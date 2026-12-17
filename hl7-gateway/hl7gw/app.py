"""Receiving application logic: validate, store, ACK, keep the RIS/LIS worklist."""

from __future__ import annotations

import socketserver
import threading

from hl7gw.hl7 import CR, FS, VT, Hl7, ack
from hl7gw.store import Store

SUPPORTED = {"ADT^A01", "ADT^A02", "ADT^A03", "ADT^A04", "ADT^A08", "ORM^O01", "ORU^R01", "SIU^S12", "SIU^S13", "SIU^S15"}
ORDER_STATUS = {"NW": "Scheduled", "CA": "Cancelled", "SC": "Status changed", "XO": "Changed"}


class Gateway:
    def __init__(self, store: Store):
        self.store = store

    def handle(self, raw: str) -> str:
        try:
            msg = Hl7(raw)
        except ValueError as exc:
            return ack(None, "AR", str(exc))
        sender = msg.get("MSH", 3) or "UNKNOWN"
        previous = self.store.seen(sender, msg.control_id)
        if previous:
            return previous  # duplicate: same ACK, not processed twice
        problems = self.check(msg)
        if problems:
            code = "AR" if problems[0].startswith("Unsupported") else "AE"
            reply = ack(msg, code, "; ".join(problems))
        else:
            self.apply(msg)
            code, reply = "AA", ack(msg, "AA", "Accepted by RIS/LIS")
        self.store.log(sender, msg.control_id, msg.type, raw, reply, code)
        return reply

    @staticmethod
    def check(msg: Hl7) -> list[str]:
        problems = []
        if msg.get("MSH", 12) != "2.5":
            problems.append(f"Unsupported version {msg.get('MSH', 12) or '(none)'}")
        if msg.type not in SUPPORTED:
            problems.append(f"Unsupported message type {msg.type}")
        if not msg.control_id:
            problems.append("MSH-10 control ID is empty")
        if msg.seg("PID") is not None and not msg.get("PID", 3):
            problems.append("PID-3 patient identifier is empty")
        if msg.type == "ORM^O01" and not msg.get("ORC", 2):
            problems.append("ORC-2 placer order number is empty")
        return problems

    def apply(self, msg: Hl7) -> None:
        db = self.store.db
        pid = msg.get("PID", 3)
        name = f"{msg.get('PID', 5, 2)} {msg.get('PID', 5, 1)}".strip()
        if msg.type.startswith("ADT"):
            db.execute(
                "INSERT INTO patient(patient_id, name, birth_date, sex, last_event) VALUES (?,?,?,?,?) "
                "ON CONFLICT(patient_id) DO UPDATE SET name=excluded.name, birth_date=excluded.birth_date, "
                "sex=excluded.sex, last_event=excluded.last_event",
                (pid, name, msg.get("PID", 7), msg.get("PID", 8), msg.type),
            )
        elif msg.type == "ORM^O01":
            control = msg.get("ORC", 1)
            db.execute(
                "INSERT INTO worklist(placer_order, patient_id, patient_name, service_code, service_name, accession, section, priority, status) "
                "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(placer_order) DO UPDATE SET status=excluded.status, updated_at=CURRENT_TIMESTAMP",
                (
                    msg.get("ORC", 2),
                    pid,
                    name,
                    msg.get("OBR", 4, 1),
                    msg.get("OBR", 4, 2),
                    msg.get("OBR", 18),
                    msg.get("OBR", 24),
                    msg.get("OBR", 27, 6) or "R",
                    ORDER_STATUS.get(control, control),
                ),
            )
        elif msg.type.startswith("SIU"):
            status = {"SIU^S12": "Booked", "SIU^S13": "Rescheduled", "SIU^S15": "Cancelled"}[msg.type]
            db.execute(
                "INSERT INTO appointment(appointment_id, patient_id, start, status) VALUES (?,?,?,?) "
                "ON CONFLICT(appointment_id) DO UPDATE SET start=excluded.start, status=excluded.status",
                (msg.get("SCH", 1), pid, msg.get("SCH", 11, 4), status),
            )
        elif msg.type == "ORU^R01":
            db.execute(
                "UPDATE worklist SET status='Reported', updated_at=CURRENT_TIMESTAMP WHERE placer_order=?",
                (msg.get("OBR", 2),),
            )


class Listener:
    """MLLP server for the gateway."""

    def __init__(self, gateway: Gateway, host: str = "127.0.0.1", port: int = 2575):
        outer = gateway

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                buffer = b""
                self.request.settimeout(30)
                while True:
                    try:
                        chunk = self.request.recv(65536)
                    except OSError:
                        return
                    if not chunk:
                        return
                    buffer += chunk
                    while FS + CR in buffer:
                        frame, buffer = buffer.split(FS + CR, 1)
                        raw = frame.lstrip(VT).decode("utf-8", errors="replace")
                        reply = outer.handle(raw)
                        self.request.sendall(VT + reply.encode() + FS + CR)

        class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.server = Server((host, port), Handler)

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    def start(self) -> "Listener":
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
