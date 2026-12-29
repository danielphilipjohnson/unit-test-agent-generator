# Mini-Duolingo: unit-test generation agent

Small-scale reproduction of the Duolingo test-generation pipeline
(select → generate → verify → fix-loop → judge → report) over the
[Flight Booking Agent](https://github.com/danielphilipjohnson/Flight-booking-agent)
repo, used as a model-evaluation harness: which LLM generates the best
unit tests, and what does "best" mean?

Spec: Notion page "Mini-Duolingo unit-test generation agent" (Career / AI
Engineer Hub / Course Notes / Core Track).

## Layout

```
harness/
  config.py     experiment config + results.csv schema (T04)
  workspace.py  isolated scratch workspaces + no-production-edit guard (T03)
  select.py     untested-file selector, freezes the golden file set (T05)
  adapters.py   pinned model adapters: anthropic / openai / ollama (T06)
  generate.py   prompts + code-block extraction
  verify.py     tsc + eslint + vitest runner, retry-capped; Stryker mutation (T07/T11)
  fixloop.py    bounded fix-loop, K = 3 default (T09)
  judge.py      fixed independent judge, never a candidate (T12)
  report.py     failure taxonomy aggregation + leaderboard (T13/T16)
  cli.py        end-to-end runner
configs/
  experiment.schema.json   config schema (T04)
  pilot.example.json       pinned experiment config (models, judge, budget)
  fileset.json             frozen 15-file golden set (T05)
tests/          pytest suite for the harness itself
```

## Safety boundary (T03)

Each (model, file, attempt) runs in its own scratch copy of the pinned
target revision. Generated output may create/modify only new `*.test.ts(x)`
files and approved test helpers; any other diff invalidates the attempt as
a governance failure. API keys come from env (`ANTHROPIC_API_KEY`,
`OPENAI_API_KEY`); Ollama runs local via `OLLAMA_HOST`.

## Usage

```bash
pip install -r requirements.txt
python -m pytest tests/ -q                       # harness self-tests

# freeze the file set from a pinned checkout of the target repo
python -c "from harness.select import freeze_file_set; freeze_file_set('<target checkout>', 'configs/fileset.json', 15)"

# run the pilot (5 files x models), then the full matrix (15 files)
python -m harness.cli --config configs/pilot.example.json \
  --target-repo <pinned checkout of Flight-booking-agent> \
  --results results/results.csv
```

Target repo baseline (T01): Vitest (`npm run test:vitest`), ESLint
(`npm run lint`), and Stryker (`npm run mutation`, config in
`server/stryker.config.json`) were added alongside the existing tsx/node:test
harnesses, which are unchanged. Pinned target revision:
`19805c2cf9fcf3c7170ad72b647dbb1578d336e9` (branch `vibe/test-baseline-67d199`, PR #72).

Note: `@stryker-js/core` could not be installed from the sandbox registry
mirror used during development; install it in the target environment with
`npm install -w server -D @stryker-js/core` before running mutation scoring.
