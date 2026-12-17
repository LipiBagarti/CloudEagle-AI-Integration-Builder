"""Multi-language SaaS connector code generator with LLM provider abstraction and pre-display validation."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.security import redact_string
from app.models.schemas import (
    CodeValidateResponse,
    DocsSpec,
    GeneratedFile,
    IntegrationConfig,
)
from app.services.code_validator import validate_code_bundle
from app.services.llm_provider import DeterministicDemoProvider, resolve_llm_provider

logger = get_logger("integrateai.services.code_generator")

MODEL_LABELS = {
    "claude-3-5-sonnet": "Claude 3.5 Sonnet",
    "gpt-4o": "GPT-4o",
    "gemini-2-5-pro": "Gemini 2.5 Pro",
}


@dataclass(frozen=True)
class GenerationMetadata:
    is_demo_generated: bool
    generation_provider: str
    generation_label: str


class LLMCodeBundle(BaseModel):
    files: List[GeneratedFile]


def _to_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (name or "saas_app").lower()).strip("_") or "saas_app"


def _to_pascal(name: str) -> str:
    words = re.sub(r"[^a-zA-Z0-9]+", " ", name or "SaasApp").strip().split()
    return "".join(w[:1].upper() + w[1:] for w in words) or "SaasApp"


def _parse_rate_limit_rpm(rate_limit_text: str) -> Tuple[int, float]:
    """Derive requests-per-minute ceiling and minimum inter-request spacing from docs."""
    text = (rate_limit_text or "").lower()
    m = re.search(r"(\d[\d,]*)\s*(?:\+?\s*)?(?:requests?|req)\s*(?:/|per)\s*(\d+\s*)?(sec|second|min|minute|hour)", text)
    if m:
        count = int(m.group(1).replace(",", ""))
        unit_mult = int((m.group(2) or "1").strip())
        unit = m.group(3)
        if unit.startswith("sec"):
            rpm = max(1, int((count / max(1, unit_mult)) * 60))
        elif unit.startswith("hour"):
            rpm = max(1, int(count / (60 * max(1, unit_mult))))
        else:
            rpm = max(1, int(count / max(1, unit_mult)))
        # Keep a 10% safety headroom under documented limit
        safe_rpm = max(1, int(rpm * 0.9))
        interval = round(60.0 / safe_rpm, 3)
        return safe_rpm, min(interval, 5.0)
    return 90, 0.667


def _pick_endpoints(docs_spec: Optional[DocsSpec]) -> Tuple[str, str]:
    endpoints = docs_spec.endpoints if docs_spec else []
    user_ep = "/users"
    usage_ep = "/usage"

    for ep in endpoints:
        p_low = ep.path.lower()
        if any(tok in p_low for tok in ("membership", "users.list", "/users", "settings/v3/users")):
            if "/users/me" not in p_low:
                user_ep = ep.path
                break
    else:
        if len(endpoints) > 1:
            user_ep = endpoints[1].path
        elif endpoints:
            user_ep = endpoints[0].path

    for ep in endpoints:
        p_low = ep.path.lower()
        if any(tok in p_low for tok in ("usage", "billable", "scheduled_events", "activity", "report", "audit")):
            usage_ep = ep.path
            break
    else:
        if len(endpoints) > 2:
            usage_ep = endpoints[2].path

    return user_ep, usage_ep


def _detect_api_key_header(docs_spec: Optional[DocsSpec]) -> Optional[str]:
    if not docs_spec:
        return None
    for auth in docs_spec.auth_methods:
        if auth.scheme_type.lower() == "apikey" and ":" in auth.location:
            return auth.location.split(":", 1)[1].strip()
    return None


def _generate_python(
    app_name: str,
    docs_url: str,
    docs_spec: Optional[DocsSpec],
    config: IntegrationConfig,
    version: str,
    custom_instruction: str,
    gen_label: str,
) -> List[GeneratedFile]:
    slug = _to_slug(app_name)
    env_prefix = slug.upper()
    pascal = _to_pascal(app_name)
    pkg = f"{slug}_connector"
    base_url = docs_spec.base_url if docs_spec else f"https://api.{slug}.com/v1"
    auth_method = docs_spec.auth_method if docs_spec else "OAuth 2.0 Bearer"
    rate_limit_desc = docs_spec.rate_limit if docs_spec else "100 req/min (429 Retry-After)"
    pagination_style = docs_spec.pagination_style if docs_spec else "Cursor pagination"
    safe_rpm, min_interval = _parse_rate_limit_rpm(rate_limit_desc)
    primary_user_ep, usage_ep = _pick_endpoints(docs_spec)
    api_key_header = _detect_api_key_header(docs_spec)

    f = config.features
    custom_note = f"# Custom instruction: {custom_instruction}\n" if custom_instruction else ""

    files: List[GeneratedFile] = []

    init_exports = [f'from .config import {pascal}Config']
    if f.api_client:
        init_exports.append(f'from .client import {pascal}Client')
    if f.auth_setup:
        init_exports.append(f'from .auth import {pascal}AuthProvider')
    if f.users_usage:
        init_exports.append('from .users import SaaSUser, retrieve_users')
        init_exports.append('from .usage import UsageSummary, retrieve_usage_data')

    files.append(
        GeneratedFile(
            path=f"{pkg}/__init__.py",
            name="__init__.py",
            folder=pkg,
            language="python",
            module_key="core",
            content=f'''"""{app_name} SaaS Integration Connector ({version}).
{gen_label}
"""
{chr(10).join(init_exports)}
''',
        )
    )

    files.append(
        GeneratedFile(
            path=f"{pkg}/config.py",
            name="config.py",
            folder=pkg,
            language="python",
            module_key="core",
            content=f'''"""{app_name} Integration Configuration ({version}).
{gen_label}
Source Docs: {docs_url or "https://developer.example.com/docs"}
"""
{custom_note}from dataclasses import dataclass
import os


@dataclass(frozen=True)
class {pascal}Config:
    """Loads credentials and runtime limits strictly from environment variables."""

    base_url: str = os.getenv("{env_prefix}_BASE_URL", "{base_url}")
    client_id: str = os.getenv("{env_prefix}_CLIENT_ID", "")
    client_secret: str = os.getenv("{env_prefix}_CLIENT_SECRET", "")
    access_token: str = os.getenv("{env_prefix}_ACCESS_TOKEN", "")
    api_key: str = os.getenv("{env_prefix}_API_KEY", "")
    page_size: int = int(os.getenv("{env_prefix}_PAGE_SIZE", "{config.page_size}"))
    max_retries: int = int(os.getenv("{env_prefix}_MAX_RETRIES", "{config.max_retries}"))
    timeout_seconds: float = float(os.getenv("{env_prefix}_TIMEOUT_SECONDS", "15.0"))
    rate_limit_rpm: int = {safe_rpm}
    min_request_interval_seconds: float = {min_interval}
    read_only_scope: str = "users:read usage:read"
''',
        )
    )

    if f.auth_setup:
        err_import = "from .exceptions import IntegrationAuthError\n" if f.error_handling else ""
        err_cls = "IntegrationAuthError" if f.error_handling else "RuntimeError"
        api_key_branch = (
            f'''        if self.config.api_key:
            return {{
                "{api_key_header}": self.config.api_key,
                "Accept": "application/json",
                "User-Agent": "IntegrateAI-Connector/{version}",
            }}
'''
            if api_key_header
            else ""
        )
        files.append(
            GeneratedFile(
                path=f"{pkg}/auth.py",
                name="auth.py",
                folder=pkg,
                language="python",
                module_key="authSetup",
                content=f'''"""Authentication & Token Lifecycle Manager for {app_name}.
