"""Small HL7 v2 reader/writer for the gateway (independent of the EMR code)."""

from __future__ import annotations

import socket
import uuid
from datetime import datetime, timezone

VT, FS, CR = b"\x0b", b"\x1c", b"\x0d"


class Hl7:
    def __init__(self, raw: str):
        text = raw.strip("\x0b\x1c\r\n ")
        if not text.startswith("MSH") or len(text) < 8:
            raise ValueError("Message must start with MSH.")
        self.fs, self.cs, self.rs, self.esc, self.ss = text[3:8]
        self.segments = [line.split(self.fs) for line in text.replace("\r\n", "\r").replace("\n", "\r").split("\r") if line]

    def seg(self, name: str, occurrence: int = 1) -> list[str] | None:
        found = [s for s in self.segments if s[0] == name]
        return found[occurrence - 1] if len(found) >= occurrence else None

    def all(self, name: str) -> list[list[str]]:
        return [s for s in self.segments if s[0] == name]

    def get(self, name: str, field: int, component: int = 1, occurrence: int = 1) -> str:
        seg = self.seg(name, occurrence)
        if seg is None:
            return ""
        index = field - 1 if name == "MSH" else field
        if name == "MSH" and field == 1:
            return self.fs
        if index >= len(seg):
            return ""
        value = seg[index].split(self.rs)[0]
        parts = value.split(self.cs)
        return self._unescape(parts[component - 1]) if component <= len(parts) else ""

    def _unescape(self, value: str) -> str:
        e = self.esc
        for code, ch in (("F", self.fs), ("S", self.cs), ("R", self.rs), ("T", self.ss), (".br", "\n"), ("E", e)):
            value = value.replace(f"{e}{code}{e}", ch)
        return value

    @property
    def type(self) -> str:
        code, event = self.get("MSH", 9, 1), self.get("MSH", 9, 2)
        return f"{code}^{event}" if event else code

    @property
    def control_id(self) -> str:
        return self.get("MSH", 10)


def esc(value: str) -> str:
    out = value.replace("\\", "\\E\\").replace("|", "\\F\\").replace("^", "\\S\\").replace("~", "\\R\\").replace("&", "\\T\\")
    return out.replace("\r", "\\.br\\").replace("\n", "\\.br\\")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")


def control_id() -> str:
    return "GW" + uuid.uuid4().hex[:16].upper()


def msh(kind: str, structure: str, to_app: str = "HCIS_EMR") -> str:
    return f"MSH|^~\\&|HCIS_RIS_LIS|CU_ORTHO_REHAB|{to_app}|CU_ORTHO_REHAB|{now()}||{kind}^{structure}|{control_id()}|P|2.5|||AL|NE"


def ack(received: Hl7 | None, code: str, text: str = "") -> str:
    event = received.get("MSH", 9, 2) if received else ""
    to_app = received.get("MSH", 3) if received else "UNKNOWN"
    kind = f"ACK^{event}" if event else "ACK"
    head = f"MSH|^~\\&|HCIS_RIS_LIS|CU_ORTHO_REHAB|{to_app}|CU_ORTHO_REHAB|{now()}||{kind}^ACK|{control_id()}|P|2.5"
    return "\r".join([head, f"MSA|{code}|{received.control_id if received else ''}|{esc(text)}"]) + "\r"


def mllp_send(host: str, port: int, message: str, timeout: float = 10) -> str:
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(VT + message.encode() + FS + CR)
        data = b""
        while FS + CR not in data:
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
    return data.strip(VT + FS + CR).decode("utf-8", errors="replace")
