from pathlib import Path
import sys

from synapse_ai.functional_testing.runner import (
    discover_test_command,
    run_functional_checks,
)


def test_discovers_pytest_from_tests_directory(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    result = discover_test_command(tmp_path)

    assert result is not None
    assert result.framework == "pytest"
    assert result.command == ["pytest", "-q"]


def test_runs_discovered_command_in_copy(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert 2 + 2 == 4\n", encoding="utf-8"
    )
    result = run_functional_checks(tmp_path, timeout=30)

    assert result.status == "passed"
    assert result.passed is True
    assert result.framework == "pytest"


def test_captures_functional_failure(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_bad.py").write_text(
        "def test_bad():\n    assert False, 'known failure'\n", encoding="utf-8"
    )
    result = run_functional_checks(tmp_path, timeout=30)

    assert result.status == "failed"
    assert result.passed is False
    assert "known failure" in result.stdout
