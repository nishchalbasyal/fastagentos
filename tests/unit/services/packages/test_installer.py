"""Tests for approval-gated Agent package installation."""

import hashlib
import os
import shutil
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _installer_api() -> ModuleType:
    return import_module("agentos.services.packages.installer")


def _copy_reference_package(root: Path) -> Path:
    package = root / "frontend-developer"
    shutil.copytree(_REPO_ROOT / "agent_templates" / "frontend-developer", package)
    return package


def _refresh_checksums(package: Path) -> None:
    paths = sorted(
        (
            path.relative_to(package).as_posix()
            for path in package.rglob("*")
            if path.is_file() and path.name != "CHECKSUMS"
        ),
        key=os.fsencode,
    )
    entries = []
    for relative_path in paths:
        digest = hashlib.sha256((package / relative_path).read_bytes()).hexdigest()
        entries.append(f"{digest}  {relative_path}\n")
    (package / "CHECKSUMS").write_text("".join(entries), encoding="utf-8")


def _make_v1alpha2(package: Path, capabilities: str) -> None:
    manifest_path = package / "manifest.yaml"
    manifest = manifest_path.read_text(encoding="utf-8")
    manifest = manifest.replace(
        "apiVersion: agentos/package/v1alpha1\n",
        "apiVersion: agentos/package/v1alpha2\n",
        1,
    )
    manifest = manifest.replace(
        "role: frontend-developer\n",
        f"role: frontend-developer\ncapabilities: {capabilities}\n",
        1,
    )
    manifest = manifest.replace(
        "  runtime: claude-agent-sdk\n",
        "  runtimes: [claude-agent-sdk]\n",
        1,
    )
    manifest_path.write_text(manifest, encoding="utf-8")
    _refresh_checksums(package)


class _Approval:
    def __init__(self, approved: bool) -> None:
        self.approved = approved
        self.calls: list[tuple[str, str, str]] = []

    async def approve_installation(self, package_id: str, version: str, digest_sha256: str) -> bool:
        self.calls.append((package_id, version, digest_sha256))
        return self.approved


class _Recorder:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], tuple[str, UUID]] = {}
        self.events: list[dict[str, str]] = []
        self.packages: list[Any] = []

    async def record_installation(
        self,
        package: Any,
        source: str,
        source_ref: str | None,
        installed_path: Path,
    ) -> UUID:
        self.packages.append(package)
        package_id = package.manifest["id"]
        version = package.manifest["version"]
        key = (package_id, version)
        existing = self.rows.get(key)
        if existing is not None:
            if existing[0] != package.digest_sha256:
                raise _installer_api().PackageConflictError("conflicting package digest")
            return existing[1]
        installation_id = uuid4()
        self.rows[key] = (package.digest_sha256, installation_id)
        self.events.append(
            {
                "installation_id": str(installation_id),
                "package_id": package_id,
                "version": version,
                "digest_sha256": package.digest_sha256,
                "source": source,
                "source_ref": source_ref or "",
                "installed_path": str(installed_path),
            }
        )
        return installation_id


def _installer(package_root: Path, approval: _Approval | None, recorder: _Recorder) -> Any:
    return _installer_api().PackageInstaller(
        packages_root=package_root,
        agentos_version="0.1.0",
        approval_port=approval,
        recorder=recorder,
    )


@pytest.mark.asyncio
async def test_missing_or_denied_approval_has_no_side_effects(tmp_path: Path) -> None:
    source = _copy_reference_package(tmp_path / "source")
    for index, approval in enumerate((None, _Approval(approved=False))):
        packages_root = tmp_path / f"packages-{index}"
        recorder = _Recorder()
        installer = _installer(packages_root, approval, recorder)
        with pytest.raises(_installer_api().ApprovalRequired):
            await installer.install(
                source,
                source="file",
                source_ref="selected-folder",
            )
        assert not packages_root.exists()
        assert recorder.rows == {}
        assert recorder.events == []


