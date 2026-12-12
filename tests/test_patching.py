from __future__ import annotations

from pathlib import Path

from synapse_ai.patching.context import build_patch_context, build_patch_prompt
from synapse_ai.patching.ai_provider import _extract_response_text
from synapse_ai.patching.gemini_provider import _extract_gemini_text
from synapse_ai.patching.proposal import extract_unified_diff


def test_patch_context_includes_candidates_tests_and_bounded_source(tmp_path: Path) -> None:
    source = tmp_path / "src" / "upload.py"
    source.parent.mkdir(parents=True)
    source.write_text("def upload_file(size):\n    return size <= 10\n", encoding="utf-8")
    graph = {
        "nodes": [
            {"id": "src/upload.py", "type": "file"},
            {"id": "tests/test_upload.py", "type": "file"},
        ],
        "edges": [
            {"source": "tests/test_upload.py", "target": "src/upload.py", "type": "imports"}
        ],
        "summary": {"total_nodes": 2, "total_edges": 1},
    }
    localization = [
        {
            "rank": 1,
            "file_path": "src/upload.py",
            "score": 10,
            "confidence": 1.0,
            "confidence_level": "high",
            "evidence": ["stack trace match"],
        }
    ]

    context = build_patch_context(
        bug_report="Upload crashes for 100 MB files",
        localization=localization,
        graph=graph,
        parsed_files=[],
        repo_root=tmp_path,
    )

    assert context["review_only"] is True
    assert context["related_tests"] == ["tests/test_upload.py"]
    assert context["source_files"][0]["content"].startswith("def upload_file")
    assert "STRUCTURED_CHANGES" in build_patch_prompt(context)


def test_extract_unified_diff_does_not_modify_files() -> None:
    response = "ROOT_CAUSE\n```diff\n--- a/app.py\n+++ b/app.py\n@@\n-old\n+new\n```"

    assert extract_unified_diff(response).startswith("--- a/app.py")


def test_extract_response_text_supports_responses_api_shape() -> None:
    payload = {
        "output": [
            {"content": [{"type": "output_text", "text": "ROOT_CAUSE"}]},
            {"content": [{"type": "output_text", "text": "CONFIDENCE"}]},
        ]
    }

    assert _extract_response_text(payload) == "ROOT_CAUSE\nCONFIDENCE"


def test_extract_gemini_text_supports_generate_content_shape() -> None:
    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "ROOT_CAUSE"},
                        {"text": "CONFIDENCE"},
                    ]
                }
            }
        ]
    }

    assert _extract_gemini_text(payload) == "ROOT_CAUSE\nCONFIDENCE"
