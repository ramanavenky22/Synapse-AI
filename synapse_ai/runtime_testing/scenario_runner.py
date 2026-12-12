from __future__ import annotations

from dataclasses import asdict, dataclass
import http.client
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
from urllib.parse import urlsplit


@dataclass(frozen=True)
class RuntimeScenario:
    start_command: list[str]
    url: str
    method: str = "GET"
    expected_status: int = 200
    request_body: str = ""
    upload_size_mb: int = 0
    content_type: str = "application/octet-stream"
    startup_timeout: int = 30
    request_timeout: int = 30


@dataclass
class RuntimeScenarioResult:
    status: str
    passed: bool
    command: list[str]
    url: str
    method: str
    expected_status: int
    actual_status: int | None = None
    response_body: str = ""
    stdout: str = ""
    stderr: str = ""
    duration_seconds: float | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _copy_repository(repo_root: Path, destination: Path) -> None:
    shutil.copytree(repo_root, destination, symlinks=True, dirs_exist_ok=True)


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
        process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


def _read_log(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-12_000:]
    except OSError:
        return ""


def _request(scenario: RuntimeScenario) -> tuple[int, str]:
    parsed = urlsplit(scenario.url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Runtime scenarios require an HTTP or HTTPS URL.")
    if parsed.scheme == "https":
        connection: http.client.HTTPConnection = http.client.HTTPSConnection(
            parsed.hostname, parsed.port, timeout=scenario.request_timeout
        )
    else:
        connection = http.client.HTTPConnection(
            parsed.hostname, parsed.port, timeout=scenario.request_timeout
        )
    path = parsed.path or "/"
    if parsed.query:
        path += f"?{parsed.query}"

    body = scenario.request_body.encode("utf-8")
    if scenario.upload_size_mb:
        if scenario.upload_size_mb < 1 or scenario.upload_size_mb > 512:
            raise ValueError("upload_size_mb must be between 1 and 512.")
        body = b""
        remaining = scenario.upload_size_mb * 1024 * 1024
        connection.connect()
        connection.putrequest(scenario.method.upper(), path)
        connection.putheader("Content-Type", scenario.content_type)
        connection.putheader("Content-Length", str(remaining))
        connection.endheaders()
        chunk = b"SYNAPSE_TEST" * 8192
        while remaining:
            piece = chunk[: min(len(chunk), remaining)]
            connection.send(piece)
            remaining -= len(piece)
        response = connection.getresponse()
    else:
        headers = {"Content-Type": scenario.content_type} if body else {}
        connection.request(scenario.method.upper(), path, body=body or None, headers=headers)
        response = connection.getresponse()
    response_body = response.read(12_000).decode("utf-8", errors="replace")
    status = response.status
    connection.close()
    return status, response_body


def run_runtime_scenario(
    repo_root: Path,
    scenario: RuntimeScenario,
) -> RuntimeScenarioResult:
    """Run a localhost-oriented HTTP scenario in a temporary repository copy."""
    started = time.monotonic()
    base = RuntimeScenarioResult(
        status="not_run",
        passed=False,
        command=scenario.start_command,
        url=scenario.url,
        method=scenario.method,
        expected_status=scenario.expected_status,
    )
    if not repo_root.is_dir():
        base.status = "invalid_repository"
        base.error = f"Repository is not a directory: {repo_root}"
        return base
    parsed = urlsplit(scenario.url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        base.status = "unsafe_url"
        base.error = "Runtime scenarios may target localhost only."
        return base
    if not scenario.start_command:
        base.status = "invalid_command"
        base.error = "A local application start command is required."
        return base

    with tempfile.TemporaryDirectory(prefix="synapse_ai_runtime_") as temp_dir:
        workspace = Path(temp_dir) / "repo"
        stdout_path, stderr_path = Path(temp_dir) / "stdout.log", Path(temp_dir) / "stderr.log"
        try:
            _copy_repository(repo_root, workspace)
            stdout_file = stdout_path.open("wb")
            stderr_file = stderr_path.open("wb")
            environment = os.environ.copy()
            environment["PYTHONPATH"] = str(workspace) + os.pathsep + environment.get("PYTHONPATH", "")
            process = subprocess.Popen(
                scenario.start_command,
                cwd=workspace,
                env=environment,
                stdout=stdout_file,
                stderr=stderr_file,
                start_new_session=(os.name == "posix"),
            )
        except (OSError, ValueError) as exc:
            base.status = "start_failed"
            base.error = f"Could not start application: {exc}"
            return base

        try:
            deadline = time.monotonic() + scenario.startup_timeout
            ready = False
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    break
                try:
                    connection = http.client.HTTPConnection(
                        parsed.hostname, parsed.port, timeout=1
                    )
                    connection.request("GET", parsed.path or "/")
                    connection.getresponse().read(1)
                    connection.close()
                    ready = True
                    break
                except (OSError, http.client.HTTPException):
                    time.sleep(0.1)
            if not ready:
                base.status = "startup_failed"
                base.error = "Application did not become reachable before the startup timeout."
                base.stdout = _read_log(stdout_path)
                base.stderr = _read_log(stderr_path)
                return base

            actual_status, response_body = _request(scenario)
            base.actual_status = actual_status
            base.response_body = response_body
            base.passed = actual_status == scenario.expected_status
            base.status = "passed" if base.passed else "unexpected_response"
            if not base.passed:
                base.error = (
                    f"Expected HTTP {scenario.expected_status}, received HTTP {actual_status}."
                )
            return base
        except (OSError, ValueError, http.client.HTTPException, TimeoutError) as exc:
            base.status = "request_failed"
            base.error = str(exc)
            return base
        finally:
            _stop_process(process)
            stdout_file.close()
            stderr_file.close()
            base.stdout = _read_log(stdout_path)
            base.stderr = _read_log(stderr_path)
            base.duration_seconds = round(time.monotonic() - started, 3)
