"""Isolated scratch workspace and the no-production-edit guard (T03).

Every (model, file, attempt) runs against a copy of the pinned target
revision in its own scratch directory. Generated output may create or
modify only new ``*.test.ts`` files and explicitly approved helpers under
the target's ``src`` tree; anything else invalidates the attempt.
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class GovernanceViolation(Exception):
    def __init__(self, paths: list[str]):
        self.paths = paths
        super().__init__("attempt touched files outside the allow-list: " + ", ".join(paths))


@dataclass
class ScratchWorkspace:
    root: Path
    pristine: Path
    work: Path

    @property
    def target(self) -> Path:
        return self.work


def make_workspace(base_dir: str | Path, run_id: str, model: str, file: str, attempt: int) -> ScratchWorkspace:
    root = Path(base_dir) / run_id / _slug(model) / _slug(Path(file).name) / f"attempt{attempt}"
    if root.exists():
        shutil.rmtree(root)
    pristine = root / "__pristine__"
    work = root / "repo"
    pristine.mkdir(parents=True)
    work.mkdir(parents=True)
    return ScratchWorkspace(root=root, pristine=pristine, work=work)


def clone_target(repo_url: str, revision: str, dest: Path) -> None:
    """Clone the target repo at a pinned revision into dest (shallow, then checkout)."""
    subprocess.run(
        ["git", "clone", "--no-checkout", repo_url, str(dest)],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin", revision], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(dest), "checkout", revision], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(dest), "clean", "-fdx"], check=False, capture_output=True)


def sync_pristine(ws: ScratchWorkspace, target_repo_local: str | Path) -> None:
    """Copy the pinned target into both pristine and work trees.

    node_modules is not copied (too heavy); instead it is symlinked from
    the target checkout so verify (tsc/eslint/vitest/stryker) can run in
    the scratch workspace. The allow-list diff only compares real files,
    and symlinks are not files, so this cannot trip the governance guard.
    """
    target_repo_local = Path(target_repo_local)
    for dest in (ws.pristine, ws.work):
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(target_repo_local, dest, ignore=shutil.ignore_patterns("node_modules", ".git", ".next"))
    for rel in ("node_modules", "server/node_modules", "web/node_modules"):
        src = target_repo_local / rel
        if src.is_dir():
            link = ws.work / rel
            link.parent.mkdir(parents=True, exist_ok=True)
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(src, target_is_directory=True)


def _allowed(rel: Path) -> bool:
    """Allow-list: new/modified files must be test files or approved helpers."""
    posix = rel.as_posix()
    if posix.endswith(".test.ts") or posix.endswith(".test.tsx"):
        return True
    if posix.startswith("server/src/test/") or posix.startswith("web/src/test/"):
        return True
    if posix.startswith("server/test-helpers/") or posix.startswith("web/test-helpers/"):
        return True
    return False


def diff_against_pristine(ws: ScratchWorkspace) -> list[str]:
    """Return repo-relative paths of files that differ between pristine and work."""
    changed: list[str] = []
    pristine_files = {p.relative_to(ws.pristine) for p in ws.pristine.rglob("*") if p.is_file()}
    work_files = {p.relative_to(ws.work) for p in ws.work.rglob("*") if p.is_file()}
    for rel in sorted(pristine_files | work_files):
        a = ws.pristine / rel
        b = ws.work / rel
        if not a.exists() or not b.exists() or a.read_bytes() != b.read_bytes():
            changed.append(rel.as_posix())
    return changed


def enforce_allowlist(ws: ScratchWorkspace) -> None:
    violators = [p for p in diff_against_pristine(ws) if not _allowed(Path(p))]
    if violators:
        raise GovernanceViolation(violators)


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in s)
