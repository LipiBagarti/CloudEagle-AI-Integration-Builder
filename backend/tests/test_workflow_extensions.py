"""Tests for 7-category Security Scanner, AI Debug & Fix, 3-state Production Approval, Monitoring & Audit Logs."""
from __future__ import annotations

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
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    os.environ["DATABASE_URL"] = str(tmp_path / "test_extensions.db")
    os.environ["AI_PROVIDER"] = "auto"
    os.environ["OPENAI_API_KEY"] = ""
    os.environ["ANTHROPIC_API_KEY"] = ""
    os.environ["GEMINI_API_KEY"] = ""
    settings = Settings()
    app = create_app(custom_settings=settings)
    with TestClient(app) as test_client:
        yield test_client


def test_security_scanner_detects_all_categories_and_scores(client: TestClient) -> None:
    insecure_files = [
        {
            "path": "bad_connector/client.py",
            "name": "client.py",
            "folder": "bad_connector",
            "language": "python",
            "module_key": "apiClient",
            "content": (
                "import httpx\n"
                "import logging\n"
                'API_KEY = "sk-live-secretValue123456"\n'
                'SCOPE = "admin org:admin"\n'
                "def call(access_token):\n"
                '    logging.info(f"Token={access_token}")\n'
                '    return httpx.get("http://api.insecure.example.com/users", verify=False)\n'
            ),
        },
        {
            "path": "requirements.txt",
            "name": "requirements.txt",
            "folder": "root",
            "language": "plaintext",
            "module_key": "core",
            "content": "httpx\npickle5==0.0.12\n",
        },
    ]
    resp = client.post(
        "/api/security/scan",
        json={"language": "python", "files": insecure_files},
    )
    assert resp.status_code == 200
    report = resp.json()["report"]
    assert report["sandbox_blocked"] is True
    assert report["security_score"] < 50
    assert report["severity_counts"]["critical"] >= 2
    assert report["severity_counts"]["high"] >= 3
    rules = {f["rule"] for f in report["security_findings"]}
    assert "HARDCODED_API_KEY" in rules
    assert "TLS_VERIFICATION_DISABLED" in rules
    assert "INSECURE_HTTP_ENDPOINT" in rules
    assert "EXCESSIVE_API_PERMISSIONS" in rules
    assert "SENSITIVE_DATA_IN_LOGS" in rules
    assert "DANGEROUS_DEPENDENCY" in rules
    assert any(f["line_number"] is not None for f in report["security_findings"])

    # Clean persisted Calendly connector passes security scan with high score
    cal_scan = client.post("/api/security/scan", json={"integration_id": "int-calendly"})
    assert cal_scan.status_code == 200
    assert cal_scan.json()["report"]["sandbox_blocked"] is False
    assert cal_scan.json()["report"]["security_score"] >= 90


def test_ai_debug_analyze_confirm_and_apply_version_bump(client: TestClient) -> None:
    # Seeded int-hubspot starts with failed auth/users/usage/pagination sandbox tests
    analyze_resp = client.post(
        "/api/debug/analyze",
        json={"integration_id": "int-hubspot"},
    )
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    assert data["failed_count"] >= 1
    assert data["is_demo_generated"] is True
    assert "Demo Mode — No Live AI API Connected" in data["generation_label"]
    assert len(data["suggestions"]) >= 1
    first_fix = data["suggestions"][0]
    assert first_fix["unified_diff"]

    # Unconfirmed apply request must be rejected cleanly
    rejected = client.post(
        "/api/debug/apply",
        json={
            "integration_id": "int-hubspot",
            "suggestion_id": first_fix["id"],
            "target_file": first_fix["target_file"],
            "patched_code": first_fix["suggested_code"],
            "confirmed": False,
        },
    )
    assert rejected.status_code == 422

    # Confirmed fix applies patch, bumps version, logs audit, and does NOT auto-deploy
    applied = client.post(
        "/api/debug/apply",
        json={
            "integration_id": "int-hubspot",
            "suggestion_id": first_fix["id"],
            "target_file": first_fix["target_file"],
            "patched_code": first_fix["suggested_code"],
            "explanation_summary": "Added token cache reset on 401 expiry",
            "confirmed": True,
        },
    )
    assert applied.status_code == 200
    body = applied.json()
    assert body["previous_version"] == "v1.1"
    assert body["new_version"] == "v1.2"
    assert body["integration"]["status"] != "deployed"
    assert body["integration"]["deployment"]["human_approved"] is False
    assert any(
        a["event_type"] == "CODE_FIX_APPLIED"
        for a in body["integration"]["sandbox"]["audit_logs"]
    )


