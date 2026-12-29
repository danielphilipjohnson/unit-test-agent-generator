"""Independent LLM judge with a fixed rubric (T10/T12).

The judge is never a candidate model. Scoring is calibrated against human
hand-grades (rubric frozen in T10); scores are reported alongside, never
instead of, mechanical metrics.
"""
from __future__ import annotations

import json
import re

from .adapters import BaseAdapter

JUDGE_SYSTEM = """You are an impartial judge scoring generated unit tests. Score the test
suite 0-10 on behavior coverage and meaningfulness. Reject vacuous
assertions and tests that mock away the logic under test. Output ONLY a
JSON object: {"score": number, "reason": string}.
"""

JUDGE_USER = """File under test: {file}

Source:
```ts
{source}
```

Generated test suite:
```ts
{test}
```
"""


def judge_suite(adapter: BaseAdapter, file: str, source: str, test: str) -> tuple[float, str]:
    user = JUDGE_USER.format(file=file, source=source, test=test)
    completion = adapter.complete(JUDGE_SYSTEM, user, temperature=0.0)
    m = re.search(r"\{.*\}", completion.text, re.DOTALL)
    if not m:
        return 0.0, "unparseable judge output"
    try:
        data = json.loads(m.group(0))
        return float(data.get("score", 0.0)), str(data.get("reason", ""))
    except (ValueError, AttributeError):
        return 0.0, "unparseable judge output"
