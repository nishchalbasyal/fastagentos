"""Validate the filesystem boundary and integrity of an Agent package."""

import hashlib
import os
import re
import stat
import warnings
from collections import Counter
from collections.abc import Hashable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError
from yaml.nodes import MappingNode

from agentos.core.secret_patterns import SECRET_PATTERNS
from agentos.services.packages.capabilities import CAPABILITIES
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
_SEMVER = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_COMPARISON = re.compile(r"(>=|>|<=|<|==)(\S+)$")
_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[bytes]], ...] = (
    *SECRET_PATTERNS,
    ("absolute path", re.compile(rb"/Users/")),
    ("absolute path", re.compile(rb"/home/")),
    ("absolute path", re.compile(rb"C:\\Users\\")),
    (
        "email address",
        re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    ),
)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Contributor(_StrictModel):
    name: str = Field(min_length=1, max_length=120)
    role: Literal["author", "contributor"]
    handle: str | None = None


class _Compatibility(_StrictModel):
    agentos: str = Field(min_length=1)
    runtime: Literal["claude-agent-sdk"] | None = None
    runtimes: list[Literal["claude-agent-sdk"]] | None = None
    runtime_version: str | None = None
    container_platforms: list[str] = Field(default_factory=list)


class _PackageContents(_StrictModel):
    agent: str
    permissions: str
    instructions: list[str] = Field(min_length=1)
    skills: list[str] = Field(default_factory=list)
    workflows: list[str] = Field(default_factory=list)
    evaluations: list[str] = Field(default_factory=list)
    changelog: str | None = None
    license_file: str | None = None


class _Manifest(_StrictModel):
    apiVersion: Literal["agentos/package/v1alpha1", "agentos/package/v1alpha2"]
    kind: Literal["AgentPackage"]
    id: str = Field(min_length=1, max_length=129)
    name: str = Field(min_length=1, max_length=80)
    version: str
    role: str = Field(min_length=1)
    capabilities: list[str] | None = None
    description: str = Field(max_length=1000)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    license: str = Field(min_length=1)
    contributors: list[_Contributor]
    compatibility: _Compatibility
    contents: _PackageContents


class _AgentModelPreference(_StrictModel):
    tier: Literal["fast", "default", "deep"]


class _AgentTools(_StrictModel):
    required: list[str]
    optional: list[str]


class _ResourceDefaults(_StrictModel):
    cpu: float = Field(gt=0)
    memory_mb: int = Field(gt=0)
    disk_mb: int = Field(gt=0)
    gpu: Literal["none", "optional", "required"] = "none"
    timeout_s: int = Field(gt=0)


class _AgentLimits(_StrictModel):
    max_turns: int = Field(gt=0)
    default_budget_usd: float = Field(gt=0)


class _AgentWorkflows(_StrictModel):
    default: str | None = None


class _Agent(_StrictModel):
    apiVersion: Literal["agentos/package/v1alpha1", "agentos/package/v1alpha2"]
    kind: Literal["AgentDefinition"]
    role: str = Field(min_length=1)
    display_name: str = Field(min_length=1, max_length=80)
    instructions: str = Field(min_length=1)
    model: _AgentModelPreference
    tools: _AgentTools
    resources: _ResourceDefaults
    limits: _AgentLimits
    skills: list[str] = Field(default_factory=list)
    workflows: _AgentWorkflows = Field(default_factory=_AgentWorkflows)


_TOOL_PERMISSION_SCOPES = {
    "Read": "filesystem.read",
    "Glob": "filesystem.read",
    "Grep": "filesystem.read",
    "Edit": "filesystem.write",
    "Write": "filesystem.write",
    "NotebookEdit": "filesystem.write",
    "Delete": "filesystem.delete",
    "Bash": "shell.exec",
    "WebFetch": "network.egress",
    "WebSearch": "network.egress",
}


class _SkillFrontMatter(_StrictModel):
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)


