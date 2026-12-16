"""Validate the filesystem boundary and integrity of an Agent package."""

import hashlib
import os
import re
import stat
from pathlib import Path, PurePosixPath

from agentos.services.packages.interface import (
    PackageValidationError,
    UnsupportedPackageFormat,
    ValidatedPackage,
)

_MAX_FILES = 500
_MAX_FILE_BYTES = 2 * 1024 * 1024
_MAX_TOTAL_BYTES = 10 * 1024 * 1024
_CHECKSUM_LINE = re.compile(rb"([0-9a-fA-F]{64})  (.+)")
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW


def _read_file_at(directory_fd: int, name: str, relative_path: str) -> tuple[bytes, os.stat_result]:
    try:
        file_fd = os.open(name, _FILE_FLAGS, dir_fd=directory_fd)
    except OSError as exc:
        raise PackageValidationError(f"{relative_path}: unable to open a regular file") from exc

    try:
        file_stat = os.fstat(file_fd)
        if not stat.S_ISREG(file_stat.st_mode):
            raise PackageValidationError(f"{relative_path}: not a regular file")
        if file_stat.st_nlink != 1:
            raise PackageValidationError(f"{relative_path}: hard links are not allowed")
        if file_stat.st_size > _MAX_FILE_BYTES:
            raise PackageValidationError(f"{relative_path}: file exceeds the 2 MiB limit")

        chunks: list[bytes] = []
        size = 0
        while chunk := os.read(file_fd, 64 * 1024):
            chunks.append(chunk)
            size += len(chunk)
            if size > _MAX_FILE_BYTES:
                raise PackageValidationError(f"{relative_path}: file exceeds the 2 MiB limit")
        return b"".join(chunks), file_stat
    finally:
        os.close(file_fd)


def _validate_relative_path(path: str) -> str:
    pure_path = PurePosixPath(path)
    if (
        not path
        or path.startswith("/")
        or "\\" in path
        or pure_path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.split("/"))
    ):
        raise PackageValidationError(f"{path or '<empty>'}: invalid relative package path")
    return pure_path.as_posix()


def _inventory_at(directory_fd: int, parent: str = "") -> tuple[dict[str, bytes], int, int]:
    inventory: dict[str, bytes] = {}
    file_count = 0
    total_size = 0
    try:
        with os.scandir(directory_fd) as iterator:
            entries = sorted(iterator, key=lambda entry: os.fsencode(entry.name))
    except OSError as exc:
        message = f"{parent or '.'}: unable to inspect package directory"
        raise PackageValidationError(message) from exc

    for entry in entries:
        relative_path = f"{parent}/{entry.name}" if parent else entry.name
        try:
            entry_stat = entry.stat(follow_symlinks=False)
        except OSError as exc:
            message = f"{relative_path}: unable to inspect package entry"
            raise PackageValidationError(message) from exc

        if stat.S_ISLNK(entry_stat.st_mode):
            raise PackageValidationError(f"{relative_path}: symbolic links are not allowed")
        if stat.S_ISDIR(entry_stat.st_mode):
            try:
                child_fd = os.open(entry.name, _DIRECTORY_FLAGS, dir_fd=directory_fd)
            except OSError as exc:
                raise PackageValidationError(
                    f"{relative_path}: unable to open package directory without following links"
                ) from exc
            try:
                if not stat.S_ISDIR(os.fstat(child_fd).st_mode):
                    raise PackageValidationError(f"{relative_path}: not a directory")
                child_files, child_count, child_size = _inventory_at(child_fd, relative_path)
                inventory.update(child_files)
                file_count += child_count
                total_size += child_size
                if file_count > _MAX_FILES:
                    raise PackageValidationError(
                        f"{relative_path}: package exceeds the 500-file limit"
                    )
                if total_size > _MAX_TOTAL_BYTES:
                    raise PackageValidationError(
                        f"{relative_path}: package exceeds the 10 MiB total-size limit"
                    )
            finally:
                os.close(child_fd)
            continue
        if not stat.S_ISREG(entry_stat.st_mode):
            raise PackageValidationError(f"{relative_path}: special files are not allowed")

        file_count += 1
        if file_count > _MAX_FILES:
            raise PackageValidationError(f"{relative_path}: package exceeds the 500-file limit")
        content, opened_stat = _read_file_at(directory_fd, entry.name, relative_path)
        if opened_stat.st_dev != entry_stat.st_dev or opened_stat.st_ino != entry_stat.st_ino:
            raise PackageValidationError(f"{relative_path}: file changed while being inspected")
        inventory[relative_path] = content
        total_size += len(content)
        if total_size > _MAX_TOTAL_BYTES:
            message = f"{relative_path}: package exceeds the 10 MiB total-size limit"
            raise PackageValidationError(message)

    return inventory, file_count, total_size


