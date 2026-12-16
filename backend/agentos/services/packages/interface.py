"""Public contracts for Agent package validation and installation."""

from pathlib import Path

from pydantic import BaseModel


class PackageValidationError(ValueError):
    """A package violates a safety or integrity rule."""


class UnsupportedPackageFormat(PackageValidationError):
    """The supplied package is not a directory."""


class ValidatedPackage(BaseModel, frozen=True):
    path: Path
    digest_sha256: str
    files: tuple[str, ...]
