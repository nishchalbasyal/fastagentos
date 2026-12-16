"""Approval-gated installation of validated Agent package folders."""

import os
import re
import shutil
import stat
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Literal
from uuid import UUID

from sqlalchemy import select

from agentos.core.ids import new_id
from agentos.infrastructure.events import Event, EventBus
from agentos.infrastructure.storage.postgres.models import PackageInstallationRow
from agentos.services.packages.interface import (
    ApprovalRequired,
    InstallationApproval,
    InstallationRecorder,
    PackageConflictError,
    PackageInstallationError,
    PackageInstallationResult,
    PackageValidationError,
    UnsupportedPackageFormat,
    ValidatedPackage,
)
from agentos.services.packages.validator import validate_package

_PACKAGE_ID_PART = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
_READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW
_WRITE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL
_MAX_FILES = 500
_MAX_FILE_BYTES = 2 * 1024 * 1024
_MAX_TOTAL_BYTES = 10 * 1024 * 1024


def _package_identity(package: ValidatedPackage) -> tuple[str, str]:
    package_id = package.manifest.get("id")
    version = package.manifest.get("version")
    if not isinstance(package_id, str) or not isinstance(version, str):
        raise PackageValidationError("manifest.yaml: package identity is invalid")
    parts = package_id.split("/")
    if len(parts) != 2 or any(_PACKAGE_ID_PART.fullmatch(part) is None for part in parts):
        raise PackageValidationError("manifest.yaml: package id is not a valid namespace/name")
    return package_id, version


def _copy_file(source: Path, destination: Path, relative_path: str) -> int:
    try:
        source_fd = os.open(source, _READ_FLAGS)
    except OSError as exc:
        raise PackageValidationError(f"{relative_path}: unable to read source file safely") from exc
    destination_fd: int | None = None
    try:
        source_stat = os.fstat(source_fd)
        if not stat.S_ISREG(source_stat.st_mode):
            raise PackageValidationError(f"{relative_path}: not a regular file")
        if source_stat.st_nlink != 1:
            raise PackageValidationError(f"{relative_path}: hard links are not allowed")
        if source_stat.st_size > _MAX_FILE_BYTES:
            raise PackageValidationError(f"{relative_path}: file exceeds the 2 MiB limit")
        destination_fd = os.open(destination, _WRITE_FLAGS, 0o600)
        size = 0
        while chunk := os.read(source_fd, 64 * 1024):
            size += len(chunk)
            if size > _MAX_FILE_BYTES:
                raise PackageValidationError(f"{relative_path}: file exceeds the 2 MiB limit")
            view = memoryview(chunk)
            while view:
                written = os.write(destination_fd, view)
                view = view[written:]
        return size
    except OSError as exc:
        raise PackageValidationError(f"{relative_path}: unable to copy source file safely") from exc
    finally:
        os.close(source_fd)
        if destination_fd is not None:
            os.close(destination_fd)


def _copy_directory(source: Path, destination: Path, parent: str = "") -> tuple[int, int]:
    try:
        source_stat = source.lstat()
    except OSError as exc:
        message = f"{parent or '.'}: unable to inspect source directory"
        raise PackageValidationError(message) from exc
    if not stat.S_ISDIR(source_stat.st_mode):
        raise UnsupportedPackageFormat("package input is not a directory")

    destination.mkdir(mode=0o700, exist_ok=True)
    file_count = 0
    total_size = 0
    try:
        with os.scandir(source) as iterator:
            entries = sorted(iterator, key=lambda entry: os.fsencode(entry.name))
    except OSError as exc:
        message = f"{parent or '.'}: unable to inspect source directory"
        raise PackageValidationError(message) from exc

    for entry in entries:
        relative_path = f"{parent}/{entry.name}" if parent else entry.name
        source_entry = source / entry.name
        destination_entry = destination / entry.name
        try:
            entry_stat = entry.stat(follow_symlinks=False)
        except OSError as exc:
            message = f"{relative_path}: unable to inspect source entry"
            raise PackageValidationError(message) from exc
        if stat.S_ISLNK(entry_stat.st_mode):
            raise PackageValidationError(f"{relative_path}: symbolic links are not allowed")
        if stat.S_ISDIR(entry_stat.st_mode):
            child_count, child_size = _copy_directory(
                source_entry, destination_entry, relative_path
            )
            file_count += child_count
            total_size += child_size
        elif stat.S_ISREG(entry_stat.st_mode):
            file_count += 1
            total_size += _copy_file(source_entry, destination_entry, relative_path)
        else:
            raise PackageValidationError(f"{relative_path}: special files are not allowed")
        if file_count > _MAX_FILES:
            raise PackageValidationError(f"{relative_path}: package exceeds the 500-file limit")
        if total_size > _MAX_TOTAL_BYTES:
            raise PackageValidationError(
                f"{relative_path}: package exceeds the 10 MiB total-size limit"
            )
    return file_count, total_size


def _make_read_only(package_path: Path) -> None:
    for current, _directories, files in os.walk(package_path, topdown=False):
        for filename in files:
            os.chmod(Path(current) / filename, 0o444, follow_symlinks=False)
        directory_mode = 0o755 if Path(current) == package_path else 0o555
        os.chmod(current, directory_mode)


