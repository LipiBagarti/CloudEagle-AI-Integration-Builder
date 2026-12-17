"""Tests for AI Integration Code Generator, LLM provider abstraction, syntax validation, and generated Python execution."""
from __future__ import annotations

import ast
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings
from app.main import create_app
from app.models.schemas import GeneratedFile
from app.services.code_generator import generate_code_with_validation
from app.services.code_validator import validate_code_bundle
from app.services.llm_provider import (
    AnthropicProvider,
    DeterministicDemoProvider,
    GeminiProvider,
    OpenAIProvider,
    resolve_llm_provider,
)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    os.environ["DATABASE_URL"] = str(tmp_path / "test_codegen.db")
    os.environ["AI_PROVIDER"] = "auto"
    os.environ["OPENAI_API_KEY"] = ""
    os.environ["ANTHROPIC_API_KEY"] = ""
    os.environ["GEMINI_API_KEY"] = ""
    settings = Settings()
    app = create_app(custom_settings=settings)
    with TestClient(app) as test_client:
        yield test_client


def test_llm_provider_abstraction_switches_via_config() -> None:
    os.environ["AI_PROVIDER"] = "openai"
    os.environ["OPENAI_API_KEY"] = "sk-test-openai-key"
    assert isinstance(resolve_llm_provider(Settings()), OpenAIProvider)

    os.environ["AI_PROVIDER"] = "anthropic"
    os.environ["ANTHROPIC_API_KEY"] = "sk-ant-test-key"
    assert isinstance(resolve_llm_provider(Settings()), AnthropicProvider)

    os.environ["AI_PROVIDER"] = "gemini"
    os.environ["GEMINI_API_KEY"] = "AIzaTestGeminiKey1234567890"
    assert isinstance(resolve_llm_provider(Settings()), GeminiProvider)

    os.environ["AI_PROVIDER"] = "demo"
    provider = resolve_llm_provider(Settings())
    assert isinstance(provider, DeterministicDemoProvider)
    assert provider.is_live_ai is False

    # Clear keys and verify auto mode chooses DeterministicDemoProvider
    os.environ["AI_PROVIDER"] = "auto"
    os.environ["OPENAI_API_KEY"] = ""
    os.environ["ANTHROPIC_API_KEY"] = ""
    os.environ["GEMINI_API_KEY"] = ""
    auto_provider = resolve_llm_provider(Settings())
    assert isinstance(auto_provider, DeterministicDemoProvider)


