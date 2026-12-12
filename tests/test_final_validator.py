from pathlib import Path
import sys

from synapse_ai.validation.final_validator import validate_final_patch


def test_final_validator_repeats_checks_and_confirms_finding_gone(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_text("def run():\n    return missing()\n", encoding="utf-8")
    diff = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def run():
-    return missing()
+    return 1
"""

    result = validate_final_patch(
        repo_root=tmp_path,
        diff_text=diff,
        test_command=[sys.executable, "-c", "from app import run; assert run() == 1"],
        original_finding={
            "type": "unresolved_symbol",
            "file_path": "app.py",
        },
        repeat_count=2,
    )

    assert result.status == "passed"
    assert result.passed is True
    assert result.completed_runs == 2
    assert all(item["dependency_graph_rebuilt"] for item in result.runs)
    assert all(item["remaining_original_finding"] is False for item in result.runs)
    assert source.read_text(encoding="utf-8") == "def run():\n    return missing()\n"


def test_final_validator_rejects_more_than_three_runs(tmp_path: Path) -> None:
    result = validate_final_patch(
        repo_root=tmp_path,
        diff_text="diff --git a/a b/a\n",
        test_command=None,
        repeat_count=4,
    )

    assert result.status == "invalid_configuration"
