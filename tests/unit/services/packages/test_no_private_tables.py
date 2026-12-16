"""Import and SQL boundaries for the packages service."""

import ast
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[4]
_PACKAGE_ROOT = _REPO_ROOT / "backend" / "agentos" / "services" / "packages"
_MODELS_MODULE = "agentos.infrastructure.storage.postgres.models"
_STORAGE_MODULE = "agentos.infrastructure.storage.postgres"


def _private_table_names() -> set[str]:
    schema = (_REPO_ROOT / "docs" / "DATABASE_SCHEMA.md").read_text(encoding="utf-8")
    headings = list(re.finditer(r"^### `([^`]+)`\s*$", schema, flags=re.MULTILINE))
    private_tables: set[str] = set()
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(schema)
        if re.search(r"Class \*\*P\*\*", schema[heading.end() : end]):
            private_tables.add(heading.group(1))
    return private_tables


def _string_literals(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    return [value for child in ast.iter_child_nodes(node) for value in _string_literals(child)]


def _violations(source: str, private_tables: set[str]) -> list[str]:
    tree = ast.parse(source)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == _MODELS_MODULE:
            for alias in node.names:
                if alias.name != "PackageInstallationRow":
                    violations.append(f"forbidden model import: {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module == _STORAGE_MODULE:
            if any(alias.name == "models" for alias in node.names):
                violations.append(f"forbidden models module import at line {node.lineno}")
        elif isinstance(node, ast.Import):
            if any(alias.name == _MODELS_MODULE for alias in node.names):
                violations.append(f"forbidden models module import at line {node.lineno}")
        elif isinstance(node, ast.Call) and node.args:
            function_name = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else node.func.attr
                if isinstance(node.func, ast.Attribute)
                else None
            )
            if function_name == "text":
                sql_tokens = {
                    token.lower()
                    for literal in _string_literals(node.args[0])
                    for token in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", literal)
                }
                for table in sorted(private_tables & sql_tokens):
                    violations.append(f"private table in text() SQL: {table}")
    return violations


def test_package_services_import_only_package_installation_row() -> None:
    sources = sorted(_PACKAGE_ROOT.glob("*.py"))
    assert sources
    for source_path in sources:
        violations = _violations(
            source_path.read_text(encoding="utf-8"),
            _private_table_names(),
        )
        assert not violations, f"{source_path.relative_to(_REPO_ROOT)}: {violations}"


def test_package_service_sql_does_not_name_private_tables() -> None:
    private_tables = _private_table_names()
    assert private_tables
    for source_path in sorted(_PACKAGE_ROOT.glob("*.py")):
        violations = _violations(
            source_path.read_text(encoding="utf-8"),
            private_tables,
        )
        sql_violations = [
            violation for violation in violations if violation.startswith("private table in text()")
        ]
        assert not sql_violations, f"{source_path.relative_to(_REPO_ROOT)}: {sql_violations}"


def test_boundary_guard_detects_private_imports_and_sql() -> None:
    source = """
from agentos.infrastructure.storage.postgres.models import ProjectRow
from sqlalchemy import text

text("SELECT * FROM projects")
"""

    violations = _violations(source, {"projects"})

    assert violations == [
        "forbidden model import: ProjectRow",
        "private table in text() SQL: projects",
    ]
    assert _violations(
        "from agentos.infrastructure.storage.postgres import models as pg_models",
        {"projects"},
    ) == ["forbidden models module import at line 1"]
