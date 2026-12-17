"""Health endpoint."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from agentos.infrastructure.isolation import (
    DockerReadiness,
    DockerState,
    get_docker_readiness,
)
from agentos.infrastructure.storage.postgres.engine import check_database

router = APIRouter(prefix="/api")


@router.get("/health")
async def health(request: Request) -> JSONResponse:
    """Report database and Docker readiness without exposing probe error details."""
    database_ok = await check_database(request.app.state.engine)
    docker: DockerReadiness = await get_docker_readiness()
    docker_report = {
        "state": docker.state.value,
        "engine_name": docker.engine_name,
        "endpoint": docker.endpoint,
        "fix": docker.fix,
    }
    ready = database_ok and docker.state is DockerState.READY
    return JSONResponse(
        {
            "status": "ok" if ready else "error",
            "database": "ok" if database_ok else "unavailable",
            "docker": docker_report,
        },
        status_code=200 if ready else 503,
    )
