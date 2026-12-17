"""Live HTTP end-to-end integration tests against a running Uvicorn server + SQLite DB."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings
from app.main import create_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_live_ai_code_generation_mode_when_key_configured(tmp_path: Path) -> None:
    os.environ["DATABASE_URL"] = str(tmp_path / "live_ai_mode.db")
    os.environ["AI_PROVIDER"] = "openai"
    os.environ["OPENAI_API_KEY"] = "sk-test-live-ai-key-123456"
    settings = Settings()
    app = create_app(custom_settings=settings)

    valid_bundle = json.dumps(
        {
            "files": [
                {
                    "path": "calendly_connector/config.py",
                    "name": "config.py",
                    "folder": "calendly_connector",
                    "language": "python",
                    "module_key": "core",
                    "content": 'import os\nTOKEN = os.getenv("CALENDLY_ACCESS_TOKEN", "")\n',
                },
                {
                    "path": "calendly_connector/client.py",
                    "name": "client.py",
                    "folder": "calendly_connector",
                    "language": "python",
                    "module_key": "apiClient",
                    "content": (
                        "import httpx\n"
                        "# Handle 429 Retry-After and REDACTED logs\n"
                        "class CalendlyClient:\n"
                        "    def ping(self) -> int:\n"
                        "        return 200\n"
                    ),
                },
            ]
        }
    )

    with TestClient(app) as client:
        with patch("app.services.llm_provider.OpenAIProvider.complete_json", return_value=valid_bundle):
            resp = client.post(
                "/api/code/generate",
                json={"integration_id": "int-calendly", "increment_version": True},
            )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_demo_generated"] is False
    assert body["generation_provider"] == "openai"
    assert "Live AI Generated" in body["generation_label"]
    assert body["validation"]["valid"] is True

    os.environ["AI_PROVIDER"] = "auto"
    os.environ["OPENAI_API_KEY"] = ""


def test_full_stack_live_uvicorn_http_workflow(tmp_path: Path) -> None:
    port = _find_free_port()
    db_file = tmp_path / "e2e_live.db"
    log_file = tmp_path / "uvicorn_e2e.log"
    env = os.environ.copy()
    env["DATABASE_URL"] = str(db_file)
    env["AI_PROVIDER"] = "heuristic"
    env["OPENAI_API_KEY"] = ""
    env["ANTHROPIC_API_KEY"] = ""
    env["GEMINI_API_KEY"] = ""

    with open(log_file, "w", encoding="utf-8") as lf:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=lf,
            stderr=lf,
        )

        base_url = f"http://127.0.0.1:{port}"
        try:
            ready = False
            with httpx.Client(base_url=base_url, timeout=10.0) as http:
                for _ in range(30):
                    try:
                        h = http.get("/api/health")
                        if h.status_code == 200:
                            ready = True
                            break
                    except httpx.HTTPError:
                        time.sleep(0.2)
                assert ready, "Live Uvicorn backend failed to start"

                # 1. Verify Swagger UI & initial seeded integrations
                assert http.get("/docs").status_code == 200
                list_resp = http.get("/api/integrations")
                assert list_resp.status_code == 200
                assert list_resp.json()["summary"]["total"] == 7

                # 2. Verify SSRF blocking over real HTTP
                ssrf_resp = http.post(
                    "/api/documentation/analyze",
                    json={
                        "app_name": "BadLocal",
                        "docs_url": "http://127.0.0.1:8000/openapi.json",
                        "source_mode": "auto",
                    },
                )
                assert ssrf_resp.status_code == 422
                assert ssrf_resp.json()["error"]["code"] == "SSRF_BLOCKED"

                # 3. Analyze documentation using offline Demo SaaS Fixture
                doc_resp = http.post(
                    "/api/documentation/analyze",
                    json={
                        "app_name": "Demo SaaS Fixture",
                        "docs_url": "https://demo.integrateai.io/openapi.json",
                        "source_mode": "demo",
                    },
                )
                assert doc_resp.status_code == 200
                demo_id = doc_resp.json()["integration"]["id"]
                assert len(doc_resp.json()["docs_spec"]["endpoints"]) == 3

                # 4. Configure integration modules & Python language
                cfg_resp = http.post(
                    "/api/integration/configure",
                    json={
                        "integration_id": demo_id,
                        "language": "python",
                        "ai_model": "claude-3-5-sonnet",
                        "max_retries": 3,
                        "page_size": 25,
                        "sync_interval": "Every 4 hours",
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
                assert cfg_resp.json()["config"]["max_retries"] == 3

                # 5. Generate & validate code (demo mode cleanly labelled)
                gen_resp = http.post(
                    "/api/code/generate",
                    json={"integration_id": demo_id, "increment_version": True},
                )
                assert gen_resp.status_code == 200
                gen_data = gen_resp.json()
                assert gen_data["is_demo_generated"] is True
                assert gen_data["validation"]["valid"] is True

                val_resp = http.post("/api/code/validate", json={"integration_id": demo_id})
                assert val_resp.status_code == 200
                assert val_resp.json()["valid"] is True

                # 6. Sandbox status & refusal of host execution when Docker is unavailable
                sbx_status = http.get("/api/sandbox/status")
                assert sbx_status.status_code == 200
                if not sbx_status.json()["docker_available"]:
                    sbx_run = http.post(
                        "/api/sandbox/test",
                        json={"integration_id": demo_id, "scenario": "standard"},
                    )
                    assert sbx_run.status_code == 200
                    assert sbx_run.json()["sandbox_status"] == "unavailable"
                    assert sbx_run.json()["all_passed"] is False

                    blocked_dep = http.post(
                        "/api/deployment/approve",
                        json={
                            "integration_id": demo_id,
                            "human_approved": True,
                            "approved_by": "QA Engineer",
                            "deploy_now": True,
                        },
                    )
                    assert blocked_dep.status_code == 409

                # 7. Verify deployment approval restriction & success on seeded sandbox_passed project
                unapproved = http.post(
                    "/api/deployment/approve",
                    json={
                        "integration_id": "int-calendly",
                        "human_approved": False,
                        "approved_by": "QA Engineer",
                        "deploy_now": True,
                    },
                )
                assert unapproved.status_code == 409

                approved = http.post(
                    "/api/deployment/approve",
                    json={
                        "integration_id": "int-calendly",
                        "human_approved": True,
                        "approved_by": "QA Engineer",
                        "deploy_now": True,
                    },
                )
                assert approved.status_code == 200
                assert approved.json()["deployed"] is True

                # Verify SQLite persistence
                get_cal = http.get("/api/integrations/int-calendly")
                assert get_cal.status_code == 200
                assert get_cal.json()["status"] == "deployed"

                # 8. Reset demo state
                reset_resp = http.post("/api/integrations/reset")
                assert reset_resp.status_code == 200
                assert reset_resp.json()["summary"]["total"] == 7
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