class _FilesystemPermissions(_StrictModel):
    read: list[str]
    write: list[str]
    delete: list[str]


class _ShellPermissions(_StrictModel):
    exec: bool
    denied_commands: list[str]


class _OptionalEgress(_StrictModel):
    domain: str
    reason: str


class _NetworkPermissions(_StrictModel):
    egress: list[str]
    optional_egress: list[_OptionalEgress]


class _SecretDeclaration(_StrictModel):
    name: str
    domain: str
    reason: str


class _Permissions(_StrictModel):
    apiVersion: Literal["agentos/package/v1alpha1", "agentos/package/v1alpha2"]
    kind: Literal["PermissionDeclaration"]
    filesystem: _FilesystemPermissions
    shell: _ShellPermissions
    network: _NetworkPermissions
    devices: list[Literal["camera", "microphone", "usb", "gpu"]]
    docker: bool
    host_commands: bool
    secrets: list[_SecretDeclaration]
    approval_required: list[str]


class _WorkflowStep(_StrictModel):
    id: str = Field(min_length=1)
    instruction: str = Field(min_length=1)
    report_progress: bool = False
    checks: list[Literal["typecheck", "lint", "test"]] = Field(default_factory=list)


class _Workflow(_StrictModel):
    apiVersion: Literal["agentos/package/v1alpha1", "agentos/package/v1alpha2"]
    kind: Literal["Workflow"]
    name: str
    description: str
    applies_to: list[str] = Field(default_factory=list)
    steps: list[_WorkflowStep]


class _BenchmarkTask(_StrictModel):
    title: str
    description: str
    acceptance_criteria: list[str] = Field(min_length=1)
    write_paths: list[str]


class _BenchmarkCheck(_StrictModel):
    name: str
    command: str
    egress: list[str] = Field(default_factory=list)


class _Benchmark(_StrictModel):
    apiVersion: Literal["agentos/package/v1alpha1", "agentos/package/v1alpha2"]
    kind: Literal["EvaluationBenchmark"]
    name: str
    description: str
    fixture: str | None = None
    task: _BenchmarkTask
    checks: list[_BenchmarkCheck]
    review: bool
    scoring: dict[str, object]
    budget_usd: float = Field(gt=0)


class _DuplicateYamlKeyError(ValueError):
    pass


class _UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Hashable, object]:
        self.flatten_mapping(node)
        mapping: dict[Hashable, object] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, Hashable):
                raise _DuplicateYamlKeyError
            if key in mapping:
                raise _DuplicateYamlKeyError
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


@dataclass(frozen=True)
class _SemanticVersion:
    release: tuple[int, int, int]
    prerelease: tuple[str, ...] | None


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


def _load_yaml[ModelT: BaseModel](
    content: bytes, relative_path: str, model_type: type[ModelT]
) -> ModelT:
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise PackageValidationError(f"{relative_path}: invalid UTF-8 YAML encoding") from exc
    try:
        document = yaml.load(text, Loader=_UniqueKeyLoader)
    except _DuplicateYamlKeyError as exc:
        raise PackageValidationError(f"{relative_path}: duplicate YAML key") from exc
    except (TypeError, ValueError, yaml.YAMLError) as exc:
        raise PackageValidationError(f"{relative_path}: invalid YAML") from exc
    try:
        return model_type.model_validate(document)
    except PydanticValidationError as exc:
        raise PackageValidationError(f"{relative_path}: invalid schema") from exc


def _get_package_file(inventory: dict[str, bytes], relative_path: str) -> bytes:
    safe_path = _validate_relative_path(relative_path)
    try:
        return inventory[safe_path]
    except KeyError as exc:
        raise PackageValidationError(f"{safe_path}: referenced package file is missing") from exc


