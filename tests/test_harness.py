import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness.config import ConfigError, append_result, load_experiment
from harness.fixloop import categorize, run_fix_loop
from harness.generate import build_user_prompt, extract_code_block
from harness.generate import test_path_for as _test_path_for
from harness.judge import judge_suite
from harness.report import failure_distribution, leaderboard
from harness.select import freeze_file_set, select_files
from harness.verify import VerifyResult
from harness.workspace import GovernanceViolation, enforce_allowlist, make_workspace, sync_pristine

REPO = Path(__file__).resolve().parent.parent


class FakeCompletion:
    def __init__(self, text="```ts\ntest('x', () => {});\n```", prompt=10, completion=5, latency=0.1):
        self.text = text
        self.prompt_tokens = prompt
        self.completion_tokens = completion
        self.latency_s = latency
        self.ttft_s = None


class FakeAdapter:
    def __init__(self, spec, outputs=None):
        self.spec = spec
        self.outputs = outputs or []
        self.calls = 0

    def complete(self, system, user, temperature):
        self.calls += 1
        text = self.outputs[min(self.calls - 1, len(self.outputs) - 1)] if self.outputs else FakeCompletion().text
        return FakeCompletion(text=text)

    def cost_usd(self, p, c):
        return 0.0


def _cfg(tmp_path):
    from harness.config import ExperimentConfig, ModelSpec

    model = ModelSpec("m", "openai", "m-1", 0.0, 0.0)
    judge = ModelSpec("j", "openai", "j-1", 0.0, 0.0)
    return ExperimentConfig(
        run_id="t", target_repo="r", target_revision="abc", file_set=["server/src/x.ts"],
        models=[model], judge=judge, prompt_version="v1", k=3,
    )


def test_extract_code_block():
    assert extract_code_block("here:\n```ts\nconst a = 1;\n```\ndone") == "const a = 1;\n"
    with pytest.raises(ValueError):
        extract_code_block("no code block")


def test_test_path_for():
    assert _test_path_for("server/src/tools/rules.ts") == "server/src/tools/rules.test.ts"


def test_prompt_contains_file_and_source():
    cfg = _cfg(None)
    p = build_user_prompt(cfg, "server/src/x.ts", "export const x = 1;")
    assert "server/src/x.ts" in p and "export const x = 1;" in p


def test_config_rejects_judge_as_candidate(tmp_path):
    bad = {
        "run_id": "x", "target_repo": "r", "target_revision": "abc",
        "file_set": ["a.ts"],
        "models": [{"name": "m", "provider": "openai", "version": "v"}],
        "judge": {"name": "m", "provider": "openai", "version": "v"},
    }
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(bad))
    with pytest.raises(ConfigError):
        load_experiment(p)


def test_config_loads_example():
    cfg = load_experiment(REPO / "configs" / "pilot.example.json")
    assert cfg.k == 3 and len(cfg.models) == 3 and cfg.judge.name == "gpt-4o"


def test_results_csv_roundtrip(tmp_path):
    out = tmp_path / "results.csv"
    append_result(out, {"model": "m", "file": "f", "accepted": "true"})
    append_result(out, {"model": "m", "file": "g", "accepted": "false"})
    from harness.report import read_results

    rows = read_results(out)
    assert len(rows) == 2 and rows[0]["model"] == "m"


def test_fixloop_stops_at_k(tmp_path):
    cfg = _cfg(tmp_path)
    distinct = [f"```ts\n// attempt {i}\ntest('x', () => {{}});\n```" for i in range(cfg.k + 1)]
    adapter = FakeAdapter(cfg.models[0], outputs=distinct)
    failing = VerifyResult(False, False, False, error_log="boom")
    loop = run_fix_loop(adapter, cfg, "server/src/x.ts", "src", lambda t: failing)
    assert not loop.green and loop.attempts == cfg.k and adapter.calls == cfg.k + 1
    assert loop.failure_category == "budget_exhausted"


def test_fixloop_green_first_try(tmp_path):
    cfg = _cfg(tmp_path)
    adapter = FakeAdapter(cfg.models[0])
    ok = VerifyResult(True, True, True)
    loop = run_fix_loop(adapter, cfg, "server/src/x.ts", "src", lambda t: ok)
    assert loop.green and loop.attempts == 0 and loop.failure_category == "none"


def test_fixloop_stalled_output_guard(tmp_path):
    cfg = _cfg(tmp_path)
    adapter = FakeAdapter(cfg.models[0])  # always returns the same output
    failing = VerifyResult(False, True, True, error_log="lint")
    loop = run_fix_loop(adapter, cfg, "server/src/x.ts", "src", lambda t: failing)
    assert not loop.green and loop.attempts == 1 and adapter.calls == 2
    assert loop.failure_category == "budget_exhausted"


