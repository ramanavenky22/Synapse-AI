from __future__ import annotations

from dataclasses import dataclass
import difflib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
from typing import Any, Sequence


@dataclass(frozen=True)
class StructuredChange:
    path: str
    old_text: str
    new_text: str

    def to_dict(self) -> dict[str, str]:
        return {
            "path": self.path,
            "old_text": self.old_text,
            "new_text": self.new_text,
        }


def extract_structured_changes(response: str) -> list[StructuredChange]:
    """Extract safe changes from fenced, inline, or duplicated JSON sections.

    Gemini may repeat a proposal or place the JSON immediately after the
    ``STRUCTURED_CHANGES`` label.  Parsing JSON objects individually avoids a
    later repeated section making an otherwise valid first section invalid.
    """
    text = response.strip()
    candidates: list[str] = []
    candidates.extend(
        match.group(1).strip()
        for match in re.finditer(r"```(?:json)?\s*\n?(.*?)```", text, re.IGNORECASE | re.DOTALL)
    )

    decoder = json.JSONDecoder()
    for start, character in enumerate(text):
        if character != "{":
            continue
        try:
            _, end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        candidates.append(text[start : start + end])

    for candidate in candidates:
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get("files"), list):
            continue

        changes: list[StructuredChange] = []
        for item in payload["files"]:
            if not isinstance(item, dict):
                continue
            path, old_text, new_text = item.get("path"), item.get("old_text"), item.get("new_text")
            if not all(isinstance(value, str) for value in (path, old_text, new_text)):
                continue
            normalized = path.replace("\\", "/").lstrip("/")
            pure = PurePosixPath(normalized)
            if not normalized or ".." in pure.parts or pure.is_absolute():
                continue
            changes.append(StructuredChange(normalized, old_text, new_text))
        if changes:
            return changes
    return []


def apply_structured_changes(repo_root: Path, changes: Sequence[StructuredChange]) -> dict[str, Any]:
    """Apply exact replacements to an isolated workspace only."""
    if not repo_root.is_dir():
        return {"applied": False, "status": "invalid_workspace", "error": str(repo_root)}
    applied: list[str] = []
    try:
        for change in changes:
            root = repo_root.resolve(strict=False)
            target = (root / change.path).resolve(strict=False)
            target.relative_to(root)
            if not target.is_file():
                return {"applied": False, "status": "file_not_found", "error": change.path}
            content = target.read_text(encoding="utf-8")
            count = content.count(change.old_text)
            if count != 1:
                return {
                    "applied": False,
                    "status": "old_text_mismatch",
                    "error": f"Expected one match in {change.path}, found {count}.",
                }
            target.write_text(content.replace(change.old_text, change.new_text, 1), encoding="utf-8")
            applied.append(change.path)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return {"applied": False, "status": "apply_failed", "error": str(exc), "files": applied}
    return {"applied": True, "status": "applied", "files": applied}


def structured_changes_to_diff(repo_root: Path, changes: Sequence[StructuredChange]) -> str:
    """Apply changes in a temporary copy and generate a clean unified diff."""
    with tempfile.TemporaryDirectory(prefix="synapse_ai_structured_") as temp_dir:
        modified = Path(temp_dir) / "repo"
        shutil.copytree(repo_root, modified, symlinks=True, dirs_exist_ok=True)
        result = apply_structured_changes(modified, changes)
        if not result.get("applied"):
            return ""
        chunks: list[str] = []
        for path in result.get("files", []):
            before = (repo_root / path).read_text(encoding="utf-8").splitlines(keepends=True)
            after = (modified / path).read_text(encoding="utf-8").splitlines(keepends=True)
            chunks.append(f"diff --git a/{path} b/{path}\n")
            chunks.extend(
                difflib.unified_diff(
                    before,
                    after,
                    fromfile=f"a/{path}",
                    tofile=f"b/{path}",
                )
            )
        return "".join(chunks)


def extract_patch_diff(repo_root: Path, response: str) -> str:
    """Prefer structured changes; retain legacy unified-diff compatibility."""
    changes = extract_structured_changes(response)
    if changes:
        return structured_changes_to_diff(repo_root, changes)
    from synapse_ai.patching.proposal import extract_unified_diff

    return extract_unified_diff(response)
