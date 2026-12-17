"""The Master Agent, discovery part: goal → clarifying questions → answers (ADR 0004).

Status changes go through `check_transition`; each one is written together with its
`master.project.state_changed` event in one event-bus transaction. The model only proposes
questions; code validates them before they are stored.
"""

import re
import unicodedata
import uuid
from contextlib import AbstractAsyncContextManager
from decimal import Decimal
from pathlib import Path
from typing import Final, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from agentos.core.ids import new_id
from agentos.infrastructure.events.model import Event
from agentos.pillars.master_agent.discovery import (
    DISCOVERY_OUTPUT_SCHEMA,
    DISCOVERY_SYSTEM_PROMPT,
    ParsedQuestion,
    build_discovery_prompt,
    parse_questions,
)
from agentos.pillars.master_agent.interface import (
    AnswerRejectedError,
    DiscoveryAnswer,
    DiscoveryFailedError,
    DiscoveryStateError,
    ProjectId,
    ProjectNotFoundError,
    ProjectRequest,
    ProjectStatus,
    ProjectView,
    RepositoryNotReadyError,
)
from agentos.pillars.master_agent.state_machine import check_transition
from agentos.pillars.master_agent.store import NewQuestion, ProjectRecord, ProjectStore
from agentos.pillars.repo_manager.interface import RepoInspection
from agentos.pillars.session_manager.interface import SessionHandle, SessionResult, SessionSpec

ACTOR: Final = "master_agent"
STATE_CHANGED: Final = "master.project.state_changed"
QUESTIONS_POSTED: Final = "master.discovery.questions_posted"
_DISCOVERY_ATTEMPTS: Final = 2
_SLUG_MAX: Final = 40


class _RepoInspector(Protocol):
    """The read-only part of the Repo Manager interface discovery uses."""

    async def inspect(self, repo_path: Path, base_branch: str) -> RepoInspection: ...


class _DiscoverySessions(Protocol):
    async def start(self, spec: SessionSpec) -> SessionHandle: ...

    async def wait(self, session_id: uuid.UUID) -> SessionResult: ...


class _EventTransactionPort(Protocol):
    @property
    def session(self) -> AsyncSession | None: ...

    async def record(self, event: Event) -> object: ...


