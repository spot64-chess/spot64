"""Script successive replies over real HTTP without DNS or third-party services."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass(frozen=True)
class Reply:
    body: bytes = b""
    status: int = 200
    headers: tuple[tuple[str, str], ...] = ()
    interrupted: bool = False
    chunked: bool = False


@dataclass
class Peer:
    url: str
    requests: list[str] = field(default_factory=list)
    authorizations: list[str | None] = field(default_factory=list)


@contextmanager
def serve(*replies: Reply) -> Iterator[Peer]:
    remaining = deque(replies)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            with lock:
                peer.requests.append(self.path)
                peer.authorizations.append(self.headers.get("Authorization"))
                reply = remaining.popleft() if remaining else Reply(status=500)
            self.send_response(reply.status)
            self.send_header("Connection", "close")
            self.close_connection = True
            for key, value in reply.headers:
                self.send_header(key, value)
            if reply.chunked:
                self.send_header("Transfer-Encoding", "chunked")
            else:
                self.send_header("Content-Length", str(len(reply.body)))
            self.end_headers()
            # Close before the advertised body ends to produce a real incomplete read.
            if reply.interrupted:
                self.wfile.write(reply.body[: len(reply.body) // 2])
            elif reply.chunked:
                for offset in range(0, len(reply.body), 31):
                    chunk = reply.body[offset : offset + 31]
                    self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                self.wfile.write(b"0\r\n\r\n")
            else:
                self.wfile.write(reply.body)
            self.wfile.flush()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    peer = Peer(f"http://127.0.0.1:{server.server_port}")
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
    thread.start()
    try:
        yield peer
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
