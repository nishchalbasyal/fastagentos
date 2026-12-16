"""Tests for safe Agent package validation."""

import hashlib
import os
import re
from importlib import import_module
from pathlib import Path
from types import ModuleType

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _package_api() -> ModuleType:
    return import_module("agentos.services.packages.validator")


def _write_package(root: Path, files: dict[str, bytes] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    package = root / "package"
    package.mkdir()
    contents = files or {"instructions/system.md": b"Build a component.\n"}
    for relative_path, content in contents.items():
        target = package / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    entries = []
    for relative_path, content in contents.items():
        digest = hashlib.sha256(content).hexdigest()
        entries.append((relative_path, f"{digest}  {relative_path}\n"))
    checksums = "".join(entry for _, entry in sorted(entries, key=lambda item: item[0].encode()))
    (package / "CHECKSUMS").write_text(checksums, encoding="utf-8")
    return package


def test_reference_package_validates_and_digest_matches_checksums_bytes() -> None:
    validate_package = _package_api().validate_package
    package_path = _REPO_ROOT / "agent_templates" / "frontend-developer"
    validated = validate_package(package_path, agentos_version="0.1.0")
    checksums_bytes = (package_path / "CHECKSUMS").read_bytes()
    assert validated.digest_sha256 == hashlib.sha256(checksums_bytes).hexdigest()


def test_changed_file_is_rejected_as_checksum_mismatch(tmp_path: Path) -> None:
    package_api = _package_api()
    package_path = _write_package(tmp_path)
    (package_path / "instructions/system.md").write_bytes(b"Changed after checksumming.\n")

    with pytest.raises(
        package_api.PackageValidationError, match=re.escape("instructions/system.md")
    ):
        package_api.validate_package(package_path, agentos_version="0.1.0")


def test_missing_and_unlisted_files_are_rejected(tmp_path: Path) -> None:
    package_api = _package_api()
    missing_package = _write_package(tmp_path / "missing")
    (missing_package / "instructions/system.md").unlink()
    with pytest.raises(
        package_api.PackageValidationError, match=re.escape("instructions/system.md")
    ):
        package_api.validate_package(missing_package, agentos_version="0.1.0")

    unlisted_package = _write_package(tmp_path / "unlisted")
    (unlisted_package / "extra.txt").write_bytes(b"not checksummed")
    with pytest.raises(package_api.PackageValidationError, match=re.escape("extra.txt")):
        package_api.validate_package(unlisted_package, agentos_version="0.1.0")


def test_untrusted_paths_links_types_and_formats_are_rejected(tmp_path: Path) -> None:
    package_api = _package_api()
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"outside")

    symlink_package = _write_package(tmp_path / "symlink")
    (symlink_package / "escape").symlink_to(outside)
    with pytest.raises(package_api.PackageValidationError, match="escape"):
        package_api.validate_package(symlink_package, agentos_version="0.1.0")

    fifo_package = _write_package(tmp_path / "fifo")
    os.mkfifo(fifo_package / "pipe")
    with pytest.raises(package_api.PackageValidationError, match="pipe"):
        package_api.validate_package(fifo_package, agentos_version="0.1.0")

    for index, invalid_path in enumerate(("/absolute/file", "../outside.txt")):
        path_package = _write_package(tmp_path / f"path-{index}")
        (path_package / "CHECKSUMS").write_text(f"{'0' * 64}  {invalid_path}\n", encoding="utf-8")
        with pytest.raises(package_api.PackageValidationError, match=r"outside|absolute"):
            package_api.validate_package(path_package, agentos_version="0.1.0")

    hardlink_package = _write_package(tmp_path / "hardlink")
    try:
        os.link(hardlink_package / "instructions/system.md", hardlink_package / "linked.md")
    except OSError as exc:
        pytest.skip(f"filesystem cannot create hard links: {exc}")
    with pytest.raises(
        package_api.PackageValidationError, match=r"instructions/system\.md|linked\.md"
    ):
        package_api.validate_package(hardlink_package, agentos_version="0.1.0")

    for invalid_format in (tmp_path / "archive.agentpkg.tar.gz", tmp_path / "not-a-folder"):
        invalid_format.write_bytes(b"not a package directory")
        with pytest.raises(package_api.UnsupportedPackageFormat):
            package_api.validate_package(invalid_format, agentos_version="0.1.0")


def test_directory_size_file_count_and_special_file_limits_are_enforced(tmp_path: Path) -> None:
    package_api = _package_api()
    oversized_file = _write_package(
        tmp_path / "large-file", {"large.bin": b"x" * (2 * 1024 * 1024 + 1)}
    )
    with pytest.raises(package_api.PackageValidationError, match=re.escape("large.bin")):
        package_api.validate_package(oversized_file, agentos_version="0.1.0")

    oversized_package = _write_package(
        tmp_path / "large-package",
        {f"file-{index}.bin": b"x" * 1_800_000 for index in range(6)},
    )
    with pytest.raises(package_api.PackageValidationError):
        package_api.validate_package(oversized_package, agentos_version="0.1.0")

    too_many_files = _write_package(
        tmp_path / "many-files", {f"file-{index}.txt": b"" for index in range(501)}
    )
    with pytest.raises(package_api.PackageValidationError):
        package_api.validate_package(too_many_files, agentos_version="0.1.0")

    special_file = _write_package(tmp_path / "special")
    os.mkfifo(special_file / "device")
    with pytest.raises(package_api.PackageValidationError, match="device"):
        package_api.validate_package(special_file, agentos_version="0.1.0")
