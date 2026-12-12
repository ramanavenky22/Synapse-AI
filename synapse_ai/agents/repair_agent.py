from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence
import os

from synapse_ai.repair.repair_loop import RepairLoopResult, run_repair_loop


class LangChainRepairAgentError(RuntimeError):
    """Raised when the optional LangChain repair agent cannot run."""


def _langchain_generate(prompt: str) -> str:
    try:
        from langchain.agents import create_agent
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as exc:
        raise LangChainRepairAgentError(
            "Install LangChain support with: "
            "python -m pip install langchain langchain-google-genai"
        ) from exc

    api_key = os.environ.get("GEMINI_API_KEY")
    model_name = os.environ.get("SYNAPSE_AI_MODEL")
    if not api_key:
        raise LangChainRepairAgentError("GEMINI_API_KEY is not configured.")
    if not model_name:
        raise LangChainRepairAgentError("SYNAPSE_AI_MODEL is not configured.")

    model = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0,
    )
    agent = create_agent(
        model=model,
        tools=[],
        system_prompt=(
            "You are Synapse's Repair Agent. Analyze the supplied bug evidence "
            "and return exactly one review-only STRUCTURED_CHANGES JSON block "
            "inside a ```json code block. Use files with path, exact old_text, "
            "and new_text fields. Do not return a unified diff. "
            "Do not claim a fix is valid without test evidence. If evidence is "
            "insufficient, return an empty diff and explain why."
        ),
    )
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    messages = result.get("messages", []) if isinstance(result, dict) else []
    for message in reversed(messages):
        content = getattr(message, "content", None)
        if isinstance(content, str) and content.strip():
            return content
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return message["content"]
    raise LangChainRepairAgentError("LangChain returned no repair proposal.")


def run_langchain_repair_agent(
    *,
    repo_root: Path,
    repair_prompt: str,
    test_command: str | Sequence[str],
    initial_proposal: str | None = None,
    generated_tests: Sequence[dict] | None = None,
    max_attempts: int = 6,
    timeout: int = 300,
) -> RepairLoopResult:
    """Run a LangChain repair agent with Synapse's isolated validation loop."""
    return run_repair_loop(
        repo_root=repo_root,
        base_prompt=repair_prompt,
        test_command=test_command,
        generate_proposal=_langchain_generate,
        initial_proposal=initial_proposal,
        generated_tests=generated_tests,
        max_attempts=max_attempts,
        timeout=timeout,
    )
