"""Pure conversions and edit validation for Plan approval (ADR 0004, ADR 0016)."""

import uuid
from collections.abc import Sequence
from decimal import Decimal

from agentos.pillars.master_agent.interface import (
    MilestoneDraft,
    PlanDraft,
    PlanEditError,
    PlanRosterEntryView,
    PlanRosterView,
    PlanView,
    TaskDraft,
    TaskEdit,
    TaskView,
)
from agentos.pillars.multi_agent_manager.interface import TaskRosterEntry, TaskRosterProposal

_NON_NULLABLE_FIELDS = frozenset(
    {
        "title",
        "role",
        "required_capabilities",
        "acceptance_criteria",
        "depends_on",
        "write_paths",
        "reviewer_capability",
        "estimated_cost_usd",
        "priority",
        "resources",
    }
)


def draft_from_plan_view(plan: PlanView) -> PlanDraft:
    """Rebuild the validated PlanDraft snapshot from a PlanView."""
    return PlanDraft(
        summary=plan.summary,
        milestones=tuple(
            MilestoneDraft(title=milestone.title, description=milestone.description)
            for milestone in plan.milestones
        ),
        tasks=tuple(_task_draft(task) for task in plan.tasks),
    )


def _task_draft(task: TaskView) -> TaskDraft:
    return TaskDraft(
        key=task.key,
        title=task.title,
        description=task.description,
        role=task.role,
        required_capabilities=task.required_capabilities,
        acceptance_criteria=task.acceptance_criteria,
        depends_on=task.depends_on,
        write_paths=task.write_paths,
        suggested_workflow=task.suggested_workflow,
        reviewer_capability=task.reviewer_capability or "",
        estimated_cost_usd=task.estimated_cost_usd,
        priority=task.priority,
        resources=task.resources,
    )


def apply_task_edit(
    plan: PlanView, draft: PlanDraft, task_id: uuid.UUID, edit: TaskEdit
) -> tuple[PlanDraft, tuple[str, ...]]:
    """Apply only the fields the user named; return the new PlanDraft and changed field names."""
    if not edit.model_fields_set:
        raise PlanEditError("an edit must change at least one field")
    task_view = next((task for task in plan.tasks if task.task_id == task_id), None)
    if task_view is None:
        raise PlanEditError(f"Task {task_id} is not in the proposed Plan")
    updated: list[TaskDraft] = []
    changed: list[str] = []
    for task in draft.tasks:
        if task.key != task_view.key:
            updated.append(task)
            continue
        updates: dict[str, object] = {}
        for field in edit.model_fields_set:
            value = getattr(edit, field)
            if value is None and field in _NON_NULLABLE_FIELDS:
                raise PlanEditError(f"{field} must not be null")
            updates[field] = value
            changed.append(field)
        updated.append(task.model_copy(update=updates))
    if not changed:
        raise PlanEditError(f"Task {task_id} is not in the proposed Plan")
    return draft.model_copy(update={"tasks": tuple(updated)}), tuple(changed)


def roster_view_from_proposal(
    proposal: TaskRosterProposal,
    *,
    roster_version: int = 1,
    rejected_by_task: dict[str, tuple[uuid.UUID, ...]] | None = None,
) -> PlanRosterView:
    entries = tuple(
        PlanRosterEntryView(
            task_id=entry.task_id,
            agent_version_id=entry.agent_version_id,
            role=entry.role,
            capabilities=entry.capabilities,
            uncovered_capabilities=entry.uncovered_capabilities,
            permissions=entry.permissions,
        )
        for entry in proposal.entries
    )
    return PlanRosterView(
        roster_version=roster_version,
        entries=entries,
        gaps=proposal.gaps,
        rejected_by_task=rejected_by_task or {},
    )


def roster_entry_view(entry: TaskRosterEntry) -> PlanRosterEntryView:
    return PlanRosterEntryView(
        task_id=entry.task_id,
        agent_version_id=entry.agent_version_id,
        role=entry.role,
        capabilities=entry.capabilities,
        uncovered_capabilities=entry.uncovered_capabilities,
        permissions=entry.permissions,
    )


def gaps_from_entries(entries: Sequence[PlanRosterEntryView]) -> tuple[str, ...]:
    gaps: list[str] = []
    for entry in entries:
        for capability in entry.uncovered_capabilities:
            if capability not in gaps:
                gaps.append(capability)
    return tuple(gaps)


def task_view_from_draft(task: TaskDraft, existing: TaskView) -> TaskView:
    """Update a TaskView's Plan fields from its edited draft, keeping execution state."""
    return existing.model_copy(
        update={
            "title": task.title.strip(),
            "description": task.description,
            "role": task.role.strip(),
            "required_capabilities": tuple(
                capability.strip() for capability in task.required_capabilities
            ),
            "acceptance_criteria": tuple(
                criterion.strip() for criterion in task.acceptance_criteria
            ),
            "depends_on": tuple(task.depends_on),
            "write_paths": tuple(task.write_paths),
            "suggested_workflow": task.suggested_workflow,
            "reviewer_capability": task.reviewer_capability.strip(),
            "priority": task.priority,
            "estimated_cost_usd": task.estimated_cost_usd,
            "resources": dict(task.resources),
        }
    )


def estimated_cost(draft: PlanDraft) -> Decimal:
    return sum((task.estimated_cost_usd for task in draft.tasks), Decimal("0"))
