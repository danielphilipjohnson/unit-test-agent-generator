"""Experiment configuration loading, validation, and the results schema (T04)."""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

RESULTS_CSV_COLUMNS = [
    "run_id",
    "target_revision",
    "file",
    "model",
    "model_version",
    "prompt_version",
    "temperature",
    "k",
    "attempt",
    "compile_pass",
    "lint_pass",
    "tests_pass",
    "mutation_killed",
    "mutation_survived",
    "mutation_inconclusive",
    "mutation_score",
    "judge_score",
    "fix_depth",
    "tokens_prompt",
    "tokens_completion",
    "cost_usd",
    "latency_s",
    "ttft_s",
    "failure_category",
    "accepted",
    "governance_violation",
    "timestamp",
]

FAILURE_CATEGORIES = [
    "none",
    "hallucinated_api",
    "mocked_away_logic",
    "vacuous_assertion",
    "lint_failure",
    "compile_failure",
    "test_failure",
    "flaky",
    "wrong_behavior_assumption",
    "governance_violation",
    "budget_exhausted",
]


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str  # "anthropic" | "openai" | "ollama"
    version: str
    price_per_1k_prompt_usd: float
    price_per_1k_completion_usd: float


@dataclass(frozen=True)
class ExperimentConfig:
    run_id: str
    target_repo: str
    target_revision: str
    file_set: list[str]
    models: list[ModelSpec]
    judge: ModelSpec
    prompt_version: str
    k: int = 3
    temperature: float = 0.2
    pilot_files: int = 5
    golden_files: int = 15
    budget_cap_usd: float = 25.0
    verify_retry_cap: int = 2
    raw: dict[str, Any] = field(default_factory=dict)


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ConfigError(msg)


def load_experiment(path: str | Path) -> ExperimentConfig:
    data = json.loads(Path(path).read_text())
    _require(isinstance(data, dict), "experiment config must be a JSON object")
    for key in ("run_id", "target_repo", "target_revision", "file_set", "models", "judge"):
        _require(key in data, f"missing required key: {key}")

    models = []
    for m in data["models"]:
        models.append(
            ModelSpec(
                name=m["name"],
                provider=m["provider"],
                version=m.get("version", "unpinned"),
                price_per_1k_prompt_usd=float(m.get("price_per_1k_prompt_usd", 0.0)),
                price_per_1k_completion_usd=float(m.get("price_per_1k_completion_usd", 0.0)),
            )
        )
    j = data["judge"]
    judge = ModelSpec(
        name=j["name"],
        provider=j["provider"],
        version=j.get("version", "unpinned"),
        price_per_1k_prompt_usd=float(j.get("price_per_1k_prompt_usd", 0.0)),
        price_per_1k_completion_usd=float(j.get("price_per_1k_completion_usd", 0.0)),
    )
    _require(
        judge.name not in {m.name for m in models},
        "judge must not be one of the candidate models (judge != candidate)",
    )
    _require(data["file_set"], "file_set must be non-empty")
    _require(int(data.get("k", 3)) >= 0, "k must be >= 0")
    return ExperimentConfig(
        run_id=data["run_id"],
        target_repo=data["target_repo"],
        target_revision=data["target_revision"],
        file_set=list(data["file_set"]),
        models=models,
        judge=judge,
        prompt_version=data.get("prompt_version", "v1"),
        k=int(data.get("k", 3)),
        temperature=float(data.get("temperature", 0.2)),
        pilot_files=int(data.get("pilot_files", 5)),
        golden_files=int(data.get("golden_files", 15)),
        budget_cap_usd=float(data.get("budget_cap_usd", 25.0)),
        verify_retry_cap=int(data.get("verify_retry_cap", 2)),
        raw=data,
    )


def append_result(results_csv: str | Path, row: dict[str, Any]) -> None:
    path = Path(results_csv)
    write_header = not path.exists()
    with path.open("a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=RESULTS_CSV_COLUMNS)
        if write_header:
            writer.writeheader()
        writer.writerow({col: row.get(col, "") for col in RESULTS_CSV_COLUMNS})
