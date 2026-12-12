from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
from typing import Any

from synapse_ai.bug_localization.localizer import localize_bug


def _tokens(text: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_./-]*", text)
        if len(token) > 1
    }


def _keyword_baseline(bug_report: str, graph: dict[str, Any]) -> list[str]:
    """Rank files using only filename/path token overlap, without graph evidence."""
    report_tokens = _tokens(bug_report)
    ranked: list[tuple[int, str]] = []
    for node in graph.get("nodes", []):
        if not isinstance(node, dict) or node.get("type") != "file":
            continue
        file_id = node.get("id")
        if not isinstance(file_id, str):
            continue
        file_tokens = _tokens(file_id) | {Path(file_id).stem.lower()}
        ranked.append((len(report_tokens & file_tokens), file_id))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]))
    return [file_id for score, file_id in ranked if score > 0] + [
        file_id for score, file_id in ranked if score == 0
    ]


def _case_metrics(ranked: list[str], expected: set[str]) -> dict[str, Any]:
    first_rank: int | None = None
    for index, file_path in enumerate(ranked, start=1):
        if file_path in expected:
            first_rank = index
            break
    return {
        "top_1": first_rank is not None and first_rank <= 1,
        "top_5": first_rank is not None and first_rank <= 5,
        "first_relevant_rank": first_rank,
        "reciprocal_rank": 0.0 if first_rank is None else 1.0 / first_rank,
    }


def _aggregate(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(case_results)
    if count == 0:
        return {
            "cases": 0,
            "top_1_accuracy": 0.0,
            "top_5_accuracy": 0.0,
            "mean_reciprocal_rank": 0.0,
        }
    return {
        "cases": count,
        "top_1_accuracy": round(sum(item["top_1"] for item in case_results) / count, 4),
        "top_5_accuracy": round(sum(item["top_5"] for item in case_results) / count, 4),
        "mean_reciprocal_rank": round(
            sum(item["reciprocal_rank"] for item in case_results) / count,
            4,
        ),
    }


def evaluate_cases(
    cases: list[dict[str, Any]],
    *,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Evaluate Synapse localization against a filename-only baseline.

    Each case must contain ``id``, ``bug_report``, ``graph``, and
    ``expected_files``. Expected files are repository-relative paths.
    """
    baseline_results: list[dict[str, Any]] = []
    synapse_results: list[dict[str, Any]] = []
    per_case: list[dict[str, Any]] = []

    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            continue
        bug_report = str(case.get("bug_report", ""))
        graph = case.get("graph", {})
        expected = {
            str(path) for path in case.get("expected_files", []) if isinstance(path, str)
        }
        if not isinstance(graph, dict) or not expected:
            continue

        baseline_ranked = _keyword_baseline(bug_report, graph)
        synapse_ranked = [
            str(item["file_path"])
            for item in localize_bug(bug_report, graph, repo_root=repo_root)
        ]
        baseline_metrics = _case_metrics(baseline_ranked, expected)
        synapse_metrics = _case_metrics(synapse_ranked, expected)
        case_result = {
            "id": str(case.get("id", f"case-{index}")),
            "expected_files": sorted(expected),
            "baseline": {"ranked_files": baseline_ranked, **baseline_metrics},
            "synapse": {"ranked_files": synapse_ranked, **synapse_metrics},
        }
        per_case.append(case_result)
        baseline_results.append(baseline_metrics)
        synapse_results.append(synapse_metrics)

    baseline_summary = _aggregate(baseline_results)
    synapse_summary = _aggregate(synapse_results)
    return {
        "evaluation": "dependency-aware-bug-localization",
        "baseline": {"name": "filename-token-overlap", **baseline_summary},
        "synapse": {"name": "dependency-aware-localizer", **synapse_summary},
        "improvement": {
            "top_1_accuracy": round(
                synapse_summary["top_1_accuracy"] - baseline_summary["top_1_accuracy"],
                4,
            ),
            "top_5_accuracy": round(
                synapse_summary["top_5_accuracy"] - baseline_summary["top_5_accuracy"],
                4,
            ),
            "mean_reciprocal_rank": round(
                synapse_summary["mean_reciprocal_rank"]
                - baseline_summary["mean_reciprocal_rank"],
                4,
            ),
        },
        "per_case": per_case,
    }
