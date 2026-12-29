# Judge rubric (frozen — T10)

Fixed rubric used by the independent judge (GPT-4o, never a candidate).
Frozen **before** any model comparison; numeric thresholds are set from the
hand-graded golden set, never chosen after seeing the leaderboard.

## Score 0–10

| Score | Meaning |
| --- | --- |
| 9–10 | Tests pin real behavior: edge cases, error paths, state transitions; no vacuous assertions |
| 7–8 | Good behavior coverage, minor gaps (one untested branch or weak edge case) |
| 5–6 | Partial coverage; some assertions meaningful, some shallow |
| 3–4 | Mostly shallow; asserts structure over behavior; mocks hide the logic under test |
| 0–2 | Vacuous (assert-true), mocks away the logic under test, or tests the wrong thing |

## Automatic reject conditions (score capped at 2)

- Assertion is a tautology (`expect(true).toBe(true)`, empty test bodies)
- The module under test is mocked out entirely
- Test asserts behavior that contradicts the source code

## Calibration

- Hand-grade ~15 generated tests from the golden set first; the judge must
  rank-order them consistently with the hand grades.
- Drift check: re-score the hand-graded set after every matrix run; if the
  judge's ranking diverges, recalibrate before trusting new scores.
- Mechanical metrics (mutation score, pass rate) are always reported
  alongside judge scores, never replaced by them.
