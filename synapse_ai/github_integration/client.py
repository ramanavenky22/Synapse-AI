from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import subprocess

from synapse_ai.github_integration.preview import PullRequestPreview
from synapse_ai.validation.patch_validator import apply_patch_to_workspace


@dataclass
class GitHubOperationResult:
    status: str
    success: bool
    branch_name: str | None = None
    commit: str | None = None
    pull_request_url: str | None = None
    stdout: str = ""
    stderr: str = ""
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            text=True,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(
            command,
            127,
            stdout="",
            stderr=f"Required command '{command[0]}' was not found: {exc}",
        )


def _authenticated(workspace: Path) -> tuple[bool, str]:
    result = _run(["gh", "auth", "status"], workspace)
    return result.returncode == 0, (result.stderr or result.stdout).strip()


def create_github_pull_request(
    *,
    workspace: Path,
    diff_text: str,
    preview: PullRequestPreview,
    patch_already_applied: bool = False,
) -> GitHubOperationResult:
    """Apply an approved patch and create a GitHub PR using an authenticated gh CLI."""
    if not workspace.is_dir():
        return GitHubOperationResult(
            status="invalid_workspace",
            success=False,
            error=f"Workspace is not a directory: {workspace}",
        )
    authenticated, auth_message = _authenticated(workspace)
    if not authenticated:
        return GitHubOperationResult(
            status="authentication_required",
            success=False,
            stderr=auth_message,
            error=(
                "GitHub CLI is not installed or authenticated. Install it with "
                "`brew install gh`, then run `gh auth login`."
            ),
        )

    status = _run(["git", "status", "--porcelain"], workspace)
    if status.returncode != 0:
        return GitHubOperationResult(
            status="git_status_failed",
            success=False,
            stderr=status.stderr,
            error="Could not inspect the task workspace.",
        )
    if status.stdout.strip() and not patch_already_applied:
        return GitHubOperationResult(
            status="workspace_not_clean",
            success=False,
            stdout=status.stdout,
            error="The task workspace contains uncommitted changes.",
        )

    branch = _run(["git", "switch", "-c", preview.branch_name], workspace)
    if branch.returncode != 0:
        return GitHubOperationResult(
            status="branch_failed",
            success=False,
            stderr=branch.stderr,
            error="Could not create the proposed branch.",
        )

    if not patch_already_applied:
        applied = apply_patch_to_workspace(workspace, diff_text)
        if not applied.get("applied"):
            return GitHubOperationResult(
                status="patch_failed",
                success=False,
                stderr=str(applied.get("stderr", "")),
                error=str(applied.get("error", "Could not apply patch.")),
                branch_name=preview.branch_name,
            )

    add = _run(["git", "add", "-A"], workspace)
    if add.returncode != 0:
        return GitHubOperationResult("commit_failed", False, preview.branch_name, stderr=add.stderr, error="Could not stage changes.")
    commit = _run(["git", "commit", "-m", preview.commit_message], workspace)
    if commit.returncode != 0:
        return GitHubOperationResult("commit_failed", False, preview.branch_name, stderr=commit.stderr, error="Could not commit changes.")
    push = _run(["git", "push", "--set-upstream", "origin", preview.branch_name], workspace)
    if push.returncode != 0:
        return GitHubOperationResult("push_failed", False, preview.branch_name, stderr=push.stderr, error="Could not push the branch.")
    pr = _run(
        [
            "gh", "pr", "create",
            "--base", preview.base_branch,
            "--head", preview.branch_name,
            "--title", preview.title,
            "--body", preview.body,
        ],
        workspace,
    )
    if pr.returncode != 0:
        return GitHubOperationResult("pr_failed", False, preview.branch_name, stderr=pr.stderr, error="Branch was pushed, but the pull request could not be created.")
    return GitHubOperationResult(
        status="created",
        success=True,
        branch_name=preview.branch_name,
        commit=commit.stdout.strip(),
        pull_request_url=pr.stdout.strip().splitlines()[-1] if pr.stdout.strip() else None,
        stdout=pr.stdout,
    )
