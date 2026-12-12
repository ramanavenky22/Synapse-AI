from __future__ import annotations

import json
from pathlib import Path
from typing import Any


MAX_SOURCE_CHARS = 12_000
MAX_TEST_OUTPUT_CHARS = 8_000


def _safe_repo_path(repo_root: Path, relative_path: str) -> Path | None:
    root = repo_root.expanduser().resolve(strict=False)
    candidate = (root / relative_path).resolve(strict=False)
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _source_context(repo_root: Path, file_path: str) -> dict[str, Any]:
    path = _safe_repo_path(repo_root, file_path)
    if path is None or not path.is_file():
        return {"file_path": file_path, "available": False, "content": ""}
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return {
            "file_path": file_path,
            "available": False,
            "content": "",
            "read_error": f"{type(exc).__name__}: {exc}",
        }
    truncated = len(content) > MAX_SOURCE_CHARS
    return {
        "file_path": file_path,
        "available": True,
        "truncated": truncated,
        "content": content[:MAX_SOURCE_CHARS],
    }


def _related_test_paths(graph: dict[str, Any], candidate_paths: set[str]) -> set[str]:
    file_ids = {
        str(node["id"])
        for node in graph.get("nodes", [])
        if isinstance(node, dict)
        and node.get("type") == "file"
        and isinstance(node.get("id"), str)
    }
    test_ids = {
        path
        for path in file_ids
        if "/test" in path.lower()
        or path.lower().startswith("test_")
        or path.lower().endswith("_test.py")
    }
    related: set[str] = set()
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            continue
        source, target = edge.get("source"), edge.get("target")
        if source in test_ids and target in candidate_paths:
            related.add(source)
        if target in test_ids and source in candidate_paths:
            related.add(target)
    return related


def build_patch_context(
    *,
    bug_report: str,
    localization: list[dict[str, Any]],
    graph: dict[str, Any],
    parsed_files: list[dict[str, Any]],
    repo_root: Path,
    max_candidates: int = 5,
    functional_result: dict[str, Any] | None = None,
    runtime_result: dict[str, Any] | None = None,
    generated_test_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect bounded, structured context for a review-only AI proposal."""
    candidates = localization[:max_candidates]
    candidate_paths = {
        str(item["file_path"])
        for item in candidates
        if isinstance(item, dict) and isinstance(item.get("file_path"), str)
    }
    test_paths = _related_test_paths(graph, candidate_paths)
    context_paths = list(candidate_paths | test_paths)
    source_context = [_source_context(repo_root, path) for path in sorted(context_paths)]
    parsed_by_path = {
        str(item["file_path"]): item
        for item in parsed_files
        if isinstance(item, dict) and isinstance(item.get("file_path"), str)
    }
    bounded_functional_result = None
    if functional_result is not None:
        bounded_functional_result = dict(functional_result)
        for key in ("stdout", "stderr"):
            value = bounded_functional_result.get(key, "")
            if isinstance(value, str) and len(value) > MAX_TEST_OUTPUT_CHARS:
                bounded_functional_result[key] = value[-MAX_TEST_OUTPUT_CHARS:]

    bounded_runtime_result = None
    if runtime_result is not None:
        bounded_runtime_result = dict(runtime_result)
        for key in ("stdout", "stderr", "response_body"):
            value = bounded_runtime_result.get(key, "")
            if isinstance(value, str) and len(value) > MAX_TEST_OUTPUT_CHARS:
                bounded_runtime_result[key] = value[-MAX_TEST_OUTPUT_CHARS:]

    bounded_generated_test_result = None
    if generated_test_result is not None:
        bounded_generated_test_result = dict(generated_test_result)
        for key in ("stdout", "stderr"):
            value = bounded_generated_test_result.get(key, "")
            if isinstance(value, str) and len(value) > MAX_TEST_OUTPUT_CHARS:
                bounded_generated_test_result[key] = value[-MAX_TEST_OUTPUT_CHARS:]

    return {
        "bug_report": bug_report.strip(),
        "candidates": candidates,
        "related_tests": sorted(test_paths),
        "source_files": source_context,
        "parsed_metadata": [parsed_by_path[path] for path in sorted(context_paths) if path in parsed_by_path],
        "graph_summary": graph.get("summary", {}),
        "functional_test_result": bounded_functional_result,
        "runtime_scenario_result": bounded_runtime_result,
        "generated_test_result": bounded_generated_test_result,
        "review_only": True,
    }


def build_patch_prompt(context: dict[str, Any]) -> str:
    """Create a bounded prompt for an external AI provider, without calling it."""
    payload = json.dumps(context, indent=2)
    return (
        "You are reviewing a proposed bug fix for a software repository.\n"
        "Do not assume the bug is confirmed. Use only the supplied evidence.\n"
        "Return exactly these sections: ROOT_CAUSE, REASONING, STRUCTURED_CHANGES, "
        "TEST_PLAN, CONFIDENCE.\n"
        "STRUCTURED_CHANGES must be valid JSON inside a ```json code block with "
        "exactly this shape: {\"files\":[{\"path\":\"relative/path\","
        "\"old_text\":\"exact existing text\",\"new_text\":\"replacement text\"}]}. "
        "old_text must match exactly once in the supplied file. Do not return a "
        "unified diff. Do not change files outside the supplied context. If "
        "evidence is insufficient, return an empty files list and explain why.\n\n"
        "SYNAPSE_CONTEXT:\n"
        f"{payload}"
    )
