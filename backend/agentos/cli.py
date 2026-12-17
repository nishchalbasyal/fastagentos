"""The `agentos` command line."""

import argparse
import asyncio
import sys
from collections.abc import Sequence

import uvicorn

from agentos.api.app import create_app
from agentos.core.errors import ConfigurationError
from agentos.core.settings import load_settings
from agentos.infrastructure.isolation import (
    DockerReadiness,
    DockerState,
    get_docker_readiness,
)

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
    subcommands.add_parser("doctor", help="check Docker readiness")
    return parser


async def _doctor() -> int:
    readiness: DockerReadiness = await get_docker_readiness(timeout_s=10)
    print(f"Docker readiness: {readiness.state.value}")
    print(f"Engine: {readiness.engine_name or 'unavailable'}")
    print(f"Endpoint: {readiness.endpoint or 'unavailable'}")
    print(f"Fix: {readiness.fix}")
    return 0 if readiness.state is DockerState.READY else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "doctor":
        return asyncio.run(_doctor())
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
