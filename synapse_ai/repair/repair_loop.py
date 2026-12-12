from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from synapse_ai.patching.proposal import extract_unified_diff
from synapse_ai.patching.structured_patch import extract_patch_diff
from synapse_ai.validation.patch_validator import validate_patch


@dataclass
class RepairAttempt:
    attempt: int
    proposal: str
    diff: str
    validation: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RepairLoopResult:
    status: str
    attempts: list[RepairAttempt] = field(default_factory=list)
    final_proposal: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "attempts": [attempt.to_dict() for attempt in self.attempts],
            "final_proposal": self.final_proposal,
            "error": self.error,
        }


def _retry_prompt(base_prompt: str, attempt: RepairAttempt) -> str:
    validation = attempt.validation
    stdout = str(validation.get("stdout", ""))[-8_000:]
    stderr = str(validation.get("stderr", ""))[-8_000:]
    return (
        f"{base_prompt}\n\n"
        "REPAIR RETRY CONTEXT\n"
        f"Previous attempt number: {attempt.attempt}\n"
        f"Previous validation status: {validation.get('status')}\n"
        "The previous repair attempt failed. Diagnose the test or apply output "
        "and return a revised proposal. Do not repeat the same failed change. "
        "Your response must contain a STRUCTURED_CHANGES JSON block in a ```json "
        "block with files, path, exact old_text, and new_text fields. Do not "
        "return a unified diff. If you cannot produce a safe change, return an "
        "empty files list and explain why.\n"
        f"STDOUT:\n{stdout}\n"
        f"STDERR:\n{stderr}\n"
    )


def run_repair_loop(
    *,
    repo_root: Path,
    base_prompt: str,
    test_command: str | Sequence[str],
    generate_proposal: Callable[[str], str],
    initial_proposal: str | None = None,
    max_attempts: int = 6,
    timeout: int = 300,
    generated_tests: Sequence[dict] | None = None,
) -> RepairLoopResult:
    """Iteratively generate and validate proposals without modifying repo_root."""
    return run_repair_loop_with_validator(
        base_prompt=base_prompt,
        generate_proposal=generate_proposal,
        validate_proposal=lambda diff: validate_patch(
            repo_root=repo_root,
            diff_text=diff,
            test_command=test_command,
            generated_tests=generated_tests,
            timeout=timeout,
        ).to_dict(),
        initial_proposal=initial_proposal,
        max_attempts=max_attempts,
        proposal_to_diff=lambda proposal: extract_patch_diff(repo_root, proposal),
    )


def run_repair_loop_with_validator(
    *,
    base_prompt: str,
    generate_proposal: Callable[[str], str],
    validate_proposal: Callable[[str], dict[str, Any]],
    proposal_to_diff: Callable[[str], str] | None = None,
    initial_proposal: str | None = None,
    max_attempts: int = 3,
) -> RepairLoopResult:
    """Run the repair loop with detector, test, or runtime validation evidence."""
    if max_attempts <= 0:
        return RepairLoopResult(
            status="invalid_configuration",
            error="max_attempts must be positive",
        )

    attempts: list[RepairAttempt] = []
    proposal = initial_proposal
    prompt = base_prompt

    for attempt_number in range(1, max_attempts + 1):
        if proposal is None:
            try:
                proposal = generate_proposal(prompt)
            except Exception as exc:
                return RepairLoopResult(
                    status="generation_failed",
                    attempts=attempts,
                    error=str(exc),
                )

        diff = (
            proposal_to_diff(proposal)
            if proposal_to_diff is not None
            else extract_unified_diff(proposal)
        )
        validation = validate_proposal(diff)
        repair_attempt = RepairAttempt(
            attempt=attempt_number,
            proposal=proposal,
            diff=diff,
            validation=validation,
        )
        attempts.append(repair_attempt)

        if validation.get("passed"):
            return RepairLoopResult(
                status="passed",
                attempts=attempts,
                final_proposal=proposal,
            )

        if attempt_number == max_attempts:
            break

        prompt = _retry_prompt(base_prompt, repair_attempt)
        proposal = None

    return RepairLoopResult(
        status="max_attempts_reached",
        attempts=attempts,
        final_proposal=attempts[-1].proposal if attempts else None,
    )
