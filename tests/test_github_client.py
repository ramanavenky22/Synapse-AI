from pathlib import Path

from synapse_ai.github_integration.client import create_github_pull_request
from synapse_ai.github_integration.preview import PullRequestPreview


def test_github_operation_requires_authentication(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "synapse_ai.github_integration.client._authenticated",
        lambda workspace: (False, "not logged in"),
    )
    preview = PullRequestPreview(
        repository="example/project",
        base_branch="main",
        branch_name="synapse/fix-test",
        commit_message="Fix test",
        title="Fix test",
        body="body",
        changed_files=["app.py"],
        validation={"passed": True},
    )

    result = create_github_pull_request(
        workspace=tmp_path,
        diff_text="diff --git a/app.py b/app.py\n",
        preview=preview,
    )

    assert result.status == "authentication_required"
    assert result.success is False
