"""PostgresProjectStore guards: compare-and-set Task saves, the tick lock, provisioning stamps."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agentos.core.ids import new_id
from agentos.pillars.master_agent.interface import PlanDraft, TaskChangedError
from agentos.pillars.master_agent.postgres import PostgresProjectStore
from agentos.pillars.master_agent.store import NewPlan, NewTask, ProjectRecord
from tests.unit.pillars.master_agent.test_planning import plan_payload

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _config(url: str) -> Config:
    config = Config(_REPO_ROOT / "alembic.ini")
    config.attributes["database_url"] = url
    return config


@pytest.fixture
async def factory(fresh_db_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    command.upgrade(_config(fresh_db_url), "head")
    engine = create_async_engine(fresh_db_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _project_with_plan(store: PostgresProjectStore) -> tuple[object, object, object]:
    project_id = new_id()
    await store.create(
        ProjectRecord(
            project_id=project_id,
            name="Guards",
            slug=f"guards-{project_id.hex[-8:]}",
            goal="Exercise the store guards.",
            repo_path="/unused/guards",
            base_branch="main",
            budget_usd=Decimal("20"),
        )
    )
    draft = PlanDraft.model_validate(plan_payload())
    plan_id = new_id()
    task_id = new_id()
    source = draft.tasks[0]
    await store.save_plan(
        NewPlan(
            plan_id=plan_id,
            project_id=project_id,
            version=1,
            summary=draft.summary,
            plan=draft,
            budget_estimate_usd=source.estimated_cost_usd,
            flagged_capabilities=(),
            created_by_session_id=None,
            milestones=(),
            tasks=(
                NewTask(
                    task_id=task_id,
                    key=source.key,
                    title=source.title,
                    description=source.description,
                    role=source.role,
                    required_capabilities=source.required_capabilities,
                    acceptance_criteria=source.acceptance_criteria,
                    depends_on=(),
                    write_paths=source.write_paths,
                    suggested_workflow=source.suggested_workflow,
                    reviewer_capability=source.reviewer_capability,
                    priority=source.priority,
                    estimated_cost_usd=source.estimated_cost_usd,
                    resources=dict(source.resources),
                ),
            ),
        )
    )
    return project_id, plan_id, task_id


@pytest.mark.integration
async def test_save_task_with_a_stale_status_writes_nothing(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    store = PostgresProjectStore(factory)
    _, _, task_id = await _project_with_plan(store)
    task = await store.task(task_id)  # type: ignore[arg-type]
    assert task is not None and task.status == "pending"

    ready = task.model_copy(update={"status": "ready", "review_findings": ("fix the search",)})
    await store.save_task(ready, expected_status="pending")
    stored = await store.task(task_id)  # type: ignore[arg-type]
    assert stored is not None
    assert stored.status == "ready"
    assert stored.review_findings == ("fix the search",)

    stale = task.model_copy(update={"status": "ready", "title": "overwritten"})
    with pytest.raises(TaskChangedError):
        await store.save_task(stale, expected_status="pending")
    after = await store.task(task_id)  # type: ignore[arg-type]
    assert after is not None and after.title == stored.title


@pytest.mark.integration
async def test_tick_lock_admits_one_holder_per_project(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    store = PostgresProjectStore(factory)
    project_id, _, _ = await _project_with_plan(store)
    other_id, _, _ = await _project_with_plan(store)

    async with store.tick_lock(project_id) as first:  # type: ignore[arg-type]
        assert first is True
        async with store.tick_lock(project_id) as second:  # type: ignore[arg-type]
            assert second is False
        async with store.tick_lock(other_id) as other:  # type: ignore[arg-type]
            assert other is True
    async with store.tick_lock(project_id) as again:  # type: ignore[arg-type]
        assert again is True


@pytest.mark.integration
async def test_provisioning_steps_are_stamped_on_the_plan(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    store = PostgresProjectStore(factory)
    project_id, plan_id, _ = await _project_with_plan(store)
    at = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)

    await store.mark_provisioned(plan_id, "workforce", at)  # type: ignore[arg-type]
    plan = await store.plan(project_id)  # type: ignore[arg-type]
    assert plan is not None
    assert plan.workforce_recruited_at == at
    assert plan.repository_prepared_at is None

    await store.mark_provisioned(plan_id, "repository", at)  # type: ignore[arg-type]
    plan = await store.plan(project_id)  # type: ignore[arg-type]
    assert plan is not None and plan.repository_prepared_at == at
