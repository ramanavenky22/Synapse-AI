from pathlib import Path
import json

from synapse_ai.ai_testing.generator import (
    build_test_generation_prompt,
    extract_generated_tests,
)
from synapse_ai.functional_testing.runner import run_functional_checks


def test_extracts_and_sanitizes_structured_generated_tests() -> None:
    response = "```json\n" + json.dumps({
        "tests": [
            {
                "path": "upload_behavior.py",
                "behavior": "rejects empty upload",
                "content": "def test_empty_upload():\n    assert True\n",
            },
            {"path": "../escape.py", "behavior": "unsafe", "content": "assert False"},
        ]
    }) + "\n```"

    tests = extract_generated_tests(response)

    assert len(tests) == 1
    assert tests[0].path == "test_upload_behavior.py"
    assert tests[0].behavior == "rejects empty upload"


def test_generation_prompt_requests_json_tests() -> None:
    prompt = build_test_generation_prompt(
        manifest={"source_files": [{"original_path": "app.py"}]},
        parsed_files=[{"file_path": "app.py", "functions": ["upload"]}],
        graph={"summary": {"nodes": 1}},
        bug_report="Uploading a 100 MB file crashes the server",
        localization=[{"file_path": "app.py", "rank": 1}],
    )

    assert "functional tests" in prompt
    assert '"tests"' in prompt
    assert "do not modify production code" in prompt
    assert "100 MB file" in prompt
    assert "app.py" in prompt


def test_generated_tests_run_in_copy_only(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    generated = [
        {
            "path": "test_generated_value.py",
            "content": "from app import VALUE\n\ndef test_value():\n    assert VALUE == 2\n",
        }
    ]

    result = run_functional_checks(tmp_path, generated_tests=generated, timeout=30)

    assert result.status == "passed"
    assert not (tmp_path / "tests" / "synapse_generated").exists()
