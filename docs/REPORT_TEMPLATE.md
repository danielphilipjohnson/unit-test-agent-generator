# Mini-Duolingo report (T16 template)

## 1. Architecture write-up

What we copied from Duolingo's pipeline, what we simplified, and where
Temporal would matter at scale (crash recovery, long-running retries) —
not needed at this scale.

## 2. Checklist (before) → leaderboard (after)

Per-model table over accepted suites:

| Model | Accepted suites | Mean mutation score | Mean judge score | Mean fix depth | Total cost (USD) | Latency |
| --- | --- | --- | --- | --- | --- | --- |

Headline metric: **mutation score** (Stryker killed / total mutants) on
mechanically green, judge-accepted suites.

## 3. Failure-mode distribution per model

Counts per category: hallucinated_api, mocked_away_logic, vacuous_assertion,
lint_failure, compile_failure, test_failure, flaky,
wrong_behavior_assumption, governance_violation, budget_exhausted.

## 4. Cost-effectiveness

Cost per accepted, mutation-killing test. Local Ollama compute reported
separately — never presented as free.

## 5. Benchmark limits (Week 4 tie-in)

Coding-benchmark rank vs unit-test-generation rank; what the harness
can and cannot conclude at 15 files × 3 models.

## 6. Reproducibility statement (T15)

Pinned target revision, file set, prompt version, model versions, and
experiment config retained with every result; judge drift-check outcome.
