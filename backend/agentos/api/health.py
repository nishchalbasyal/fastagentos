"""Health endpoint."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from agentos.infrastructure.storage.postgres.engine import check_database

router = APIRouter(prefix="/api")


@router.get("/health")
async def health(request: Request) -> JSONResponse:
    """Report whether the database answers; never expose error details."""
    if await check_database(request.app.state.engine):
        return JSONResponse({"status": "ok", "database": "ok"})
    return JSONResponse({"status": "error", "database": "unavailable"}, status_code=503)
