"""The `agentos` command line."""

import argparse
import sys
from collections.abc import Sequence

import uvicorn

from agentos.api.app import create_app
from agentos.core.errors import ConfigurationError
from agentos.core.settings import load_settings

_BIND_HOST = "127.0.0.1"


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer from 1 to 65535") from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("must be an integer from 1 to 65535")
    return port


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentos")
    subcommands = parser.add_subparsers(dest="command", required=True)
    serve = subcommands.add_parser("serve", help="run the API on 127.0.0.1")
    serve.add_argument("--port", type=_port, help="port (default: AGENTOS_API_PORT or 58780)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = load_settings()
        settings.database_url()  # surface configuration errors before uvicorn starts
    except ConfigurationError as exc:
        print(f"agentos: configuration error: {exc}", file=sys.stderr)
        return 2
    port: int = args.port if args.port is not None else settings.api_port
    uvicorn.run(create_app(settings), host=_BIND_HOST, port=port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
