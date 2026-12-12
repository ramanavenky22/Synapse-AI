from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import tempfile

from synapse_ai.ingestion.repo_loader import (
    cleanup_temporary_repository,
    load_repository,
)


@dataclass
class TaskWorkspace:
    """An isolated repository copy used for one analysis/repair task."""

    source_input: str
    root: Path
    repo_path: Path
    _closed: bool = False

    @classmethod
    def create(cls, source_input: str) -> "TaskWorkspace":
        """Create an isolated workspace from a local path or GitHub URL."""
        source_context = None
        task_root: Path | None = None
        try:
            source_context = load_repository(source_input)
            task_root = Path(tempfile.mkdtemp(prefix="synapse_ai_task_"))
            repo_path = task_root / "repo"
            shutil.copytree(
                source_context.local_path,
                repo_path,
                symlinks=True,
                dirs_exist_ok=True,
            )
            return cls(
                source_input=source_input,
                root=task_root,
                repo_path=repo_path,
            )
        except Exception:
            if task_root is not None:
                shutil.rmtree(task_root, ignore_errors=True)
            raise
        finally:
            if source_context is not None:
                cleanup_temporary_repository(source_context)

    def close(self) -> None:
        """Delete the isolated workspace. Safe to call more than once."""
        if self._closed:
            return
        shutil.rmtree(self.root, ignore_errors=True)
        self._closed = True

    def __enter__(self) -> "TaskWorkspace":
        if self._closed:
            raise RuntimeError("Cannot enter a closed task workspace.")
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
