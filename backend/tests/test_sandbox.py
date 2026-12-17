"""Security and isolation tests for the Docker sandbox testing workflow."""
from __future__ import annotations

import ast
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings
from app.main import create_app
from app.models.schemas import GeneratedFile
from app.services.code_validator import scan_code_for_sandbox
from app.services.docker_sandbox import (
    DockerAvailability,
    _build_in_memory_tar,
    build_hardened_create_command,
    run_in_docker_sandbox,
)
from app.services.sandbox_harness_template import SANDBOX_HARNESS_SCRIPT


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    os.environ["DATABASE_URL"] = str(tmp_path / "test_sandbox.db")
    os.environ["ANTHROPIC_API_KEY"] = "sk-ant-prod-secret-never-enter-sandbox"
    os.environ["VAULT_SIGNING_SECRET"] = "vault-prod-signing-secret"
    settings = Settings()
    app = create_app(custom_settings=settings)
    with TestClient(app) as test_client:
        yield test_client


def test_docker_unavailable_shows_clear_status_and_blocks_host_execution(
    client: TestClient,
) -> None:
    with patch("app.services.docker_sandbox.shutil.which", return_value=None):
        status_resp = client.get("/api/sandbox/status")
        assert status_resp.status_code == 200
        s_data = status_resp.json()
        assert s_data["docker_available"] is False
        assert s_data["sandbox_status"] == "unavailable"
        assert "host execution is disabled" in s_data["reason"].lower()

        run_resp = client.post(
            "/api/sandbox/test",
            json={"integration_id": "int-calendly", "scenario": "standard"},
        )
        assert run_resp.status_code == 200
        r_data = run_resp.json()
        assert r_data["sandbox_available"] is False
        assert r_data["sandbox_status"] == "unavailable"
        assert r_data["all_passed"] is False
        assert len(r_data["tests"]) == 9
        assert all(t["status"] == "unavailable" for t in r_data["tests"])
        assert any(a["event_type"] == "SANDBOX_UNAVAILABLE" for a in r_data["audit_logs"])

    # Even with human approval, deployment MUST stay blocked when sandbox is unavailable
    deploy_resp = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": "int-calendly",
            "human_approved": True,
            "approved_by": "Priya Sharma",
            "deploy_now": True,
        },
    )
    assert deploy_resp.status_code == 409
    assert deploy_resp.json()["error"]["code"] == "DEPLOYMENT_BLOCKED"


def test_pre_execution_security_scan_blocks_dangerous_code_before_container(
    client: TestClient,
) -> None:
    bad_files = [
        GeneratedFile(
            path="evil_connector/client.py",
            name="client.py",
            folder="evil_connector",
            language="python",
            module_key="apiClient",
            content="import subprocess\nsubprocess.run(['id'])\n",
        )
    ]
    scan = scan_code_for_sandbox(bad_files, "python")
    assert scan.valid is False
    assert any(f.rule == "DISALLOWED_SANDBOX_IMPORT" for f in scan.security_findings)

    # Also verify runner refuses to invoke Docker if stored code fails scan
    from app.models.schemas import IntegrationConfig
    from app.services.sandbox_runner import execute_sandbox_suite

    with patch("app.services.sandbox_runner.run_in_docker_sandbox") as mock_docker:
        report = execute_sandbox_suite(
            app_name="EvilApp",
            version="v1.0",
            docs_spec=None,
            config=IntegrationConfig(),
            files=bad_files,
        )
        mock_docker.assert_not_called()
        assert report.sandbox_status == "security_blocked"
        assert report.audit_event == "SANDBOX_SCAN_BLOCKED"
        assert all(t.status == "blocked" for t in report.tests)


def test_hardened_docker_command_enforces_limits_and_forbids_host_mounts() -> None:
    settings = Settings()
    cmd = build_hardened_create_command(
        docker_bin="docker",
        container_name="integrateai-sbx-test123",
        image="integrateai-sandbox:latest",
        app_name="Calendly",
        scenario="standard",
        docs_spec=None,
        single_test_id=None,
        settings=settings,
    )
    cmd_str = " ".join(cmd)
    assert "--network=none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--security-opt=no-new-privileges" in cmd
    assert "--cpus=0.5" in cmd
    assert "--memory=256m" in cmd
    assert "--pids-limit=64" in cmd
    assert "/workspace:rw,nosuid,size=32m" in cmd
    assert "-v" not in cmd
    assert "--volume" not in cmd
    assert "--mount" not in cmd
    assert "docker.sock" not in cmd_str.lower()
    # Production env secrets must NEVER be injected into container command
    assert "sk-ant-prod-secret-never-enter-sandbox" not in cmd_str
    assert "vault-prod-signing-secret" not in cmd_str
    assert "sandbox-dummy-token-not-for-prod" in cmd_str


def test_in_memory_tar_and_harness_syntax() -> None:
    ast.parse(SANDBOX_HARNESS_SCRIPT, filename="sandbox_harness.py")
    tar_bytes = _build_in_memory_tar(
        [
            GeneratedFile(
                path="demo_connector/config.py",
                name="config.py",
                folder="demo_connector",
                language="python",
                module_key="core",
                content="BASE = 'https://api.example.com'\n",
            )
        ]
    )
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r") as tf:
        names = tf.getnames()
        assert "demo_connector/config.py" in names
        assert "sandbox_harness.py" in names

    with pytest.raises(ValueError):
        _build_in_memory_tar(
            [
                GeneratedFile(
                    path="../../etc/passwd",
                    name="passwd",
                    folder="root",
                    language="plaintext",
                    module_key="core",
                    content="x",
                )
            ]
        )


