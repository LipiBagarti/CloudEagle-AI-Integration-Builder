"""Isolated Docker container sandbox executor with strict security constraints."""
from __future__ import annotations

import io
import json
import posixpath
import re
import shutil
import subprocess
import tarfile
import uuid
from dataclasses import dataclass
from typing import List, Optional

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.security import redact_string
from app.models.schemas import DocsSpec, GeneratedFile, SandboxTestResult
from app.services.sandbox_harness_template import SANDBOX_HARNESS_SCRIPT

logger = get_logger("integrateai.services.docker_sandbox")


@dataclass(frozen=True)
class DockerAvailability:
    available: bool
    docker_version: Optional[str] = None
    image_ready: bool = False
    reason: Optional[str] = None


@dataclass(frozen=True)
class DockerExecutionOutput:
    executed: bool
    sandbox_status: str  # "completed" | "unavailable" | "timeout" | "execution_error"
    tests: List[SandboxTestResult]
    logs: List[str]
    container_id: Optional[str] = None
    unavailable_reason: Optional[str] = None


def check_docker_availability(settings: Optional[Settings] = None) -> DockerAvailability:
    """Inspect whether Docker CLI and daemon are accessible without executing user code."""
    cfg = settings or get_settings()
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return DockerAvailability(
            available=False,
            reason=(
                "Docker CLI is not installed or unavailable on PATH. "
                "Isolated Docker execution is required; host execution is disabled."
            ),
        )

    try:
        info_proc = subprocess.run(
            [docker_bin, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=4,
            shell=False,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return DockerAvailability(
            available=False,
            reason=f"Docker daemon check failed ({type(exc).__name__}). Host execution is disabled.",
        )

    if info_proc.returncode != 0:
        return DockerAvailability(
            available=False,
            reason=(
                "Docker daemon is not running or unreachable. Start Docker Desktop / dockerd "
                "to execute sandbox tests in an isolated container."
            ),
        )

    server_ver = info_proc.stdout.strip() or "unknown"
    img_proc = subprocess.run(
        [docker_bin, "image", "inspect", cfg.sandbox_docker_image],
        capture_output=True,
        text=True,
        timeout=4,
        shell=False,
    )
    return DockerAvailability(
        available=True,
        docker_version=server_ver,
        image_ready=(img_proc.returncode == 0),
    )


def build_hardened_create_command(
    docker_bin: str,
    container_name: str,
    image: str,
    app_name: str,
    scenario: str,
    docs_spec: Optional[DocsSpec],
    single_test_id: Optional[str],
    settings: Settings,
) -> List[str]:
    """Build hardened `docker create` command with zero host mounts, zero network, and strict limits."""
    slug = re.sub(r"[^a-z0-9]+", "_", (app_name or "saas").lower()).strip("_") or "saas"
    env_prefix = slug.upper()
    endpoints = docs_spec.endpoints if docs_spec else []
    user_ep = endpoints[1].path if len(endpoints) > 1 else (endpoints[0].path if endpoints else "/users")
    usage_ep = endpoints[2].path if len(endpoints) > 2 else "/usage"

    cmd = [
        docker_bin,
        "create",
        "--name",
        container_name,
        "--network=none",
        "--read-only",
        "--tmpfs",
        "/workspace:rw,nosuid,size=32m",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        f"--cpus={settings.sandbox_cpu_limit}",
        f"--memory={settings.sandbox_memory_limit}",
        f"--memory-swap={settings.sandbox_memory_limit}",
        f"--pids-limit={settings.sandbox_pids_limit}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=10001:10001",
        "-e",
        f"SANDBOX_SCENARIO={scenario}",
        "-e",
        f"SANDBOX_TEST_ID={single_test_id or ''}",
        "-e",
        f"SANDBOX_USER_ENDPOINT={user_ep}",
        "-e",
        f"SANDBOX_USAGE_ENDPOINT={usage_ep}",
        # Strictly synthetic non-production credentials inside sandbox
        "-e",
        f"{env_prefix}_ACCESS_TOKEN=sandbox-dummy-token-not-for-prod",
        "-e",
        f"{env_prefix}_CLIENT_ID=sandbox-dummy-client-id",
        "-e",
        f"{env_prefix}_CLIENT_SECRET=sandbox-dummy-client-secret",
        "-e",
        f"{env_prefix}_API_KEY=sandbox-dummy-api-key",
        image,
        "python",
        "/workspace/sandbox_harness.py",
    ]

    # Defense-in-depth invariant: verify no bind mounts or docker socket references exist
    forbidden = {"-v", "--volume", "--mount"}
    for token in cmd:
        if token in forbidden or "docker.sock" in token.lower():
            raise ValueError(f"Forbidden host mount argument detected: {token}")
    return cmd


def _sanitize_tar_relpath(raw_path: str) -> str:
    """Strictly sanitize file paths before archiving into container tar stream."""
    cleaned = raw_path.replace("\\", "/").strip()
    if not cleaned or cleaned.startswith("/") or "\x00" in cleaned:
        raise ValueError(f"Unsafe file path in generated bundle: {raw_path!r}")
    normed = posixpath.normpath(cleaned)
    if normed.startswith("..") or normed == ".":
        raise ValueError(f"Path traversal detected in generated bundle: {raw_path!r}")
    return normed


def _build_in_memory_tar(files: List[GeneratedFile]) -> bytes:
    """Package generated connector files + sandbox harness into an in-memory tar stream."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for f in files:
            safe_rel = _sanitize_tar_relpath(f.path)
            raw = f.content.encode("utf-8")
            info = tarfile.TarInfo(name=safe_rel)
            info.size = len(raw)
            info.mode = 0o644
            info.uid = 10001
            info.gid = 10001
            tar.addfile(info, io.BytesIO(raw))

        harness_bytes = SANDBOX_HARNESS_SCRIPT.encode("utf-8")
        h_info = tarfile.TarInfo(name="sandbox_harness.py")
        h_info.size = len(harness_bytes)
        h_info.mode = 0o644
        h_info.uid = 10001
        h_info.gid = 10001
        tar.addfile(h_info, io.BytesIO(harness_bytes))

    return buf.getvalue()


def run_in_docker_sandbox(
    files: List[GeneratedFile],
    app_name: str,
    docs_spec: Optional[DocsSpec],
    scenario: str = "standard",
    single_test_id: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> DockerExecutionOutput:
    """Execute generated integration tests exclusively inside an isolated Docker container."""
    cfg = settings or get_settings()
    availability = check_docker_availability(cfg)

    if not availability.available:
        return DockerExecutionOutput(
            executed=False,
            sandbox_status="unavailable",
            tests=[],
            logs=[f"[AUDIT] SANDBOX_UNAVAILABLE: {availability.reason}"],
            unavailable_reason=availability.reason,
        )

    if not availability.image_ready:
        reason = (
            f"Sandbox container image '{cfg.sandbox_docker_image}' is not built locally. "
            "Run `docker build -t integrateai-sandbox:latest ./backend/sandbox`."
        )
        return DockerExecutionOutput(
            executed=False,
            sandbox_status="unavailable",
            tests=[],
            logs=[f"[AUDIT] SANDBOX_IMAGE_MISSING: {reason}"],
            unavailable_reason=reason,
        )

    docker_bin = shutil.which("docker") or "docker"
    container_name = f"integrateai-sbx-{uuid.uuid4().hex[:12]}"
    container_id: Optional[str] = None

    try:
        create_cmd = build_hardened_create_command(
            docker_bin=docker_bin,
            container_name=container_name,
            image=cfg.sandbox_docker_image,
            app_name=app_name,
            scenario=scenario,
            docs_spec=docs_spec,
            single_test_id=single_test_id,
            settings=cfg,
        )
        create_proc = subprocess.run(
            create_cmd,
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
        if create_proc.returncode != 0:
            err_msg = redact_string(create_proc.stderr.strip() or "Failed to create sandbox container")
            return DockerExecutionOutput(
                executed=False,
                sandbox_status="execution_error",
                tests=[],
                logs=[f"[AUDIT] DOCKER_CREATE_FAILED: {err_msg}"],
                unavailable_reason=err_msg,
            )

        container_id = create_proc.stdout.strip() or container_name

        # Copy files over stdin tar stream into ephemeral container /workspace tmpfs (zero host bind-mounts)
        tar_bytes = _build_in_memory_tar(files)
        cp_proc = subprocess.run(
            [docker_bin, "cp", "-", f"{container_id}:/workspace"],
            input=tar_bytes,
            capture_output=True,
            timeout=10,
            shell=False,
        )
        if cp_proc.returncode != 0:
            err_msg = redact_string(cp_proc.stderr.decode("utf-8", errors="replace").strip())
            return DockerExecutionOutput(
                executed=False,
                sandbox_status="execution_error",
                tests=[],
                logs=[f"[AUDIT] DOCKER_CP_FAILED: {err_msg}"],
                container_id=container_id,
                unavailable_reason=err_msg,
            )

        # Execute with strict timeout
        run_proc = subprocess.run(
            [docker_bin, "start", "-a", container_id],
            capture_output=True,
            text=True,
            timeout=cfg.sandbox_timeout_seconds,
            shell=False,
        )
        stdout_clean = redact_string(run_proc.stdout.strip())
        stderr_clean = redact_string(run_proc.stderr.strip())

        if run_proc.returncode != 0 and not stdout_clean:
            return DockerExecutionOutput(
                executed=False,
                sandbox_status="execution_error",
                tests=[],
                logs=[f"[AUDIT] SANDBOX_RUNTIME_ERROR: {stderr_clean or 'Non-zero exit code'}"],
                container_id=container_id,
                unavailable_reason=stderr_clean or "Sandbox container exited unexpectedly.",
            )

        report_line = None
        for line in reversed(stdout_clean.splitlines()):
            if line.startswith("__INTEGRATEAI_REPORT__:"):
                report_line = line[len("__INTEGRATEAI_REPORT__:") :]
                break
        if report_line is None:
            report_line = stdout_clean.splitlines()[-1]
        parsed = json.loads(report_line)
        tests = [SandboxTestResult(**t) for t in parsed.get("tests", [])]
        logs = [redact_string(str(line)) for line in parsed.get("logs", [])]
        return DockerExecutionOutput(
            executed=True,
            sandbox_status="completed",
            tests=tests,
            logs=logs,
            container_id=container_id,
        )
    except subprocess.TimeoutExpired:
        return DockerExecutionOutput(
            executed=False,
            sandbox_status="timeout",
            tests=[],
            logs=[
                f"[AUDIT] SANDBOX_TIMEOUT: Container execution exceeded {cfg.sandbox_timeout_seconds}s ceiling and was terminated."
            ],
            container_id=container_id,
            unavailable_reason=f"Sandbox execution timed out after {cfg.sandbox_timeout_seconds}s.",
        )
    except (json.JSONDecodeError, ValueError, subprocess.SubprocessError) as exc:
        msg = redact_string(f"{type(exc).__name__}: {exc}")
        return DockerExecutionOutput(
            executed=False,
            sandbox_status="execution_error",
            tests=[],
            logs=[f"[AUDIT] SANDBOX_ERROR: {msg}"],
            container_id=container_id,
            unavailable_reason=msg,
        )
    finally:
        # Always clean up container & ephemeral tmpfs
        if container_id:
            try:
                subprocess.run(
                    [docker_bin, "rm", "-f", container_id],
                    capture_output=True,
                    timeout=5,
                    shell=False,
                )
            except Exception as cleanup_exc:
                logger.warning(
                    "Failed to remove ephemeral sandbox container",
                    extra={"structured_data": {"container_id": container_id, "error": str(cleanup_exc)}},
                )
