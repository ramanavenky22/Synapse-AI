from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any


@dataclass(frozen=True)
class PullRequestPreview:
    repository: str
    base_branch: str
    branch_name: str
    commit_message: str
    title: str
    body: str
    changed_files: list[str]
    validation: dict[str, Any]
    dry_run: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _repository_name(repo_input: str) -> str:
    value = repo_input.strip().rstrip("/")
    value = re.sub(r"\.git$", "", value)
    if "://" in value:
        value = value.rsplit("/", 1)[-1]
    elif "/" in value and value.startswith(("git@", "ssh://")):
        value = value.rsplit(":", 1)[-1].rsplit("/", 1)[-1]
    return value or "local-repository"


def _summary_text(bug_report: str) -> str:
    text = " ".join(bug_report.split())
    return text[:100] if text else "validated Synapse AI repair"


def _changed_files(diff_text: str) -> list[str]:
    files: list[str] = []
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            path = line[6:].strip()
            if path != "/dev/null" and path not in files:
                files.append(path)
    return files


def build_pull_request_preview(
    *,
    repository: str,
    base_branch: str,
    diff_text: str,
    bug_report: str,
    validation_result: dict[str, Any],
) -> PullRequestPreview:
    """Prepare a PR description without making any GitHub changes."""
    summary = _summary_text(bug_report)
    slug = re.sub(r"[^a-z0-9]+", "-", summary.lower()).strip("-")[:48]
    slug = slug or "validated-repair"
    branch_name = f"synapse/{slug}"
    commit_message = f"Fix: {summary}"
    title = f"Fix: {summary}"
    passed = validation_result.get("passed", False)
    runs = validation_result.get("completed_runs", 0)
    body = (
        "## Summary\n"
        f"- {summary}\n\n"
        "## Synapse AI validation\n"
        f"- Final validation: {'passed' if passed else 'not passed'}\n"
        f"- Validation runs completed: {runs}\n"
        "- This PR was prepared after isolated-workspace validation.\n\n"
        "## Changed files\n"
        + "\n".join(f"- `{path}`" for path in _changed_files(diff_text))
        + "\n\n_Review the generated diff before merging._"
    )
    return PullRequestPreview(
        repository=repository,
        base_branch=base_branch.strip() or "main",
        branch_name=branch_name,
        commit_message=commit_message,
        title=title,
        body=body,
        changed_files=_changed_files(diff_text),
        validation=validation_result,
    )
