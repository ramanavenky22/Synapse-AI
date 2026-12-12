from __future__ import annotations

from pathlib import Path

from synapse_ai.dependency_graph.parser_registry import parse_file_by_extension


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_python_parser_extracts_imports_definitions_and_calls(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "app.py",
        """import os
from helpers import clean

class Service:
    def run(self):
        return clean(os.getcwd())
""",
    )

    parsed = parse_file_by_extension(source, tmp_path)

    assert parsed.language == "python"
    assert not parsed.parse_errors
    assert {item.module for item in parsed.imports} == {"os", "helpers"}
    assert {item.qualified_name for item in parsed.classes} == {"Service"}
    assert {item.qualified_name for item in parsed.functions} == {"Service.run"}
    assert any(item.name == "clean" and item.caller == "Service.run" for item in parsed.calls)


def test_javascript_parser_extracts_imports_functions_classes_and_calls(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "app.js",
        """import helper from './helper.js';
class App {}
const run = () => helper();
run();
""",
    )

    parsed = parse_file_by_extension(source, tmp_path)

    assert parsed.language == "javascript"
    assert not parsed.parse_errors
    assert any(item.module == "./helper.js" for item in parsed.imports)
    assert {item.name for item in parsed.classes} == {"App"}
    assert {item.name for item in parsed.functions} == {"run"}
    assert any(item.name == "helper" for item in parsed.calls)


def test_invalid_python_is_reported_without_raising(tmp_path: Path) -> None:
    source = _write(tmp_path / "broken.py", "def broken(:\n    pass\n")

    parsed = parse_file_by_extension(source, tmp_path)

    assert parsed.language == "python"
    assert parsed.parse_errors
    assert parsed.functions == []
