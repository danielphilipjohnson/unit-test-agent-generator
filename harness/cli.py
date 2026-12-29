"""End-to-end experiment runner: select -> generate -> verify -> fix-loop -> judge -> report."""
from __future__ import annotations

import argparse
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .adapters import get_adapter
from .config import append_result, load_experiment
from .fixloop import run_fix_loop
from .generate import test_path_for
from .judge import judge_suite
from .verify import mutation_score, verify_workspace
from .workspace import GovernanceViolation, enforce_allowlist, make_workspace, sync_pristine


def run_one(cfg, model, file: str, target_repo_local: str | Path, results_csv: str | Path, scratch_base: str | Path) -> dict:
    adapter = get_adapter(model)
    source = (Path(target_repo_local) / file).read_text()
    ws = make_workspace(scratch_base, cfg.run_id, model.name, file, attempt=0)
    sync_pristine(ws, target_repo_local)

    def verify_fn(test: str) -> object:
        test_file = ws.work / test_path_for(file)
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text(test)
        try:
            enforce_allowlist(ws)
        except GovernanceViolation as exc:
            from .verify import VerifyResult

            return VerifyResult(False, False, False, error_log=str(exc), details={"violation": exc.paths})
        return verify_workspace(ws.work, retry_cap=cfg.verify_retry_cap)

    loop = run_fix_loop(adapter, cfg, file, source, verify_fn)

    row = {
        "run_id": cfg.run_id,
        "target_revision": cfg.target_revision,
        "file": file,
        "model": model.name,
        "model_version": model.version,
        "prompt_version": cfg.prompt_version,
        "temperature": cfg.temperature,
        "k": cfg.k,
        "attempt": loop.attempts,
        "compile_pass": loop.final_verify.compile_pass if loop.final_verify else False,
        "lint_pass": loop.final_verify.lint_pass if loop.final_verify else False,
        "tests_pass": loop.final_verify.tests_pass if loop.final_verify else False,
        "fix_depth": loop.attempts,
        "failure_category": loop.failure_category,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    for i, c in enumerate(loop.completions):
        if i == 0:
            row["tokens_prompt"] = c.prompt_tokens
            row["tokens_completion"] = c.completion_tokens
            row["latency_s"] = round(c.latency_s, 3)
            row["ttft_s"] = c.ttft_s if c.ttft_s is not None else ""
        else:
            row["tokens_prompt"] = int(row.get("tokens_prompt", 0)) + c.prompt_tokens
            row["tokens_completion"] = int(row.get("tokens_completion", 0)) + c.completion_tokens
            row["latency_s"] = round(float(row.get("latency_s", 0)) + c.latency_s, 3)
    row["cost_usd"] = round(adapter.cost_usd(row["tokens_prompt"], row["tokens_completion"]), 6)

    accepted = loop.green
    if accepted:
        mut = mutation_score(ws.work, test_path_for(file))
        row["mutation_killed"] = mut.get("killed", 0)
        row["mutation_survived"] = mut.get("survived", 0)
        row["mutation_inconclusive"] = mut.get("inconclusive", 0)
        row["mutation_score"] = mut.get("score", 0.0)
        judge_adapter = get_adapter(cfg.judge)
        score, _reason = judge_suite(judge_adapter, file, source, loop.final_test)
        row["judge_score"] = score
    row["accepted"] = str(accepted).lower()
    row["governance_violation"] = "false"
    append_result(results_csv, row)
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description="Mini-Duolingo harness runner")
    parser.add_argument("--config", required=True, help="path to experiment JSON")
    parser.add_argument("--target-repo", required=True, help="local pinned checkout of the target repo")
    parser.add_argument("--results", default="results/results.csv")
    parser.add_argument("--scratch", default=None, help="scratch dir for isolated workspaces")
    parser.add_argument("--files", default=None, help="comma-separated subset of files (default: pilot set)")
    args = parser.parse_args()

    cfg = load_experiment(args.config)
    scratch = args.scratch or tempfile.mkdtemp(prefix="miniduolingo-")
    files = args.files.split(",") if args.files else cfg.file_set[: cfg.pilot_files]
    started = time.monotonic()
    for model in cfg.models:
        for file in files:
            row = run_one(cfg, model, file, args.target_repo, args.results, scratch)
            print(f"[{model.name}] {file} accepted={row['accepted']} category={row['failure_category']}")
            total_cost = sum(
                float(r["cost_usd"]) for r in _read_all(args.results)
            )
            if total_cost >= cfg.budget_cap_usd:
                print(f"budget cap {cfg.budget_cap_usd} USD reached; stopping before full matrix")
                return
    print(f"done in {time.monotonic() - started:.1f}s")


def _read_all(results_csv):
    from .report import read_results

    return read_results(results_csv)


if __name__ == "__main__":
    main()
