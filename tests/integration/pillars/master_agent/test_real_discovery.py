"""Opt-in, owner-run: discovery through a real host master Session (Claude Agent SDK).

Run only with AGENTOS_RUN_REAL_MODEL_TESTS=1, ANTHROPIC_API_KEY and AGENTOS_TEST_MODEL set.
It spends real money (budget capped at $0.25) and is skipped everywhere else, including CI.
"""

import os
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.infrastructure.events.bus import EventBus
from agentos.infrastructure.runtime.claude import ClaudeRuntime
from agentos.pillars.master_agent.interface import ProjectRequest
from agentos.pillars.master_agent.postgres import PostgresProjectStore
from agentos.pillars.master_agent.service import MasterAgentService
from agentos.pillars.session_manager.manager import SessionManager
from tests.unit.pillars.master_agent.fakes import FakeRepo

_REPO_ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
async def factory(fresh_db_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = fresh_db_url
    command.upgrade(config, "head")
    engine = create_async_engine(fresh_db_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("AGENTOS_RUN_REAL_MODEL_TESTS") != "1",
    reason="set AGENTOS_RUN_REAL_MODEL_TESTS=1 to run the real discovery session",
)
async def test_real_master_session_asks_valid_questions(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.fail("ANTHROPIC_API_KEY is not set")
    model = os.environ.get("AGENTOS_TEST_MODEL")
    if not model:
        pytest.fail("AGENTOS_TEST_MODEL is not set")

    agent = MasterAgentService(
        repo=FakeRepo(),
        sessions=SessionManager(
            ClaudeRuntime(tmp_path), factory, EventBus(factory), tmp_path / "sessions"
        ),
        store=PostgresProjectStore(factory),
        bus=EventBus(factory),
        discovery_model=model,
        discovery_budget_usd=Decimal("0.25"),
        discovery_max_turns=3,
        discovery_timeout_s=180.0,
    )
    project_id = await agent.start_project(
        ProjectRequest(
            name="Team lunch poll",
            goal="A small web app my team uses to vote on where to eat lunch.",
            repo_path=str(tmp_path / "repo"),
            base_branch="main",
            budget_usd=Decimal("5"),
        )
    )

    view = await agent.project_view(project_id)
    assert view.status in {"discovery", "planning"}
    assert len(view.questions) <= 8
    assert all(q.question.strip() and q.state == "open" for q in view.questions)
    print(f"questions={[q.question for q in view.questions]}")
