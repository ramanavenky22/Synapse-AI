from __future__ import annotations

from pathlib import Path
import sys

from synapse_ai.validation.patch_validator import apply_patch_to_workspace, validate_patch


def test_patch_validator_applies_patch_only_in_temporary_copy(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    diff = """diff --git a/app.py b/app.py
index 5d2c2f3..6c9a2e7 100644
--- a/app.py
+++ b/app.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = 2
"""
    command = [sys.executable, "-c", "from app import VALUE; assert VALUE == 2"]

    result = validate_patch(tmp_path, diff, command)

    assert result.status == "passed"
    assert result.passed is True
    assert result.patch_applied is True
    assert source.read_text(encoding="utf-8") == "VALUE = 1\n"


def test_patch_validator_rejects_invalid_diff(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")

    result = validate_patch(
        tmp_path,
        """diff --git a/missing.py b/missing.py
--- a/missing.py
+++ b/missing.py
@@ -1 +1 @@
-missing
+changed
""",
        [sys.executable, "-c", "print('should not run')"],
    )

    assert result.status == "patch_rejected"
    assert result.patch_applied is False


def test_patch_validator_requires_test_command(tmp_path: Path) -> None:
    result = validate_patch(tmp_path, "diff --git a/a b/a\n", None)

    assert result.status == "not_run"
    assert result.passed is False


def test_approved_patch_applies_only_to_workspace(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    diff = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = 2
"""

    result = apply_patch_to_workspace(tmp_path, diff)

    assert result["status"] == "applied"
    assert result["applied"] is True
    assert source.read_text(encoding="utf-8") == "VALUE = 2\n"
