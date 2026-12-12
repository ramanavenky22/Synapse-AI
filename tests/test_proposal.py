from synapse_ai.patching.proposal import extract_unified_diff


def test_extracts_first_diff_and_removes_duplicate_model_sections() -> None:
    response = """ROOT_CAUSE\nThe string was formatted as a float.\n
UNIFIED_DIFF
diff --git a/stock_app.py b/stock_app.py
\\--- a/stock_app.py
+++ b/stock_app.py
@@ -1 +1 @@
-old
+new
TEST_PLAN
Run tests.
diff --git a/stock_app.py b/stock_app.py
--- a/stock_app.py
+++ b/stock_app.py
@@ -1 +1 @@
-old
+new
"""

    diff = extract_unified_diff(response)

    assert diff.startswith("diff --git a/stock_app.py b/stock_app.py")
    assert "\\---" not in diff
    assert "TEST_PLAN" not in diff
    assert diff.count("diff --git") == 1


def test_repairs_inconsistent_model_hunk_counts() -> None:
    response = """```diff
diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,3 +1,3 @@
 line one
-line two
-line three
+replacement
```"""

    diff = extract_unified_diff(response)

    assert "@@ -1,3 +1,2 @@" in diff
