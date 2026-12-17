"""Validation of the static AgentRuntime capability declaration."""

import pytest
from pydantic import ValidationError

from agentos.infrastructure.runtime import RuntimeCapabilities


def _values(**changes: object) -> dict[str, object]:
    values: dict[str, object] = {
        "providers": frozenset({"anthropic"}),
        "structured_output": True,
        "built_in_tools": False,
        "mcp": False,
        "per_tool_permissions": False,
        "hard_budget": True,
        "resume": False,
        "environments": frozenset({"host"}),
    }
    values.update(changes)
    return values


def test_capabilities_accept_a_nonblank_provider() -> None:
    capabilities = RuntimeCapabilities.model_validate(_values())

    assert capabilities.providers == frozenset({"anthropic"})


def test_capabilities_require_at_least_one_provider() -> None:
    with pytest.raises(ValidationError, match="at least 1 item"):
        RuntimeCapabilities.model_validate(_values(providers=frozenset()))


@pytest.mark.parametrize("provider", ["", "  ", "\t", " anthropic "])
def test_capabilities_reject_blank_or_padded_provider_names(provider: str) -> None:
    with pytest.raises(ValidationError, match="provider"):
        RuntimeCapabilities.model_validate(_values(providers=frozenset({provider})))
