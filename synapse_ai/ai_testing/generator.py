from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import PurePosixPath
from typing import Any


MAX_GENERATED_TESTS = 10
MAX_TEST_SOURCE_CHARS = 20_000


@dataclass(frozen=True)
class GeneratedTest:
    path: str
    content: str
    behavior: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "path": self.path,
            "content": self.content,
            "behavior": self.behavior,
        }


def build_test_generation_prompt(
    *,
    manifest: dict[str, Any],
    parsed_files: list[dict[str, Any]],
    graph: dict[str, Any],
    bug_report: str = "",
    localization: list[dict[str, Any]] | None = None,
) -> str:
    """Build a bounded prompt asking Gemini for behavior tests, not production edits."""
    source_files = [
        str(item.get("original_path"))
        for item in manifest.get("source_files", [])
        if isinstance(item, dict) and item.get("original_path")
    ][:150]
    metadata = [
        {
            "file_path": item.get("file_path"),
            "functions": item.get("functions", []),
            "classes": item.get("classes", []),
            "parse_errors": item.get("parse_errors", []),
        }
        for item in parsed_files[:150]
        if isinstance(item, dict)
    ]
    context = {
        "bug_report": bug_report.strip(),
        "likely_locations": localization or [],
        "source_files": source_files,
        "parsed_metadata": metadata,
        "graph_summary": graph.get("summary", {}),
    }
    return (
        "You are generating functional tests for a software repository.\n"
        "Identify the most important user-visible behaviors and edge cases. "
        "If a BUG_REPORT is supplied, prioritize a deterministic reproduction "
        "test for that exact issue.\n"
        "Generate only tests; do not modify production code. Tests must be "
        "deterministic, local, and avoid network calls or destructive actions.\n"
        "For a reported bug, write a regression test for the CORRECT expected "
        "behavior so the original buggy code fails. Do not use pytest.raises "
        "to make the reported bug exception count as a passing test. The bug "
        "exception must be an unexpected test failure.\n"
        "Only import modules whose exact paths appear in SOURCE_FILES. Never "
        "invent a package or module name. For a formatting bug, prefer a small "
        "local fixture that reproduces the reported expression when importing "
        "the application would start a server, call a network, or require an "
        "unavailable package.\n"
        "Before returning a test, verify every constructor call against the "
        "actual class definition and provide all required arguments. A failure "
        "caused by an incomplete fixture is not a bug reproduction.\n"
        "The test must exercise the target application or assert target-source "
        "behavior. Do not merely copy the failing expression into the test, "
        "because that test would keep failing after the production fix.\n"
        "Return valid JSON only in this exact shape:\n"
        '{"tests":[{"path":"test_generated_behavior.py",'
        '"behavior":"short description","content":"complete test source"}]}\n'
        "Use Python pytest tests when the repository is Python. Keep the number "
        "of tests small and useful. If evidence is insufficient, return an empty list.\n\n"
        "REPOSITORY_CONTEXT:\n"
        + json.dumps(context, indent=2)
    )


def _json_object(response: str) -> dict[str, Any] | None:
    text = response.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return value if isinstance(value, dict) else None


def _safe_test_path(path: str) -> str | None:
    normalized = path.replace("\\", "/").lstrip("/")
    pure = PurePosixPath(normalized)
    if ".." in pure.parts or pure.is_absolute():
        return None
    if not pure.name.startswith("test_"):
        pure = pure.with_name(f"test_{pure.name}")
    if pure.suffix not in {".py", ".js", ".ts", ".jsx", ".tsx"}:
        return None
    # Generated tests are kept in their own directory by the runner.
    return pure.name


def extract_generated_tests(response: str) -> list[GeneratedTest]:
    """Parse and safety-filter Gemini's structured test response."""
    payload = _json_object(response)
    if payload is None or not isinstance(payload.get("tests"), list):
        return []
    tests: list[GeneratedTest] = []
    for item in payload["tests"][:MAX_GENERATED_TESTS]:
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        content = item.get("content")
        if not isinstance(path, str) or not isinstance(content, str):
            continue
        safe_path = _safe_test_path(path)
        if safe_path is None or not content.strip():
            continue
        tests.append(
            GeneratedTest(
                path=safe_path,
                content=content[:MAX_TEST_SOURCE_CHARS],
                behavior=str(item.get("behavior", "")),
            )
        )
    return tests
