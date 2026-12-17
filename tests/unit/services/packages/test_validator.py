"""Tests for safe Agent package validation."""

import hashlib
import os
import re
import shutil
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
        content = (package / relative_path).read_bytes()
        entries.append(f"{hashlib.sha256(content).hexdigest()}  {relative_path}\n")
    (package / "CHECKSUMS").write_text("".join(entries), encoding="utf-8")


def _make_v1alpha2(package: Path, capabilities: str | None = "[frontend, react]") -> None:
    manifest_path = package / "manifest.yaml"
    manifest = manifest_path.read_text(encoding="utf-8")
    manifest = manifest.replace(
        "apiVersion: agentos/package/v1alpha1\n",
        "apiVersion: agentos/package/v1alpha2\n",
        1,
    )
    manifest = manifest.replace(
        "role: frontend-developer\n",
        "role: frontend-developer\n"
        + (f"capabilities: {capabilities}\n" if capabilities is not None else ""),
        1,
    )
    manifest = manifest.replace(
        "  runtime: claude-agent-sdk\n",
        "  runtimes: [claude-agent-sdk]\n",
        1,
    )
    manifest_path.write_text(manifest, encoding="utf-8")

    workflow_path = package / "workflows/implement-ui-task.yaml"
    workflow = workflow_path.read_text(encoding="utf-8").replace(
        "apiVersion: agentos/package/v1alpha1\n",
        "apiVersion: agentos/package/v1alpha2\n",
        1,
    )
    workflow = workflow.replace(
        "description: Default sequence for implementing a user-interface task.\n",
        "description: Default sequence for implementing a user-interface task.\n"
        "applies_to: [frontend, accessibility]\n",
        1,
    )
    workflow_path.write_text(workflow, encoding="utf-8")

    agent_path = package / "agent.yaml"
    agent = agent_path.read_text(encoding="utf-8").replace(
        "workflows:\n  default: implement-ui-task\n",
        "",
        1,
    )
    agent_path.write_text(agent, encoding="utf-8")
    _refresh_checksums(package)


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

    undeclared_package = _copy_reference_package(tmp_path / "undeclared")
    (undeclared_package / "extra.txt").write_text("extra package content\n", encoding="utf-8")
    _refresh_checksums(undeclared_package)
    with pytest.raises(package_api.PackageValidationError, match=re.escape("extra.txt")):
        package_api.validate_package(undeclared_package, agentos_version="0.1.0")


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


def test_bad_yaml_duplicate_keys_and_invalid_schema_are_rejected(tmp_path: Path) -> None:
    package_api = _package_api()
    duplicate_package = _copy_reference_package(tmp_path / "duplicate")
    manifest_path = duplicate_package / "manifest.yaml"
    manifest = manifest_path.read_text(encoding="utf-8")
    manifest_path.write_text(
        manifest.replace("kind: AgentPackage\n", "kind: AgentPackage\nkind: AgentPackage\n"),
        encoding="utf-8",
    )
    _refresh_checksums(duplicate_package)
    with pytest.raises(package_api.PackageValidationError) as duplicate_error:
        package_api.validate_package(duplicate_package, agentos_version="0.1.0")
    assert "manifest.yaml" in str(duplicate_error.value)
    assert "duplicate" in str(duplicate_error.value)

    invalid_schema_package = _copy_reference_package(tmp_path / "invalid-schema")
    manifest_path = invalid_schema_package / "manifest.yaml"
    manifest_path.write_text(
        manifest_path.read_text(encoding="utf-8") + "unexpected: true\n",
        encoding="utf-8",
    )
    _refresh_checksums(invalid_schema_package)
    with pytest.raises(package_api.PackageValidationError) as schema_error:
        package_api.validate_package(invalid_schema_package, agentos_version="0.1.0")
    assert "manifest.yaml" in str(schema_error.value)
    assert "schema" in str(schema_error.value)


