from __future__ import annotations

from pathlib import Path

from synapse_ai.ingestion.pipeline import build_repository_manifest
from synapse_ai.ingestion.repo_loader import RepositoryContext, load_repository


def _write(path: Path, content: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_manifest_filters_non_source_files_and_skipped_directories(tmp_path: Path) -> None:
    _write(tmp_path / "src" / "main.py", "print('ok')\n")
    _write(tmp_path / "README.md", "not indexed\n")
    _write(tmp_path / "node_modules" / "ignored.py", "not indexed\n")
    _write(tmp_path / ".git" / "ignored.py", "not indexed\n")

    manifest = build_repository_manifest(
        RepositoryContext(local_path=tmp_path),
        include_directory_tree=True,
    )

    paths = {entry["original_path"] for entry in manifest["source_files"]}
    assert paths == {"src/main.py"}
    assert manifest["extension_summary"] == {".py": 1}
    assert "node_modules" not in manifest["directory_tree"]["directories"]


def test_manifest_deduplicates_symlinked_source_files(tmp_path: Path) -> None:
    original = _write(tmp_path / "src" / "original.py", "value = 1\n")
    link = tmp_path / "src" / "alias.py"
    link.symlink_to(original)

    manifest = build_repository_manifest(
        RepositoryContext(local_path=tmp_path),
        include_directory_tree=False,
    )

    assert manifest["total_resolved_files"] == 2
    assert manifest["total_unique_files"] == 1
    assert manifest["total_duplicate_files"] == 1
    assert manifest["symlink_count"] == 1


def test_load_repository_accepts_local_directory(tmp_path: Path) -> None:
    context = load_repository(str(tmp_path))

    assert context.local_path == tmp_path.resolve()
    assert context.is_temporary is False
