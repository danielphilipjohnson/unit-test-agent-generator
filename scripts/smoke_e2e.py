"""End-to-end smoke run: full pipeline with a stub adapter against the real
pinned target repo. Validates workspace isolation, allow-list guard, verify
(tsc+eslint+vitest), fix-loop, and results.csv wiring without any LLM keys.

Usage: python scripts/smoke_e2e.py [path-to-target-checkout]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness import cli
from harness.config import ModelSpec, load_experiment

TARGET = sys.argv[1] if len(sys.argv) > 1 else "/workspace/github__danielphilipjohnson__Flight-booking-agent"
FILE = "server/src/agent/airports.ts"

TEST_BODY = '''import { describe, expect, it } from "vitest";
import { resolveAirports, type AirportRowLite } from "./airports.ts";

const rows: AirportRowLite[] = [
  { iata: "LHR", name: "Heathrow", city: "London", country: "UK" },
  { iata: "JFK", name: "John F Kennedy", city: "New York", country: "US" },
];

describe("resolveAirports", () => {
  it("matches IATA code case-insensitively", () => {
    expect(resolveAirports("lhr", rows).exact.map((a) => a.iata)).toEqual(["LHR"]);
  });
  it("returns empty for a blank query", () => {
    expect(resolveAirports("   ", rows)).toEqual({ exact: [], candidates: [] });
  });
  it("falls back to substring candidates", () => {
    const r = resolveAirports("heath", rows);
    expect(r.exact).toEqual([]);
    expect(r.candidates.map((a) => a.iata)).toContain("LHR");
  });
});
'''


class StubCompletion:
    def __init__(self, text):
        self.text = text
        self.prompt_tokens = 100
        self.completion_tokens = 50
        self.latency_s = 0.01
        self.ttft_s = 0.005


class StubAdapter:
    def __init__(self, spec):
        self.spec = spec

    def complete(self, system, user, temperature):
        return StubCompletion("```ts\n" + TEST_BODY + "```")

    def cost_usd(self, p, c):
        return 0.0


_orig_sync = cli.sync_pristine


def sync_with_node_modules(ws, target_repo_local):
    _orig_sync(ws, target_repo_local)
    for nm in ("node_modules", "server/node_modules", "web/node_modules"):
        src = Path(target_repo_local) / nm
        if src.exists():
            link = ws.work / nm
            if link.exists() or link.is_symlink():
                link.unlink() if link.is_symlink() else None
            os.symlink(src, link)


def main() -> int:
    cli.get_adapter = lambda spec: StubAdapter(spec)
    cli.sync_pristine = sync_with_node_modules

    cfg = load_experiment(Path(__file__).resolve().parent.parent / "configs" / "pilot.example.json")
    cfg = type(cfg)(**{**cfg.__dict__, "file_set": [FILE], "k": 1})
    model = ModelSpec("stub", "openai", "stub-1", 0.0, 0.0)

    scratch = tempfile.mkdtemp(prefix="miniduolingo-smoke-")
    results = Path(scratch) / "results.csv"
    row = cli.run_one(cfg, model, FILE, TARGET, results, scratch)
    print(json.dumps({k: row[k] for k in ("file", "compile_pass", "lint_pass", "tests_pass", "accepted", "failure_category", "fix_depth")}, indent=2))
    if row["accepted"] != "true":
        print("SMOKE FAILED")
        return 1
    print("SMOKE OK — pipeline green end to end, row written to results.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
