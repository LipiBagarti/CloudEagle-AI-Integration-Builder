"""End-to-end API, SQLite persistence, code validation, and secret redaction tests."""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings
from app.core.logging import StructuredJsonFormatter
from app.main import create_app
from app.models.schemas import SandboxTestResult
from app.services.docker_sandbox import DockerExecutionOutput


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    os.environ["DATABASE_URL"] = str(tmp_path / "test_integrateai.db")
    os.environ["ANTHROPIC_API_KEY"] = "sk-ant-secret-value-never-leak-12345"
    os.environ["VAULT_SIGNING_SECRET"] = "super-secret-signing-key-99999"

    settings = Settings()
    app = create_app(custom_settings=settings)
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_swagger_ui_never_expose_secrets(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body_text = resp.text
    assert "sk-ant-secret-value-never-leak-12345" not in body_text
    assert "super-secret-signing-key-99999" not in body_text
    assert resp.json()["runtime"]["providers_configured"]["anthropic"] is True

    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200
    openapi_resp = client.get("/openapi.json")
    assert openapi_resp.status_code == 200
    paths = openapi_resp.json()["paths"]
    for expected_path in (
        "/api/documentation/analyze",
        "/api/integration/configure",
        "/api/code/generate",
        "/api/code/validate",
        "/api/sandbox/test",
        "/api/integrations",
        "/api/integrations/{integration_id}",
        "/api/deployment/approve",
    ):
        assert expected_path in paths


def test_list_and_get_integration(client: TestClient) -> None:
    list_resp = client.get("/api/integrations")
    assert list_resp.status_code == 200
    data = list_resp.json()
    assert data["summary"]["total"] == 7
    assert any(item["id"] == "int-calendly" for item in data["integrations"])

    detail_resp = client.get("/api/integrations/int-calendly")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["name"] == "Calendly"

    missing_resp = client.get("/api/integrations/does-not-exist")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"]["code"] == "INTEGRATION_NOT_FOUND"


def test_full_integration_pipeline_and_safeguards(client: TestClient) -> None:
    # 1. Analyze documentation (including credential stripping in URL)
    bad_url = client.post(
        "/api/documentation/analyze",
        json={"app_name": "Stripe", "docs_url": "not-a-valid-url"},
    )
    assert bad_url.status_code == 422

    analyze_resp = client.post(
        "/api/documentation/analyze",
        json={
            "app_name": "Stripe",
            "docs_url": "https://user:my-secret-pass@docs.stripe.com/api",
            "source_mode": "demo",
        },
    )
    assert analyze_resp.status_code == 200
    assert "my-secret-pass" not in analyze_resp.text
    stripe = analyze_resp.json()["integration"]
    stripe_id = stripe["id"]
    assert stripe["docs_url"] == "https://docs.stripe.com/api"
    assert stripe["docs_status"] == "completed"

    # 2. Configure integration
    cfg_resp = client.post(
        "/api/integration/configure",
        json={
            "integration_id": stripe_id,
            "language": "python",
            "ai_model": "claude-3-5-sonnet",
            "max_retries": 4,
            "page_size": 50,
            "sync_interval": "Every 6 hours",
            "features": {
                "api_client": True,
                "auth_setup": True,
                "users_usage": True,
                "error_handling": True,
                "pagination": True,
                "logging": True,
            },
        },
    )
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["config"]["language"] == "python"

    # 3. Generate & validate code
    gen_resp = client.post(
        "/api/code/generate",
        json={
            "integration_id": stripe_id,
            "custom_instruction": "Enforce strict timeout",
            "increment_version": True,
        },
    )
    assert gen_resp.status_code == 200
    assert gen_resp.json()["version"] == "v1.1"
    assert len(gen_resp.json()["files"]) >= 8

    val_resp = client.post("/api/code/validate", json={"integration_id": stripe_id})
    assert val_resp.status_code == 200
    assert val_resp.json()["valid"] is True

    # Negative validation check: unsafe eval / hardcoded secret
    bad_val = client.post(
        "/api/code/validate",
        json={
            "language": "python",
            "files": [
                {
                    "path": "bad.py",
                    "name": "bad.py",
                    "folder": "root",
                    "language": "python",
                    "module_key": "core",
                    "content": 'API_KEY = "sk-live-secret1234567890"\neval("1+1")\n',
                }
            ],
        },
    )
    assert bad_val.status_code == 200
    assert bad_val.json()["valid"] is False
    assert len(bad_val.json()["security_findings"]) >= 2

    # 4. Sandbox failure blocks deployment even if human_approved=True
    def fake_fail_docker(**kwargs):
        return DockerExecutionOutput(
            executed=True,
            sandbox_status="completed",
            tests=[
                SandboxTestResult(
                    id="auth",
                    name="Authentication test",
                    category="Security & Scopes",
                    status="failed",
                    duration_ms=25,
                    summary="401 invalid_grant",
                    trace="401",
                ),
                SandboxTestResult(
                    id="connection",
                    name="API connection test",
                    category="Transport & TLS",
                    status="passed",
                    duration_ms=10,
                    summary="ok",
                    trace="200",
                ),
                SandboxTestResult(
                    id="data",
                    name="Data retrieval test",
                    category="Schema & Mapping",
                    status="failed",
                    duration_ms=10,
                    summary="blocked",
                    trace="401",
                ),
                SandboxTestResult(
                    id="pagination",
                    name="Pagination test",
                    category="Cursor Traversal",
                    status="failed",
                    duration_ms=5,
                    summary="blocked",
                    trace="401",
                ),
                SandboxTestResult(
                    id="error_handling",
                    name="Error handling test",
                    category="Resilience & Backoff",
                    status="passed",
                    duration_ms=15,
                    summary="ok",
                    trace="401 handled",
                ),
            ],
            logs=["[FAIL] Auth failed"],
        )

    with patch("app.services.sandbox_runner.run_in_docker_sandbox", side_effect=fake_fail_docker):
        fail_sbx = client.post(
            "/api/sandbox/test",
            json={"integration_id": stripe_id, "scenario": "auth_failure"},
        )
    assert fail_sbx.status_code == 200
    assert fail_sbx.json()["all_passed"] is False

    blocked_deploy = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": stripe_id,
            "human_approved": True,
            "approved_by": "Priya Sharma",
            "deploy_now": True,
        },
    )
    assert blocked_deploy.status_code == 409
    assert blocked_deploy.json()["error"]["code"] == "DEPLOYMENT_BLOCKED"

    # 5. Passing sandbox allows deployment once human_approved=True
    def fake_pass_docker(**kwargs):
        return DockerExecutionOutput(
            executed=True,
            sandbox_status="completed",
            tests=[
                SandboxTestResult(id="auth", name="API authentication", category="Security & Scopes", status="passed", duration_ms=12, summary="ok", trace="200"),
                SandboxTestResult(id="connection", name="API connectivity", category="Transport & TLS", status="passed", duration_ms=10, summary="ok", trace="200"),
                SandboxTestResult(id="users", name="Fetch users", category="Schema & Mapping", status="passed", duration_ms=18, summary="ok", trace="200"),
                SandboxTestResult(id="usage", name="Fetch usage data", category="Usage & Metering", status="passed", duration_ms=16, summary="ok", trace="200"),
                SandboxTestResult(id="pagination", name="Pagination", category="Cursor Traversal", status="passed", duration_ms=22, summary="ok", trace="200"),
                SandboxTestResult(id="rate_limiting", name="Rate limiting", category="Throttling & 429", status="passed", duration_ms=25, summary="ok", trace="200"),
                SandboxTestResult(id="invalid_credentials", name="Invalid credentials", category="Auth Rejection", status="passed", duration_ms=9, summary="ok", trace="401 handled"),
                SandboxTestResult(id="api_errors", name="API errors", category="HTTP 5xx Recovery", status="passed", duration_ms=19, summary="ok", trace="503 recovered"),
                SandboxTestResult(id="timeout_handling", name="Timeout handling", category="Transport Timeouts", status="passed", duration_ms=21, summary="ok", trace="Timeout recovered"),
            ],
            logs=["[PASS] 9/9 isolated container tests passed"],
        )

    with patch("app.services.sandbox_runner.run_in_docker_sandbox", side_effect=fake_pass_docker):
        pass_sbx = client.post(
            "/api/sandbox/test",
            json={"integration_id": stripe_id, "scenario": "standard"},
        )
    assert pass_sbx.status_code == 200
    assert pass_sbx.json()["all_passed"] is True
    assert pass_sbx.json()["passed_count"] == 9

    # Still blocked when human_approved=False
    unapproved_deploy = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": stripe_id,
            "human_approved": False,
            "approved_by": "Priya Sharma",
            "deploy_now": True,
        },
    )
    assert unapproved_deploy.status_code == 409

    # Succeeds when both pass
    ok_deploy = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": stripe_id,
            "human_approved": True,
            "approved_by": "Priya Sharma",
            "deploy_now": True,
        },
    )
    assert ok_deploy.status_code == 200
    assert ok_deploy.json()["deployed"] is True
    assert ok_deploy.json()["integration"]["status"] == "deployed"

    # Verify persisted in SQLite on GET
    fetched = client.get(f"/api/integrations/{stripe_id}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "deployed"


def test_structured_logger_redacts_secrets() -> None:
    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="integrateai.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Calling API with Bearer supersecretToken12345 and sk-live-abcdef1234567890",
        args=(),
        exc_info=None,
    )
    record.structured_data = {
        "client_secret": "my-client-secret",
        "access_token": "tok_987654",
        "safe_field": "ok",
    }
    formatted = formatter.format(record)
    assert "supersecretToken12345" not in formatted
    assert "sk-live-abcdef1234567890" not in formatted
    assert "my-client-secret" not in formatted
    assert "tok_987654" not in formatted
    assert "***REDACTED***" in formatted
    assert '"safe_field": "ok"' in formatted
