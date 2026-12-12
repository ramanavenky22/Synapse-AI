from __future__ import annotations

from pathlib import Path

from synapse_ai.dependency_graph.graph_builder import build_dependency_graph
from synapse_ai.dependency_graph.import_resolver import resolve_all_imports
from synapse_ai.dependency_graph.parser_registry import parse_file_by_extension
from synapse_ai.ingestion.pipeline import build_repository_manifest
from synapse_ai.ingestion.repo_loader import RepositoryContext


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_internal_and_external_imports_are_resolved_and_graphed(tmp_path: Path) -> None:
    _write(tmp_path / "pkg" / "__init__.py", "")
    helper = _write(
        tmp_path / "pkg" / "helper.py",
        "def clean(value):\n    return value.strip()\n",
    )
    app = _write(
        tmp_path / "app.py",
        "from pkg.helper import clean\nimport requests\n\ndef run(value):\n    return clean(value)\n",
    )

    manifest = build_repository_manifest(
        RepositoryContext(local_path=tmp_path),
        include_directory_tree=False,
    )
    parsed_files = [
        parse_file_by_extension(path, tmp_path).to_dict()
        for path in (app, helper)
    ]
    dependencies = resolve_all_imports(manifest, parsed_files)
    graph = build_dependency_graph(manifest, parsed_files, dependencies)

    internal = [d for d in dependencies if not d["is_external"]]
    external = [d for d in dependencies if d["is_external"]]
    assert any(d["target_file"] == "pkg/helper.py" for d in internal)
    assert any(d["import_module"] == "requests" for d in external)
    assert graph["summary"]["file_nodes"] == 2
    assert graph["summary"]["import_edges"] == 2
    assert graph["summary"]["definition_edges"] >= 1


def test_relative_python_import_resolves_from_package_context(tmp_path: Path) -> None:
    _write(tmp_path / "pkg" / "__init__.py", "")
    helper = _write(tmp_path / "pkg" / "helper.py", "def clean(value):\n    return value\n")
    app = _write(tmp_path / "pkg" / "app.py", "from .helper import clean\n")

    manifest = build_repository_manifest(
        RepositoryContext(local_path=tmp_path),
        include_directory_tree=False,
    )
    parsed = [parse_file_by_extension(path, tmp_path).to_dict() for path in (app, helper)]
    dependencies = resolve_all_imports(manifest, parsed)

    assert dependencies[0]["target_file"] == "pkg/helper.py"
    assert dependencies[0]["resolution_status"] == "resolved"


def test_relative_javascript_import_resolves_extensions_and_index_files(tmp_path: Path) -> None:
    _write(tmp_path / "src" / "utils.js", "export function clean(value) { return value; }\n")
    app = _write(tmp_path / "src" / "app.ts", "import { clean } from './utils';\n")

    manifest = build_repository_manifest(
        RepositoryContext(local_path=tmp_path),
        include_directory_tree=False,
    )
    parsed = [parse_file_by_extension(app, tmp_path).to_dict()]
    dependencies = resolve_all_imports(manifest, parsed)

    assert dependencies[0]["target_file"] == "src/utils.js"
    assert dependencies[0]["resolution_status"] == "resolved"


def test_graph_deduplicates_same_edge() -> None:
    parsed_files = [
        {
            "file_path": "app.py",
            "absolute_path": "/tmp/app.py",
            "language": "python",
            "imports": [],
            "functions": [
                {"name": "run", "qualified_name": "run", "line_start": 1, "line_end": 1},
            ],
            "classes": [],
            "calls": [],
            "parse_errors": [],
        }
    ]

    graph = build_dependency_graph({}, parsed_files, [])

    assert graph["summary"]["total_nodes"] == 2
    assert graph["summary"]["total_edges"] == 1
    assert graph["summary"]["definition_edges"] == 1
