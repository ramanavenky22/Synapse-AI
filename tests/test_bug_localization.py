from __future__ import annotations

import subprocess
from pathlib import Path

from synapse_ai.bug_localization.localizer import localize_bug
from synapse_ai.dependency_graph.graph_builder import build_dependency_graph
from synapse_ai.dependency_graph.import_resolver import resolve_all_imports
from synapse_ai.dependency_graph.parser_registry import parse_file_by_extension
from synapse_ai.ingestion.pipeline import build_repository_manifest
from synapse_ai.ingestion.repo_loader import RepositoryContext


def _graph() -> dict:
    return {
        "nodes": [
            {"id": "src/upload.py", "type": "file"},
            {"id": "src/upload.py::upload_file", "type": "function", "name": "upload_file", "qualified_name": "upload_file", "line_start": 35, "line_end": 50},
            {"id": "src/validators.py", "type": "file"},
            {"id": "src/validators.py::validate_size", "type": "function", "name": "validate_size", "qualified_name": "validate_size"},
            {"id": "src/config.py", "type": "file"},
            {"id": "tests/test_upload.py", "type": "file"},
        ],
        "edges": [
            {"source": "src/upload.py", "target": "src/validators.py", "type": "imports"},
            {"source": "src/validators.py", "target": "src/config.py", "type": "imports"},
            {"source": "tests/test_upload.py", "target": "src/upload.py", "type": "imports"},
            {"source": "src/upload.py", "target": "src/upload.py::upload_file", "type": "defines_function"},
            {"source": "src/validators.py", "target": "src/validators.py::validate_size", "type": "defines_function"},
        ],
    }


def test_localizer_ranks_stack_trace_file_first() -> None:
    results = localize_bug(
        "Large uploads crash in src/upload.py:42 while calling upload_file",
        _graph(),
    )

    assert results
    assert results[0]["file_path"] == "src/upload.py"
    assert results[0]["confidence"] == 1.0
    assert results[0]["confidence_level"] == "high"
    assert results[0]["evidence"]


def test_localizer_uses_exact_stack_trace_line_and_test_relationship() -> None:
    results = localize_bug(
        "Crash at src/upload.py:42 while calling upload_file",
        _graph(),
    )

    upload = next(item for item in results if item["file_path"] == "src/upload.py")
    assert any("line 42 falls inside symbol" in reason for reason in upload["evidence"])
    assert any("test file" in reason for reason in upload["evidence"])


def test_localizer_uses_symbol_matches_and_dependency_neighbors() -> None:
    results = localize_bug("validate_size rejects files larger than 10 MB", _graph())
    paths = [item["file_path"] for item in results]

    assert paths[0] == "src/validators.py"
    assert "src/upload.py" in paths
    assert any("defined symbol" in reason for reason in results[0]["evidence"])


def test_empty_report_returns_no_candidates() -> None:
    assert localize_bug("", _graph()) == []


def test_end_to_end_localization_uses_graph_and_recent_git_change(tmp_path: Path) -> None:
    src = tmp_path / "src" / "upload.py"
    test_file = tmp_path / "tests" / "test_upload.py"
    src.parent.mkdir(parents=True)
    test_file.parent.mkdir(parents=True)
    src.write_text(
        "from src.config import MAX_UPLOAD_SIZE\n\n"
        "def upload_file(size):\n"
        "    return size <= MAX_UPLOAD_SIZE\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "config.py").write_text(
        "MAX_UPLOAD_SIZE = 10\n", encoding="utf-8"
    )
    test_file.write_text(
        "from src.upload import upload_file\n\n"
        "def test_large_upload():\n"
        "    assert upload_file(100)\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Test User"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qm", "initial"], check=True)
    src.write_text(src.read_text(encoding="utf-8") + "\n# recently changed\n", encoding="utf-8")

    manifest = build_repository_manifest(
        RepositoryContext(local_path=tmp_path),
        include_directory_tree=False,
    )
    source_paths = [Path(item["absolute_path"]) for item in manifest["source_files"]]
    parsed = [parse_file_by_extension(path, tmp_path).to_dict() for path in source_paths]
    dependencies = resolve_all_imports(manifest, parsed)
    graph = build_dependency_graph(manifest, parsed, dependencies)

    results = localize_bug(
        "The server crashes while uploading a 100 MB file in upload_file",
        graph,
        repo_root=tmp_path,
    )

    upload = next(item for item in results if item["file_path"] == "src/upload.py")
    assert upload["confidence_level"] in {"high", "medium"}
    assert any("recent local Git changes" in reason for reason in upload["evidence"])
    assert any("test file" in reason for reason in upload["evidence"])
