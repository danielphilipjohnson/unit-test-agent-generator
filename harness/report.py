"""results.csv writing, failure taxonomy aggregation, leaderboard (T13/T16)."""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

from .config import RESULTS_CSV_COLUMNS


def read_results(results_csv: str | Path) -> list[dict]:
    with Path(results_csv).open(newline="") as fh:
        return list(csv.DictReader(fh))


def failure_distribution(rows: list[dict]) -> dict[str, dict[str, int]]:
    dist: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.get("accepted") != "true":
            dist[r.get("model", "?")][r.get("failure_category", "none")] += 1
    return {m: dict(c) for m, c in dist.items()}


def leaderboard(rows: list[dict]) -> list[dict]:
    """One row per model over accepted suites; headline metric = mutation score."""
    per_model: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("accepted") == "true":
            per_model[r["model"]].append(r)
    board = []
    for model, rs in per_model.items():
        scores = [float(r["mutation_score"]) for r in rs if r.get("mutation_score")]
        costs = [float(r["cost_usd"]) for r in rs if r.get("cost_usd")]
        depths = [int(r["fix_depth"]) for r in rs if r.get("fix_depth")]
        judges = [float(r["judge_score"]) for r in rs if r.get("judge_score")]
        board.append(
            {
                "model": model,
                "accepted_suites": len(rs),
                "mean_mutation_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
                "mean_judge_score": round(sum(judges) / len(judges), 3) if judges else 0.0,
                "mean_fix_depth": round(sum(depths) / len(depths), 3) if depths else 0.0,
                "total_cost_usd": round(sum(costs), 4),
            }
        )
    board.sort(key=lambda r: r["mean_mutation_score"], reverse=True)
    return board


def write_leaderboard_csv(board: list[dict], out_path: str | Path) -> None:
    if not board:
        return
    with Path(out_path).open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(board[0].keys()))
        writer.writeheader()
        writer.writerows(board)
