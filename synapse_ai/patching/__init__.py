"""Safe, review-only patch-generation support."""

from synapse_ai.patching.context import build_patch_context, build_patch_prompt
from synapse_ai.patching.finding_context import build_finding_patch_context
from synapse_ai.patching.structured_patch import (
    StructuredChange,
    apply_structured_changes,
    extract_patch_diff,
    extract_structured_changes,
)
from synapse_ai.patching.ai_provider import AIProviderError, generate_patch_proposal
from synapse_ai.patching.proposal import extract_unified_diff
from synapse_ai.patching.gemini_provider import GeminiProviderError, generate_gemini_proposal

__all__ = [
    "AIProviderError",
    "build_patch_context",
    "build_patch_prompt",
    "build_finding_patch_context",
    "StructuredChange",
    "apply_structured_changes",
    "extract_patch_diff",
    "extract_structured_changes",
    "extract_unified_diff",
    "generate_patch_proposal",
    "GeminiProviderError",
    "generate_gemini_proposal",
]
