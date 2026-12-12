from __future__ import annotations

import re


def _normalize_diff(diff: str) -> str:
    lines: list[str] = []
    for line in diff.splitlines():
        # Some model responses escape unified-diff markers as \--- / \+++.
        if line.startswith(r"\--- ") or line.startswith(r"\+++ "):
            line = line[1:]
        elif line.startswith(r"\-") or line.startswith(r"\+"):
            line = line[1:]
        lines.append(line)
    normalized = "\n".join(lines).strip()
    return _repair_hunk_counts(normalized)


def _repair_hunk_counts(diff: str) -> str:
    """Correct model-generated hunk counts from the actual hunk contents."""
    lines = diff.splitlines()
    output: list[str] = []
    hunk_index = 0
    header_pattern = re.compile(
        r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? "
        r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@(?P<suffix>.*)$"
    )
    while hunk_index < len(lines):
        line = lines[hunk_index]
        match = header_pattern.match(line)
        if not match:
            output.append(line)
            hunk_index += 1
            continue
        body: list[str] = []
        cursor = hunk_index + 1
        while cursor < len(lines) and not lines[cursor].startswith(("@@ ", "diff --git ")):
            body.append(lines[cursor])
            cursor += 1
        old_count = sum(1 for item in body if not item.startswith("+"))
        new_count = sum(1 for item in body if not item.startswith("-"))
        old_count -= sum(1 for item in body if item.startswith("\\ No newline"))
        new_count -= sum(1 for item in body if item.startswith("\\ No newline"))
        suffix = match.group("suffix") or ""
        output.append(
            f"@@ -{match.group('old_start')},{old_count} "
            f"+{match.group('new_start')},{new_count} @@{suffix}"
        )
        output.extend(body)
        hunk_index = cursor
    return "\n".join(output)


def _first_diff_block(diff: str) -> str:
    """Keep one diff and remove model sections appended after it."""
    second = diff.find("diff --git ", 1)
    if second >= 0:
        diff = diff[:second]
    for marker in ("\nTEST_PLAN", "\nCONFIDENCE", "\nROOT_CAUSE", "\nREASONING"):
        position = diff.find(marker)
        if position >= 0:
            diff = diff[:position]
    return _normalize_diff(diff)


def extract_unified_diff(response: str) -> str:
    """Extract a unified diff from an AI response without applying it."""
    if not isinstance(response, str) or not response.strip():
        return ""
    fenced = re.search(r"```diff\s*(?P<diff>.*?)```", response, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        diff = _first_diff_block(fenced.group("diff"))
        return diff + "\n" if diff else ""
    marker = response.find("diff --git ")
    if marker >= 0:
        diff = _first_diff_block(response[marker:])
        return diff + "\n" if diff else ""
    return ""
