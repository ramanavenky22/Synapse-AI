from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
import re
import subprocess
from typing import Any


_TOKEN_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_./-]*")
_STACK_LOCATION_PATTERN = re.compile(
    r"(?P<path>[A-Za-z0-9_./-]+\.(?:py|js|jsx|ts|tsx|java|go|rs|rb|php|c|cpp|h))"
    r"(?::(?P<line>\d+))?"
)
_GENERIC_TOKENS = frozenset(
    {
        "a",
        "an",
        "and",
        "application",
        "bug",
        "crash",
        "error",
        "fail",
        "failed",
        "failure",
        "file",
        "function",
        "when",
        "with",
        "the",
        "this",
        "that",
        "to",
        "from",
        "in",
        "is",
        "of",
        "on",
        "for",
    }
)


def _tokens(text: str) -> set[str]:
    return {
        token.lower()
        for token in _TOKEN_PATTERN.findall(text)
        if token.lower() not in _GENERIC_TOKENS and len(token) > 1
    }


def _file_node_ids(graph: dict[str, Any]) -> set[str]:
    return {
        str(node["id"])
        for node in graph.get("nodes", [])
        if isinstance(node, dict)
        and node.get("type") == "file"
        and isinstance(node.get("id"), str)
    }


def _name_tokens(value: str) -> set[str]:
    parts = set(_tokens(value))
    stem = Path(value).stem.lower()
    if stem and stem not in _GENERIC_TOKENS:
        parts.add(stem)
    return parts


def _nearby_files(graph: dict[str, Any]) -> dict[str, set[str]]:
    """Build one-hop file adjacency from graph edges."""
    file_ids = _file_node_ids(graph)
    nearby: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            continue
        source = edge.get("source")
        target = edge.get("target")
        if source in file_ids and target in file_ids:
            nearby[source].add(target)
            nearby[target].add(source)
    return nearby


def _path_matches(file_id: str, reported_path: str) -> bool:
    file_path = file_id.replace("\\", "/").lstrip("./")
    reported = reported_path.replace("\\", "/").lstrip("./")
    return reported == file_path or reported.endswith("/" + file_path) or (
        Path(reported).name.lower() == Path(file_path).name.lower()
    )


def _dependency_distances(
    starts: set[str], nearby: dict[str, set[str]], max_distance: int = 2
) -> dict[str, int]:
    distances: dict[str, int] = {}
    queue: deque[tuple[str, int]] = deque((start, 0) for start in starts)
    while queue:
        current, distance = queue.popleft()
        if current in distances and distances[current] <= distance:
            continue
        distances[current] = distance
        if distance >= max_distance:
            continue
        for neighbor in nearby.get(current, set()):
            queue.append((neighbor, distance + 1))
    return distances


def _recently_changed_files(repo_root: Path | None) -> set[str]:
    """Read local Git history/status without changing the repository."""
    if repo_root is None:
        return set()
    changed: set[str] = set()
    commands = [
        ["git", "-C", str(repo_root), "diff", "--name-only", "HEAD"],
        ["git", "-C", str(repo_root), "log", "-n", "10", "--name-only", "--format="],
    ]
    for command in commands:
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=3,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if completed.returncode == 0:
            changed.update(
                line.strip().replace("\\", "/")
                for line in completed.stdout.splitlines()
                if line.strip()
            )
    return changed