def _remove_tree(package_path: Path) -> None:
    for current, directories, files in os.walk(package_path, topdown=False):
        for filename in files:
            os.chmod(Path(current) / filename, 0o600, follow_symlinks=False)
        for directory in directories:
            os.chmod(Path(current) / directory, 0o700, follow_symlinks=False)
        os.chmod(current, 0o700)
    shutil.rmtree(package_path)


class EventBusInstallationRecorder:
    """Persist an installation and its completion event in one EventBus transaction."""

    def __init__(self, event_bus: EventBus) -> None:
        self._event_bus = event_bus

    async def record_installation(
        self,
        package: ValidatedPackage,
        source: Literal["builtin", "file", "hub"],
        source_ref: str | None,
        installed_path: Path,
    ) -> UUID:
        package_id, version = _package_identity(package)
        async with self._event_bus.transaction() as transaction:
            result = await transaction.session.execute(
                select(PackageInstallationRow)
                .where(
                    PackageInstallationRow.package_id == package_id,
                    PackageInstallationRow.version == version,
                )
                .with_for_update()
            )
            existing = result.scalar_one_or_none()
            if existing is not None:
                if existing.digest_sha256 != package.digest_sha256:
                    raise PackageConflictError("an installed package version has different content")
                return existing.id

            installation_id = new_id()
            transaction.session.add(
                PackageInstallationRow(
                    id=installation_id,
                    package_id=package_id,
                    version=version,
                    source=source,
                    source_ref=source_ref,
                    digest_sha256=package.digest_sha256,
                    manifest=package.manifest,
                    installed_path=str(installed_path),
                )
            )
            await transaction.session.flush()
            await transaction.record(
                Event(
                    type="packages.installation.completed",
                    actor="packages",
                    payload={
                        "installation_id": str(installation_id),
                        "package_id": package_id,
                        "version": version,
                        "digest_sha256": package.digest_sha256,
                    },
                )
            )
            return installation_id


class PackageInstaller:
    def __init__(
        self,
        *,
        packages_root: Path,
        agentos_version: str,
        approval_port: InstallationApproval | None,
        recorder: InstallationRecorder,
    ) -> None:
        self._packages_root = packages_root
        self._agentos_version = agentos_version
        self._approval_port = approval_port
        self._recorder = recorder

    async def install(
        self,
        source_path: Path,
        *,
        source: Literal["builtin", "file", "hub"],
        source_ref: str | None,
    ) -> PackageInstallationResult:
        if self._approval_port is None:
            raise ApprovalRequired("installation approval is required")

        source_package = validate_package(source_path, self._agentos_version)
        package_id, version = _package_identity(source_package)
        namespace, name = package_id.split("/")
        installed_path = self._packages_root / namespace / name / version

        if installed_path.exists():
            installed_package = validate_package(installed_path, self._agentos_version)
            if installed_package.digest_sha256 != source_package.digest_sha256:
                raise PackageConflictError("installed package version has different content")
            installation_id = await self._recorder.record_installation(
                installed_package, source, source_ref, installed_path
            )
            return PackageInstallationResult(
                installation_id=installation_id,
                package_id=package_id,
                version=version,
                digest_sha256=installed_package.digest_sha256,
                installed_path=installed_path,
            )

        approved = await self._approval_port.approve_installation(
            package_id, version, source_package.digest_sha256
        )
        if not approved:
            raise ApprovalRequired("installation approval was denied")

        self._ensure_packages_root()
        staging_path = Path(tempfile.mkdtemp(prefix=".staging-", dir=self._packages_root))
        installed = False
        try:
            _copy_directory(source_path, staging_path)
            staged_package = validate_package(staging_path, self._agentos_version)
            if staged_package.digest_sha256 != source_package.digest_sha256:
                raise PackageConflictError("package changed after approval")
            _make_read_only(staging_path)
            self._ensure_destination_parent(installed_path.parent)
            os.rename(staging_path, installed_path)
            installed = True
            os.chmod(installed_path, 0o555)
            installation_id = await self._recorder.record_installation(
                staged_package, source, source_ref, installed_path
            )
        except BaseException:
            if installed:
                _remove_tree(installed_path)
            raise
        finally:
            if not installed:
                _remove_tree(staging_path)

        return PackageInstallationResult(
            installation_id=installation_id,
            package_id=package_id,
            version=version,
            digest_sha256=staged_package.digest_sha256,
            installed_path=installed_path,
        )

    def _ensure_packages_root(self) -> None:
        try:
            root_stat = self._packages_root.lstat()
        except FileNotFoundError:
            self._packages_root.mkdir(parents=True)
            return
        except OSError as exc:
            raise PackageInstallationError("unable to inspect packages root") from exc
        if not stat.S_ISDIR(root_stat.st_mode):
            raise PackageInstallationError("packages root must be a real directory")

    def _ensure_destination_parent(self, parent: Path) -> None:
        relative_parts = parent.relative_to(self._packages_root).parts
        current = self._packages_root
        for part in relative_parts:
            current = current / part
            with suppress(FileExistsError):
                current.mkdir(mode=0o755)
            try:
                current_stat = current.lstat()
            except OSError as exc:
                raise PackageInstallationError("unable to inspect package destination") from exc
            if not stat.S_ISDIR(current_stat.st_mode):
                raise PackageInstallationError("package destination parent must be a directory")
