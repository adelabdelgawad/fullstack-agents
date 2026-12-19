#!/usr/bin/env python3
"""Write the last fenced JSON result of an implementer transcript to the run's result file."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from result_fence import parse


def main(log_path: str, out_path: str) -> int:
    with open(log_path, encoding="utf-8", errors="replace") as handle:
        result = parse(handle.read())
    if result is None:
        print("no fenced JSON result matching the result schema in the transcript", file=sys.stderr)
        return 1
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
