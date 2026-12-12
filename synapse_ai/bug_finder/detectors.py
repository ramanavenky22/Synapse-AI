from __future__ import annotations

from collections import defaultdict
from typing import Any


def _finding(
    *,
    finding_type: str,
    severity: str,
    confidence: float,
    file_path: str | None,
    message: str,
    evidence: list[str],
    line_no: int | None = None,
) -> dict[str, Any]:
    return {
        "type": finding_type,
        "severity": severity,
        "confidence": confidence,
        "file_path": file_path,
        "line_no": line_no,
        "message": message,
        "evidence": evidence,
    }


def _parse_error_findings(parsed_files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for parsed in parsed_files:
        if not isinstance(parsed, dict):
            continue
        errors = parsed.get("parse_errors", [])
        if not isinstance(errors, list):
            continue
        for error in errors:
            findings.append(
                _finding(
                    finding_type="parse_error",
                    severity="high",
                    confidence=0.99,
                    file_path=parsed.get("file_path"),
                    message="Source file could not be parsed.",
                    evidence=[str(error)],
                )
            )
    return findings


def _unresolved_import_findings(
    manifest: dict[str, Any], dependencies: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    source_paths = {
        str(item.get("original_path"))
        for item in manifest.get("source_files", [])
        if isinstance(item, dict) and item.get("original_path")
    }
    findings: list[dict[str, Any]] = []
    for dependency in dependencies:
        if not isinstance(dependency, dict) or not dependency.get("is_external"):
            continue
        module = str(dependency.get("import_module") or "")
        looks_internal = (
            module.startswith(".")
            or module.startswith("/")
            or "/" in module
            or any(path.startswith(module.replace(".", "/")) for path in source_paths)
        )
        if not looks_internal:
            continue
        findings.append(
            _finding(
                finding_type="unresolved_internal_import",
                severity="high",
                confidence=0.92,
                file_path=dependency.get("source_file"),
                line_no=dependency.get("line_no"),
                message=f"Internal import could not be resolved: {module}",
                evidence=[
                    f"Import module: {module}",
                    f"Resolution status: {dependency.get('resolution_status')}",
                ],
            )
        )
    return findings


def _unresolved_symbol_findings(graph: dict[str, Any]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict) or edge.get("type") != "calls_unresolved":
            continue
        target = str(edge.get("target", "symbol::unknown"))
        symbol = target.removeprefix("symbol::")
        source = str(edge.get("source", ""))
        file_path = source.split("::", 1)[0]
        findings.append(
            _finding(
                finding_type="unresolved_symbol",
                severity="medium",
                confidence=0.78,
                file_path=file_path or None,
                line_no=edge.get("line_no"),
                message=f"Call target could not be matched to a definition: {symbol}",
                evidence=[
                    f"Caller: {source}",
                    f"Target node: {target}",
                ],
            )
        )
    return findings


def _file_import_edges(graph: dict[str, Any]) -> dict[str, set[str]]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict) or edge.get("type") != "imports":
            continue
        source, target = edge.get("source"), edge.get("target")
        if isinstance(source, str) and isinstance(target, str):
            adjacency[source].add(target)
    return adjacency


def _cycle_findings(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Find simple directed cycles in the file import graph."""
    adjacency = _file_import_edges(graph)
    findings: list[dict[str, Any]] = []
    seen_cycles: set[tuple[str, ...]] = set()

    def visit(start: str, current: str, path: list[str], active: set[str]) -> None:
        for neighbor in sorted(adjacency.get(current, set())):
            if neighbor == start and len(path) > 1:
                cycle = path[:]
                rotations = [tuple(cycle[i:] + cycle[:i]) for i in range(len(cycle))]
                canonical = min(rotations)
                if canonical in seen_cycles:
                    continue
                seen_cycles.add(canonical)
                findings.append(
                    _finding(
                        finding_type="circular_dependency",
                        severity="medium",
                        confidence=0.9,
                        file_path=canonical[0],
                        message="Circular file dependency detected.",
                        evidence=[" → ".join((*canonical, canonical[0]))],
                    )
                )
            elif neighbor not in active and len(path) < len(adjacency) + 1:
                visit(start, neighbor, [*path, neighbor], active | {neighbor})

    for start in sorted(adjacency):
        visit(start, start, [start], {start})
    return findings


def find_automatic_bugs(
    *,
    manifest: dict[str, Any],
    parsed_files: list[dict[str, Any]],
    dependencies: list[dict[str, Any]],
    graph: dict[str, Any],
) -> list[dict[str, Any]]:
    """Run deterministic, evidence-backed bug detectors over analysis outputs."""
    findings = [
        *_parse_error_findings(parsed_files),
        *_unresolved_import_findings(manifest, dependencies),
        *_unresolved_symbol_findings(graph),
        *_cycle_findings(graph),
    ]
    severity_order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(
        key=lambda item: (
            severity_order.get(str(item.get("severity")), 3),
            -float(item.get("confidence", 0)),
            str(item.get("file_path") or ""),
            str(item.get("type") or ""),
        )
    )
    for index, finding in enumerate(findings, start=1):
        finding["id"] = f"finding-{index:03d}"
    return findings
