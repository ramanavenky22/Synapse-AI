from __future__ import annotations

from pathlib import Path
import sys

from synapse_ai.repair.repair_loop import run_repair_loop, run_repair_loop_with_validator


def _diff(value: int) -> str:
    return f"""```diff
diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = {value}
```"""


def test_repair_loop_retries_after_failed_tests(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    generated_prompts: list[str] = []
    corrected = _diff(3)

    def generate(prompt: str) -> str:
        generated_prompts.append(prompt)
        return corrected

    result = run_repair_loop(
        repo_root=tmp_path,
        base_prompt="Fix VALUE",
        test_command=[sys.executable, "-c", "from app import VALUE; assert VALUE == 3"],
        generate_proposal=generate,
        initial_proposal=_diff(2),
        max_attempts=3,
    )

    assert result.status == "passed"
    assert len(result.attempts) == 2
    assert result.attempts[0].validation["status"] == "tests_failed"
    assert result.attempts[1].validation["status"] == "passed"
    assert generated_prompts
    assert "previous repair attempt failed" in generated_prompts[0].lower()
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_repair_loop_stops_at_max_attempts(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")

    result = run_repair_loop(
        repo_root=tmp_path,
        base_prompt="Fix VALUE",
        test_command=[sys.executable, "-c", "raise SystemExit(1)"],
        generate_proposal=lambda prompt: _diff(2),
        max_attempts=2,
    )

    assert result.status == "max_attempts_reached"
    assert len(result.attempts) == 2


def test_repair_loop_accepts_runtime_style_validator() -> None:
    attempts = {"count": 0}

    def generate(prompt: str) -> str:
        return _diff(3)

    def validate(diff: str) -> dict:
        attempts["count"] += 1
        return {
            "status": "runtime_passed",
            "passed": True,
            "stdout": "HTTP 200",
            "stderr": "",
            "evidence_type": "runtime_scenario",
        }

    result = run_repair_loop_with_validator(
        base_prompt="Fix upload runtime failure",
        generate_proposal=generate,
        validate_proposal=validate,
        max_attempts=3,
    )

    assert result.status == "passed"
    assert attempts["count"] == 1
    assert result.attempts[0].validation["evidence_type"] == "runtime_scenario"
