"""Synchronous HTTP transport with cancellation during connection setup and reads."""

from __future__ import annotations

import ssl
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import Future

import httpcore
import httpx

# The longest the request worker waits before checking for a cancel.
_CANCEL_POLL_SECONDS = 0.1


def _setup_connection(
    cancel: threading.Event,
    setup: Callable[[], httpcore.NetworkStream],
    *,
    close_unstarted: Callable[[], None] | None = None,
) -> httpcore.NetworkStream:
    if cancel.is_set():
        if close_unstarted is not None:
            close_unstarted()
        raise httpcore.ConnectError("Download cancelled")

    # Keep the original connection timeout and handshake. Rolling short TCP
    # attempts would never connect on a slow link, and closing a socket while
    # another thread is setting it up is unsafe on Windows.
    result: Future[httpcore.NetworkStream] = Future()

    def connect() -> None:
        try:
            stream = setup()
        except Exception as error:
            result.set_exception(error)
        else:
            result.set_result(stream)

    threading.Thread(target=connect, daemon=True).start()
    while not cancel.is_set():
        try:
            stream = result.result(timeout=_CANCEL_POLL_SECONDS)
        except TimeoutError:
            if result.done():
                stream = result.result()
            else:
                continue
        if not cancel.is_set():
            return stream
        break

    def close_abandoned(done: Future[httpcore.NetworkStream]) -> None:
        if done.exception() is None:
            done.result().close()

    # The setup thread owns the socket until completion. If the request leaves
    # first, dispose of any late stream instead of handing it to httpcore.
    result.add_done_callback(close_abandoned)
    raise httpcore.ConnectError("Download cancelled")


class _CancellableStream(httpcore.NetworkStream):
    """Read in short slices so the worker itself sees a cancel and stops.

    Once connected, only the request worker calls the socket. A cancel sets
    an event and never closes it while another call is in progress.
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
        stream = _setup_connection(
            self._cancel,
            lambda: self._stream.start_tls(ssl_context, server_hostname, timeout),
            close_unstarted=self._stream.close,
        )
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
        connect_tcp = super().connect_tcp
        stream = _setup_connection(
            self._cancel,
            lambda: connect_tcp(host, port, timeout, local_address, socket_options),
        )
        return _CancellableStream(stream, self._cancel)


class DownloadTransport(httpx.HTTPTransport):
    """Stop even during connection setup or a stalled response body."""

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
