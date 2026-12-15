"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agentos.api.health import router as health_router
from agentos.core.settings import Settings
from agentos.infrastructure.storage.postgres.engine import create_engine


def create_app(settings: Settings, *, engine: AsyncEngine | None = None) -> FastAPI:
    """Build the app. A supplied engine is owned by the caller; otherwise one is created lazily."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if engine is not None:
            yield
            return
        own_engine = create_engine(settings.database_url())
        app.state.engine = own_engine
        try:
            yield
        finally:
            await own_engine.dispose()

    app = FastAPI(title="AgentOS", lifespan=lifespan)
    if engine is not None:
        app.state.engine = engine
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.include_router(health_router)
    return app