def _parse_semver(value: str) -> _SemanticVersion | None:
    match = _SEMVER.fullmatch(value)
    if match is None:
        return None
    prerelease_text = match.group(4)
    return _SemanticVersion(
        release=(int(match.group(1)), int(match.group(2)), int(match.group(3))),
        prerelease=tuple(prerelease_text.split(".")) if prerelease_text else None,
    )


def _compare_semver(left: _SemanticVersion, right: _SemanticVersion) -> int:
    if left.release != right.release:
        return 1 if left.release > right.release else -1
    if left.prerelease is None:
        return 0 if right.prerelease is None else 1
    if right.prerelease is None:
        return -1
    for left_part, right_part in zip(left.prerelease, right.prerelease, strict=False):
        if left_part == right_part:
            continue
        left_numeric = left_part.isdigit()
        right_numeric = right_part.isdigit()
        if left_numeric and right_numeric:
            return 1 if int(left_part) > int(right_part) else -1
        if left_numeric != right_numeric:
            return -1 if left_numeric else 1
        return 1 if left_part > right_part else -1
    if len(left.prerelease) == len(right.prerelease):
        return 0
    return 1 if len(left.prerelease) > len(right.prerelease) else -1


def _parse_comparisons(value: str) -> list[tuple[str, _SemanticVersion]] | None:
    comparisons: list[tuple[str, _SemanticVersion]] = []
    for term in value.split():
        match = _COMPARISON.fullmatch(term)
        if match is None:
            return None
        version = _parse_semver(match.group(2))
        if version is None:
            return None
        comparisons.append((match.group(1), version))
    return comparisons or None


def _agentos_range_matches(value: str, agentos_version: str) -> bool:
    comparisons = _parse_comparisons(value)
    running_version = _parse_semver(agentos_version)
    if comparisons is None or running_version is None:
        raise PackageValidationError("manifest.yaml: invalid AgentOS compatibility range syntax")
    for operator, constraint in comparisons:
        comparison = _compare_semver(running_version, constraint)
        if (
            (operator == ">=" and comparison < 0)
            or (operator == ">" and comparison <= 0)
            or (operator == "<=" and comparison > 0)
            or (operator == "<" and comparison >= 0)
            or (operator == "==" and comparison != 0)
        ):
            return False
    return True


def _manifest_without_contributors(content: bytes) -> bytes:
    lines = content.splitlines(keepends=True)
    remaining: list[bytes] = []
    inside_contributors = False
    for line in lines:
        if not inside_contributors and re.match(rb"^contributors\s*:", line):
            inside_contributors = True
            continue
        if inside_contributors and line.strip() and not line.startswith((b" ", b"\t")):
            inside_contributors = False
        if not inside_contributors:
            remaining.append(line)
    return b"".join(remaining)


def _reject_v1alpha2_document_in_v1alpha1_package(
    package_api_version: str,
    document_api_version: str,
    relative_path: str,
    kind: str,
) -> None:
    if (
        package_api_version == "agentos/package/v1alpha1"
        and document_api_version == "agentos/package/v1alpha2"
    ):
        raise PackageValidationError(
            f"{relative_path}: {kind} v1alpha2 is not supported in v1alpha1 package"
        )


def _check_forbidden_content(inventory: dict[str, bytes]) -> None:
    for relative_path, content in inventory.items():
        filename = PurePosixPath(relative_path).name
        if filename == ".env" or filename.startswith(".env."):
            raise PackageValidationError(f"{relative_path}: forbidden environment file")
        scanned_content = (
            _manifest_without_contributors(content) if relative_path == "manifest.yaml" else content
        )
        for rule, pattern in _FORBIDDEN_PATTERNS:
            if pattern.search(scanned_content):
                raise PackageValidationError(f"{relative_path}: forbidden {rule}")


