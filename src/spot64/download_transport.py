"""Synchronous HTTP transport with cancellation during stalled reads."""

from __future__ import annotations

import ssl
import threading
import time
from collections.abc import Iterable

import httpcore
import httpx


# The longest a stalled body read waits before the worker checks for a cancel.
_CANCEL_POLL_SECONDS = 0.1


class _CancellableStream(httpcore.NetworkStream):
    """Read in short slices so the worker itself sees a cancel and stops.

    Only the worker thread calls the socket. A cancel sets an event and never
    touches the socket from another thread; Winsock forbids a closesocket() that
    runs at the same time as another call on that socket.
    """

    def __init__(self, stream: httpcore.NetworkStream, cancel: threading.Event) -> None:
        self._stream = stream
        self._cancel = cancel

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            if self._cancel.is_set():
                # httpcore closes the connection on this worker thread.
                raise httpcore.ReadError("Download cancelled")
            wait = _CANCEL_POLL_SECONDS
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    # A zero timeout would make the socket non-blocking.
                    raise httpcore.ReadTimeout("Download read timed out")
                wait = min(wait, remaining)
            try:
                return self._stream.read(max_bytes, wait)
            except httpcore.ReadTimeout:
                continue

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._stream.write(buffer, timeout)

    def close(self) -> None:
        self._stream.close()

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore.NetworkStream:
        stream = self._stream.start_tls(ssl_context, server_hostname, timeout)
        return _CancellableStream(stream, self._cancel)

    def get_extra_info(self, info: str) -> object:
        return self._stream.get_extra_info(info)


class _CancellableBackend(httpcore.SyncBackend):
    def __init__(self, cancel: threading.Event) -> None:
        self._cancel = cancel

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.NetworkStream:
        stream = super().connect_tcp(host, port, timeout, local_address, socket_options)
        return _CancellableStream(stream, self._cancel)


class DownloadTransport(httpx.HTTPTransport):
    """Stop even a stalled response body, not just the next progress callback."""

    def __init__(self, cancel: threading.Event) -> None:
        super().__init__()
        # httpx's default pool settings, with a backend whose reads see a cancel.
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            max_connections=100,
            max_keepalive_connections=20,
            keepalive_expiry=5.0,
            network_backend=_CancellableBackend(cancel),
        )