def test_production_approval_workflow_separates_approve_reject_changes_and_deploy(
    client: TestClient,
) -> None:
    # Failing project (int-hubspot) cannot be approved
    blocked_approve = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": "int-hubspot",
            "human_approved": True,
            "decision": "approved",
            "approved_by": "Priya Sharma",
            "reviewer_comments": "Looks good",
            "deploy_now": False,
        },
    )
    assert blocked_approve.status_code == 409

    # Reject works cleanly with comments and records audit log
    rejected = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": "int-calendly",
            "human_approved": False,
            "decision": "rejected",
            "approved_by": "Alex Rivera",
            "reviewer_comments": "Hold release until rate limit doc confirmed",
            "deploy_now": False,
        },
    )
    assert rejected.status_code == 200
    assert rejected.json()["deployed"] is False
    assert rejected.json()["readiness_status"] == "rejected"

    # Request Changes keeps integration non-deployed
    changes = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": "int-calendly",
            "human_approved": False,
            "decision": "changes_requested",
            "approved_by": "Alex Rivera",
            "reviewer_comments": "Adjust timeout interval",
            "deploy_now": False,
        },
    )
    assert changes.status_code == 200
    assert changes.json()["deployed"] is False
    assert changes.json()["readiness_status"] == "changes_requested"

    # Approve WITHOUT deploy_now transitions to "approved" — NEVER automatically deploys!
    approved_only = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": "int-calendly",
            "human_approved": True,
            "decision": "approved",
            "approved_by": "Priya Sharma",
            "reviewer_comments": "9/9 sandbox passed & security score verified",
            "deploy_now": False,
        },
    )
    assert approved_only.status_code == 200
    assert approved_only.json()["deployed"] is False
    assert approved_only.json()["readiness_status"] == "approved"
    assert approved_only.json()["integration"]["status"] != "deployed"

    # Explicit manual Deploy transitions to "deployed"
    manual_deploy = client.post(
        "/api/deployment/approve",
        json={
            "integration_id": "int-calendly",
            "human_approved": True,
            "decision": "approved",
            "approved_by": "Priya Sharma",
            "reviewer_comments": "Approved manual production rollout",
            "deploy_now": True,
        },
    )
    assert manual_deploy.status_code == 200
    assert manual_deploy.json()["deployed"] is True
    assert manual_deploy.json()["readiness_status"] == "deployed"


def test_monitoring_and_global_audit_logs_endpoints(client: TestClient) -> None:
    mon = client.get("/api/monitoring")
    assert mon.status_code == 200
    mon_data = mon.json()
    assert "Mock / Sample Telemetry" in mon_data["telemetry_label"]
    assert mon_data["summary"]["total_integrations"] == 7
    assert any(i["health"] == "failing" for i in mon_data["items"])

    logs_resp = client.get("/api/audit-logs")
    assert logs_resp.status_code == 200
    logs_data = logs_resp.json()
    assert logs_data["total"] >= 7
    events = {item["event_type"] for item in logs_data["logs"]}
    assert "DOC_ANALYZED" in events
    assert "CODE_GENERATED" in events
    assert "SECURITY_SCAN" in events
