"""Extract the last valid fenced implementer result."""
from __future__ import annotations

import json
import re

REQUIRED = {"summary": str, "files": list, "tests": list, "open_risks": list}
LIMITS = {"summary": 12000, "files": 40, "tests": 10, "open_risks": 5}
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
FENCE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)


def parse(text: str) -> dict | None:
    for candidate in reversed(FENCE.findall(ANSI.sub("", text))):
        try:
            result = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(result, dict) or not all(isinstance(result.get(k), t) for k, t in REQUIRED.items()):
            continue
        return {k: result[k][: LIMITS[k]] for k in REQUIRED}
    return None
