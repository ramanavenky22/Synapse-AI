from pathlib import Path
import json

from synapse_ai.agents.testing_agent import run_testing_agent


def _response(assertion: str) -> str:
    return json.dumps(
        {
            "tests": [
                {
                    "path": "bug_reproduction.py",
                    "behavior": "reported behavior",
                    "content": f"def test_reported_behavior():\n    {assertion}\n",
                }
            ]
        }
    )


def test_testing_agent_retries_passing_test_until_failure(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    responses = iter([
        _response("assert True"),
        _response("assert False, 'reproduced bug'"),
    ])

    result = run_testing_agent(
        repo_root=tmp_path,
        bug_report="The reported behavior is broken",
        localization=[{"file_path": "app.py", "rank": 1}],
        manifest={"source_files": [{"original_path": "app.py"}]},
        parsed_files=[{"file_path": "app.py"}],
        graph={"summary": {}, "nodes": [], "edges": []},
        generate_response=lambda prompt: next(responses),
        max_attempts=3,
    )

    assert result.status == "reproduced"
    assert result.confirmed is True
    assert len(result.attempts) == 2
    assert result.attempts[0].result["status"] == "passed"
    assert result.attempts[1].result["status"] == "failed"


def test_testing_agent_reports_not_reproduced(tmp_path: Path) -> None:
    responses = iter([_response("assert True") for _ in range(2)])
    result = run_testing_agent(
        repo_root=tmp_path,
        bug_report="The reported behavior is broken",
        localization=[],
        manifest={"source_files": []},
        parsed_files=[],
        graph={"summary": {}, "nodes": [], "edges": []},
        generate_response=lambda prompt: next(responses),
        max_attempts=2,
    )

    assert result.status == "not_reproduced"
    assert result.confirmed is False
    assert len(result.attempts) == 2
