"""Public contracts for Agent package validation and installation."""

from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, JsonValue


class PackageValidationError(ValueError):
    """A package violates a safety or integrity rule."""


class UnsupportedPackageFormat(PackageValidationError):
    """The supplied package is not a directory."""


class PackageInstallationError(PackageValidationError):
    """An approved package could not be installed safely."""


class PackageConflictError(PackageInstallationError):
    """An installed package version has different immutable content."""


class ApprovalRequired(PackageInstallationError):
    """Installation requires explicit approval from the user."""


class ValidatedPackage(BaseModel, frozen=True):
    path: Path
    digest_sha256: str
    files: tuple[str, ...]
    manifest: dict[str, JsonValue]
    agent: dict[str, JsonValue]
    permissions: dict[str, JsonValue]
    workflows: dict[str, dict[str, JsonValue]]
    benchmarks: dict[str, dict[str, JsonValue]]
    instructions_body: str = ""
    skills: tuple[dict[str, JsonValue], ...] = ()
    installation_source: Literal["builtin", "file", "hub"] | None = None
    installation_source_ref: str | None = None


class PackageInstallationResult(BaseModel, frozen=True):
    installation_id: UUID
    package_id: str
    version: str
    digest_sha256: str
    installed_path: Path


class InstallationApproval(Protocol):
    async def approve_installation(
        self, package_id: str, version: str, digest_sha256: str
    ) -> bool: ...


class InstallationRecorder(Protocol):
    async def record_installation(
        self,
        package: ValidatedPackage,
        source: Literal["builtin", "file", "hub"],
        source_ref: str | None,
        installed_path: Path,
    ) -> UUID: ...
