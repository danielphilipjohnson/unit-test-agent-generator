"""Prompt building and test generation (T06)."""
from __future__ import annotations

import re
from pathlib import Path

from .adapters import BaseAdapter
from .config import ExperimentConfig

PROMPT_VERSION = "v1"

SYSTEM_PROMPT = """You are a unit-test generation agent. You write Vitest test files for an
existing TypeScript repository. Rules:
- Write ONLY new test files. Never modify production code or existing tests.
- Import from the source file under test using its relative path with .ts extension.
- Tests must assert real behavior, not tautologies. Never mock away the logic under test.
- Output exactly one fenced code block containing the full test file, and nothing else.
"""

USER_TEMPLATE = """Target repo: {repo}
File under test: {file}

Source code:
```ts
{source}
```

Write a Vitest test file for this module. Suggested test file path: {test_path}
"""

FIX_TEMPLATE = """Your previous test file failed verification. Fix it without touching production code.

Previous test file:
```ts
{previous}
```

Verification errors:
```
{errors}
```

Output exactly one fenced code block with the corrected full test file.
"""


def test_path_for(file: str) -> str:
    p = Path(file)
    return str(p.with_suffix(".test.ts"))


def build_user_prompt(cfg: ExperimentConfig, file: str, source: str) -> str:
    return USER_TEMPLATE.format(
        repo=cfg.target_repo, file=file, source=source, test_path=test_path_for(file)
    )


def build_fix_prompt(file: str, previous: str, errors: str) -> str:
    return FIX_TEMPLATE.format(previous=previous, errors=errors)


def extract_code_block(text: str) -> str:
    """Pull the first fenced code block out of a model response."""
    m = re.search(r"```(?:ts|typescript)?\s*\n(.*?)```", text, re.DOTALL)
    if not m:
        raise ValueError("model output contained no fenced code block")
    return m.group(1).strip() + "\n"


def generate_test(
    adapter: BaseAdapter, cfg: ExperimentConfig, file: str, source: str
) -> tuple[str, object]:
    user = build_user_prompt(cfg, file, source)
    completion = adapter.complete(SYSTEM_PROMPT, user, cfg.temperature)
    return extract_code_block(completion.text), completion


def fix_test(adapter: BaseAdapter, cfg: ExperimentConfig, file: str, previous: str, errors: str) -> tuple[str, object]:
    user = build_fix_prompt(file, previous, errors)
    completion = adapter.complete(SYSTEM_PROMPT, user, cfg.temperature)
    return extract_code_block(completion.text), completion