Documented Auth Model: {auth_method}
"""
from __future__ import annotations

import time
from typing import Dict, Optional
import httpx

from .config import {pascal}Config
{err_import}

class {pascal}AuthProvider:
    """Manages OAuth2 token acquisition/rotation and environment-loaded API credentials."""

    def __init__(self, config: {pascal}Config) -> None:
        self.config = config
        self._token: Optional[str] = config.access_token or None
        self._expires_at: float = 0.0

    def get_headers(self) -> Dict[str, str]:
{api_key_branch}        token = self.ensure_valid_token()
        return {{
            "Authorization": f"Bearer {{token}}",
            "Accept": "application/json",
            "User-Agent": "IntegrateAI-Connector/{version}",
        }}

    def ensure_valid_token(self) -> str:
        now = time.time()
        if self._token and (self._expires_at == 0.0 or now < self._expires_at - 60):
            return self._token

        if not (self.config.client_id and self.config.client_secret):
            if self._token:
                return self._token
            raise {err_cls}(
                "Missing credentials: set {env_prefix}_ACCESS_TOKEN or {env_prefix}_CLIENT_ID/{env_prefix}_CLIENT_SECRET."
            )

        with httpx.Client(timeout=self.config.timeout_seconds) as session:
            resp = session.post(
                f"{{self.config.base_url}}/oauth/token",
                data={{
                    "grant_type": "client_credentials",
                    "client_id": self.config.client_id,
                    "client_secret": self.config.client_secret,
                    "scope": self.config.read_only_scope,
                }},
            )
            if resp.status_code in (401, 403):
                raise {err_cls}(
                    f"OAuth2 token exchange rejected ({{resp.status_code}})"
                )
            resp.raise_for_status()
            payload = resp.json()
            self._token = payload["access_token"]
            self._expires_at = now + float(payload.get("expires_in", 3600))
            return self._token
''',
            )
        )

    if f.error_handling:
        files.append(
            GeneratedFile(
                path=f"{pkg}/exceptions.py",
                name="exceptions.py",
                folder=pkg,
                language="python",
                module_key="errorHandling",
                content=f'''"""Error Handling, Timeout Guardrails & Retry Policies for {app_name}.
Documented Rate Limit: {rate_limit_desc}
"""
from __future__ import annotations

import random
import time
from typing import Callable
import httpx


class IntegrationError(Exception):
    """Base exception for all {app_name} connector errors."""


class IntegrationAuthError(IntegrationError):
    """Non-retryable authentication or insufficient scope error (401/403)."""


class IntegrationTimeoutError(IntegrationError):
    """Raised when upstream requests exceed timeout ceiling after retries."""


class RateLimitExceededError(IntegrationError):
    """Raised when 429 rate-limit retries are exhausted."""


def execute_with_backoff(
    operation: Callable[[], httpx.Response],
    max_retries: int = {config.max_retries},
) -> httpx.Response:
    """Executes an HTTP call with Retry-After respect, timeout retries, and jittered backoff."""
    attempt = 0
    while True:
        try:
            response = operation()
            if response.status_code in (401, 403):
                raise IntegrationAuthError(
                    f"Authentication or scope rejected (HTTP {{response.status_code}})"
                )

            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= max_retries:
                    if response.status_code == 429:
                        raise RateLimitExceededError(
                            f"Exceeded max_retries={{max_retries}} on HTTP 429"
                        )
                    raise IntegrationError(
                        f"Upstream error persisted after {{max_retries}} retries (HTTP {{response.status_code}})"
                    )
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else 0.0
                except ValueError:
                    delay = 0.0
                if delay <= 0:
                    delay = min(30.0, (2 ** attempt) * 0.5 + random.uniform(0.05, 0.25))
                time.sleep(delay)
                attempt += 1
                continue

            response.raise_for_status()
            return response
        except httpx.TimeoutException as exc:
            if attempt >= max_retries:
                raise IntegrationTimeoutError(f"Request timed out after {{max_retries}} retries") from exc
            time.sleep((2 ** attempt) * 0.4)
            attempt += 1
        except httpx.TransportError as exc:
            if attempt >= max_retries:
                raise IntegrationError(f"Transport failure after retries: {{exc}}") from exc
            time.sleep((2 ** attempt) * 0.4)
            attempt += 1
''',
            )
        )

    if f.pagination:
        files.append(
            GeneratedFile(
                path=f"{pkg}/pagination.py",
                name="pagination.py",
                folder=pkg,
                language="python",
                module_key="pagination",
                content=f'''"""Pagination Iterator for {app_name}.
