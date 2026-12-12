from __future__ import annotations

from dataclasses import asdict, dataclass
import os
import shlex
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Sequence

from synapse_ai.ingestion.repo_loader import (
    cleanup_temporary_repository,
    load_repository,
)


@dataclass
class ValidationResult:
    status: str
    passed: bool
    patch_applied: bool
    test_command: list[str]
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def apply_patch_to_workspace(repo_root: Path, diff_text: str) -> dict:
    """Apply an approved diff to the isolated task workspace only."""
    if not diff_text.strip():
        return {
            "status": "invalid_patch",
            "applied": False,
            "error": "No unified diff was provided.",
        }
    if not repo_root.is_dir():
        return {
            "status": "invalid_workspace",
            "applied": False,
            "error": f"Workspace is not a directory: {repo_root}",
        }

    check = subprocess.run(
        ["git", "apply", "--check", "--whitespace=nowarn", "-"],
        cwd=repo_root,
        input=diff_text,
        text=True,
        capture_output=True,
        check=False,
    )
    if check.returncode != 0:
        return {
            "status": "patch_rejected",
            "applied": False,
            "stdout": check.stdout,
            "stderr": check.stderr,
            "error": "The approved diff no longer applies cleanly.",
        }

    result = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        cwd=repo_root,
        input=diff_text,
        text=True,
        capture_output=True,
        check=False,
    )
    return {
        "status": "applied" if result.returncode == 0 else "apply_failed",
        "applied": result.returncode == 0,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "error": None if result.returncode == 0 else "Patch application failed.",
    }


def _normalize_command(command: str | Sequence[str] | None) -> list[str]:
    if command is None:
        return []
    if isinstance(command, str):
        return shlex.split(command)
    return [str(part) for part in command]


def _copy_repository(repo_root: Path, destination: Path) -> None:
    shutil.copytree(repo_root, destination, symlinks=True, dirs_exist_ok=True)


def _write_generated_tests(workspace: Path, generated_tests: Sequence[dict]) -> None:
    destination = workspace / "tests" / "synapse_generated"
    destination.mkdir(parents=True, exist_ok=True)
    for index, test in enumerate(generated_tests, start=1):
        original_name = Path(str(test.get("path", f"test_generated_{index}.py"))).name
        content = test.get("content")
        if original_name != str(test.get("path", original_name)) or not original_name.startswith("test_"):
            raise ValueError(f"Unsafe generated test path: {original_name}")
        if not isinstance(content, str) or not content.strip():
            raise ValueError(f"Generated test {original_name} has no source content")
        name = f"test_synapse_generated_{index}_{original_name}"
        (destination / name).write_text(content, encoding="utf-8")


def validate_patch(
    repo_root: Path,
    diff_text: str,
    test_command: str | Sequence[str] | None,
    *,
    generated_tests: Sequence[dict] | None = None,
    timeout: int = 300,
) -> ValidationResult:
    """Apply a unified diff and run tests in an isolated temporary copy."""
    command = _normalize_command(test_command)
    if not diff_text.strip():
        return ValidationResult(
            status="invalid_patch",
            passed=False,
            patch_applied=False,
            test_command=command,
            error="No unified diff was provided.",
        )
    if not command:
        return ValidationResult(
            status="not_run",
            passed=False,
            patch_applied=False,
            test_command=[],
            error="No test command was provided.",
        )
    if not repo_root.is_dir():
        return ValidationResult(
            status="invalid_repository",
            passed=False,
            patch_applied=False,
            test_command=command,
            error=f"Repository is not a directory: {repo_root}",
        )

    with tempfile.TemporaryDirectory(prefix="synapse_ai_validation_") as temp_dir:
        workspace = Path(temp_dir) / "repo"
        try:
            _copy_repository(repo_root, workspace)
            if generated_tests:
                _write_generated_tests(workspace, generated_tests)
        except OSError as exc:
            return ValidationResult(
                status="copy_failed",
                passed=False,
                patch_applied=False,
                test_command=command,
                error=f"Could not create temporary workspace: {exc}",
            )
        except ValueError as exc:
            return ValidationResult(
                status="generated_tests_rejected",
                passed=False,
                patch_applied=False,
                test_command=command,
                error=str(exc),
            )

        apply_check = subprocess.run(
            ["git", "apply", "--check", "--whitespace=nowarn", "-"],
            cwd=workspace,
            input=diff_text,
            text=True,
            capture_output=True,
            check=False,
        )
        if apply_check.returncode != 0:
            return ValidationResult(
                status="patch_rejected",
                passed=False,
                patch_applied=False,
                test_command=command,
                exit_code=apply_check.returncode,
                stdout=apply_check.stdout,
                stderr=apply_check.stderr,
                error="The proposed diff could not be applied.",
            )

        apply_result = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=workspace,
            input=diff_text,
            text=True,
            capture_output=True,
            check=False,
        )
        if apply_result.returncode != 0:
            return ValidationResult(
                status="patch_apply_failed",
                passed=False,
                patch_applied=False,
                test_command=command,
                exit_code=apply_result.returncode,
                stdout=apply_result.stdout,
                stderr=apply_result.stderr,
                error="The proposed diff failed during application.",
            )

        try:
            test_environment = os.environ.copy()
            existing_pythonpath = test_environment.get("PYTHONPATH", "")
            test_environment["PYTHONPATH"] = os.pathsep.join(
                part for part in (str(workspace), existing_pythonpath) if part
            )
            test_result = subprocess.run(
                command,
                cwd=workspace,
                env=test_environment,
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            return ValidationResult(
                status="test_timeout",
                passed=False,
                patch_applied=True,
                test_command=command,
                stdout=exc.stdout or "",
                stderr=exc.stderr or "",
                error=f"Tests exceeded the {timeout}-second timeout.",
            )
        except OSError as exc:
            return ValidationResult(
                status="test_start_failed",
                passed=False,
                patch_applied=True,
                test_command=command,
                error=f"Could not start test command: {exc}",
            )

        passed = test_result.returncode == 0
        return ValidationResult(
            status="passed" if passed else "tests_failed",
            passed=passed,
            patch_applied=True,
            test_command=command,
            exit_code=test_result.returncode,
            stdout=test_result.stdout,
            stderr=test_result.stderr,
        )


def validate_patch_for_repository(
    repo_input: str,
    diff_text: str,
    test_command: str | Sequence[str] | None,
    *,
    timeout: int = 300,
) -> ValidationResult:
    """Load a local/GitHub repository, validate in a temp copy, then clean up."""
    repo_context = None
    try:
        repo_context = load_repository(repo_input)
        return validate_patch(
            repo_context.local_path,
            diff_text,
            test_command,
            timeout=timeout,
        )
    except (FileNotFoundError, NotADirectoryError, RuntimeError, ValueError) as exc:
        return ValidationResult(
            status="repository_load_failed",
            passed=False,
            patch_applied=False,
            test_command=_normalize_command(test_command),
            error=str(exc),
        )
    finally:
        if repo_context is not None:
            cleanup_temporary_repository(repo_context)
