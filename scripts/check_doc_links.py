#!/usr/bin/env python3
"""Report relative Markdown links whose target file does not exist.

Usage: python3 scripts/check_doc_links.py [root]

Checks every *.md file under root (default: current directory). External links
(http, https, mailto), same-page anchors (#...), and links inside fenced code
blocks or inline code spans are ignored. For a relative link to a Markdown file
with a #fragment, the fragment must match a heading in that file (GitHub-style
anchor: lowercase, punctuation removed, spaces to hyphens). Exits 1 and prints
"file:line -> target" for each broken link, otherwise exits 0.
Standard library only.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
INLINE_CODE = re.compile(r"`[^`]*`")
SKIP_DIRS = {".git", "node_modules", ".venv", ".superpowers", "dist", "build"}
EXTERNAL = ("http://", "https://", "mailto:")


def markdown_files(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*.md") if not SKIP_DIRS.intersection(p.relative_to(root).parts)
    )


def heading_anchors(md_file: Path) -> set[str]:
    anchors: set[str] = set()
    seen: dict[str, int] = {}
    in_code_block = False
    for line in md_file.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not line.startswith("#"):
            continue
        text = line.lstrip("#").strip().lower()
        slug = re.sub(r"[^\w\- ]", "", text).replace(" ", "-")
        count = seen.get(slug, 0)
        anchors.add(slug if count == 0 else f"{slug}-{count}")
        seen[slug] = count + 1
    return anchors


def broken_links(md_file: Path) -> list[tuple[int, str]]:
    broken: list[tuple[int, str]] = []
    in_code_block = False
    for line_no, line in enumerate(md_file.read_text(encoding="utf-8").splitlines(), start=1):
        if line.lstrip().startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        for target in LINK.findall(INLINE_CODE.sub("", line)):
            if target.startswith(EXTERNAL) or target.startswith("#"):
                continue
            path, _, fragment = target.partition("#")
            if not path:
                continue
            resolved = md_file.parent / path
            if not resolved.exists():
                broken.append((line_no, target))
            elif fragment and resolved.suffix == ".md" and fragment not in heading_anchors(resolved):
                broken.append((line_no, target))
    return broken


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else ".").resolve()
    failures = 0
    for md_file in markdown_files(root):
        for line_no, target in broken_links(md_file):
            print(f"{md_file.relative_to(root)}:{line_no} -> {target}")
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