Detected Scheme: {pagination_style}
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterator, Optional, Set


def iter_paginated_records(
    fetch_page: Callable[[Optional[str]], Dict[str, Any]],
    collection_key: str = "collection",
    max_pages: int = 250,
) -> Iterator[Dict[str, Any]]:
    """Safely traverses cursor pages with cycle detection and deduplication."""
    cursor: Optional[str] = None
    seen_cursors: Set[str] = set()
    page_count = 0

    while page_count < max_pages:
        payload = fetch_page(cursor)
        records = (
            payload.get(collection_key)
            or payload.get("data")
            or payload.get("members")
            or payload.get("results")
            or []
        )
        for item in records:
            yield item

        pagination = payload.get("pagination") or payload.get("response_metadata") or {{}}
        paging_next = (payload.get("paging") or {{}}).get("next") or {{}}
        next_cursor = (
            pagination.get("next_page_token")
            or pagination.get("next_cursor")
            or paging_next.get("after")
            or payload.get("next_cursor")
        )
        if not next_cursor or next_cursor in seen_cursors:
            break

        seen_cursors.add(next_cursor)
        cursor = next_cursor
        page_count += 1
''',
            )
        )

    if f.logging:
        files.append(
            GeneratedFile(
                path=f"{pkg}/logger.py",
                name="logger.py",
                folder=pkg,
                language="python",
                module_key="logging",
                content=f'''"""Structured Telemetry & Secret/PII Redaction Logger for {app_name}."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict

SENSITIVE_KEY_PATTERN = re.compile(r"(token|secret|authorization|password|api_?key)", re.I)


def redact_dict(payload: Dict[str, Any]) -> Dict[str, Any]:
    sanitized: Dict[str, Any] = {{}}
    for key, value in payload.items():
        if SENSITIVE_KEY_PATTERN.search(str(key)):
            sanitized[key] = "***REDACTED***"
        elif isinstance(value, dict):
            sanitized[key] = redact_dict(value)
        else:
            sanitized[key] = value
    return sanitized


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_entry: Dict[str, Any] = {{
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "connector": "{slug}",
            "version": "{version}",
            "message": record.getMessage(),
        }}
        extra = getattr(record, "structured_data", None)
        if isinstance(extra, dict):
            log_entry["meta"] = redact_dict(extra)
        return json.dumps(log_entry)


def get_logger(name: str = "{pkg}") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
''',
            )
        )

    if f.api_client:
        auth_imp = f"from .auth import {pascal}AuthProvider\n" if f.auth_setup else ""
        err_imp = "from .exceptions import execute_with_backoff\n" if f.error_handling else ""
        log_imp = "from .logger import get_logger\n" if f.logging else ""
        auth_init = f"self.auth = {pascal}AuthProvider(self.config)" if f.auth_setup else "# Auth disabled"
        log_init = f'self.logger = get_logger("{pkg}.client")' if f.logging else "# Logging disabled"
        hdr_expr = "self.auth.get_headers()" if f.auth_setup else '{"Accept": "application/json"}'
        log_call = (
            'self.logger.info("Executing API request", extra={"structured_data": {"method": method, "path": path, "params": params or {}}})'
            if f.logging
            else ""
        )
        req_exec = (
            "response = execute_with_backoff(_send, max_retries=self.config.max_retries)"
            if f.error_handling
            else "response = _send()\n        response.raise_for_status()"
        )
        files.append(
            GeneratedFile(
                path=f"{pkg}/client.py",
                name="client.py",
                folder=pkg,
                language="python",
                module_key="apiClient",
                content=f'''"""Core HTTP API Client for {app_name} ({version}).
Respects documented rate limits ({rate_limit_desc}) using httpx and adaptive pacing.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional
import httpx

from .config import {pascal}Config
{auth_imp}{err_imp}{log_imp}

