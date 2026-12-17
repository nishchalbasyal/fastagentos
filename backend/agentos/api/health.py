"""Health endpoint."""

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from agentos.infrastructure.isolation import (
    get_docker_readiness,
)
from agentos.infrastructure.storage.postgres.engine import check_database

router = APIRouter(prefix="/api")


@router.get("/health")
async def health(request: Request) -> JSONResponse:
    """Report database and Docker readiness without exposing probe error details."""
    database_ok, docker = await asyncio.gather(
        check_database(request.app.state.engine),
        get_docker_readiness(timeout_s=2),
    )
    docker_report = {
        "state": docker.state.value,
        "engine_name": docker.engine_name,
        "endpoint": docker.endpoint,
        "fix": docker.fix,
    }
    return JSONResponse(
        {
            "status": "ok" if database_ok else "error",
            "database": "ok" if database_ok else "unavailable",
            "docker": docker_report,
        },
        status_code=200 if database_ok else 503,
    )