def test_incompatible_agentos_or_runtime_range_is_rejected(tmp_path: Path) -> None:
    package_api = _package_api()
    incompatible_package = _copy_reference_package(tmp_path / "incompatible")
    manifest_path = incompatible_package / "manifest.yaml"
    manifest_path.write_text(
        manifest_path.read_text(encoding="utf-8").replace(
            'agentos: ">=0.1.0 <0.2.0"', 'agentos: ">=0.2.0"'
        ),
        encoding="utf-8",
    )
    _refresh_checksums(incompatible_package)
    with pytest.raises(package_api.PackageValidationError) as incompatible_error:
        package_api.validate_package(incompatible_package, agentos_version="0.1.0")
    assert "manifest.yaml" in str(incompatible_error.value)
    assert "compatibility" in str(incompatible_error.value)

    invalid_runtime_package = _copy_reference_package(tmp_path / "invalid-runtime")
    manifest_path = invalid_runtime_package / "manifest.yaml"
    manifest_path.write_text(
        manifest_path.read_text(encoding="utf-8").replace(
            'runtime_version: ">=0.2.193"', 'runtime_version: "^0.2.193"'
        ),
        encoding="utf-8",
    )
    _refresh_checksums(invalid_runtime_package)
    with pytest.raises(package_api.PackageValidationError) as runtime_error:
        package_api.validate_package(invalid_runtime_package, agentos_version="0.1.0")
    assert "manifest.yaml" in str(runtime_error.value)
    assert "runtime" in str(runtime_error.value)


def test_forbidden_permissions_are_rejected(tmp_path: Path) -> None:
    package_api = _package_api()
    cases = (
        ("docker", "docker: false", "docker: true"),
        ("host_commands", "host_commands: false", "host_commands: true"),
        (
            "secrets",
            "secrets: []",
            "secrets: [{name: token, domain: example.com, reason: testing}]",
        ),
    )
    for index, (rule, old, new) in enumerate(cases):
        package = _copy_reference_package(tmp_path / f"permission-{index}")
        permissions_path = package / "permissions.yaml"
        permissions_path.write_text(
            permissions_path.read_text(encoding="utf-8").replace(old, new),
            encoding="utf-8",
        )
        _refresh_checksums(package)
        with pytest.raises(package_api.PackageValidationError) as error:
            package_api.validate_package(package, agentos_version="0.1.0")
        assert "permissions.yaml" in str(error.value)
        assert rule in str(error.value)


@pytest.mark.parametrize(
    ("old", "new", "tool"),
    [
        ("exec: true", "exec: false", "Bash"),
        ("read: [workspace]", "read: []", "Read"),
        ("write: [task_write_paths]", "write: []", "Edit"),
    ],
)
def test_requested_tools_require_matching_permissions(
    tmp_path: Path, old: str, new: str, tool: str
) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    permissions_path = package / "permissions.yaml"
    permissions_path.write_text(
        permissions_path.read_text(encoding="utf-8").replace(old, new),
        encoding="utf-8",
    )
    _refresh_checksums(package)

    with pytest.raises(package_api.PackageValidationError) as error:
        package_api.validate_package(package, agentos_version="0.1.0")

    assert tool in str(error.value)