class {pascal}Client:
    """Thread-safe httpx API client with timeout, retry, and rate-limit pacing."""

    def __init__(self, config: Optional[{pascal}Config] = None) -> None:
        self.config = config or {pascal}Config()
        {auth_init}
        {log_init}
        self._rate_lock = threading.Lock()
        self._last_request_ts = 0.0
        self._http = httpx.Client(
            base_url=self.config.base_url,
            timeout=httpx.Timeout(self.config.timeout_seconds),
        )

    def _respect_rate_limit(self) -> None:
        """Enforce documented pacing interval between consecutive API calls."""
        with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_ts
            wait_for = self.config.min_request_interval_seconds - elapsed
            if wait_for > 0:
                time.sleep(wait_for)
            self._last_request_ts = time.monotonic()

    def _adapt_from_headers(self, headers: httpx.Headers) -> None:
        """Pause briefly if X-RateLimit-Remaining drops to zero."""
        remaining = headers.get("X-RateLimit-Remaining")
        reset_after = headers.get("X-RateLimit-Reset")
        if remaining == "0" and reset_after:
            try:
                delay = min(10.0, max(0.1, float(reset_after)))
                time.sleep(delay)
            except ValueError:
                pass

    def request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        headers = {hdr_expr}
        {log_call}

        def _send() -> httpx.Response:
            self._respect_rate_limit()
            return self._http.request(method, path, params=params, headers=headers)

        {req_exec}
        self._adapt_from_headers(response.headers)
        return response.json()

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "{pascal}Client":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
''',
            )
        )

    if f.users_usage:
        client_imp = f"from .client import {pascal}Client\n" if f.api_client else ""
        pag_imp = "from .pagination import iter_paginated_records\n" if f.pagination else ""
        log_imp = "from .logger import get_logger\n" if f.logging else ""
        client_type = f"{pascal}Client" if f.api_client else "Any"
        log_init = f'logger = get_logger("{pkg}.users")\n' if f.logging else ""
        fetch_expr = (
            "raw_records = list(iter_paginated_records(_fetch_page))"
            if f.pagination
            else 'payload = _fetch_page(None)\n    raw_records = payload.get("collection") or payload.get("data") or payload.get("members") or payload.get("results") or []'
        )
        log_users = (
            'logger.info("Retrieved users", extra={"structured_data": {"count": len(users)}})'
            if f.logging
            else ""
        )
        files.append(
            GeneratedFile(
                path=f"{pkg}/users.py",
                name="users.py",
                folder=pkg,
                language="python",
                module_key="usersUsage",
                content=f'''"""User Retrieval Functions for {app_name} ({version})."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

{client_imp}{pag_imp}{log_imp}
{log_init}

@dataclass
class SaaSUser:
    external_id: str
    email: str
    full_name: str
    role: str
    license_status: str
    last_active_at: Optional[str]


def retrieve_users(client: {client_type}) -> List[SaaSUser]:
    """Retrieve all provisioned users from {app_name} ({primary_user_ep})."""

    def _fetch_page(cursor: Optional[str]) -> Dict[str, Any]:
        params: Dict[str, Any] = {{"count": client.config.page_size}}
        if cursor:
            params["page_token"] = cursor
        return client.request("GET", "{primary_user_ep}", params=params)

    {fetch_expr}

    users: List[SaaSUser] = []
    for row in raw_records:
        user_obj = row.get("user", row)
        users.append(
            SaaSUser(
                external_id=str(user_obj.get("uri") or user_obj.get("id", "")),
                email=str(user_obj.get("email", "unknown@example.com")),
                full_name=str(user_obj.get("name", "Unknown User")),
                role=str(row.get("role", "member")),
                license_status="active" if row.get("active", True) else "inactive",
                last_active_at=user_obj.get("updated_at") or user_obj.get("last_login_at"),
            )
        )
    {log_users}
    return users


def users_as_dicts(client: {client_type}) -> List[Dict[str, Any]]:
    """Return normalized user records as plain dictionaries."""
    return [asdict(u) for u in retrieve_users(client)]
''',
            )
        )

        usage_log_init = f'logger = get_logger("{pkg}.usage")\n' if f.logging else ""
        usage_log_call = (
            'logger.info("Retrieved usage summary", extra={"structured_data": {"active_seats": active_seats, "total_seats": total_seats}})'
            if f.logging
            else ""
        )
        files.append(
            GeneratedFile(
                path=f"{pkg}/usage.py",
                name="usage.py",
                folder=pkg,
                language="python",
                module_key="usersUsage",
                content=f'''"""Usage Telemetry Retrieval Functions for {app_name} ({version})."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

{client_imp}{log_imp}from .users import SaaSUser, retrieve_users

{usage_log_init}

@dataclass
class UsageSummary:
    application: str
    total_provisioned_seats: int
    active_seats: int
    utilization_pct: float
    usage_events_count: int


def retrieve_usage_data(
    client: {client_type},
    users: Optional[List[SaaSUser]] = None,
) -> Dict[str, Any]:
    """Retrieve license utilization and usage activity events from {app_name} ({usage_ep})."""
    resolved_users = users if users is not None else retrieve_users(client)
    usage_payload = client.request("GET", "{usage_ep}")
    events = (
        usage_payload.get("collection")
        or usage_payload.get("data")
        or usage_payload.get("results")
        or []
    )
    total_seats = len(resolved_users)
    active_seats = sum(1 for u in resolved_users if u.license_status == "active")
    utilization = round((active_seats / total_seats) * 100, 1) if total_seats else 0.0
    {usage_log_call}
    summary = UsageSummary(
        application="{app_name}",
        total_provisioned_seats=total_seats,
        active_seats=active_seats,
        utilization_pct=utilization,
        usage_events_count=len(events),
    )
    return {{
        **asdict(summary),
        "users": [asdict(u) for u in resolved_users],
    }}
''',
            )
        )

    test_client_imp = f"from {pkg}.client import {pascal}Client\n" if f.api_client else ""
    test_usage_imp = (
        f"from {pkg}.users import retrieve_users\nfrom {pkg}.usage import retrieve_usage_data\n"
        if f.users_usage
        else ""
    )
    mock_spec = f"spec={pascal}Client" if f.api_client else ""
    test_assert = (
        """users = retrieve_users(mock_client)
    assert len(users) == 2
    summary = retrieve_usage_data(mock_client, users=users)
    assert summary["total_provisioned_seats"] == 2
    assert summary["active_seats"] == 1
    assert summary["utilization_pct"] == 50.0"""
        if f.users_usage
        else "assert mock_client is not None"
    )
    files.append(
        GeneratedFile(
            path="tests/test_sandbox.py",
            name="test_sandbox.py",
            folder="tests",
            language="python",
            module_key="tests",
            content=f'''"""Automated Sandbox Verification Suite for {app_name} ({version})."""
from unittest.mock import MagicMock
{test_client_imp}{test_usage_imp}

def test_retrieve_users_and_usage_data() -> None:
    mock_client = MagicMock({mock_spec})
    mock_client.config.page_size = {config.page_size}
    mock_client.request.side_effect = [
        {{
            "collection": [
                {{"role": "admin", "active": True, "user": {{"id": "u_1", "email": "ada@acme.io", "name": "Ada Lovelace"}}}},
                {{"role": "user", "active": False, "user": {{"id": "u_2", "email": "grace@acme.io", "name": "Grace Hopper"}}}},
            ],
            "pagination": {{"next_page_token": None}},
        }},
        {{"collection": [{{"event_id": "evt_101"}}]}},
    ]
    {test_assert}