@pytest.mark.asyncio
async def test_approved_install_is_read_only_and_idempotent_and_rejects_conflicting_digest(
    tmp_path: Path,
) -> None:
    source = _copy_reference_package(tmp_path / "source")
    packages_root = tmp_path / "packages"
    approval = _Approval(approved=True)
    recorder = _Recorder()
    installer = _installer(packages_root, approval, recorder)

    first = await installer.install(
        source,
        source="file",
        source_ref="selected-folder",
    )
    installed_path = first.installed_path
    assert installed_path.is_dir()
    for current, _directories, files in os.walk(installed_path):
        assert os.stat(current).st_mode & 0o777 == 0o555
        for filename in files:
            assert os.stat(Path(current) / filename).st_mode & 0o777 == 0o444

    second = await installer.install(source, source="file", source_ref="selected-folder")
    assert second.installation_id == first.installation_id
    assert len(recorder.rows) == 1
    assert len(recorder.events) == 1

    instruction_path = source / "instructions/system.md"
    instruction_path.write_text("Different but checksummed content.\n", encoding="utf-8")
    _refresh_checksums(source)
    with pytest.raises(_installer_api().PackageConflictError):
        await installer.install(source, source="file", source_ref="selected-folder")
    assert len(recorder.events) == 1


@pytest.mark.asyncio
async def test_v1alpha1_package_installs_with_converted_manifest(tmp_path: Path) -> None:
    source = _copy_reference_package(tmp_path / "source")
    recorder = _Recorder()
    installer = _installer(tmp_path / "packages", _Approval(approved=True), recorder)

    with pytest.warns(UserWarning, match="unknown package capabilities: frontend-developer"):
        installed = await installer.install(
            source,
            source="file",
            source_ref="selected-folder",
        )

    assert installed.installed_path.is_dir()
    assert recorder.packages[0].manifest["capabilities"] == ["frontend-developer"]
    assert recorder.packages[0].manifest["compatibility"]["runtimes"] == ["claude-agent-sdk"]


@pytest.mark.asyncio
async def test_v1alpha2_reference_package_installs(tmp_path: Path) -> None:
    source = _REPO_ROOT / "agent_templates" / "frontend-developer-v1alpha2"
    recorder = _Recorder()
    installer = _installer(tmp_path / "packages", _Approval(approved=True), recorder)

    installed = await installer.install(
        source,
        source="file",
        source_ref="selected-folder",
    )

    assert installed.installed_path.is_dir()
    assert recorder.packages[0].manifest["apiVersion"] == "agentos/package/v1alpha2"
    assert recorder.packages[0].manifest["capabilities"] == [
        "frontend",
        "react",
        "typescript",
        "accessibility",
    ]
    assert recorder.packages[0].manifest["compatibility"]["runtimes"] == ["claude-agent-sdk"]


@pytest.mark.asyncio
async def test_v1alpha2_package_with_unknown_capability_installs_with_warning(
    tmp_path: Path,
) -> None:
    source = _copy_reference_package(tmp_path / "source")
    _make_v1alpha2(source, "[frontend, custom-capability]")
    recorder = _Recorder()
    installer = _installer(tmp_path / "packages", _Approval(approved=True), recorder)

    with pytest.warns(UserWarning, match="unknown package capabilities: custom-capability"):
        installed = await installer.install(
            source,
            source="file",
            source_ref="selected-folder",
        )

    assert installed.installed_path.is_dir()
    assert recorder.packages[0].manifest["capabilities"] == ["frontend", "custom-capability"]


@pytest.mark.asyncio
async def test_install_uses_validated_staged_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package_api = import_module("agentos.services.packages.validator")
    installer_api = _installer_api()
    source = _copy_reference_package(tmp_path / "source")
    source_instructions = source / "instructions/system.md"
    original_content = source_instructions.read_bytes()
    original_validate = installer_api.validate_package

    def validate_then_change_source(path: Path, agentos_version: str) -> Any:
        validated = original_validate(path, agentos_version)
        if path != source:
            source_instructions.write_text("Changed after staging.\n", encoding="utf-8")
        return validated

    monkeypatch.setattr(installer_api, "validate_package", validate_then_change_source)
    recorder = _Recorder()
    installer = _installer(tmp_path / "packages", _Approval(approved=True), recorder)
    installed = await installer.install(source, source="file", source_ref="selected-folder")

    assert source_instructions.read_text(encoding="utf-8") == "Changed after staging.\n"
    assert (installed.installed_path / "instructions/system.md").read_bytes() == original_content
    installed_package = package_api.validate_package(installed.installed_path, "0.1.0")
    assert installed_package.digest_sha256 == installed.digest_sha256
