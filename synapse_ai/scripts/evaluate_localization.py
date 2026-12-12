#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from synapse_ai.evaluation.localization_eval import evaluate_cases


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate filename baseline versus Synapse bug localization."
    )
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("localization_evaluation.json"))
    args = parser.parse_args()

    payload = json.loads(args.benchmark.read_text(encoding="utf-8"))
    cases = payload.get("cases", payload) if isinstance(payload, dict) else payload
    if not isinstance(cases, list):
        raise ValueError("Benchmark must contain a list of cases or a {\"cases\": [...]} object.")

    result = evaluate_cases(cases)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"Saved evaluation: {args.out.resolve(strict=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
