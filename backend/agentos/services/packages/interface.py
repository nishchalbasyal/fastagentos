"""Public contracts for Agent package validation and installation."""

from pathlib import Path

from pydantic import BaseModel, JsonValue


class PackageValidationError(ValueError):
    """A package violates a safety or integrity rule."""


class UnsupportedPackageFormat(PackageValidationError):
    """The supplied package is not a directory."""


class ValidatedPackage(BaseModel, frozen=True):
    path: Path
    digest_sha256: str
    files: tuple[str, ...]
    manifest: dict[str, JsonValue]
    agent: dict[str, JsonValue]
    permissions: dict[str, JsonValue]
    workflows: dict[str, dict[str, JsonValue]]
    benchmarks: dict[str, dict[str, JsonValue]]