@pytest.mark.parametrize(
    ("relative_path", "content", "matched_text", "rule"),
    [
        ("instructions/system.md", "sk-ant-testcredential", "sk-ant-testcredential", "credential"),
        (
            "instructions/system.md",
            "-----BEGIN RSA PRIVATE KEY-----",
            "-----BEGIN RSA PRIVATE KEY-----",
            "private key",
        ),
        ("instructions/system.md", "AKIA1234567890ABCDEF", "AKIA1234567890ABCDEF", "credential"),
        ("instructions/system.md", f"ghp_{'a' * 36}", f"ghp_{'a' * 36}", "token"),
        ("instructions/system.md", "xoxb-testtoken", "xoxb-testtoken", "token"),
        ("instructions/system.md", "/Users/private-user", "/Users/private-user", "absolute path"),
        ("instructions/system.md", "/home/private-user", "/home/private-user", "absolute path"),
        (
            "instructions/system.md",
            r"C:\Users\private-user",
            r"C:\Users\private-user",
            "absolute path",
        ),
        ("instructions/system.md", "owner@example.com", "owner@example.com", "email"),
        (".env", "PRIVATE_VALUE=hidden-value", "hidden-value", "environment file"),
        (".env.local", "PRIVATE_VALUE=hidden-value", "hidden-value", "environment file"),
    ],
)
def test_each_forbidden_content_pattern_is_rejected(
    tmp_path: Path, relative_path: str, content: str, matched_text: str, rule: str
) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    target = package / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _refresh_checksums(package)

    with pytest.raises(package_api.PackageValidationError) as error:
        package_api.validate_package(package, agentos_version="0.1.0")
    message = str(error.value)
    assert relative_path in message
    assert rule in message
    assert matched_text not in message


def test_reference_package_schema_and_permissions_validate(tmp_path: Path) -> None:
    package_api = _package_api()
    validated = package_api.validate_package(
        _REPO_ROOT / "agent_templates" / "frontend-developer",
        agentos_version="0.1.0",
    )
    assert validated.agent["role"] == "frontend-developer"
    assert validated.permissions["docker"] is False


def test_email_in_contributors_is_allowed(tmp_path: Path) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    manifest_path = package / "manifest.yaml"
    manifest_path.write_text(
        manifest_path.read_text(encoding="utf-8").replace(
            "name: AgentOS project", "name: developer@example.com"
        ),
        encoding="utf-8",
    )
    _refresh_checksums(package)

    package_api.validate_package(package, agentos_version="0.1.0")


def test_v1alpha2_package_validates_capabilities_runtimes_and_optional_workflow(
    tmp_path: Path,
) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    _make_v1alpha2(package)

    validated = package_api.validate_package(package, agentos_version="0.1.0")

    assert validated.manifest["apiVersion"] == "agentos/package/v1alpha2"
    assert validated.manifest["capabilities"] == ["frontend", "react"]
    assert validated.manifest["compatibility"]["runtimes"] == ["claude-agent-sdk"]
    assert validated.agent["workflows"]["default"] is None
    assert validated.workflows["implement-ui-task"]["applies_to"] == [
        "frontend",
        "accessibility",
    ]


def test_v1alpha1_role_and_runtime_are_converted_to_v1alpha2_fields(
    tmp_path: Path,
) -> None:
    validated = _package_api().validate_package(
        _copy_reference_package(tmp_path),
        agentos_version="0.1.0",
    )

    assert validated.manifest["capabilities"] == ["frontend-developer"]
    assert validated.manifest["compatibility"]["runtimes"] == ["claude-agent-sdk"]
    assert "runtime" not in validated.manifest["compatibility"]


def test_v1alpha2_without_capabilities_is_rejected_with_reason(tmp_path: Path) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    _make_v1alpha2(package, capabilities=None)

    with pytest.raises(
        package_api.PackageValidationError,
        match=re.escape("manifest.yaml: capabilities is required for v1alpha2"),
    ):
        package_api.validate_package(package, agentos_version="0.1.0")


def test_v1alpha1_without_legacy_runtime_is_rejected(tmp_path: Path) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    manifest_path = package / "manifest.yaml"
    manifest_path.write_text(
        manifest_path.read_text(encoding="utf-8").replace(
            "  runtime: claude-agent-sdk\n",
            "",
            1,
        ),
        encoding="utf-8",
    )
    _refresh_checksums(package)

    with pytest.raises(
        package_api.PackageValidationError,
        match=re.escape("compatibility.runtime"),
    ):
        package_api.validate_package(package, agentos_version="0.1.0")


