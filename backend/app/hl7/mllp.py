"""Minimal Lower Layer Protocol (MLLP) over TCP (lecture 7, transport).

Each message is framed as ``<VT> message <FS><CR>`` (0x0B ... 0x1C 0x0D).
The sender waits for the receiver's ACK on the same connection.
"""

from __future__ import annotations

import socket
import socketserver
import threading
from collections.abc import Callable

START = b"\x0b"
END = b"\x1c\x0d"


def frame(message: str) -> bytes:
    return START + message.encode("utf-8") + END


def unframe(data: bytes) -> str:
    if not data.startswith(START) or not data.endswith(END):
        raise ValueError("Not an MLLP frame.")
    return data[1:-2].decode("utf-8", errors="replace")


def _read_frame(sock: socket.socket, timeout: float) -> bytes:
    sock.settimeout(timeout)
    buffer = b""
    while END not in buffer:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("Connection closed before the end of the frame.")
        buffer += chunk
        if len(buffer) > 10 * 1024 * 1024:
            raise ValueError("MLLP frame too large.")
    start = buffer.find(START)
    end = buffer.find(END)
    return buffer[start : end + len(END)]


def send(host: str, port: int, message: str, timeout: float = 10.0) -> str:
    """Send one message and return the reply (usually an ACK)."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(frame(message))
        return unframe(_read_frame(sock, timeout))


class MllpServer:
    """Threaded MLLP listener; ``handler(raw) -> reply`` builds each ACK/response."""

    def __init__(self, host: str, port: int, handler: Callable[[str], str]):
        outer_handler = handler

        class _Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                while True:
                    try:
                        data = _read_frame(self.request, timeout=30)
                    except (ConnectionError, TimeoutError, OSError, ValueError):
                        return
                    reply = outer_handler(unframe(data))
                    self.request.sendall(frame(reply))

        class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._server = _Server((host, port), _Handler)
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def start(self) -> MllpServer:
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
