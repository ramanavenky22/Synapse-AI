from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable
import ast
import re

from synapse_ai.ai_testing.generator import (
    build_test_generation_prompt,
    extract_generated_tests,
)
from synapse_ai.functional_testing.runner import (
    DiscoveredTestCommand,
    run_functional_checks,
)


@dataclass
class TestingAttempt:
    attempt: int
    tests: list[dict[str, str]]
    result: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TestingAgentResult:
    status: str
    attempts: list[TestingAttempt] = field(default_factory=list)
    confirmed: bool = False
    final_tests: list[dict[str, str]] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "attempts": [attempt.to_dict() for attempt in self.attempts],
            "confirmed": self.confirmed,
            "final_tests": self.final_tests,
            "error": self.error,
        }


def reproduction_confirmed(result: dict[str, Any]) -> bool:
    """Return true only when a targeted test failed after valid setup."""
    if result.get("status") != "failed":
        return False
    output = "\n".join(
        str(result.get(field, "")) for field in ("stdout", "stderr", "error")
    ).lower()
    invalid_setup_markers = (
        "importerror while importing test module",
        "modulenotfounderror",
        "error collecting",
        "no module named",
        "missing required positional argument",
        "missing 1 required positional argument",
        "missing 2 required positional arguments",
        "unexpected keyword argument",
        "syntaxerror",
    )
    return not any(marker in output for marker in invalid_setup_markers)


def _retry_prompt(base_prompt: str, result: dict[str, Any], attempt: int) -> str:
    stdout = str(result.get("stdout", ""))[-6_000:]
    stderr = str(result.get("stderr", ""))[-6_000:]
    return (
        f"{base_prompt}\n\n"
        "TESTING AGENT RETRY\n"
        f"Previous test-generation attempt: {attempt}\n"
        "The proposed reproduction test did not fail against the original code. "
        "Generate a stronger test that directly exercises the reported failure. "
        "Do not generate a normal happy-path test. Return the same JSON format.\n"
        f"Previous stdout:\n{stdout}\n"
        f"Previous stderr:\n{stderr}\n"
    )


def _rejects_expected_bug_exception(tests: list[dict[str, str]]) -> bool:
    """Reject tests that pass by expecting the reported bug exception."""
    return any(
        re.search(r"pytest\.raises|unittest\.assertRaises", test.get("content", ""))
        for test in tests
    )


def _has_collection_or_import_error(result: dict[str, Any]) -> bool:
    """A test that cannot import its target is not a reproduction test."""
    output = "\n".join(
        str(result.get(field, "")) for field in ("stdout", "stderr", "error")
    ).lower()
    return any(
        marker in output
        for marker in (
            "importerror while importing test module",
            "modulenotfounderror",
            "error collecting",
            "no module named",
        )
    )


def _has_test_setup_error(result: dict[str, Any]) -> bool:
    """A fixture/construction error is not evidence of the reported bug."""
    output = "\n".join(
        str(result.get(field, "")) for field in ("stdout", "stderr", "error")
    ).lower()
    return any(
        marker in output
        for marker in (
            "missing 1 required positional argument",
            "missing 2 required positional arguments",
            "missing required positional argument",
            "unexpected keyword argument",
            "syntaxerror",
        )
    )


def run_testing_agent(
    *,
    repo_root: Path,
    bug_report: str,
    localization: list[dict[str, Any]],
    manifest: dict[str, Any],
    parsed_files: list[dict[str, Any]],
    graph: dict[str, Any],
    generate_response: Callable[[str], str],
    max_attempts: int = 3,
    timeout: int = 300,
) -> TestingAgentResult:
    """Generate and execute targeted reproduction tests before any repair."""
    if max_attempts <= 0:
        return TestingAgentResult(
            status="invalid_configuration",
            error="max_attempts must be positive",
        )

    prompt = build_test_generation_prompt(
        manifest=manifest,
        parsed_files=parsed_files,
        graph=graph,
        bug_report=bug_report,
        localization=localization,
    )
    attempts: list[TestingAttempt] = []

    for attempt_number in range(1, max_attempts + 1):
        try:
            response = generate_response(prompt)
        except Exception as exc:
            return TestingAgentResult(
                status="generation_failed",
                attempts=attempts,
                error=str(exc),
            )
        generated = extract_generated_tests(response)
        tests = [test.to_dict() for test in generated]
        if (
            not tests
            or _rejects_expected_bug_exception(tests)
        ):
            result = {
                "status": "invalid_reproduction_test",
                "passed": False,
                "command": [],
                "error": (
                    "The reproduction test must assert correct behavior and fail on "
                    "the original bug; it must not expect the bug exception with pytest.raises."
                    if tests
                    else "Gemini returned no safe structured reproduction test."
                ),
            }
            attempts.append(TestingAttempt(attempt_number, [], result))
            prompt = _retry_prompt(prompt, result, attempt_number)
            continue

        # Reproduction tests are executed alone. Existing unrelated tests must
        # not hide whether this specific scenario fails.
        command = DiscoveredTestCommand(
            command=["pytest", "-q", "tests/synapse_generated"],
            framework="pytest",
            reason="Testing Agent targeted reproduction test",
        )
        result = run_functional_checks(
            repo_root,
            command,
            generated_tests=tests,
            timeout=timeout,
        ).to_dict()
        attempts.append(TestingAttempt(attempt_number, tests, result))

        if (
            result.get("status") == "failed"
            and not _has_collection_or_import_error(result)
            and not _has_test_setup_error(result)
        ):
            return TestingAgentResult(
                status="reproduced",
                attempts=attempts,
                confirmed=True,
                final_tests=tests,
            )

        if _has_collection_or_import_error(result):
            result["error"] = (
                "The generated test could not import its target. Regenerate it using "
                "only repository files listed in the context, or isolate the exact "
                "reported expression with local test fixtures."
            )
        elif _has_test_setup_error(result):
            result["error"] = (
                "The generated test failed during setup rather than reproducing the "
                "reported issue. Re-read the class or function signature and provide "
                "every required constructor argument."
            )
        prompt = _retry_prompt(prompt, result, attempt_number)

    return TestingAgentResult(
        status="not_reproduced",
        attempts=attempts,
        confirmed=False,
        final_tests=attempts[-1].tests if attempts else [],
        error="The Testing Agent could not reproduce the reported issue.",
    )