def _validate_package_documents(
    inventory: dict[str, bytes], agentos_version: str
) -> tuple[
    _Manifest,
    _Agent,
    _Permissions,
    dict[str, _Workflow],
    dict[str, _Benchmark],
]:
    manifest = _load_yaml(inventory["manifest.yaml"], "manifest.yaml", _Manifest)
    compatibility = manifest.compatibility
    if manifest.apiVersion == "agentos/package/v1alpha1":
        if "capabilities" in manifest.model_fields_set:
            raise PackageValidationError("manifest.yaml: capabilities is not supported in v1alpha1")
        if "runtimes" in compatibility.model_fields_set:
            raise PackageValidationError(
                "manifest.yaml: compatibility.runtimes is not supported in v1alpha1"
            )
        if compatibility.runtime is None:
            raise PackageValidationError(
                "manifest.yaml: compatibility.runtime is required for v1alpha1"
            )
        manifest.capabilities = [manifest.role]
        compatibility.runtimes = [compatibility.runtime]
    else:
        if manifest.capabilities is None:
            raise PackageValidationError("manifest.yaml: capabilities is required for v1alpha2")
        if not manifest.capabilities:
            raise PackageValidationError("manifest.yaml: capabilities must not be empty")
        if any(not capability.strip() for capability in manifest.capabilities):
            raise PackageValidationError("manifest.yaml: capability tags must not be blank")
        duplicates = sorted(
            capability for capability, count in Counter(manifest.capabilities).items() if count > 1
        )
        if duplicates:
            raise PackageValidationError(
                f"manifest.yaml: duplicate capability tags: {', '.join(duplicates)}"
            )
        if "runtime" in compatibility.model_fields_set:
            raise PackageValidationError(
                "manifest.yaml: compatibility.runtime is not supported in v1alpha2"
            )
        if not compatibility.runtimes:
            raise PackageValidationError(
                "manifest.yaml: compatibility.runtimes is required for v1alpha2"
            )
    unknown = sorted(set(manifest.capabilities) - CAPABILITIES)
    if unknown:
        warnings.warn(
            f"unknown package capabilities: {', '.join(unknown)}",
            UserWarning,
            stacklevel=2,
        )
    if _parse_semver(manifest.version) is None:
        raise PackageValidationError("manifest.yaml: invalid package version syntax")
    if not _agentos_range_matches(manifest.compatibility.agentos, agentos_version):
        raise PackageValidationError(
            "manifest.yaml: AgentOS version is outside compatibility range"
        )
    if (
        manifest.compatibility.runtime_version is not None
        and _parse_comparisons(manifest.compatibility.runtime_version) is None
    ):
        raise PackageValidationError("manifest.yaml: invalid runtime version range syntax")

    agent_path = manifest.contents.agent
    permissions_path = manifest.contents.permissions
    agent = _load_yaml(_get_package_file(inventory, agent_path), agent_path, _Agent)
    permissions = _load_yaml(
        _get_package_file(inventory, permissions_path), permissions_path, _Permissions
    )
    _reject_v1alpha2_document_in_v1alpha1_package(
        manifest.apiVersion,
        agent.apiVersion,
        agent_path,
        "AgentDefinition",
    )
    _reject_v1alpha2_document_in_v1alpha1_package(
        manifest.apiVersion,
        permissions.apiVersion,
        permissions_path,
        "PermissionDeclaration",
    )
    if agent.role != manifest.role:
        raise PackageValidationError(f"{agent_path}: role does not match manifest")
    if manifest.apiVersion == "agentos/package/v1alpha1" and agent.workflows.default is None:
        raise PackageValidationError(f"{agent_path}: a default workflow is required for v1alpha1")
    for tool in (*agent.tools.required, *agent.tools.optional):
        permission_scope = _TOOL_PERMISSION_SCOPES.get(tool)
        if permission_scope == "filesystem.read" and not permissions.filesystem.read:
            raise PackageValidationError(f"{agent_path}: tool {tool} requires filesystem.read")
        if permission_scope == "filesystem.write" and not permissions.filesystem.write:
            raise PackageValidationError(f"{agent_path}: tool {tool} requires filesystem.write")
        if permission_scope == "filesystem.delete" and not permissions.filesystem.delete:
            raise PackageValidationError(f"{agent_path}: tool {tool} requires filesystem.delete")
        if permission_scope == "shell.exec" and not permissions.shell.exec:
            raise PackageValidationError(f"{agent_path}: tool {tool} requires shell.exec")
        if permission_scope == "network.egress" and not (
            permissions.network.egress or permissions.network.optional_egress
        ):
            raise PackageValidationError(f"{agent_path}: tool {tool} requires network egress")
        if permission_scope is None:
            raise PackageValidationError(f"{agent_path}: tool {tool} has no permission mapping")
    if agent.instructions not in manifest.contents.instructions:
        raise PackageValidationError(f"{agent_path}: instructions are not declared in manifest")
    _get_package_file(inventory, agent.instructions)
    for instruction_path in manifest.contents.instructions:
        _get_package_file(inventory, instruction_path)
    for skill_name in manifest.contents.skills:
        _get_package_file(inventory, f"skills/{skill_name}/SKILL.md")
    if not set(agent.skills).issubset(manifest.contents.skills):
        raise PackageValidationError(f"{agent_path}: an Agent skill is not declared in manifest")
    if (
        agent.workflows.default is not None
        and agent.workflows.default not in manifest.contents.workflows
    ):
        raise PackageValidationError(f"{agent_path}: default workflow is not declared in manifest")
    if permissions.docker:
        raise PackageValidationError(f"{permissions_path}: forbidden docker permission")
    if permissions.host_commands:
        raise PackageValidationError(f"{permissions_path}: forbidden host_commands permission")
    if permissions.secrets:
        raise PackageValidationError(f"{permissions_path}: forbidden secrets permission")

    workflows: dict[str, _Workflow] = {}
    for name in manifest.contents.workflows:
        workflow_path = f"workflows/{name}.yaml"
        workflow = _load_yaml(_get_package_file(inventory, workflow_path), workflow_path, _Workflow)
        _reject_v1alpha2_document_in_v1alpha1_package(
            manifest.apiVersion,
            workflow.apiVersion,
            workflow_path,
            "Workflow",
        )
        if (
            manifest.apiVersion == "agentos/package/v1alpha1"
            and "applies_to" in workflow.model_fields_set
        ):
            raise PackageValidationError(
                f"{workflow_path}: applies_to is not supported in v1alpha1"
            )
        if workflow.name != name:
            raise PackageValidationError(f"{workflow_path}: workflow name does not match manifest")
        workflows[name] = workflow

    benchmarks: dict[str, _Benchmark] = {}
    for name in manifest.contents.evaluations:
        benchmark_path = f"evaluations/{name}/benchmark.yaml"
        benchmark = _load_yaml(
            _get_package_file(inventory, benchmark_path), benchmark_path, _Benchmark
        )
        _reject_v1alpha2_document_in_v1alpha1_package(
            manifest.apiVersion,
            benchmark.apiVersion,
            benchmark_path,
            "EvaluationBenchmark",
        )
        if benchmark.name != name:
            raise PackageValidationError(
                f"{benchmark_path}: benchmark name does not match manifest"
            )
        benchmarks[name] = benchmark

    for reference_path in (manifest.contents.changelog, manifest.contents.license_file):
        if reference_path is not None:
            _get_package_file(inventory, reference_path)
    _check_forbidden_content(inventory)
    return manifest, agent, permissions, workflows, benchmarks


