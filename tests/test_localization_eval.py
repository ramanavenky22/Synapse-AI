from __future__ import annotations

from synapse_ai.evaluation.localization_eval import evaluate_cases


def _graph() -> dict:
    return {
        "nodes": [
            {"id": "src/upload.py", "type": "file"},
            {"id": "src/upload.py::upload_file", "type": "function", "name": "upload_file", "qualified_name": "upload_file", "line_start": 1, "line_end": 3},
            {"id": "src/validators.py", "type": "file"},
            {"id": "src/validators.py::validate_size", "type": "function", "name": "validate_size", "qualified_name": "validate_size", "line_start": 1, "line_end": 3},
        ],
        "edges": [
            {"source": "src/upload.py", "target": "src/validators.py", "type": "imports"},
            {"source": "src/upload.py", "target": "src/upload.py::upload_file", "type": "defines_function"},
            {"source": "src/validators.py", "target": "src/validators.py::validate_size", "type": "defines_function"},
        ],
    }


def test_evaluation_reports_baseline_and_synapse_metrics() -> None:
    result = evaluate_cases(
        [
            {
                "id": "upload-size",
                "bug_report": "validate_size fails while upload_file handles 100 MB",
                "graph": _graph(),
                "expected_files": ["src/validators.py"],
            }
        ]
    )

    assert result["baseline"]["cases"] == 1
    assert result["synapse"]["cases"] == 1
    assert "top_1_accuracy" in result["improvement"]
    assert result["per_case"][0]["synapse"]["ranked_files"]
