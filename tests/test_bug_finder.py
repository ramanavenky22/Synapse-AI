from __future__ import annotations

from synapse_ai.bug_finder.detectors import find_automatic_bugs


def test_bug_finder_detects_parse_errors_unresolved_symbols_and_cycles() -> None:
    manifest = {
        "source_files": [
            {"original_path": "src/a.py"},
            {"original_path": "src/b.py"},
        ]
    }
    parsed_files = [
        {
            "file_path": "src/a.py",
            "parse_errors": ["syntax_error"],
        }
    ]
    dependencies = [
        {
            "source_file": "src/b.py",
            "import_module": ".missing",
            "line_no": 2,
            "is_external": True,
            "resolution_status": "external_or_unresolved",
        }
    ]
    graph = {
        "nodes": [
            {"id": "src/a.py", "type": "file"},
            {"id": "src/b.py", "type": "file"},
            {"id": "symbol::missing", "type": "unresolved_symbol"},
        ],
        "edges": [
            {"source": "src/a.py", "target": "src/b.py", "type": "imports"},
            {"source": "src/b.py", "target": "src/a.py", "type": "imports"},
            {"source": "src/b.py::run", "target": "symbol::missing", "type": "calls_unresolved", "line_no": 8},
        ],
    }

    findings = find_automatic_bugs(
        manifest=manifest,
        parsed_files=parsed_files,
        dependencies=dependencies,
        graph=graph,
    )
    finding_types = {finding["type"] for finding in findings}

    assert "parse_error" in finding_types
    assert "unresolved_internal_import" in finding_types
    assert "unresolved_symbol" in finding_types
    assert "circular_dependency" in finding_types
    assert all(finding["id"].startswith("finding-") for finding in findings)


def test_bug_finder_does_not_report_normal_external_import_as_internal_bug() -> None:
    findings = find_automatic_bugs(
        manifest={"source_files": [{"original_path": "app.py"}]},
        parsed_files=[{"file_path": "app.py", "parse_errors": []}],
        dependencies=[
            {
                "source_file": "app.py",
                "import_module": "requests",
                "is_external": True,
                "resolution_status": "external_or_unresolved",
            }
        ],
        graph={"nodes": [], "edges": []},
    )

    assert findings == []
