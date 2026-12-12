from pathlib import Path
import sys

from synapse_ai.runtime_testing import RuntimeScenario, run_runtime_scenario


def test_runtime_scenario_captures_startup_failure(tmp_path: Path) -> None:
    (tmp_path / "server.py").write_text(
        "raise RuntimeError('startup problem')\n", encoding="utf-8"
    )
    result = run_runtime_scenario(
        tmp_path,
        RuntimeScenario(
            start_command=[sys.executable, "server.py"],
            url="http://127.0.0.1:8765/",
        ),
    )

    assert result.status == "startup_failed"
    assert "startup problem" in result.stderr
    assert result.passed is False


def test_runtime_scenario_rejects_non_local_url(tmp_path: Path) -> None:
    result = run_runtime_scenario(
        tmp_path,
        RuntimeScenario(
            start_command=[sys.executable, "server.py"],
            url="https://example.com/",
        ),
    )

    assert result.status == "unsafe_url"
    assert result.passed is False