def test_repro_checks(tmp_path):
    from harness.repro import check_reproducibility, judge_drift_check

    cfg = _cfg(tmp_path)
    out = tmp_path / "r.csv"
    append_result(out, {"target_revision": "abc", "prompt_version": "v1", "k": 3, "file": "server/src/x.ts", "model": "m"})
    assert check_reproducibility(cfg, out) == []
    append_result(out, {"target_revision": "different", "prompt_version": "v1", "k": 3, "file": "server/src/x.ts", "model": "m"})
    problems = check_reproducibility(cfg, out)
    assert any("revision drift" in p for p in problems)
    assert judge_drift_check([8.0, 6.0], [8.0, 4.0]) == 1.0
    assert judge_drift_check([8.0], []) == float("inf")


def test_categorize():
    assert categorize(VerifyResult(True, True, True), True, False) == "none"
    assert categorize(VerifyResult(False, False, False), False, True) == "budget_exhausted"
    assert categorize(VerifyResult(False, True, True), False, False) == "compile_failure"
    assert categorize(VerifyResult(True, False, True), False, False) == "lint_failure"
    assert categorize(VerifyResult(True, True, False), False, False) == "test_failure"


def test_allowlist_guard(tmp_path):
    fake_target = tmp_path / "target"
    (fake_target / "src").mkdir(parents=True)
    (fake_target / "src" / "prod.ts").write_text("export const p = 1;")
    ws = make_workspace(tmp_path, "r", "m", "f.ts", 0)
    sync_pristine(ws, fake_target)
    enforce_allowlist(ws)  # no changes -> ok
    (ws.work / "src" / "prod.ts").write_text("tampered")
    with pytest.raises(GovernanceViolation):
        enforce_allowlist(ws)
    sync_pristine(ws, fake_target)
    (ws.work / "src" / "prod.test.ts").write_text("test")
    enforce_allowlist(ws)  # new test file is allowed


def test_sync_pristine_symlinks_node_modules(tmp_path):
    fake_target = tmp_path / "target"
    (fake_target / "src").mkdir(parents=True)
    (fake_target / "src" / "prod.ts").write_text("export const p = 1;")
    (fake_target / "node_modules" / ".bin").mkdir(parents=True)
    (fake_target / "node_modules" / ".bin" / "tsc").write_text("x")
    ws = make_workspace(tmp_path, "r", "m", "f.ts", 0)
    sync_pristine(ws, fake_target)
    assert (ws.work / "node_modules").is_symlink()
    assert not (ws.pristine / "node_modules").exists()
    enforce_allowlist(ws)
    (ws.work / "src" / "prod.test.ts").write_text("test")
    enforce_allowlist(ws)


def test_selector_finds_untested(tmp_path):
    repo = tmp_path / "repo"
    (repo / "server/src").mkdir(parents=True)
    (repo / "server/src/a.ts").write_text("export const a = 1;")
    (repo / "server/src/b.ts").write_text("export const b = 1;")
    (repo / "server/src/b.test.ts").write_text("test")
    files = select_files(repo, 10)
    assert files == ["server/src/a.ts"]
    frozen = freeze_file_set(repo, tmp_path / "fileset.json", 10)
    assert frozen == ["server/src/a.ts"]
    assert json.loads((tmp_path / "fileset.json").read_text())["files"] == frozen


def test_leaderboard_and_taxonomy():
    rows = [
        {"model": "m1", "accepted": "true", "mutation_score": "0.8", "cost_usd": "0.01", "fix_depth": "1", "judge_score": "9"},
        {"model": "m1", "accepted": "true", "mutation_score": "0.6", "cost_usd": "0.02", "fix_depth": "2", "judge_score": "7"},
        {"model": "m1", "accepted": "false", "failure_category": "lint_failure", "mutation_score": "", "cost_usd": "", "fix_depth": "3", "judge_score": ""},
        {"model": "m2", "accepted": "true", "mutation_score": "0.9", "cost_usd": "0.05", "fix_depth": "0", "judge_score": "8"},
    ]
    board = leaderboard(rows)
    assert board[0]["model"] == "m2" and board[0]["mean_mutation_score"] == 0.9
    assert board[1]["mean_mutation_score"] == 0.7
    dist = failure_distribution(rows)
    assert dist["m1"]["lint_failure"] == 1


def test_judge_parses_score():
    class J(FakeAdapter):
        def complete(self, system, user, temperature):
            return FakeCompletion(text='{"score": 8, "reason": "solid"}')

    from harness.config import ModelSpec

    score, reason = judge_suite(J(ModelSpec("j", "openai", "v", 0, 0)), "f.ts", "src", "test")
    assert score == 8.0 and reason == "solid"
