from __future__ import annotations

import http.client
from collections.abc import Callable
from threading import Thread
from typing import Any
from unittest.mock import patch

import pytest
from scripts import probe_sdk_proxy as proxy


class _Response:
    status = 200

    def __init__(self) -> None:
        self._chunks = iter((b"first", b"second", b""))
        self.read1_calls = 0

    def getheaders(self) -> list[tuple[str, str]]:
        return [("Content-Type", "text/event-stream")]

    def read(self, size: int) -> bytes:
        raise AssertionError("proxy must use read1 to forward streamed chunks")

    def read1(self, size: int) -> bytes:
        self.read1_calls += 1
        return next(self._chunks)


class _Connection:
    def __init__(self, response: _Response) -> None:
        self.response = response
        self.request_args: tuple[Any, ...] | None = None

    def request(self, *args: Any, **kwargs: Any) -> None:
        self.request_args = (*args, kwargs)

    def getresponse(self) -> _Response:
        return self.response

    def close(self) -> None:
        pass


def _serve_request(
    method: str,
    path: str,
    *,
    connection_factory: Callable[[], _Connection],
) -> tuple[int, bytes, _Connection]:
    connection = connection_factory()
    server = proxy._ProbeServer("synthetic-key", "synthetic-token")
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        with patch("http.client.HTTPSConnection", return_value=connection):
            client = http.client.HTTPConnection("127.0.0.1", server.server_port)
            client.request(
                method,
                path,
                body=b"{}" if method == "POST" else None,
                headers={"Authorization": "Bearer synthetic-token"},
            )
            response = client.getresponse()
            body = response.read()
            client.close()
            return response.status, body, connection
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/v1/messages"),
        ("BREW", "/v1/messages"),
        ("POST", "/v1/other"),
        ("POST", "/v1/messages/private"),
    ],
)
def test_proxy_refuses_unapproved_routes(method: str, path: str) -> None:
    response = _Response()

    status, _, connection = _serve_request(
        method, path, connection_factory=lambda: _Connection(response)
    )

    assert status == 403
    assert connection.request_args is None


@pytest.mark.parametrize("path", ["/v1/messages", "/v1/messages/count_tokens"])
def test_proxy_forwards_stream_chunks_with_read1(path: str) -> None:
    response = _Response()

    status, body, connection = _serve_request(
        "POST",
        path,
        connection_factory=lambda: _Connection(response),
    )

    assert status == 200
    assert body == b"firstsecond"
    assert response.read1_calls == 3
    assert connection.request_args is not None
