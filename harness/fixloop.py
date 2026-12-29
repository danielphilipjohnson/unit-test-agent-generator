"""Bounded fix-loop: feed verification errors back, retry up to K (T09)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .adapters import BaseAdapter
from .config import ExperimentConfig
from .generate import fix_test, generate_test
from .verify import VerifyResult


@dataclass
class FixLoopResult:
    green: bool
    attempts: int  # fix-loop depth: 0 means first generation was green
    final_test: str
    final_verify: VerifyResult | None = None
    completions: list = field(default_factory=list)
    failure_category: str = "none"


def categorize(verify: VerifyResult | None, green: bool, exhausted: bool) -> str:
    if green:
        return "none"
    if exhausted:
        return "budget_exhausted"
    if verify is None:
        return "compile_failure"
    if not verify.compile_pass:
        return "compile_failure"
    if not verify.lint_pass:
        return "lint_failure"
    return "test_failure"


def run_fix_loop(
    adapter: BaseAdapter,
    cfg: ExperimentConfig,
    file: str,
    source: str,
    verify_fn,
) -> FixLoopResult:
    test, completion = generate_test(adapter, cfg, file, source)
    completions = [completion]
    verify = verify_fn(test)
    depth = 0
    stalled = False
    while not verify.green and depth < cfg.k and not stalled:
        depth += 1
        previous = test
        test, completion = fix_test(adapter, cfg, file, test, verify.error_log)
        completions.append(completion)
        if test == previous:
            stalled = True
        verify = verify_fn(test)
    green = verify.green
    return FixLoopResult(
        green=green,
        attempts=depth,
        final_test=test,
        final_verify=verify,
        completions=completions,
        failure_category="budget_exhausted" if stalled and not green else categorize(verify, green, exhausted=not green),
    )
