from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Sequence

from synapse_ai.bug_finder.detectors import find_automatic_bugs
from synapse_ai.dependency_graph.graph_builder import build_dependency_graph
from synapse_ai.dependency_graph.import_resolver import resolve_all_imports
from synapse_ai.dependency_graph.parser_registry import parse_file_by_extension
from synapse_ai.ingestion.pipeline import build_repository_manifest
from synapse_ai.ingestion.repo_loader import RepositoryContext
from synapse_ai.runtime_testing.scenario_runner import RuntimeScenario, run_runtime_scenario
from synapse_ai.validation.patch_validator import validate_patch


@dataclass
class FinalValidationResult:
    status: str
    passed: bool
    required_runs: int
    completed_runs: int
    runs: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _apply_to_copy(repo_root: Path, diff_text: str) -> tuple[Path | None, tempfile.TemporaryDirectory | None, str | None]:
    holder = tempfile.TemporaryDirectory(prefix="synapse_ai_recheck_")
    workspace = Path(holder.name) / "repo"
    try:
        shutil.copytree(repo_root, workspace, symlinks=True, dirs_exist_ok=True)
        result = subprocess.run(
            ["git", "apply", "--check", "--whitespace=nowarn", "-"],
            cwd=workspace,
            input=diff_text,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            holder.cleanup()
            return None, None, result.stderr or "Patch could not be applied."
        result = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=workspace,
            input=diff_text,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            holder.cleanup()
            return None, None, result.stderr or "Patch application failed."
        return workspace, holder, None
    except OSError as exc:
        holder.cleanup()
        return None, None, str(exc)


def _rebuild_findings(workspace: Path) -> list[dict[str, Any]]:
    manifest = build_repository_manifest(
        RepositoryContext(local_path=workspace),
        include_directory_tree=False,
    )
    parsed_files: list[dict[str, Any]] = []
    for item in manifest.get("source_files", []):
        if not isinstance(item, dict) or not item.get("absolute_path"):
            continue
        parsed = parse_file_by_extension(
            Path(str(item["absolute_path"])),
            workspace,
            item.get("extension"),
        )
        parsed_files.append(parsed.to_dict())
    dependencies = resolve_all_imports(manifest, parsed_files)
    graph = build_dependency_graph(manifest, parsed_files, dependencies)
    return find_automatic_bugs(
        manifest=manifest,
        parsed_files=parsed_files,
        dependencies=dependencies,
        graph=graph,
    )


def _original_finding_remains(
    original_finding: dict[str, Any] | None,
    findings: list[dict[str, Any]],
) -> bool:
    if not original_finding:
        return False
    target_type = original_finding.get("type")
    target_file = original_finding.get("file_path")
    return any(
        item.get("type") == target_type
        and (not target_file or item.get("file_path") == target_file)
        for item in findings
    )


def validate_final_patch(
    *,
    repo_root: Path,
    diff_text: str,
    test_command: str | Sequence[str] | None,
    generated_tests: Sequence[dict] | None = None,
    runtime_scenario: RuntimeScenario | None = None,
    original_finding: dict[str, Any] | None = None,
    repeat_count: int = 3,
    timeout: int = 300,
) -> FinalValidationResult:
    """Run the complete final validation pipeline in fresh workspaces."""
    if repeat_count < 1 or repeat_count > 3:
        return FinalValidationResult(
            status="invalid_configuration",
            passed=False,
            required_runs=repeat_count,
            completed_runs=0,
            error="repeat_count must be between 1 and 3.",
        )
    if not diff_text.strip():
        return FinalValidationResult(
            status="invalid_patch",
            passed=False,
            required_runs=repeat_count,
            completed_runs=0,
            error="No unified diff was provided.",
        )

    run_results: list[dict[str, Any]] = []
    for run_number in range(1, repeat_count + 1):
        test_result = validate_patch(
            repo_root,
            diff_text,
            test_command,
            generated_tests=generated_tests,
            timeout=timeout,
        )
        result: dict[str, Any] = {
            "run": run_number,
            "tests": test_result.to_dict(),
            "runtime": None,
            "dependency_graph_rebuilt": False,
            "remaining_original_finding": None,
            "passed": False,
        }
        if not test_result.passed:
            run_results.append(result)
            return FinalValidationResult(
                status="tests_failed",
                passed=False,
                required_runs=repeat_count,
                completed_runs=run_number,
                runs=run_results,
            )

        if runtime_scenario is not None:
            patched, holder, error = _apply_to_copy(repo_root, diff_text)
            if error or patched is None or holder is None:
                result["runtime"] = {"status": "patch_failed", "passed": False, "error": error}
                run_results.append(result)
                return FinalValidationResult("runtime_failed", False, repeat_count, run_number, run_results)
            try:
                runtime_result = run_runtime_scenario(patched, runtime_scenario).to_dict()
            finally:
                holder.cleanup()
            result["runtime"] = runtime_result
            if not runtime_result.get("passed"):
                run_results.append(result)
                return FinalValidationResult("runtime_failed", False, repeat_count, run_number, run_results)

        patched, holder, error = _apply_to_copy(repo_root, diff_text)
        if error or patched is None or holder is None:
            result["dependency_graph_error"] = error
            run_results.append(result)
            return FinalValidationResult("reanalysis_failed", False, repeat_count, run_number, run_results)
        try:
            findings = _rebuild_findings(patched)
        except Exception as exc:  # defensive validation boundary
            holder.cleanup()
            result["dependency_graph_error"] = str(exc)
            run_results.append(result)
            return FinalValidationResult("reanalysis_failed", False, repeat_count, run_number, run_results)
        finally:
            if holder is not None:
                holder.cleanup()
        result["dependency_graph_rebuilt"] = True
        remains = _original_finding_remains(original_finding, findings)
        result["remaining_original_finding"] = remains
        if remains:
            result["finding_count"] = len(findings)
            run_results.append(result)
            return FinalValidationResult("finding_remains", False, repeat_count, run_number, run_results)
        result["passed"] = True
        run_results.append(result)

    return FinalValidationResult("passed", True, repeat_count, repeat_count, run_results)
