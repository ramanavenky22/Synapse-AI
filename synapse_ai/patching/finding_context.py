from __future__ import annotations

from pathlib import Path
from typing import Any

from synapse_ai.patching.context import build_patch_context


def build_finding_patch_context(
    *,
    finding: dict[str, Any],
    graph: dict[str, Any],
    parsed_files: list[dict[str, Any]],
    repo_root: Path,
    functional_result: dict[str, Any] | None = None,
    runtime_result: dict[str, Any] | None = None,
    generated_test_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert an automatic finding into the existing AI patch context format."""
    file_path = finding.get("file_path")
    confidence = float(finding.get("confidence", 0.0))
    localization: list[dict[str, Any]] = []
    if isinstance(file_path, str) and file_path:
        localization.append(
            {
                "rank": 1,
                "file_path": file_path,
                "score": confidence,
                "confidence": confidence,
                "confidence_level": "high" if confidence >= 0.85 else "medium",
                "evidence": list(finding.get("evidence", [])),
            }
        )

    evidence = "\n".join(str(item) for item in finding.get("evidence", []))
    report = (
        f"Automatic Synapse finding: {finding.get('type', 'unknown')}\n"
        f"Severity: {finding.get('severity', 'unknown')}\n"
        f"File: {file_path or 'not identified'}\n"
        f"Line: {finding.get('line_no') or 'not identified'}\n"
        f"Message: {finding.get('message', '')}\n"
        f"Evidence:\n{evidence}"
    )
    context = build_patch_context(
        bug_report=report,
        localization=localization,
        graph=graph,
        parsed_files=parsed_files,
        repo_root=repo_root,
        functional_result=functional_result,
        runtime_result=runtime_result,
        generated_test_result=generated_test_result,
    )
    context["automatic_finding"] = finding
    return context
