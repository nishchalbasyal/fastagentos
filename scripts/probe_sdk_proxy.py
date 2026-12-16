#!/usr/bin/env python3
"""Loopback-only credential proxy for the opt-in SDK container probe."""

import argparse
import hmac
import http.client
import json
import os
import ssl
import subprocess
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

_UPSTREAM_HOST = "api.anthropic.com"
_HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


class _ProbeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, api_key: str, proxy_token: str) -> None:
        super().__init__(("127.0.0.1", 0), _ProbeHandler)
        self.api_key = api_key
        self.proxy_token = proxy_token


class _ProbeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def do_GET(self) -> None:
        self._forward()

    def do_POST(self) -> None:
        self._forward()

    def do_PUT(self) -> None:
        self._forward()

    def do_DELETE(self) -> None:
        self._forward()

    def do_PATCH(self) -> None:
        self._forward()

    def do_HEAD(self) -> None:
        self._forward()

    def do_OPTIONS(self) -> None:
        self._forward()

    def do_CONNECT(self) -> None:
        self._forward()

    def do_TRACE(self) -> None:
        self._forward()

    def log_message(self, format: str, *args: object) -> None:
        return

    def send_error(
        self,
        code: int,
        message: str | None = None,
        explain: str | None = None,
    ) -> None:
        if code == HTTPStatus.NOT_IMPLEMENTED:
            self._respond(403, b"Forbidden")
            return
        super().send_error(code, message, explain)

    def _write_log(self, status: int) -> None:
        path = urlsplit(self.path).path
        print(f"{self.command} {path} {status}", file=sys.stderr, flush=True)

    def _respond(self, status: int, body: bytes) -> None:
        self.send_response_only(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True
        self._write_log(status)

    def _forward(self) -> None:
        allowed_paths = {"/v1/messages", "/v1/messages/count_tokens"}
        if self.command != "POST" or urlsplit(self.path).path not in allowed_paths:
            self._respond(403, b"Forbidden")
            return

        server = cast(_ProbeServer, self.server)
        expected = f"Bearer {server.proxy_token}"
        provided = self.headers.get("Authorization", "")
        if not hmac.compare_digest(provided, expected):
            self._respond(401, b"Unauthorized")
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._respond(400, b"Invalid content length")
            return
        if content_length < 0:
            self._respond(400, b"Invalid content length")
            return
        body = self.rfile.read(content_length) if content_length else None

        headers: dict[str, str] = {}
        connection_tokens = {
            token.strip().lower()
            for token in self.headers.get("Connection", "").split(",")
            if token.strip()
        }
        excluded = (
            _HOP_BY_HOP_HEADERS
            | connection_tokens
            | {
                "authorization",
                "content-length",
                "host",
                "x-api-key",
            }
        )
        for name, value in self.headers.items():
            if name.lower() not in excluded:
                headers[name] = value
        headers["x-api-key"] = server.api_key

        connection = http.client.HTTPSConnection(_UPSTREAM_HOST, timeout=120)
        response_started = False
        status = 502
        try:
            connection.request(self.command, self.path, body=body, headers=headers)
            response = connection.getresponse()
            status = response.status
            self.send_response_only(status)
            for name, value in response.getheaders():
                if name.lower() not in _HOP_BY_HOP_HEADERS:
                    self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            response_started = True
            while chunk := response.read1(64 * 1024):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (http.client.HTTPException, OSError, ssl.SSLError):
            status = 502
            if not response_started:
                self._respond(status, b"Upstream request failed")
                return
        finally:
            connection.close()
        self.close_connection = True
        self._write_log(status)


def _check_container_environment(container_name: str, api_key: str) -> None:
    result = subprocess.run(
        ["docker", "inspect", "--format", "{{json .Config.Env}}", container_name],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode:
        raise SystemExit("Unable to inspect the probe container environment")
    try:
        variables = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise SystemExit("Docker returned an invalid container environment") from error
    if not isinstance(variables, list) or not all(isinstance(item, str) for item in variables):
        raise SystemExit("Docker returned an invalid container environment")
    if any(item.partition("=")[2] == api_key for item in variables if "=" in item):
        raise SystemExit("The API key was passed to the probe container")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port-file", type=Path)
    parser.add_argument("--check-container")
    args = parser.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise SystemExit("ANTHROPIC_API_KEY is not set")

    if args.check_container:
        _check_container_environment(args.check_container, api_key)
        return

    proxy_token = os.environ.get("AGENTOS_PROBE_PROXY_TOKEN")
    if not proxy_token:
        raise SystemExit("The probe proxy token is not set")
    if args.port_file is None:
        parser.error("--port-file is required when starting the proxy")

    server = _ProbeServer(api_key, proxy_token)
    try:
        args.port_file.write_text(f"{server.server_port}\n", encoding="ascii")
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