class _EventBusPort(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[_EventTransactionPort]: ...


def make_slug(name: str, project_id: uuid.UUID) -> str:
    """A branch-safe slug: ASCII words from the name, then 8 hex digits of the id."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    words = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:_SLUG_MAX].strip("-")
    return f"{words or 'project'}-{project_id.hex[-8:]}"


def _state_event(
    project_id: uuid.UUID, current: ProjectStatus | None, target: ProjectStatus, reason: str
) -> Event:
    return Event(
        type=STATE_CHANGED,
        actor=ACTOR,
        project_id=project_id,
        payload={"from": current, "to": target, "reason": reason},
    )


def _repository_problem(inspection: RepoInspection) -> str | None:
    changed = sum(len(paths) for paths in inspection.dirty.values())
    if changed:
        return f"the repository has {changed} uncommitted change(s); commit or stash them"
    return None


class MasterAgentService:
    def __init__(
        self,
        repo: _RepoInspector,
        sessions: _DiscoverySessions,
        store: ProjectStore,
        bus: _EventBusPort,
        discovery_model: str,
        discovery_budget_usd: Decimal,
        discovery_max_turns: int,
        discovery_timeout_s: float,
    ) -> None:
        self.repo = repo
        self.sessions = sessions
        self.store = store
        self.bus = bus
        self.discovery_model = discovery_model
        self.discovery_budget_usd = discovery_budget_usd
        self.discovery_max_turns = discovery_max_turns
        self.discovery_timeout_s = discovery_timeout_s

    async def start_project(self, req: ProjectRequest) -> ProjectId:
        """Create the Project, check its repository, then ask the clarifying questions.

        Raises RepositoryNotReadyError (the Project stays `draft`) or DiscoveryFailedError
        (it stays `discovery`); both carry the new Project's id.
        """
        project_id = new_id()
        record = ProjectRecord(
            project_id=project_id,
            name=req.name.strip(),
            slug=make_slug(req.name, project_id),
            goal=req.goal.strip(),
            repo_path=req.repo_path,
            base_branch=req.base_branch,
            budget_usd=req.budget_usd,
        )
        async with self.bus.transaction() as tx:
            await self.store.create(record, tx.session)
            await tx.record(_state_event(project_id, None, "draft", "created"))
        try:
            inspection = await self.repo.inspect(Path(req.repo_path), req.base_branch)
        except Exception as error:
            raise RepositoryNotReadyError(
                project_id, f"repository inspection failed: {type(error).__name__}"
            ) from error
        problem = _repository_problem(inspection)
        if problem is not None:
            raise RepositoryNotReadyError(project_id, problem)
        await self._transition(project_id, "discovery", "repository inspected and clean")
        await self._discover(project_id)
        return project_id

    async def retry_discovery(self, project_id: ProjectId) -> None:
        """Run discovery again for a Project whose discovery failed."""
        view = await self._view(project_id)
        if view.status != "discovery" or view.questions:
            raise DiscoveryStateError(
                f"Project {project_id} is not waiting for discovery (status {view.status})."
            )
        await self._discover(project_id)

    async def submit_answers(
        self, project_id: ProjectId, answers: list[DiscoveryAnswer]
    ) -> ProjectView:
        """Record answers and skips, in any order; once none is open, move to `planning`."""
        ids = [answer.question_id for answer in answers]
        if len(set(ids)) != len(ids):
            raise AnswerRejectedError("each question may appear only once per call")
        async with self.bus.transaction() as tx:
            status = await self.store.status(project_id, tx.session, for_update=True)
            if status is None:
                raise ProjectNotFoundError(f"No Project {project_id}.")
            if status != "discovery":
                raise AnswerRejectedError(
                    f"Project {project_id} is in {status}, not discovery; answers are closed."
                )
            view = await self.store.view(project_id, tx.session)
            assert view is not None
            known = {question.question_id for question in view.questions}
            unknown = [str(question_id) for question_id in ids if question_id not in known]
            if unknown:
                raise AnswerRejectedError(f"Project {project_id} has no question {unknown[0]}.")
            for answer in answers:
                await self.store.record_answer(project_id, answer, tx.session)
            view = await self.store.view(project_id, tx.session)
            assert view is not None
            if view.questions and all(q.state != "open" for q in view.questions):
                await self._change(
                    tx, project_id, status, "planning", "all questions answered or skipped"
                )
        return await self._view(project_id)

    async def project_view(self, project_id: ProjectId) -> ProjectView:
        return await self._view(project_id)

    async def _view(self, project_id: uuid.UUID) -> ProjectView:
        view = await self.store.view(project_id)
        if view is None:
            raise ProjectNotFoundError(f"No Project {project_id}.")
        return view

    async def _transition(self, project_id: uuid.UUID, target: ProjectStatus, reason: str) -> None:
        async with self.bus.transaction() as tx:
            current = await self.store.status(project_id, tx.session, for_update=True)
            if current is None:
                raise ProjectNotFoundError(f"No Project {project_id}.")
            await self._change(tx, project_id, current, target, reason)

    async def _change(
        self,
        tx: _EventTransactionPort,
        project_id: uuid.UUID,
        current: ProjectStatus,
        target: ProjectStatus,
        reason: str,
    ) -> None:
        check_transition(current, target)
        await self.store.set_status(project_id, target, tx.session)
        await tx.record(_state_event(project_id, current, target, reason))

    async def _discover(self, project_id: uuid.UUID) -> None:
        view = await self._view(project_id)
        questions, session_id = await self._ask(view)
        new = [
            NewQuestion(new_id(), ordinal, item.question, item.rationale)
            for ordinal, item in enumerate(questions, 1)
        ]
        async with self.bus.transaction() as tx:
            status = await self.store.status(project_id, tx.session, for_update=True)
            current = await self.store.view(project_id, tx.session)
            if status != "discovery" or current is None or current.questions:
                raise DiscoveryStateError(
                    f"Project {project_id} changed while discovery ran (status {status})."
                )
            await self.store.add_questions(project_id, new, tx.session)
            await tx.record(
                Event(
                    type=QUESTIONS_POSTED,
                    actor=ACTOR,
                    project_id=project_id,
                    session_id=session_id,
                    payload={"question_ids": [str(question.question_id) for question in new]},
                )
            )
            if not new:
                await self._change(
                    tx, project_id, "discovery", "planning", "no clarifying questions needed"
                )

    async def _ask(self, view: ProjectView) -> tuple[tuple[ParsedQuestion, ...], uuid.UUID]:
        """Run the discovery session, retrying once; the reason of the last failure is raised."""
        reason: str | None = None
        for _ in range(_DISCOVERY_ATTEMPTS):
            spec = SessionSpec(
                project_id=view.project_id,
                role="master",
                prompt=build_discovery_prompt(view.name, view.goal, reason),
                system_prompt=DISCOVERY_SYSTEM_PROMPT,
                output_schema=DISCOVERY_OUTPUT_SCHEMA,
                model=self.discovery_model,
                max_turns=self.discovery_max_turns,
                budget_usd=self.discovery_budget_usd,
                timeout_s=self.discovery_timeout_s,
            )
            try:
                handle = await self.sessions.start(spec)
                result = await self.sessions.wait(handle.session_id)
            except Exception as error:
                reason = f"session error {type(error).__name__}"
                continue
            if result.status != "completed":
                reason = f"session {result.status}"
                continue
            questions = parse_questions(result.structured_output)
            if questions is None:
                reason = "the answer did not match the questions schema"
                continue
            return questions, handle.session_id
        raise DiscoveryFailedError(view.project_id, reason or "no attempt ran")
