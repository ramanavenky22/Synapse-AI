from __future__ import annotations

from pathlib import Path

from synapse_ai.workspace.task_workspace import TaskWorkspace


def test_task_workspace_copies_local_repository_and_cleans_up(tmp_path: Path) -> None:
    source_file = tmp_path / "src" / "app.py"
    source_file.parent.mkdir(parents=True)
    source_file.write_text("VALUE = 1\n", encoding="utf-8")

    workspace = TaskWorkspace.create(str(tmp_path))
    workspace_path = workspace.repo_path

    assert workspace_path != tmp_path
    assert (workspace_path / "src" / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"

    (workspace_path / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    assert source_file.read_text(encoding="utf-8") == "VALUE = 1\n"

    workspace.close()
    assert not workspace_path.exists()
    workspace.close()


def test_task_workspace_context_manager_cleans_up(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('ok')\n", encoding="utf-8")

    with TaskWorkspace.create(str(tmp_path)) as workspace:
        workspace_path = workspace.repo_path
        assert workspace_path.is_dir()

    assert not workspace_path.exists()