def test_v1alpha1_requires_default_workflow(tmp_path: Path) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    agent_path = package / "agent.yaml"
    agent_path.write_text(
        agent_path.read_text(encoding="utf-8").replace(
            "workflows:\n  default: implement-ui-task\n",
            "",
            1,
        ),
        encoding="utf-8",
    )
    _refresh_checksums(package)

    with pytest.raises(
        package_api.PackageValidationError,
        match=re.escape("agent.yaml: a default workflow is required for v1alpha1"),
    ):
        package_api.validate_package(package, agentos_version="0.1.0")


@pytest.mark.parametrize(
    ("capabilities", "reason"),
    [
        ("[]", "capabilities must not be empty"),
        ('["frontend", " "]', "capability tags must not be blank"),
        (
            "[frontend, react, frontend]",
            "duplicate capability tags: frontend",
        ),
    ],
)
def test_v1alpha2_invalid_capability_lists_are_rejected(
    tmp_path: Path, capabilities: str, reason: str
) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    _make_v1alpha2(package, capabilities=capabilities)

    with pytest.raises(package_api.PackageValidationError, match=re.escape(reason)):
        package_api.validate_package(package, agentos_version="0.1.0")


@pytest.mark.parametrize(
    "relative_path",
    [
        "agent.yaml",
        "permissions.yaml",
        "evaluations/button-component/benchmark.yaml",
    ],
)
def test_v1alpha2_package_accepts_v1alpha2_documents(tmp_path: Path, relative_path: str) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    _make_v1alpha2(package)
    document_path = package / relative_path
    document_path.write_text(
        document_path.read_text(encoding="utf-8").replace(
            "apiVersion: agentos/package/v1alpha1\n",
            "apiVersion: agentos/package/v1alpha2\n",
            1,
        ),
        encoding="utf-8",
    )
    _refresh_checksums(package)

    package_api.validate_package(package, agentos_version="0.1.0")


@pytest.mark.parametrize(
    ("relative_path", "kind"),
    [
        ("agent.yaml", "AgentDefinition"),
        ("permissions.yaml", "PermissionDeclaration"),
        ("workflows/implement-ui-task.yaml", "Workflow"),
        ("evaluations/button-component/benchmark.yaml", "EvaluationBenchmark"),
    ],
)
def test_v1alpha1_package_rejects_v1alpha2_documents_with_reason(
    tmp_path: Path, relative_path: str, kind: str
) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    document_path = package / relative_path
    document_path.write_text(
        document_path.read_text(encoding="utf-8").replace(
            "apiVersion: agentos/package/v1alpha1\n",
            "apiVersion: agentos/package/v1alpha2\n",
            1,
        ),
        encoding="utf-8",
    )
    _refresh_checksums(package)

    with pytest.raises(
        package_api.PackageValidationError,
        match=re.escape(f"{relative_path}: {kind} v1alpha2 is not supported in v1alpha1 package"),
    ):
        package_api.validate_package(package, agentos_version="0.1.0")


def test_v1alpha1_package_rejects_workflow_applies_to_with_reason(tmp_path: Path) -> None:
    package_api = _package_api()
    package = _copy_reference_package(tmp_path)
    workflow_path = package / "workflows/implement-ui-task.yaml"
    workflow_path.write_text(
        workflow_path.read_text(encoding="utf-8").replace(
            "description: Default sequence for implementing a user-interface task.\n",
            "description: Default sequence for implementing a user-interface task.\n"
            "applies_to: [frontend]\n",
            1,
        ),
        encoding="utf-8",
    )
    _refresh_checksums(package)

    with pytest.raises(
        package_api.PackageValidationError,
        match=re.escape(
            "workflows/implement-ui-task.yaml: applies_to is not supported in v1alpha1"
        ),
    ):
        package_api.validate_package(package, agentos_version="0.1.0")