def _parse_checksums(content: bytes) -> list[tuple[str, str]]:
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise PackageValidationError("CHECKSUMS: invalid UTF-8 encoding") from exc
    if content and not content.endswith(b"\n"):
        raise PackageValidationError("CHECKSUMS: final line must end with a newline")

    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line_number, line in enumerate(text.splitlines(), start=1):
        match = _CHECKSUM_LINE.fullmatch(line.encode("utf-8"))
        if match is None:
            raise PackageValidationError(f"CHECKSUMS:{line_number}: invalid checksum entry")
        digest = match.group(1).decode("ascii").lower()
        try:
            raw_path = match.group(2).decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise PackageValidationError(f"CHECKSUMS:{line_number}: invalid path encoding") from exc
        relative_path = _validate_relative_path(raw_path)
        if relative_path == "CHECKSUMS":
            raise PackageValidationError("CHECKSUMS: the checksum file cannot list itself")
        if relative_path in seen:
            raise PackageValidationError(f"{relative_path}: duplicate CHECKSUMS entry")
        seen.add(relative_path)
        entries.append((relative_path, digest))

    paths = [path for path, _ in entries]
    if paths != sorted(paths, key=os.fsencode):
        raise PackageValidationError("CHECKSUMS: entries must be sorted bytewise by relative path")
    return entries


def validate_package(path: Path, agentos_version: str) -> ValidatedPackage:
    """Validate package file types, limits, exact inventory, and SHA-256 checksums."""
    del agentos_version
    try:
        root_stat = path.lstat()
    except OSError as exc:
        raise UnsupportedPackageFormat("package input is not a directory") from exc
    if not stat.S_ISDIR(root_stat.st_mode):
        raise UnsupportedPackageFormat("package input is not a directory")

    try:
        root_fd = os.open(path, _DIRECTORY_FLAGS)
    except OSError as exc:
        raise PackageValidationError(".: unable to open package directory safely") from exc

    try:
        if not stat.S_ISDIR(os.fstat(root_fd).st_mode):
            raise UnsupportedPackageFormat("package input is not a directory")
        inventory, file_count, _total_size = _inventory_at(root_fd)
    finally:
        os.close(root_fd)

    if file_count > _MAX_FILES:
        raise PackageValidationError(".: package exceeds the 500-file limit")
    checksums = inventory.pop("CHECKSUMS", None)
    if checksums is None:
        raise PackageValidationError("CHECKSUMS: required checksum file is missing")

    entries = _parse_checksums(checksums)
    expected_paths = {relative_path for relative_path, _ in entries}
    actual_paths = set(inventory)
    missing_paths = expected_paths - actual_paths
    if missing_paths:
        relative_path = min(missing_paths, key=os.fsencode)
        raise PackageValidationError(f"{relative_path}: file listed in CHECKSUMS is missing")
    unlisted_paths = actual_paths - expected_paths
    if unlisted_paths:
        relative_path = min(unlisted_paths, key=os.fsencode)
        raise PackageValidationError(f"{relative_path}: file is not listed in CHECKSUMS")

    for relative_path, expected_digest in entries:
        actual_digest = hashlib.sha256(inventory[relative_path]).hexdigest()
        if actual_digest != expected_digest:
            raise PackageValidationError(f"{relative_path}: checksum mismatch")

    return ValidatedPackage(
        path=path,
        digest_sha256=hashlib.sha256(checksums).hexdigest(),
        files=tuple(relative_path for relative_path, _ in entries),
    )
