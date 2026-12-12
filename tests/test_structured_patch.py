from pathlib import Path

from synapse_ai.patching.structured_patch import (
    apply_structured_changes,
    extract_patch_diff,
    extract_structured_changes,
)


def test_structured_changes_apply_exactly_once(tmp_path: Path) -> None:
    source = tmp_path / "stock_app.py"
    source.write_text('value = f"{q.company:+.2f}%"\n', encoding="utf-8")
    response = '''```json
{"files":[{"path":"stock_app.py","old_text":"f\\\"{q.company:+.2f}%\\\"","new_text":"f\\\"{q.percent:+.2f}%\\\""}]}
```'''

    changes = extract_structured_changes(response)
    result = apply_structured_changes(tmp_path, changes)

    assert result["applied"] is True
    assert "q.percent" in source.read_text(encoding="utf-8")


def test_structured_changes_generate_clean_diff(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    response = '''{"files":[{"path":"app.py","old_text":"VALUE = 1","new_text":"VALUE = 2"}]}'''

    diff = extract_patch_diff(tmp_path, response)

    assert "diff --git a/app.py b/app.py" in diff
    assert "-VALUE = 1" in diff
    assert "+VALUE = 2" in diff


def test_structured_changes_accept_inline_and_repeated_sections(tmp_path: Path) -> None:
    source = tmp_path / "stock_app.py"
    source.write_text('col3.metric("Percent", f"{q.company:+.2f}%")\n', encoding="utf-8")
    response = '''ROOT_CAUSE The company field is a string.
STRUCTURED_CHANGES
{"files":[{"path":"stock_app.py","old_text":"col3.metric(\\"Percent\\", f\\"{q.company:+.2f}%\\")","new_text":"col3.metric(\\"Percent\\", f\\"{q.percent:+.2f}%\\")"}]}
STRUCTURED_CHANGES
```json
{"files":[{"path":"stock_app.py","old_text":"col3.metric(\\"Percent\\", f\\"{q.company:+.2f}%\\")","new_text":"col3.metric(\\"Percent\\", f\\"{q.percent:+.2f}%\\")"}]}
```'''

    changes = extract_structured_changes(response)

    assert len(changes) == 1
    assert extract_patch_diff(tmp_path, response)