def _extract_agent_content(
    inventory: dict[str, bytes], manifest: _Manifest, agent: _Agent
) -> tuple[str, tuple[dict[str, object], ...]]:
    try:
        instructions = _get_package_file(inventory, agent.instructions).decode(
            "utf-8", errors="strict"
        )
    except UnicodeDecodeError as exc:
        raise PackageValidationError(f"{agent.instructions}: invalid UTF-8 encoding") from exc

    skills: list[dict[str, object]] = []
    for name in manifest.contents.skills:
        relative_path = f"skills/{name}/SKILL.md"
        try:
            text = _get_package_file(inventory, relative_path).decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise PackageValidationError(f"{relative_path}: invalid UTF-8 encoding") from exc
        lines = text.splitlines(keepends=True)
        if not lines or lines[0].rstrip("\r\n") != "---":
            raise PackageValidationError(f"{relative_path}: missing YAML front matter")
        closing_index = next(
            (
                index
                for index, line in enumerate(lines[1:], start=1)
                if line.rstrip("\r\n") == "---"
            ),
            None,
        )
        if closing_index is None:
            raise PackageValidationError(f"{relative_path}: unterminated YAML front matter")
        metadata = _load_yaml(
            "".join(lines[1:closing_index]).encode("utf-8"),
            f"{relative_path}:front matter",
            _SkillFrontMatter,
        )
        if metadata.name != name:
            raise PackageValidationError(f"{relative_path}: skill name does not match directory")
        content = "".join(lines[closing_index + 1 :])
        if content.startswith("\r\n"):
            content = content[2:]
        elif content.startswith("\n"):
            content = content[1:]
        skills.append(
            {
                "name": name,
                "description": metadata.description,
                "content": content,
                "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            }
        )
    return instructions, tuple(skills)


def _validate_declared_inventory(inventory: dict[str, bytes], manifest: _Manifest) -> None:
    contents = manifest.contents
    declared_files = {
        "manifest.yaml",
        contents.agent,
        contents.permissions,
        *contents.instructions,
        *(f"skills/{name}/SKILL.md" for name in contents.skills),
        *(f"workflows/{name}.yaml" for name in contents.workflows),
        *(f"evaluations/{name}/benchmark.yaml" for name in contents.evaluations),
    }
    if contents.changelog is not None:
        declared_files.add(contents.changelog)
    if contents.license_file is not None:
        declared_files.add(contents.license_file)

    for relative_path in inventory:
        if relative_path in declared_files:
            continue
        pure_path = PurePosixPath(relative_path)
        if any(
            pure_path.is_relative_to(f"skills/{name}")
            and len(pure_path.parts) > len(PurePosixPath("skills", name).parts)
            and pure_path.suffix.lower() in {".md", ".txt"}
            for name in contents.skills
        ):
            continue
        if any(
            pure_path.is_relative_to(f"evaluations/{name}/fixture")
            and len(pure_path.parts) > len(PurePosixPath("evaluations", name, "fixture").parts)
            for name in contents.evaluations
        ):
            continue
        raise PackageValidationError(f"{relative_path}: file is not declared in manifest contents")


def validate_package(path: Path, agentos_version: str) -> ValidatedPackage:
    """Validate package safety, schemas, compatibility, content, and checksums."""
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

    if "manifest.yaml" not in inventory:
        raise PackageValidationError("manifest.yaml: required package manifest is missing")
    manifest, agent, permissions, workflows, benchmarks = _validate_package_documents(
        inventory, agentos_version
    )
    _validate_declared_inventory(inventory, manifest)
    instructions_body, skills = _extract_agent_content(inventory, manifest, agent)
    manifest_data = manifest.model_dump(mode="json")
    manifest_data["compatibility"].pop("runtime", None)
    return ValidatedPackage(
        path=path,
        digest_sha256=hashlib.sha256(checksums).hexdigest(),
        files=tuple(relative_path for relative_path, _ in entries),
        manifest=manifest_data,
        agent=agent.model_dump(mode="json"),
        permissions=permissions.model_dump(mode="json"),
        workflows={name: workflow.model_dump(mode="json") for name, workflow in workflows.items()},
        benchmarks={
            name: benchmark.model_dump(mode="json") for name, benchmark in benchmarks.items()
        },
        instructions_body=instructions_body,
        skills=skills,
    )
