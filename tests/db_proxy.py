"""A toggleable TCP proxy in front of Postgres, to simulate a database outage in tests."""

from __future__ import annotations

import contextlib
import socket
import threading
from urllib.parse import urlsplit, urlunsplit


def _pipe(src: socket.socket, dst: socket.socket, proxy: DbProxy) -> None:
    try:
        while data := src.recv(65536):
            if proxy.hanging:
                continue  # swallow: the peer waits for an answer that never comes
            dst.sendall(data)
    except OSError:
        pass
    finally:
        for s in (src, dst):
            with contextlib.suppress(OSError):
                s.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(OSError):
                s.close()


class DbProxy:
    """Forwards 127.0.0.1:<port> to the database; `cut()` drops every connection."""

    def __init__(self, database_url: str) -> None:
        parts = urlsplit(database_url)
        self._target = (parts.hostname or "127.0.0.1", parts.port or 5432)
        self._parts = parts
        self._cut = False
        self.hanging = False
        self._lock = threading.Lock()
        self._conns: list[socket.socket] = []
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(32)
        self.port: int = self._server.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._accept_loop, daemon=True).start()

    @property
    def url(self) -> str:
        """The database URL, pointing at the proxy."""
        p = self._parts
        auth = ""
        if p.username is not None:
            auth = p.username + (f":{p.password}" if p.password is not None else "") + "@"
        return urlunsplit((p.scheme, f"{auth}127.0.0.1:{self.port}", p.path, p.query, ""))

    def _accept_loop(self) -> None:
        while not self._closed:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            with self._lock:
                if self._cut:
                    client.close()
                    continue
                if self.hanging:
                    self._conns.append(client)  # accepted, never answered
                    continue
            try:
                upstream = socket.create_connection(self._target, timeout=5)
            except OSError:
                client.close()
                continue
            upstream.settimeout(None)
            with self._lock:
                self._conns.extend([client, upstream])
            threading.Thread(target=_pipe, args=(client, upstream, self), daemon=True).start()
            threading.Thread(target=_pipe, args=(upstream, client, self), daemon=True).start()

    def cut(self) -> None:
        """Close open connections; close new ones at once until `restore()`."""
        with self._lock:
            self._cut = True
            conns, self._conns = self._conns, []
        for s in conns:
            with contextlib.suppress(OSError):
                s.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(OSError):
                s.close()

    def hang(self) -> None:
        """Keep connections open but never answer (new ones are accepted and ignored)."""
        with self._lock:
            self.hanging = True

    def restore(self) -> None:
        """Accept connections again; connections held by `hang()` are closed."""
        was_hanging = self.hanging
        if was_hanging:
            self.cut()
        with self._lock:
            self._cut = False
            self.hanging = False

    def close(self) -> None:
        """Stop the proxy."""
        self._closed = True
        self.cut()
        with contextlib.suppress(OSError):
            self._server.close()
