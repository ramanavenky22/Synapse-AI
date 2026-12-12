from pathlib import Path

from synapse_ai.patching.finding_context import build_finding_patch_context


def test_automatic_finding_becomes_ai_patch_context(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "def run():\n    return missing()\n", encoding="utf-8"
    )
    finding = {
        "id": "finding-001",
        "type": "unresolved_symbol",
        "severity": "medium",
        "confidence": 0.78,
        "file_path": "app.py",
        "line_no": 2,
        "message": "Call target could not be matched to a definition: missing",
        "evidence": ["Caller: app.py::run", "Target node: symbol::missing"],
    }

    context = build_finding_patch_context(
        finding=finding,
        graph={"summary": {}, "nodes": [], "edges": []},
        parsed_files=[{"file_path": "app.py", "functions": ["run"]}],
        repo_root=tmp_path,
    )

    assert "unresolved_symbol" in context["bug_report"]
    assert context["candidates"][0]["file_path"] == "app.py"
    assert context["automatic_finding"]["id"] == "finding-001"
