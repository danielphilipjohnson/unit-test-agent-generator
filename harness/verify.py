"""Isolated verification runner: tsc + eslint + vitest, all mechanical (T07)."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class VerifyResult:
    compile_pass: bool
    lint_pass: bool
    tests_pass: bool
    error_log: str = ""
    details: dict = field(default_factory=dict)

    @property
    def green(self) -> bool:
        return self.compile_pass and self.lint_pass and self.tests_pass


def _run(cmd: list[str], cwd: Path, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def verify_workspace(repo: str | Path, retry_cap: int = 2) -> VerifyResult:
    """Run tsc, eslint, vitest in the scratch workspace. Flaky runs are retried
    up to retry_cap times; persistent failure is categorized, not retried away."""
    repo = Path(repo)
    log_parts: list[str] = []

    tsc = _run(["npm", "run", "typecheck"], repo)
    compile_pass = tsc.returncode == 0
    log_parts.append("== tsc ==\n" + (tsc.stdout + tsc.stderr)[-4000:])

    lint = _run(["npm", "run", "lint"], repo)
    lint_pass = lint.returncode == 0
    log_parts.append("== eslint ==\n" + (lint.stdout + lint.stderr)[-4000:])

    tests_pass = False
    attempts = 0
    while attempts <= retry_cap:
        attempts += 1
        vitest = _run(["npm", "run", "test:vitest"], repo, timeout=600)
        if vitest.returncode == 0:
            tests_pass = True
            break
        log_parts.append(f"== vitest (attempt {attempts}) ==\n" + (vitest.stdout + vitest.stderr)[-4000:])
    if not tests_pass:
        log_parts.append("== vitest == all attempts failed ==")

    return VerifyResult(
        compile_pass=compile_pass,
        lint_pass=lint_pass,
        tests_pass=tests_pass,
        error_log="\n".join(log_parts)[-16000:],
        details={"verify_attempts": attempts},
    )


def mutation_score(repo: str | Path, test_file: str) -> dict:
    """Run Stryker for one accepted suite (T11). Returns killed/survived/inconclusive.

    Stryker is driven through the server workspace's stryker.config.json.
    Requires @stryker-js/core installed in the target environment.
    """
    repo = Path(repo)
    proc = subprocess.run(
        ["npm", "run", "mutation", "--", "--mutate", test_file],
        cwd=repo / "server",
        capture_output=True,
        text=True,
        timeout=3600,
    )
    report = repo / "server" / "reports" / "mutation" / "mutation.json"
    if report.exists():
        data = json.loads(report.read_text())
        files = data.get("files", {})
        agg = {"killed": 0, "survived": 0, "inconclusive": 0, "total": 0}
        for f in files.values():
            for m in f.get("mutants", []):
                agg["total"] += 1
                status = m.get("status", "").lower()
                if status == "killed":
                    agg["killed"] += 1
                elif status == "survived":
                    agg["survived"] += 1
                else:
                    agg["inconclusive"] += 1
        agg["score"] = round(agg["killed"] / agg["total"], 4) if agg["total"] else 0.0
        return agg
    return {
        "killed": 0,
        "survived": 0,
        "inconclusive": 0,
        "total": 0,
        "score": 0.0,
        "error": (proc.stdout + proc.stderr)[-2000:],
    }
