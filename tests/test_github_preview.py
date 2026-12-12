from synapse_ai.github_integration.preview import build_pull_request_preview


def test_pull_request_preview_is_dry_run() -> None:
    preview = build_pull_request_preview(
        repository="https://github.com/example/project.git",
        base_branch="main",
        diff_text="""diff --git a/src/upload.py b/src/upload.py
--- a/src/upload.py
+++ b/src/upload.py
@@ -1 +1 @@
-old
+new
""",
        bug_report="Server crashes during large file upload",
        validation_result={"passed": True, "completed_runs": 3},
    )

    assert preview.repository.endswith("project.git")
    assert preview.branch_name.startswith("synapse/")
    assert preview.changed_files == ["src/upload.py"]
    assert preview.dry_run is True
    assert "3" in preview.body