''',
        )
    )

    files.append(
        GeneratedFile(
            path=".env.example",
            name=".env.example",
            folder="root",
            language="plaintext",
            module_key="core",
            content=f"""# {app_name} Integration Environment Variables ({version})
# Copy to .env and fill in real credentials locally. Never commit .env!
{env_prefix}_BASE_URL={base_url}
{env_prefix}_CLIENT_ID=
{env_prefix}_CLIENT_SECRET=
{env_prefix}_ACCESS_TOKEN=
{env_prefix}_API_KEY=
{env_prefix}_TIMEOUT_SECONDS=15.0
{env_prefix}_MAX_RETRIES={config.max_retries}
{env_prefix}_PAGE_SIZE={config.page_size}
""",
        )
    )

    files.append(
        GeneratedFile(
            path="requirements.txt",
            name="requirements.txt",
            folder="root",
            language="plaintext",
            module_key="core",
            content="httpx==0.28.1\npython-dotenv==1.2.4\npytest==9.1.1\n",
        )
    )

    files.append(
        GeneratedFile(
            path="README.md",
            name="README.md",
            folder="root",
            language="markdown",
            module_key="core",
            content=f"""# {app_name} Python Integration ({version})

> **Generation Mode:** {gen_label}

- **Source Documentation**: {docs_url or "Not specified"}
- **Base API URL**: `{base_url}`
- **Auth Scheme**: {auth_method}
- **Documented Rate Limits**: {rate_limit_desc} (client throttled to {safe_rpm} req/min)
- **Pagination**: {pagination_style}

## Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and configure environment credentials:
   ```bash
   cp .env.example .env
   ```
3. Run verification tests:
   ```bash
   pytest tests/test_sandbox.py
   ```
""",
        )
    )

    return files


def _generate_typescript(
    app_name: str,
    docs_url: str,
    docs_spec: Optional[DocsSpec],
    config: IntegrationConfig,
    version: str,
    custom_instruction: str,
    gen_label: str,
) -> List[GeneratedFile]:
    slug = _to_slug(app_name)
    pascal = _to_pascal(app_name)
    base_url = docs_spec.base_url if docs_spec else f"https://api.{slug}.com/v1"
    endpoints = docs_spec.endpoints if docs_spec else []
    primary_user_ep = endpoints[1].path if len(endpoints) > 1 else (endpoints[0].path if endpoints else "/users")
    usage_ep = endpoints[2].path if len(endpoints) > 2 else "/usage"
    f = config.features

    files: List[GeneratedFile] = [
        GeneratedFile(
            path="src/config.ts",
            name="config.ts",
            folder="src",
            language="typescript",
            module_key="core",
            content=f'''/**
 * {app_name} Integration Configuration ({version})
 * {gen_label}
 */
{"// Custom instruction: " + custom_instruction if custom_instruction else ""}
export interface {pascal}Config {{
  baseUrl: string;
  clientId: string;
  clientSecret: string;
  accessToken?: string;
  pageSize: number;
  maxRetries: number;
  timeoutMs: number;
}}

export const defaultConfig: {pascal}Config = {{
  baseUrl: "{base_url}",
  clientId: process.env.{slug.upper()}_CLIENT_ID ?? "",
  clientSecret: process.env.{slug.upper()}_CLIENT_SECRET ?? "",
  accessToken: process.env.{slug.upper()}_ACCESS_TOKEN,
  pageSize: {config.page_size},
  maxRetries: {config.max_retries},
  timeoutMs: 15000,
}};
''',
        )
    ]

    if f.auth_setup:
        files.append(
            GeneratedFile(
                path="src/auth.ts",
                name="auth.ts",
                folder="src",
                language="typescript",
                module_key="authSetup",
                content=f'''import {{ {pascal}Config }} from "./config";

export class {pascal}AuthManager {{
  private token?: string;
  private expiresAt = 0;

  constructor(private readonly config: {pascal}Config) {{
    this.token = config.accessToken;
  }}

  async getAuthHeaders(): Promise<Record<string, string>> {{
    const token = await this.ensureValidToken();
    return {{
      Authorization: `Bearer ${{token}}`,
      Accept: "application/json",
      "X-Connector-Version": "{version}",
    }};
  }}

  private async ensureValidToken(): Promise<string> {{
    const now = Date.now();
    if (this.token && (this.expiresAt === 0 || now < this.expiresAt - 60_000)) {{
      return this.token;
    }}
    const res = await fetch(`${{this.config.baseUrl}}/oauth/token`, {{
      method: "POST",
      headers: {{ "Content-Type": "application/x-www-form-urlencoded" }},
      body: new URLSearchParams({{
        grant_type: "client_credentials",
        client_id: this.config.clientId,
        client_secret: this.config.clientSecret,
      }}),
    }});
    if (!res.ok) {{
      throw new Error(`OAuth2 token exchange failed with status ${{res.status}}`);
    }}
    const data = (await res.json()) as {{ access_token: string; expires_in?: number }};
    this.token = data.access_token;
    this.expiresAt = now + (data.expires_in ?? 3600) * 1000;
    return this.token;
  }}
}}
''',
            )
        )

    if f.error_handling:
        files.append(
            GeneratedFile(
                path="src/errors.ts",
                name="errors.ts",
                folder="src",
                language="typescript",
                module_key="errorHandling",
                content=f'''export class IntegrationAuthError extends Error {{
  constructor(message: string) {{
    super(message);
    this.name = "IntegrationAuthError";
  }}
}}

export class RateLimitError extends Error {{
  constructor(message: string) {{
    super(message);
    this.name = "RateLimitError";
  }}
}}

