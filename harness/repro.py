"""Reproducibility checks (T15): same revision, file set, prompt, model versions.

Compares an experiment config against the runs recorded in results.csv
and reports any drift in the pinned inputs.
"""
from __future__ import annotations

import csv
from pathlib import Path

from .config import ExperimentConfig


def check_reproducibility(cfg: ExperimentConfig, results_csv: str | Path) -> list[str]:
    problems: list[str] = []
    with Path(results_csv).open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return ["results.csv is empty — no runs recorded"]
    for r in rows:
        if r.get("target_revision") != cfg.target_revision:
            problems.append(f"revision drift: {r.get('target_revision')} != {cfg.target_revision}")
        if r.get("prompt_version") != cfg.prompt_version:
            problems.append(f"prompt drift on {r.get('file')}: {r.get('prompt_version')} != {cfg.prompt_version}")
        if r.get("k") != str(cfg.k):
            problems.append(f"K drift on {r.get('file')}: {r.get('k')} != {cfg.k}")
        if r.get("file") not in cfg.file_set:
            problems.append(f"file {r.get('file')} not in the frozen file set")
    models_in_results = {r.get("model") for r in rows}
    expected = {m.name for m in cfg.models}
    if models_in_results - expected:
        problems.append(f"unexpected models in results: {models_in_results - expected}")
    return sorted(set(problems))


def judge_drift_check(judge_scores_a: list[float], judge_scores_b: list[float]) -> float:
    """Mean absolute difference between two judge scorings of the same set."""
    if len(judge_scores_a) != len(judge_scores_b) or not judge_scores_a:
        return float("inf")
    return sum(abs(a - b) for a, b in zip(judge_scores_a, judge_scores_b)) / len(judge_scores_a)
