"""Selector: pick N untested target files, low coverage first (T05)."""
from __future__ import annotations

import json
from pathlib import Path

TEST_DIRS = {"test", "tests", "__tests__"}
TEST_SUFFIXES = (".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")


def is_test_file(path: Path) -> bool:
    name = path.name
    return any(name.endswith(suf) for suf in TEST_SUFFIXES) or any(part in TEST_DIRS for part in path.parts)


def has_adjacent_test(source: Path, src_root: Path) -> bool:
    tests_root = src_root.parent / "test"
    candidates = [
        source.with_suffix(".test.ts"),
        source.with_suffix(".test.tsx"),
        source.with_name(source.stem + ".test.ts"),
    ]
    if tests_root.exists():
        rel = source.relative_to(src_root)
        candidates.append(tests_root / rel.with_suffix(".test.ts"))
    return any(c.exists() for c in candidates)


def select_files(target_repo: str | Path, n: int, src_globs: tuple[str, ...] = ("server/src/**/*.ts", "web/src/**/*.ts", "web/src/**/*.tsx")) -> list[str]:
    """Return repo-relative paths of the first n untested source files."""
    repo = Path(target_repo)
    untested: list[str] = []
    for pattern in src_globs:
        for path in sorted(repo.glob(pattern)):
            if not path.is_file() or is_test_file(path):
                continue
            src_root = repo / pattern.split("/")[0] / "src"
            if has_adjacent_test(path, src_root):
                continue
            untested.append(path.relative_to(repo).as_posix())
            if len(untested) >= n:
                return untested
    return untested


def freeze_file_set(target_repo: str | Path, out_path: str | Path, n: int = 15) -> list[str]:
    files = select_files(target_repo, n)
    Path(out_path).write_text(json.dumps({"files": files}, indent=2) + "\n")
    return files