export async function withExponentialBackoff(
  fn: () => Promise<Response>,
  maxRetries = {config.max_retries}
): Promise<Response> {{
  for (let attempt = 0; attempt <= maxRetries; attempt++) {{
    const response = await fn();
    if (response.status === 401 || response.status === 403) {{
      throw new IntegrationAuthError(`Auth failed (${{response.status}})`);
    }}
    if (response.status === 429 || response.status >= 500) {{
      if (attempt === maxRetries) {{
        throw new RateLimitError(`Retries exhausted at status ${{response.status}}`);
      }}
      const retryAfter = Number(response.headers.get("Retry-After"));
      const delayMs =
        Number.isFinite(retryAfter) && retryAfter > 0
          ? retryAfter * 1000
          : Math.min(30000, Math.pow(2, attempt) * 400 + Math.random() * 200);
      await new Promise((r) => setTimeout(r, delayMs));
      continue;
    }}
    if (!response.ok) {{
      throw new Error(`HTTP ${{response.status}}: ${{response.statusText}}`);
    }}
    return response;
  }}
  throw new RateLimitError("Unexpected retry exit");
}}
''',
            )
        )

    if f.pagination:
        files.append(
            GeneratedFile(
                path="src/pagination.ts",
                name="pagination.ts",
                folder="src",
                language="typescript",
                module_key="pagination",
                content='''export interface PaginatedPayload<T> {
  collection?: T[];
  data?: T[];
  pagination?: { next_page_token?: string | null };
  next_cursor?: string | null;
}

export async function* paginateCursor<T>(
  fetchPage: (cursor?: string) => Promise<PaginatedPayload<T>>,
  maxPages = 250
): AsyncGenerator<T> {
  let cursor: string | undefined;
  const seen = new Set<string>();

  for (let page = 0; page < maxPages; page++) {
    const payload = await fetchPage(cursor);
    const items = payload.collection ?? payload.data ?? [];
    for (const item of items) {
      yield item;
    }
    const next = payload.pagination?.next_page_token ?? payload.next_cursor ?? undefined;
    if (!next || seen.has(next)) break;
    seen.add(next);
    cursor = next;
  }
}
''',
            )
        )

    if f.logging:
        files.append(
            GeneratedFile(
                path="src/logger.ts",
                name="logger.ts",
                folder="src",
                language="typescript",
                module_key="logging",
                content=f'''const REDACT_KEYS = /(token|secret|authorization|password|api_key)/i;

export function redactMeta(meta: Record<string, unknown>): Record<string, unknown> {{
  return Object.fromEntries(
    Object.entries(meta).map(([k, v]) => [k, REDACT_KEYS.test(k) ? "***REDACTED***" : v])
  );
}}

export function logInfo(message: string, meta: Record<string, unknown> = {{}}): void {{
  console.info(
    JSON.stringify({{
      ts: new Date().toISOString(),
      level: "INFO",
      connector: "{slug}",
      version: "{version}",
      message,
      meta: redactMeta(meta),
    }})
  );
}}
''',
            )
        )

    if f.api_client:
        auth_imp = f'import {{ {pascal}AuthManager }} from "./auth";\n' if f.auth_setup else ""
        err_imp = 'import { withExponentialBackoff } from "./errors";\n' if f.error_handling else ""
        log_imp = 'import { logInfo } from "./logger";\n' if f.logging else ""
        auth_field = f"private readonly auth: {pascal}AuthManager;" if f.auth_setup else ""
        auth_init = f"this.auth = new {pascal}AuthManager(config);" if f.auth_setup else "// Auth disabled"
        hdr_expr = "await this.auth.getAuthHeaders()" if f.auth_setup else '{ Accept: "application/json" }'
        log_call = 'logInfo("Requesting SaaS endpoint", { path, params });' if f.logging else ""
        exec_expr = (
            "await withExponentialBackoff(exec, this.config.maxRetries)"
            if f.error_handling
            else "await exec()"
        )
        files.append(
            GeneratedFile(
                path="src/client.ts",
                name="client.ts",
                folder="src",
                language="typescript",
                module_key="apiClient",
                content=f'''import {{ {pascal}Config, defaultConfig }} from "./config";
{auth_imp}{err_imp}{log_imp}
export class {pascal}Client {{
  {auth_field}
  constructor(public readonly config: {pascal}Config = defaultConfig) {{
    {auth_init}
  }}

  async get<T>(path: string, params: Record<string, string | number> = {{}}): Promise<T> {{
    const url = new URL(`${{this.config.baseUrl}}${{path}}`);
    Object.entries(params).forEach(([k, v]) => url.searchParams.set(k, String(v)));
    const headers = {hdr_expr};
    {log_call}
    const exec = () => fetch(url.toString(), {{ method: "GET", headers }});
    const response = {exec_expr};
    return (await response.json()) as T;
  }}
}}
''',
            )
        )

    if f.users_usage:
        client_imp = f'import {{ {pascal}Client }} from "./client";\n' if f.api_client else ""
        pag_imp = 'import { paginateCursor, PaginatedPayload } from "./pagination";\n' if f.pagination else ""
        client_type = f"{pascal}Client" if f.api_client else "any"
        fetch_body = (
            f'''for await (const raw of paginateCursor<any>((cursor) =>
    client.get<PaginatedPayload<any>>("{primary_user_ep}", {{
      count: client.config.pageSize,
      ...(cursor ? {{ page_token: cursor }} : {{}}),
    }})
  )) {{
    users.push({{
      id: String(raw.id ?? raw.uri ?? ""),
      email: String(raw.email ?? raw.user?.email ?? "unknown@example.com"),
      role: String(raw.role ?? "member"),
      active: Boolean(raw.active ?? true),
    }});
  }}'''
            if f.pagination
            else f'''const payload = await client.get<any>("{primary_user_ep}", {{ count: client.config.pageSize }});
  for (const raw of payload.collection ?? payload.data ?? []) {{
    users.push({{
      id: String(raw.id ?? raw.uri ?? ""),
      email: String(raw.email ?? raw.user?.email ?? "unknown@example.com"),
      role: String(raw.role ?? "member"),
      active: Boolean(raw.active ?? true),
    }});
  }}'''
        )
        files.append(
            GeneratedFile(
                path="src/usersUsage.ts",
                name="usersUsage.ts",
                folder="src",
                language="typescript",
                module_key="usersUsage",
                content=f'''{client_imp}{pag_imp}