def localize_bug(
    bug_report: str,
    graph: dict[str, Any],
    *,
    max_results: int = 10,
    repo_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Rank likely faulty files using bug text and dependency-graph evidence.

    This is intentionally deterministic. It does not edit files or claim that a
    bug is fixed; it produces candidate locations and the evidence behind each
    score for the later patching agent.
    """
    if not isinstance(bug_report, str) or not bug_report.strip():
        return []
    if max_results <= 0:
        return []

    report = bug_report.strip()
    report_tokens = _tokens(report)
    locations = [
        (match.group("path"), match.group("line"))
        for match in _STACK_LOCATION_PATTERN.finditer(report)
    ]
    location_paths = {path.replace("\\", "/") for path, _ in locations}
    file_ids = _file_node_ids(graph)
    nearby = _nearby_files(graph)

    node_by_id = {
        str(node["id"]): node
        for node in graph.get("nodes", [])
        if isinstance(node, dict) and isinstance(node.get("id"), str)
    }
    scores: dict[str, float] = defaultdict(float)
    evidence: dict[str, list[str]] = defaultdict(list)
    recently_changed = _recently_changed_files(repo_root)

    for file_id in file_ids:
        file_tokens = _name_tokens(file_id)
        matching_tokens = sorted(report_tokens & file_tokens)
        if matching_tokens:
            scores[file_id] += 5.0 * len(matching_tokens)
            evidence[file_id].append(
                "Bug report mentions repository path/name token(s): "
                + ", ".join(matching_tokens)
            )

        matching_locations = [
            (path, line) for path, line in locations if _path_matches(file_id, path)
        ]
        if matching_locations:
            scores[file_id] += 12.0
            evidence[file_id].append("Bug report contains this file in a stack-trace location")

        file_basename = Path(file_id).name.lower()
        if any(Path(path).name.lower() == file_basename for path in location_paths):
            scores[file_id] += 8.0
            evidence[file_id].append("Bug report contains this file name in a stack-trace location")

        if file_id in recently_changed:
            scores[file_id] += 4.0
            evidence[file_id].append("File appears in recent local Git changes")

    # Symbol matches point back to the file that defines the symbol.
    for node_id, node in node_by_id.items():
        if node.get("type") not in {"function", "class"}:
            continue
        file_id = node_id.split("::", 1)[0]
        if file_id not in file_ids:
            continue
        symbol_values = {
            str(node.get("name", "")),
            str(node.get("qualified_name", "")),
        }
        symbol_tokens = set().union(*(_name_tokens(value) for value in symbol_values if value))
        matching_tokens = sorted(report_tokens & symbol_tokens)
        if matching_tokens:
            scores[file_id] += 8.0 * len(matching_tokens)
            evidence[file_id].append(
                "Bug report mentions defined symbol(s): "
                + ", ".join(matching_tokens)
            )

        for reported_path, reported_line in locations:
            if not _path_matches(file_id, reported_path):
                continue
            line_start = node.get("line_start")
            line_end = node.get("line_end") or line_start
            if reported_line is None or not isinstance(line_start, int):
                continue
            if isinstance(line_end, int) and line_start <= int(reported_line) <= line_end:
                scores[file_id] += 16.0
                evidence[file_id].append(
                    f"Stack-trace line {reported_line} falls inside symbol "
                    f"{node.get('qualified_name', node.get('name'))}"
                )

    # Give dependency neighbors a smaller score, with a stronger penalty as the
    # path gets longer. This makes the graph useful without overpowering direct
    # stack-trace and symbol evidence.
    matched_files = {file_id for file_id, score in scores.items() if score > 0}
    distances = _dependency_distances(matched_files, nearby)
    for candidate, distance in distances.items():
        if candidate in matched_files or distance == 0:
            continue
        scores[candidate] += 1.5 / distance
        evidence[candidate].append(
            f"Connected to a higher-scoring candidate at dependency distance {distance}"
        )

    # A source file referenced by a test file gets additional evidence because
    # it is part of an executable validation path.
    test_files = {
        file_id
        for file_id in file_ids
        if re.search(
            r"(^|/)(tests?|specs?)(/|_)|(?:^|/)(test_|.*_test\.|spec_)",
            file_id.lower(),
        )
    }
    for test_file in test_files:
        for candidate in nearby.get(test_file, set()):
            if candidate in test_files:
                continue
            scores[candidate] += 3.0
            evidence[candidate].append(
                f"Referenced by test file {test_file} through the dependency graph"
            )

    ranked = sorted(scores, key=lambda file_id: (-scores[file_id], file_id))
    if not ranked:
        return []

    highest_score = scores[ranked[0]]
    results: list[dict[str, Any]] = []
    for rank, file_id in enumerate(ranked[:max_results], start=1):
        score = scores[file_id]
        confidence = round(min(1.0, score / max(highest_score, 1.0)), 2)
        confidence_level = (
            "high" if confidence >= 0.75 else "medium" if confidence >= 0.45 else "low"
        )
        results.append(
            {
                "rank": rank,
                "file_path": file_id,
                "score": round(score, 2),
                "confidence": confidence,
                "confidence_level": confidence_level,
                "evidence": evidence[file_id],
            }
        )
    return results
