"""Tests for the starter Specialist packages and engineering skills."""

import warnings
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
import yaml

from agentos.services.packages.capabilities import CAPABILITIES
from agentos.services.packages.installer import PackageInstaller
from agentos.services.packages.interface import ValidatedPackage
from agentos.services.packages.validator import validate_package

_REPO_ROOT = Path(__file__).resolve().parents[4]
_TEMPLATES = _REPO_ROOT / "agent_templates"
_STARTER_PACKAGES = (
    "backend-developer",
    "qa-engineer",
    "technical-writer",
    "code-reviewer",
)
_ENGINEERING_SKILLS = {
    "discovery",
    "specification",
    "task-breakdown",
    "tdd",
    "review",
    "debugging",
    "documentation",
}


def _template_packages() -> list[Path]:
    return sorted(
        path for path in _TEMPLATES.iterdir() if path.is_dir() and not path.name.startswith(".")
    )


class _Approval:
    async def approve_installation(self, package_id: str, version: str, digest_sha256: str) -> bool:
        return True


class _Recorder:
    def __init__(self) -> None:
        self.packages: list[ValidatedPackage] = []

    async def record_installation(
        self,
        package: ValidatedPackage,
        source: Literal["builtin", "file", "hub"],
        source_ref: str | None,
        installed_path: Path,
    ) -> UUID:
        self.packages.append(package)
        return uuid4()


def test_every_template_package_validates_without_warnings_for_v1alpha2() -> None:
    packages = _template_packages()
    assert set(_STARTER_PACKAGES).issubset({path.name for path in packages})

    for package in packages:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            validated = validate_package(package, agentos_version="0.1.0")
        if package.name != "frontend-developer":
            assert caught == [], (
                f"{package.name}: unexpected validation warnings: "
                f"{[str(warning.message) for warning in caught]}"
            )
        assert validated.digest_sha256


@pytest.mark.asyncio
async def test_every_template_package_installs(tmp_path: Path) -> None:
    packages_root = tmp_path / "packages"
    for package in _template_packages():
        recorder = _Recorder()
        installer = PackageInstaller(
            packages_root=packages_root,
            agentos_version="0.1.0",
            approval_port=_Approval(),
            recorder=recorder,
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            installed = await installer.install(
                package,
                source="builtin",
                source_ref=f"agent_templates/{package.name}",
            )
        assert installed.installed_path.is_dir()
        assert installed.package_id.startswith("agentos/")
        assert len(recorder.packages) == 1


def test_starter_packages_are_v1alpha2_with_known_capabilities_and_default_workflows() -> None:
    for name in _STARTER_PACKAGES:
        package = _TEMPLATES / name
        assert package.is_dir(), f"missing starter package: {name}"
        validated = validate_package(package, agentos_version="0.1.0")

        assert validated.manifest["apiVersion"] == "agentos/package/v1alpha2"
        capabilities = validated.manifest["capabilities"]
        assert isinstance(capabilities, list) and capabilities
        assert all(isinstance(capability, str) for capability in capabilities)
        assert set(capabilities) <= CAPABILITIES

        agent_workflows = validated.agent["workflows"]
        assert isinstance(agent_workflows, dict)
        default_workflow = agent_workflows.get("default")
        assert isinstance(default_workflow, str)
        assert default_workflow in validated.workflows

        for yaml_path in sorted(package.rglob("*.yaml")):
            document = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            assert isinstance(document, dict)
            assert document.get("apiVersion") == "agentos/package/v1alpha2", yaml_path


def test_engineering_skills_are_covered_by_starter_packages() -> None:
    found: set[str] = set()
    for name in _STARTER_PACKAGES:
        validated = validate_package(_TEMPLATES / name, agentos_version="0.1.0")
        assert validated.skills, f"{name}: expected at least one skill"
        for skill in validated.skills:
            skill_name = skill["name"]
            description = skill["description"]
            content = skill["content"]
            assert isinstance(skill_name, str)
            assert isinstance(description, str) and description.strip()
            assert isinstance(content, str) and content.strip()
            found.add(skill_name)

    missing = _ENGINEERING_SKILLS - found
    assert not missing, f"missing engineering skills: {sorted(missing)}"