export interface NormalizedUser {{
  id: string;
  email: string;
  role: string;
  active: boolean;
}}

export async function getUsersAndUsage(client: {client_type}) {{
  const users: NormalizedUser[] = [];
  {fetch_body}
  const usage = await client.get<any>("{usage_ep}");
  return {{
    application: "{app_name}",
    totalUsers: users.length,
    activeUsers: users.filter((u) => u.active).length,
    usageSummary: usage,
    users,
  }};
}}
''',
            )
        )

    files.append(
        GeneratedFile(
            path=".env.example",
            name=".env.example",
            folder="root",
            language="plaintext",
            module_key="core",
            content=f"{slug.upper()}_CLIENT_ID=\n{slug.upper()}_CLIENT_SECRET=\n{slug.upper()}_ACCESS_TOKEN=\n",
        )
    )

    files.append(
        GeneratedFile(
            path="package.json",
            name="package.json",
            folder="root",
            language="json",
            module_key="core",
            content=f'''{{
  "name": "{slug}-integration",
  "version": "{version.lstrip("v")}.0",
  "type": "module",
  "scripts": {{
    "test": "node --test"
  }},
  "engines": {{
    "node": ">=20.0.0"
  }}
}}
''',
        )
    )

    files.append(
        GeneratedFile(
            path="README.md",
            name="README.md",
            folder="root",
            language="markdown",
            module_key="core",
            content=f"# {app_name} TypeScript Connector ({version})\n\n> **Generation Mode:** {gen_label}\n\nBase URL: `{base_url}`\n",
        )
    )

    return files


def _generate_go(
    app_name: str,
    docs_url: str,
    docs_spec: Optional[DocsSpec],
    config: IntegrationConfig,
    version: str,
    custom_instruction: str,
    gen_label: str,
) -> List[GeneratedFile]:
    slug = _to_slug(app_name)
    pascal = _to_pascal(app_name)
    base_url = docs_spec.base_url if docs_spec else f"https://api.{slug}.com/v1"
    endpoints = docs_spec.endpoints if docs_spec else []
    primary_user_ep = endpoints[1].path if len(endpoints) > 1 else (endpoints[0].path if endpoints else "/users")
    f = config.features

    files: List[GeneratedFile] = [
        GeneratedFile(
            path="go.mod",
            name="go.mod",
            folder="root",
            language="go",
            module_key="core",
            content=f"module github.com/integrateai/{slug}-connector\n\ngo 1.22\n",
        )
    ]

    if f.api_client or f.auth_setup:
        auth_hdr = 'req.Header.Set("Authorization", "Bearer "+c.Token)' if f.auth_setup else "// Auth disabled"
        retry_code = (
            'time.Sleep(time.Duration(attempt+1) * 300 * time.Millisecond)\n\t\t\tcontinue'
            if f.error_handling
            else 'return fmt.Errorf("upstream status %d", resp.StatusCode)'
        )
        files.append(
            GeneratedFile(
                path="client.go",
                name="client.go",
                folder="root",
                language="go",
                module_key="apiClient",
                content=f'''// Package {slug} implements the {app_name} SaaS connector ({version}).
// {gen_label}
package {slug}

import (
\t"context"
\t"encoding/json"
\t"fmt"
\t"net/http"
\t"time"
)

type Client struct {{
\tBaseURL    string
\tToken      string
\tMaxRetries int
\tHTTP       *http.Client
}}

func NewClient(token string) *Client {{
\treturn &Client{{
\t\tBaseURL:    "{base_url}",
\t\tToken:      token,
\t\tMaxRetries: {config.max_retries},
\t\tHTTP:       &http.Client{{Timeout: 15 * time.Second}},
\t}}
}}

func (c *Client) GetJSON(ctx context.Context, path string, out any) error {{
\tfor attempt := 0; attempt <= c.MaxRetries; attempt++ {{
\t\treq, err := http.NewRequestWithContext(ctx, http.MethodGet, c.BaseURL+path, nil)
\t\tif err != nil {{
\t\t\treturn err
\t\t}}
\t\t{auth_hdr}
\t\treq.Header.Set("Accept", "application/json")

\t\tresp, err := c.HTTP.Do(req)
\t\tif err != nil {{
\t\t\treturn err
\t\t}}
\t\tif resp.StatusCode == 429 || resp.StatusCode >= 500 {{
\t\t\tresp.Body.Close()
\t\t\t{retry_code}
\t\t}}
\t\tdefer resp.Body.Close()
\t\tif resp.StatusCode >= 400 {{
\t\t\treturn fmt.Errorf("api error status %d", resp.StatusCode)
\t\t}}
\t\treturn json.NewDecoder(resp.Body).Decode(out)
\t}}
\treturn fmt.Errorf("max retries (%d) exhausted", c.MaxRetries)
}}
''',
            )
        )

    if f.users_usage:
        slog_imp = '"log/slog"\n' if f.logging else ""
        slog_call = f'slog.Info("fetched saas users", "connector", "{slug}", "count", len(payload.Collection))' if f.logging else ""
        files.append(
            GeneratedFile(
                path="users_usage.go",
                name="users_usage.go",
                folder="root",
                language="go",
                module_key="usersUsage",
                content=f'''package {slug}

import (
\t"context"
\t{slog_imp}
)

type {pascal}User struct {{
\tID     string `json:"id"`
\tEmail  string `json:"email"`
\tRole   string `json:"role"`
\tActive bool   `json:"active"`
}}