def test_deterministic_demo_generation_structure_and_honest_labeling(
    client: TestClient, tmp_path: Path
) -> None:
    resp = client.post(
        "/api/code/generate",
        json={"integration_id": "int-calendly", "increment_version": True},
    )
    assert resp.status_code == 200
    body = resp.json()

    # Never pretend demo-generated code came from a live AI model
    assert body["is_demo_generated"] is True
    assert body["generation_provider"] == "deterministic_demo"
    assert "Deterministic Demo Generator" in body["generation_label"]
    assert body["validation"]["valid"] is True

    files_by_path = {f["path"]: f["content"] for f in body["files"]}

    # Verify all required files exist
    expected_paths = [
        "calendly_connector/__init__.py",
        "calendly_connector/config.py",
        "calendly_connector/client.py",
        "calendly_connector/auth.py",
        "calendly_connector/users.py",
        "calendly_connector/usage.py",
        "calendly_connector/exceptions.py",
        "calendly_connector/pagination.py",
        "calendly_connector/logger.py",
        "tests/test_sandbox.py",
        "requirements.txt",
        "README.md",
        ".env.example",
    ]
    for path in expected_paths:
        assert path in files_by_path, f"Missing generated file: {path}"

    # Verify every Python file passes ast.parse
    for path, content in files_by_path.items():
        if path.endswith(".py"):
            ast.parse(content, filename=path)

    # Verify key implementation features
    assert "httpx" in files_by_path["calendly_connector/client.py"]
    assert "_respect_rate_limit" in files_by_path["calendly_connector/client.py"]
    assert "os.getenv" in files_by_path["calendly_connector/config.py"]
    assert "rate_limit_rpm" in files_by_path["calendly_connector/config.py"]
    assert "def retrieve_users" in files_by_path["calendly_connector/users.py"]
    assert "def retrieve_usage_data" in files_by_path["calendly_connector/usage.py"]
    assert "execute_with_backoff" in files_by_path["calendly_connector/exceptions.py"]
    assert "Deterministic Demo Generator" in files_by_path["README.md"]
    assert "httpx" in files_by_path["requirements.txt"]

    # Verify .env.example contains NO real credentials
    for line in files_by_path[".env.example"].splitlines():
        if any(k in line for k in ("CLIENT_ID=", "CLIENT_SECRET=", "ACCESS_TOKEN=", "API_KEY=")):
            assert line.split("=", 1)[1].strip() == ""

    # Execute generated Python package directly against mocked httpx responses
    pkg_root = tmp_path / "gen_pkg"
    for rel_path, content in files_by_path.items():
        target = pkg_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    sys.path.insert(0, str(pkg_root))
    try:
        from calendly_connector.client import CalendlyClient
        from calendly_connector.config import CalendlyConfig
        from calendly_connector.usage import retrieve_usage_data
        from calendly_connector.users import retrieve_users

        def mock_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/organization_memberships":
                return httpx.Response(
                    200,
                    json={
                        "collection": [
                            {
                                "role": "admin",
                                "active": True,
                                "user": {"id": "u1", "email": "ada@acme.io", "name": "Ada"},
                            }
                        ],
                        "pagination": {"next_page_token": None},
                    },
                )
            return httpx.Response(200, json={"collection": [{"uri": "evt_1"}]})

        cfg = CalendlyConfig(access_token="dummy-sandbox-test-token", min_request_interval_seconds=0.0)
        client_inst = CalendlyClient(config=cfg)
        client_inst._http = httpx.Client(
            base_url=cfg.base_url,
            transport=httpx.MockTransport(mock_handler),
        )
        users = retrieve_users(client_inst)
        assert len(users) == 1
        assert users[0].email == "ada@acme.io"
        usage = retrieve_usage_data(client_inst, users=users)
        assert usage["total_provisioned_seats"] == 1
        assert usage["active_seats"] == 1
        assert usage["usage_events_count"] == 1
        client_inst.close()
    finally:
        sys.path.remove(str(pkg_root))


def test_live_ai_syntax_error_triggers_safe_fallback(client: TestClient) -> None:
    os.environ["AI_PROVIDER"] = "openai"
    os.environ["OPENAI_API_KEY"] = "sk-test-fake-key-99999"
    settings = Settings()

    integration = client.get("/api/integrations/int-calendly").json()
    from app.models.schemas import DocsSpec, IntegrationConfig

    broken_llm_json = json.dumps(
        {
            "files": [
                {
                    "path": "calendly_connector/client.py",
                    "name": "client.py",
                    "folder": "calendly_connector",
                    "language": "python",
                    "module_key": "apiClient",
                    "content": "def broken(:\n    pass\n",
                }
            ]
        }
    )

    with patch("app.services.llm_provider.OpenAIProvider.complete_json", return_value=broken_llm_json):
        files, meta, validation = generate_code_with_validation(
            app_name="Calendly",
            docs_url=integration["docs_url"],
            docs_spec=DocsSpec.model_validate(integration["docs_spec"]),
            config=IntegrationConfig.model_validate(integration["config"]),
            version="v1.3",
            settings=settings,
        )
        assert validation.valid is True
        assert meta.is_demo_generated is True
        assert "Fallback" in meta.generation_label
        assert any(f.path == "calendly_connector/users.py" for f in files)

    os.environ["AI_PROVIDER"] = "auto"
    os.environ["OPENAI_API_KEY"] = ""


def test_validator_rejects_populated_env_example_secrets() -> None:
    files = [
        GeneratedFile(
            path=".env.example",
            name=".env.example",
            folder="root",
            language="plaintext",
            module_key="core",
            content="CALENDLY_CLIENT_SECRET=real-leaked-secret\n",
        )
    ]
    res = validate_code_bundle(files, "python")
    assert res.valid is False
    assert any(f.rule == "NON_EMPTY_ENV_EXAMPLE_CREDENTIAL" for f in res.security_findings)
