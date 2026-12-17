"""Environment-driven application configuration."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv_file(env_path: Path) -> None:
    """Load key=value pairs from .env without overriding existing process env vars."""
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(dotenv_path=env_path, override=False)
        return
    except ImportError:
        pass

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


class Settings:
    """Application settings loaded from environment variables."""

    def __init__(self) -> None:
        _load_dotenv_file(BACKEND_ROOT / ".env")

        self.app_name: str = os.getenv("APP_NAME", "IntegrateAI Backend API")
        self.app_version: str = os.getenv("APP_VERSION", "1.0.0")
        self.environment: str = os.getenv("ENVIRONMENT", "development")
        self.log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()

        self.api_host: str = os.getenv("API_HOST", "127.0.0.1")
        self.api_port: int = int(os.getenv("API_PORT", "8000"))

        raw_db_url = os.getenv("DATABASE_URL", "./data/integrateai.db")
        if raw_db_url == ":memory:":
            self.database_path: str = ":memory:"
        else:
            if raw_db_url.startswith("sqlite:///"):
                raw_db_url = raw_db_url[len("sqlite:///") :]
            db_path = Path(raw_db_url)
            if not db_path.is_absolute():
                db_path = (BACKEND_ROOT / db_path).resolve()
            self.database_path = str(db_path)

        raw_origins = os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173",
        )
        self.cors_origins: List[str] = [
            origin.strip() for origin in raw_origins.split(",") if origin.strip()
        ]

        # Documentation fetching & analyzer configuration
        self.doc_fetch_timeout_seconds: float = float(
            os.getenv("DOC_FETCH_TIMEOUT_SECONDS", "10.0")
        )
        self.doc_max_bytes: int = int(os.getenv("DOC_MAX_BYTES", str(2 * 1024 * 1024)))
        self.allow_demo_fixture_fallback: bool = (
            os.getenv("ALLOW_DEMO_FIXTURE_FALLBACK", "true").lower() in ("1", "true", "yes")
        )

        # Isolated Docker Sandbox configuration
        self.sandbox_docker_image: str = os.getenv(
            "SANDBOX_DOCKER_IMAGE", "integrateai-sandbox:latest"
        )
        self.sandbox_cpu_limit: str = os.getenv("SANDBOX_CPU_LIMIT", "0.5")
        self.sandbox_memory_limit: str = os.getenv("SANDBOX_MEMORY_LIMIT", "256m")
        self.sandbox_pids_limit: str = os.getenv("SANDBOX_PIDS_LIMIT", "64")
        self.sandbox_timeout_seconds: int = int(os.getenv("SANDBOX_TIMEOUT_SECONDS", "20"))

        # LLM configuration
        self.ai_provider: str = os.getenv("AI_PROVIDER", "auto").lower()
        self.ai_default_model: str = os.getenv("AI_DEFAULT_MODEL", "claude-3-5-sonnet")
        self.llm_timeout_seconds: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "15.0"))
        self.llm_base_url: str = os.getenv("LLM_BASE_URL", "").strip()

        # Sensitive provider credentials (kept private, never returned in API responses/logs)
        self._anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
        self._openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
        self._gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
        self._vault_signing_secret: str = os.getenv("VAULT_SIGNING_SECRET", "")

    def safe_summary(self) -> Dict[str, object]:
        """Return non-sensitive runtime configuration metadata for health/status endpoints."""
        return {
            "app_name": self.app_name,
            "version": self.app_version,
            "environment": self.environment,
            "ai_provider": self.ai_provider,
            "ai_default_model": self.ai_default_model,
            "allow_demo_fixture_fallback": self.allow_demo_fixture_fallback,
            "sandbox_limits": {
                "image": self.sandbox_docker_image,
                "cpus": self.sandbox_cpu_limit,
                "memory": self.sandbox_memory_limit,
                "pids_limit": self.sandbox_pids_limit,
                "timeout_seconds": self.sandbox_timeout_seconds,
                "network": "none",
            },
            "providers_configured": {
                "anthropic": bool(self._anthropic_api_key),
                "openai": bool(self._openai_api_key),
                "gemini": bool(self._gemini_api_key),
                "vault_signing": bool(self._vault_signing_secret),
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