func FetchUsers(ctx context.Context, client *Client) ([]{pascal}User, error) {{
\tvar payload struct {{
\t\tCollection []{pascal}User `json:"collection"`
\t\tNextCursor string          `json:"next_cursor"`
\t}}
\tif err := client.GetJSON(ctx, "{primary_user_ep}", &payload); err != nil {{
\t\treturn nil, err
\t}}
\t{slog_call}
\treturn payload.Collection, nil
}}
''',
            )
        )

    files.append(
        GeneratedFile(
            path=".env.example",
            name=".env.example",
            folder="root",
            language="plaintext",
            module_key="core",
            content=f"{slug.upper()}_ACCESS_TOKEN=\n",
        )
    )

    files.append(
        GeneratedFile(
            path="README.md",
            name="README.md",
            folder="root",
            language="markdown",
            module_key="core",
            content=f"# {app_name} Go Connector ({version})\n\n> **Generation Mode:** {gen_label}\n\nBase URL: `{base_url}`\n",
        )
    )
    return files


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _generate_deterministic_bundle(
    app_name: str,
    docs_url: str,
    docs_spec: Optional[DocsSpec],
    config: IntegrationConfig,
    version: str,
    custom_instruction: str,
    gen_label: str,
) -> List[GeneratedFile]:
    if config.language == "typescript":
        return _generate_typescript(app_name, docs_url, docs_spec, config, version, custom_instruction, gen_label)
    if config.language == "go":
        return _generate_go(app_name, docs_url, docs_spec, config, version, custom_instruction, gen_label)
    return _generate_python(app_name, docs_url, docs_spec, config, version, custom_instruction, gen_label)


def generate_code_with_validation(
    app_name: str,
    docs_url: str,
    docs_spec: Optional[DocsSpec],
    config: IntegrationConfig,
    version: str = "v1.0",
    custom_instruction: str = "",
    settings: Optional[Settings] = None,
) -> Tuple[List[GeneratedFile], GenerationMetadata, CodeValidateResponse]:
    """Generate integration code via configurable LLM provider (or clearly labelled deterministic demo),
    then validate syntax and security BEFORE returning files.
    """
    active_settings = settings or get_settings()
    provider = resolve_llm_provider(active_settings, preferred_model=config.ai_model)
    safe_instruction = redact_string(custom_instruction or "")

    if provider.is_live_ai:
        live_label = f"Live AI Generated ({provider.display_label})"
        spec_json = docs_spec.model_dump_json() if docs_spec else "{}"
        sys_prompt = (
            "You are a senior Python/SaaS integration engineer. Generate clean, modular integration "
            "code as valid JSON: {\"files\": [{\"path\", \"name\", \"folder\", \"language\", \"module_key\", \"content\"}]}. "
            "Never hardcode API keys or tokens; read all credentials from environment variables, "
            "include .env.example without real credentials, requirements.txt, README.md, "
            "timeout & retry backoff, documented rate-limit pacing, pagination, and redacted logging."
        )
        usr_prompt = (
            f"App: {app_name}\nVersion: {version}\nLanguage: {config.language}\n"
            f"Features: {config.features.model_dump_json()}\n"
            f"Max Retries: {config.max_retries}, Page Size: {config.page_size}\n"
            f"Custom Instruction: {safe_instruction or 'None'}\n"
            f"Analyzed Docs Spec:\n{spec_json}\n"
        )
        try:
            raw = provider.complete_json(sys_prompt, usr_prompt)
            bundle = LLMCodeBundle.model_validate_json(_strip_json_fences(raw))
            if not bundle.files:
                raise ValueError("LLM returned empty files list")
            validation = validate_code_bundle(bundle.files, config.language)
            if not validation.valid:
                raise ValueError(f"Generated code failed validation: {validation.summary}")
            meta = GenerationMetadata(
                is_demo_generated=False,
                generation_provider=provider.provider_id,
                generation_label=live_label,
            )
            return bundle.files, meta, validation
        except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError, RuntimeError) as exc:
            logger.warning(
                "Live AI code generation failed validation or provider request; falling back to Deterministic Demo Generator",
                extra={
                    "structured_data": {
                        "provider": provider.provider_id,
                        "error_type": type(exc).__name__,
                    }
                },
            )
            demo_provider = DeterministicDemoProvider(
                reason=f"Fallback — {provider.display_label} unavailable/invalid"
            )
            files = _generate_deterministic_bundle(
                app_name,
                docs_url,
                docs_spec,
                config,
                version,
                safe_instruction,
                demo_provider.display_label,
            )
            validation = validate_code_bundle(files, config.language)
            meta = GenerationMetadata(
                is_demo_generated=True,
                generation_provider=demo_provider.provider_id,
                generation_label=demo_provider.display_label,
            )
            return files, meta, validation

    # No live API key available: clearly label as Deterministic Demo Generator
    files = _generate_deterministic_bundle(
        app_name,
        docs_url,
        docs_spec,
        config,
        version,
        safe_instruction,
        provider.display_label,
    )
    validation = validate_code_bundle(files, config.language)
    meta = GenerationMetadata(
        is_demo_generated=True,
        generation_provider=provider.provider_id,
        generation_label=provider.display_label,
    )
    return files, meta, validation


def generate_code_files(
    app_name: str,
    docs_url: str,
    docs_spec: Optional[DocsSpec],
    config: IntegrationConfig,
    version: str = "v1.0",
    custom_instruction: str = "",
) -> List[GeneratedFile]:
    """Deterministic helper returning validated source files for seeding or fallback."""
    files, _, _ = generate_code_with_validation(
        app_name=app_name,
        docs_url=docs_url,
        docs_spec=docs_spec,
        config=config,
        version=version,
        custom_instruction=custom_instruction,
        settings=Settings(),
    )
    return files