def test_docker_sandbox_timeout_triggers_cleanup_and_audit(client: TestClient) -> None:
    files = [
        GeneratedFile(
            path="cal_connector/config.py",
            name="config.py",
            folder="cal_connector",
            language="python",
            module_key="core",
            content="X = 1\n",
        )
    ]
    calls = []

    def fake_subprocess_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[1] == "create":
            return SimpleNamespace(returncode=0, stdout="cid-timeout-123\n", stderr="")
        if cmd[1] == "cp":
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if cmd[1] == "start":
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=20)
        if cmd[1] == "rm":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    avail = DockerAvailability(available=True, docker_version="27.0.0", image_ready=True)
    with patch("app.services.docker_sandbox.check_docker_availability", return_value=avail):
        with patch("app.services.docker_sandbox.shutil.which", return_value="docker"):
            with patch("app.services.docker_sandbox.subprocess.run", side_effect=fake_subprocess_run):
                res = run_in_docker_sandbox(
                    files=files,
                    app_name="Calendly",
                    docs_spec=None,
                    settings=Settings(),
                )
    assert res.executed is False
    assert res.sandbox_status == "timeout"
    # Verify guaranteed `docker rm -f` cleanup ran
    assert any(c[1:3] == ["rm", "-f"] and c[3] == "cid-timeout-123" for c in calls)


def test_docker_sandbox_success_and_secret_redaction_in_audit_logs(client: TestClient) -> None:
    sample_stdout = (
        '{"noise": "interleaved stdout log"}\n'
        + "__INTEGRATEAI_REPORT__:"
        + json.dumps(
        {
            "tests": [
                {
                    "id": "auth",
                    "name": "Authentication test",
                    "category": "Security & Scopes",
                    "status": "passed",
                    "duration_ms": 14,
                    "summary": "Verified with Bearer sk-live-secret999999999999",
                    "trace": "Authorization: Bearer superSecretToken12345",
                },
                {
                    "id": "connection",
                    "name": "API connection test",
                    "category": "Transport & TLS",
                    "status": "passed",
                    "duration_ms": 10,
                    "summary": "Connected",
                    "trace": "200 OK",
                },
                {
                    "id": "users",
                    "name": "Fetch users",
                    "category": "Schema & Mapping",
                    "status": "passed",
                    "duration_ms": 14,
                    "summary": "Retrieved users",
                    "trace": "2 users",
                },
                {
                    "id": "usage",
                    "name": "Fetch usage data",
                    "category": "Usage & Metering",
                    "status": "passed",
                    "duration_ms": 12,
                    "summary": "Retrieved usage",
                    "trace": "2 events",
                },
                {
                    "id": "pagination",
                    "name": "Pagination",
                    "category": "Cursor Traversal",
                    "status": "passed",
                    "duration_ms": 18,
                    "summary": "3 pages",
                    "trace": "3 records",
                },
                {
                    "id": "rate_limiting",
                    "name": "Rate limiting",
                    "category": "Throttling & 429",
                    "status": "passed",
                    "duration_ms": 24,
                    "summary": "429 recovered",
                    "trace": "200 OK",
                },
                {
                    "id": "invalid_credentials",
                    "name": "Invalid credentials",
                    "category": "Auth Rejection",
                    "status": "passed",
                    "duration_ms": 8,
                    "summary": "401 rejected",
                    "trace": "IntegrationAuthError",
                },
                {
                    "id": "api_errors",
                    "name": "API errors",
                    "category": "HTTP 5xx Recovery",
                    "status": "passed",
                    "duration_ms": 16,
                    "summary": "503 recovered",
                    "trace": "200 OK",
                },
                {
                    "id": "timeout_handling",
                    "name": "Timeout handling",
                    "category": "Transport Timeouts",
                    "status": "passed",
                    "duration_ms": 20,
                    "summary": "Timeout recovered",
                    "trace": "200 OK",
                },
            ],
            "logs": ["[PASS] Token Bearer superSecretToken12345 tested safely"],
        }
    )
    )

    def fake_subprocess_run(cmd, **kwargs):
        if cmd[1] == "create":
            return SimpleNamespace(returncode=0, stdout="cid-pass-456\n", stderr="")
        if cmd[1] == "cp":
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if cmd[1] == "start":
            return SimpleNamespace(returncode=0, stdout=sample_stdout, stderr="")
        if cmd[1] == "rm":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    avail = DockerAvailability(available=True, docker_version="27.0.0", image_ready=True)
    with patch("app.services.docker_sandbox.check_docker_availability", return_value=avail):
        with patch("app.services.docker_sandbox.shutil.which", return_value="docker"):
            with patch("app.services.docker_sandbox.subprocess.run", side_effect=fake_subprocess_run):
                resp = client.post(
                    "/api/sandbox/test",
                    json={"integration_id": "int-calendly", "scenario": "standard"},
                )

    assert resp.status_code == 200
    body = resp.json()
    assert body["sandbox_available"] is True
    assert body["sandbox_status"] == "completed"
    assert body["all_passed"] is True
    assert body["passed_count"] == 9
    # Verify any secret-shaped tokens in container stdout were scrubbed from logs & response
    assert "superSecretToken12345" not in resp.text
    assert "sk-live-secret999999999999" not in resp.text
    assert any(a["event_type"] == "SANDBOX_EXECUTION_COMPLETED" for a in body["audit_logs"])
