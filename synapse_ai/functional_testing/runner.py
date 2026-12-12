from __future__ import annotations

from dataclasses import asdict, dataclass
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
from typing import Sequence


@dataclass(frozen=True)
class DiscoveredTestCommand:
    command: list[str]
    framework: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FunctionalTestResult:
    status: str
    passed: bool
    command: list[str]
    framework: str | None = None
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_seconds: float | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def discover_test_command(repo_root: Path) -> DiscoveredTestCommand | None:
    """Discover a conservative, non-mutating test command from repository files."""
    root = repo_root.expanduser().resolve(strict=False)
    if not root.is_dir():
        return None

    if (root / "package.json").is_file():
        return DiscoveredTestCommand(
            ["npm", "test"], "npm", "package.json found"
        )
    if (root / "go.mod").is_file():
        return DiscoveredTestCommand(
            ["go", "test", "./..."], "go", "go.mod found"
        )
    if (root / "pom.xml").is_file():
        return DiscoveredTestCommand(
            ["mvn", "test"], "maven", "pom.xml found"
        )
    if any((root / name).is_file() for name in ("gradlew", "build.gradle", "build.gradle.kts")):
        command = ["./gradlew", "test"] if (root / "gradlew").is_file() else ["gradle", "test"]
        return DiscoveredTestCommand(command, "gradle", "Gradle build file found")

    python_config = any(
        (root / name).is_file()
        for name in ("pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml")
    )
    has_python_tests = (root / "tests").is_dir() or any(root.glob("test_*.py"))
    if python_config or has_python_tests:
        return DiscoveredTestCommand(
            ["pytest", "-q"], "pytest", "Python test configuration or tests found"
        )
    return None


def _copy_repository(repo_root: Path, destination: Path) -> None:
    shutil.copytree(repo_root, destination, symlinks=True, dirs_exist_ok=True)


def _write_generated_tests(workspace: Path, generated_tests: Sequence[dict]) -> None:
    generated_root = workspace / "tests" / "synapse_generated"
    generated_root.mkdir(parents=True, exist_ok=True)
    for index, test in enumerate(generated_tests, start=1):
        path = str(test.get("path", f"test_generated_{index}.py"))
        # The generator already validates names; this is a second filesystem guard.
        original_name = Path(path).name
        if original_name != path or original_name in {"", ".", ".."}:
            raise ValueError(f"Unsafe generated test path: {path}")
        content = test.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError(f"Generated test {path} has no source content")
        safe_name = f"test_synapse_generated_{index}_{original_name}"
        (generated_root / safe_name).write_text(content, encoding="utf-8")


def run_functional_checks(
    repo_root: Path,
    discovered: DiscoveredTestCommand | None = None,
    *,
    generated_tests: Sequence[dict] | None = None,
    timeout: int = 300,
) -> FunctionalTestResult:
    """Run discovered tests in a temporary copy, leaving the task workspace unchanged."""
    selected = discovered or discover_test_command(repo_root)
    if selected is None:
        return FunctionalTestResult(
            status="not_discovered",
            passed=False,
            command=[],
            error="No supported test configuration or test files were found.",
        )
    if not repo_root.is_dir():
        return FunctionalTestResult(
            status="invalid_repository",
            passed=False,
            command=selected.command,
            framework=selected.framework,
            error=f"Repository is not a directory: {repo_root}",
        )

    with tempfile.TemporaryDirectory(prefix="synapse_ai_functional_") as temp_dir:
        workspace = Path(temp_dir) / "repo"
        try:
            _copy_repository(repo_root, workspace)
            if generated_tests:
                _write_generated_tests(workspace, generated_tests)
        except OSError as exc:
            return FunctionalTestResult(
                status="copy_failed",
                passed=False,
                command=selected.command,
                framework=selected.framework,
                error=str(exc),
            )
        except ValueError as exc:
            return FunctionalTestResult(
                status="generated_tests_rejected",
                passed=False,
                command=selected.command,
                framework=selected.framework,
                error=str(exc),
            )
        try:
            environment = os.environ.copy()
            existing_pythonpath = environment.get("PYTHONPATH", "")
            environment["PYTHONPATH"] = (
                str(workspace)
                if not existing_pythonpath
                else str(workspace) + os.pathsep + existing_pythonpath
            )
            completed = subprocess.run(
                selected.command,
                cwd=workspace,
                env=environment,
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            return FunctionalTestResult(
                status="timeout",
                passed=False,
                command=selected.command,
                framework=selected.framework,
                stdout=exc.stdout or "",
                stderr=exc.stderr or "",
                error=f"Tests exceeded the {timeout}-second timeout.",
            )
        except OSError as exc:
            return FunctionalTestResult(
                status="start_failed",
                passed=False,
                command=selected.command,
                framework=selected.framework,
                error=f"Could not start test command: {exc}",
            )

        passed = completed.returncode == 0
        return FunctionalTestResult(
            status="passed" if passed else "failed",
            passed=passed,
            command=selected.command,
            framework=selected.framework,
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )
