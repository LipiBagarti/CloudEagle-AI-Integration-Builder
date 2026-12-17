const DEMO_LABEL = 'Deterministic Demo Generator (Standalone Mode — No Live AI API Key)';

function toSlug(name) {
  return (name || 'saas_app')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '') || 'saas_app';
}

function toPascal(name) {
  return (name || 'SaasApp')
    .replace(/[^a-zA-Z0-9]+/g, ' ')
    .trim()
    .split(/\s+/)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join('') || 'SaasApp';
}

function parseRateLimitRpm(rateLimitText) {
  const text = (rateLimitText || '').toLowerCase();
  const m = text.match(/(\d[\d,]*)\s*\+?\s*(?:requests?|req)\s*(?:\/|per)\s*(\d+\s*)?(sec|second|min|minute|hour)/);
  if (m) {
    const count = parseInt(m[1].replace(/,/g, ''), 10);
    const mult = parseInt((m[2] || '1').trim(), 10) || 1;
    const unit = m[3];
    let rpm = count;
    if (unit.startsWith('sec')) rpm = Math.max(1, Math.floor((count / mult) * 60));
    else if (unit.startsWith('hour')) rpm = Math.max(1, Math.floor(count / (60 * mult)));
    const safeRpm = Math.max(1, Math.floor(rpm * 0.9));
    return { safeRpm, interval: Math.min(5.0, Number((60 / safeRpm).toFixed(3))) };
  }
  return { safeRpm: 90, interval: 0.667 };
}

function generatePythonFiles(project) {
  const slug = toSlug(project.name);
  const envPrefix = slug.toUpperCase();
  const pascal = toPascal(project.name);
  const pkg = `${slug}_connector`;
  const spec = project.docsSpec || {};
  const baseUrl = spec.baseUrl || `https://api.${slug}.com/v1`;
  const rateLimitDesc = spec.rateLimit || '100 req/min (429 Retry-After)';
  const { safeRpm, interval } = parseRateLimitRpm(rateLimitDesc);
  const endpoints = spec.endpoints || [];
  const primaryUserEndpoint = endpoints[1]?.path || endpoints[0]?.path || '/users';
  const usageEndpoint = endpoints[2]?.path || '/usage';
  const f = project.config.features;
  const ver = project.codeGeneration?.version || 'v1.0';
  const customNote = project.codeGeneration?.customInstruction
    ? `# Custom instruction: ${project.codeGeneration.customInstruction}\n`
    : '';

  const files = [];

  const exports = [`from .config import ${pascal}Config`];
  if (f.apiClient) exports.push(`from .client import ${pascal}Client`);
  if (f.authSetup) exports.push(`from .auth import ${pascal}AuthProvider`);
  if (f.usersUsage) {
    exports.push('from .users import SaaSUser, retrieve_users');
    exports.push('from .usage import UsageSummary, retrieve_usage_data');
  }

  files.push({
    path: `${pkg}/__init__.py`,
    name: '__init__.py',
    folder: pkg,
    language: 'python',
    moduleKey: 'core',
    content: `"""${project.name} SaaS Integration Connector (${ver}).\n${DEMO_LABEL}\n"""\n${exports.join('\n')}\n`,
  });

  files.push({
    path: `${pkg}/config.py`,
    name: 'config.py',
    folder: pkg,
    language: 'python',
    moduleKey: 'core',
    content: `"""${project.name} Integration Configuration (${ver}).
${DEMO_LABEL}
Source Docs: ${project.docsUrl || 'https://developer.example.com/docs'}
"""
${customNote}from dataclasses import dataclass
import os


@dataclass(frozen=True)
class ${pascal}Config:
    base_url: str = os.getenv("${envPrefix}_BASE_URL", "${baseUrl}")
    client_id: str = os.getenv("${envPrefix}_CLIENT_ID", "")
    client_secret: str = os.getenv("${envPrefix}_CLIENT_SECRET", "")
    access_token: str = os.getenv("${envPrefix}_ACCESS_TOKEN", "")
    api_key: str = os.getenv("${envPrefix}_API_KEY", "")
    page_size: int = int(os.getenv("${envPrefix}_PAGE_SIZE", "${project.config.pageSize || 50}"))
    max_retries: int = int(os.getenv("${envPrefix}_MAX_RETRIES", "${project.config.maxRetries || 4}"))
    timeout_seconds: float = float(os.getenv("${envPrefix}_TIMEOUT_SECONDS", "15.0"))
    rate_limit_rpm: int = ${safeRpm}
    min_request_interval_seconds: float = ${interval}
    read_only_scope: str = "users:read usage:read"
`,
  });

  if (f.authSetup) {
    files.push({
      path: `${pkg}/auth.py`,
      name: 'auth.py',
      folder: pkg,
      language: 'python',
      moduleKey: 'authSetup',
      content: `"""Authentication & Token Lifecycle Manager for ${project.name}.
Auth model: ${spec.authMethod || 'OAuth 2.0 Bearer'}
"""
from __future__ import annotations

import time
from typing import Dict, Optional
import httpx

from .config import ${pascal}Config
${f.errorHandling ? 'from .exceptions import IntegrationAuthError\n' : ''}

class ${pascal}AuthProvider:
    def __init__(self, config: ${pascal}Config) -> None:
        self.config = config
        self._token: Optional[str] = config.access_token or None
        self._expires_at: float = 0.0

    def get_headers(self) -> Dict[str, str]:
        token = self.ensure_valid_token()
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "IntegrateAI-Connector/${ver}",
        }

    def ensure_valid_token(self) -> str:
        now = time.time()
        if self._token and (self._expires_at == 0.0 or now < self._expires_at - 60):
            return self._token
        if not (self.config.client_id and self.config.client_secret):
            if self._token:
                return self._token
            raise ${f.errorHandling ? 'IntegrationAuthError' : 'RuntimeError'}(
                "Missing ${envPrefix}_ACCESS_TOKEN or ${envPrefix}_CLIENT_ID/${envPrefix}_CLIENT_SECRET"
            )
        with httpx.Client(timeout=self.config.timeout_seconds) as session:
            resp = session.post(
                f"{self.config.base_url}/oauth/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.config.client_id,
                    "client_secret": self.config.client_secret,
                    "scope": self.config.read_only_scope,
                },
            )
            if resp.status_code in (401, 403):
                raise ${f.errorHandling ? 'IntegrationAuthError' : 'RuntimeError'}("OAuth2 token exchange rejected")
            resp.raise_for_status()
            payload = resp.json()
            self._token = payload["access_token"]
            self._expires_at = now + float(payload.get("expires_in", 3600))
            return self._token
`,
    });
  }

  if (f.errorHandling) {
    files.push({
      path: `${pkg}/exceptions.py`,
      name: 'exceptions.py',
      folder: pkg,
      language: 'python',
      moduleKey: 'errorHandling',
      content: `"""Error Handling, Timeout Guardrails & Retry Policies for ${project.name}.
Documented Rate Limit: ${rateLimitDesc}
"""
from __future__ import annotations

import random
import time
from typing import Callable
import httpx


class IntegrationError(Exception):
    pass


class IntegrationAuthError(IntegrationError):
    pass


class IntegrationTimeoutError(IntegrationError):
    pass


class RateLimitExceededError(IntegrationError):
    pass


def execute_with_backoff(
    operation: Callable[[], httpx.Response],
    max_retries: int = ${project.config.maxRetries || 4},
) -> httpx.Response:
    attempt = 0
    while True:
        try:
            response = operation()
            if response.status_code in (401, 403):
                raise IntegrationAuthError(f"Authentication rejected ({response.status_code})")
            if response.status_code == 429 or response.status_code >= 500:
                if attempt >= max_retries:
                    raise RateLimitExceededError(f"Exceeded max_retries={max_retries}")
                retry_after = response.headers.get("Retry-After")
                delay = (
                    float(retry_after)
                    if retry_after and retry_after.isdigit()
                    else min(30.0, (2 ** attempt) * 0.5 + random.uniform(0.05, 0.25))
                )
                time.sleep(delay)
                attempt += 1
                continue
            response.raise_for_status()
            return response
        except httpx.TimeoutException as exc:
            if attempt >= max_retries:
                raise IntegrationTimeoutError("Request timed out after retries") from exc
            time.sleep((2 ** attempt) * 0.4)
            attempt += 1
        except httpx.TransportError as exc:
            if attempt >= max_retries:
                raise IntegrationError(f"Transport failure: {exc}") from exc
            time.sleep((2 ** attempt) * 0.4)
            attempt += 1
`,
    });
  }

  if (f.pagination) {
    files.push({
      path: `${pkg}/pagination.py`,
      name: 'pagination.py',
      folder: pkg,
      language: 'python',
      moduleKey: 'pagination',
      content: `"""Pagination Iterator for ${project.name}.
Detected scheme: ${spec.paginationStyle || 'Cursor pagination'}
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterator, Optional, Set


def iter_paginated_records(
    fetch_page: Callable[[Optional[str]], Dict[str, Any]],
    collection_key: str = "collection",
    max_pages: int = 250,
) -> Iterator[Dict[str, Any]]:
    cursor: Optional[str] = None
    seen_cursors: Set[str] = set()
    page_count = 0

    while page_count < max_pages:
        payload = fetch_page(cursor)
        records = payload.get(collection_key) or payload.get("data") or payload.get("members") or payload.get("results") or []
        for item in records:
            yield item

        pagination = payload.get("pagination") or payload.get("response_metadata") or {}
        next_cursor = (
            pagination.get("next_page_token")
            or pagination.get("next_cursor")
            or payload.get("next_cursor")
        )
        if not next_cursor or next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        page_count += 1
`,
    });
  }

  if (f.logging) {
    files.push({
      path: `${pkg}/logger.py`,
      name: 'logger.py',
      folder: pkg,
      language: 'python',
      moduleKey: 'logging',
      content: `"""Structured Telemetry & Secret/PII Redaction Logger for ${project.name}."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict

SENSITIVE_KEY_PATTERN = re.compile(r"(token|secret|authorization|password|api_?key)", re.I)


def redact_dict(payload: Dict[str, Any]) -> Dict[str, Any]:
    sanitized: Dict[str, Any] = {}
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
        log_entry: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "connector": "${slug}",
            "version": "${ver}",
            "message": record.getMessage(),
        }
        extra = getattr(record, "structured_data", None)
        if isinstance(extra, dict):
            log_entry["meta"] = redact_dict(extra)
        return json.dumps(log_entry)


def get_logger(name: str = "${pkg}") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
`,
    });
  }

  if (f.apiClient) {
    files.push({
      path: `${pkg}/client.py`,
      name: 'client.py',
      folder: pkg,
      language: 'python',
      moduleKey: 'apiClient',
      content: `"""Core httpx API Client for ${project.name} (${ver}) with rate-limit pacing."""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional
import httpx

from .config import ${pascal}Config
${f.authSetup ? `from .auth import ${pascal}AuthProvider\n` : ''}${f.errorHandling ? 'from .exceptions import execute_with_backoff\n' : ''}${f.logging ? 'from .logger import get_logger\n' : ''}

class ${pascal}Client:
    def __init__(self, config: Optional[${pascal}Config] = None) -> None:
        self.config = config or ${pascal}Config()
        ${f.authSetup ? `self.auth = ${pascal}AuthProvider(self.config)` : '# Auth disabled'}
        ${f.logging ? `self.logger = get_logger("${pkg}.client")` : '# Logging disabled'}
        self._rate_lock = threading.Lock()
        self._last_request_ts = 0.0
        self._http = httpx.Client(
            base_url=self.config.base_url,
            timeout=httpx.Timeout(self.config.timeout_seconds),
        )

    def _respect_rate_limit(self) -> None:
        with self._rate_lock:
            now = time.monotonic()
            wait_for = self.config.min_request_interval_seconds - (now - self._last_request_ts)
            if wait_for > 0:
                time.sleep(wait_for)
            self._last_request_ts = time.monotonic()

    def request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        headers = ${f.authSetup ? 'self.auth.get_headers()' : '{"Accept": "application/json"}'}
        ${f.logging ? 'self.logger.info("Executing API request", extra={"structured_data": {"method": method, "path": path, "params": params or {}}})' : ''}

        def _send() -> httpx.Response:
            self._respect_rate_limit()
            return self._http.request(method, path, params=params, headers=headers)

        ${
          f.errorHandling
            ? 'response = execute_with_backoff(_send, max_retries=self.config.max_retries)'
            : 'response = _send()\n        response.raise_for_status()'
        }
        return response.json()

    def close(self) -> None:
        self._http.close()
`,
    });
  }

  if (f.usersUsage) {
    files.push({
      path: `${pkg}/users.py`,
      name: 'users.py',
      folder: pkg,
      language: 'python',
      moduleKey: 'usersUsage',
      content: `"""User Retrieval Functions for ${project.name}."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

${f.apiClient ? `from .client import ${pascal}Client\n` : ''}${f.pagination ? 'from .pagination import iter_paginated_records\n' : ''}

@dataclass
class SaaSUser:
    external_id: str
    email: str
    full_name: str
    role: str
    license_status: str
    last_active_at: Optional[str]


def retrieve_users(client: ${f.apiClient ? `${pascal}Client` : 'Any'}) -> List[SaaSUser]:
    def _fetch_page(cursor: Optional[str]) -> Dict[str, Any]:
        params: Dict[str, Any] = {"count": client.config.page_size}
        if cursor:
            params["page_token"] = cursor
        return client.request("GET", "${primaryUserEndpoint}", params=params)

    ${
      f.pagination
        ? 'raw_records = list(iter_paginated_records(_fetch_page))'
        : 'payload = _fetch_page(None)\n    raw_records = payload.get("collection") or payload.get("data") or []'
    }
    return [
        SaaSUser(
            external_id=str(row.get("user", row).get("uri") or row.get("user", row).get("id", "")),
            email=str(row.get("user", row).get("email", "unknown@example.com")),
            full_name=str(row.get("user", row).get("name", "Unknown User")),
            role=str(row.get("role", "member")),
            license_status="active" if row.get("active", True) else "inactive",
            last_active_at=row.get("user", row).get("updated_at") or row.get("user", row).get("last_login_at"),
        )
        for row in raw_records
    ]
`,
    });

    files.push({
      path: `${pkg}/usage.py`,
      name: 'usage.py',
      folder: pkg,
      language: 'python',
      moduleKey: 'usersUsage',
      content: `"""Usage Telemetry Retrieval Functions for ${project.name}."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

${f.apiClient ? `from .client import ${pascal}Client\n` : ''}from .users import SaaSUser, retrieve_users


@dataclass
class UsageSummary:
    application: str
    total_provisioned_seats: int
    active_seats: int
    utilization_pct: float
    usage_events_count: int


def retrieve_usage_data(
    client: ${f.apiClient ? `${pascal}Client` : 'Any'},
    users: Optional[List[SaaSUser]] = None,
) -> Dict[str, Any]:
    resolved_users = users if users is not None else retrieve_users(client)
    usage_payload = client.request("GET", "${usageEndpoint}")
    events = usage_payload.get("collection") or usage_payload.get("data") or []
    active_seats = sum(1 for u in resolved_users if u.license_status == "active")
    total_seats = len(resolved_users)
    summary = UsageSummary(
        application="${project.name}",
        total_provisioned_seats=total_seats,
        active_seats=active_seats,
        utilization_pct=round((active_seats / total_seats) * 100, 1) if total_seats else 0.0,
        usage_events_count=len(events),
    )
    return {**asdict(summary), "users": [asdict(u) for u in resolved_users]}
`,
    });
  }

  files.push({
    path: `tests/test_sandbox.py`,
    name: 'test_sandbox.py',
    folder: 'tests',
    language: 'python',
    moduleKey: 'tests',
    content: `"""Automated Sandbox Verification Suite for ${project.name} (${ver})."""
from unittest.mock import MagicMock
${f.apiClient ? `from ${pkg}.client import ${pascal}Client\n` : ''}${f.usersUsage ? `from ${pkg}.users import retrieve_users\nfrom ${pkg}.usage import retrieve_usage_data\n` : ''}

def test_retrieve_users_and_usage_data() -> None:
    mock_client = MagicMock(${f.apiClient ? `spec=${pascal}Client` : ''})
    mock_client.config.page_size = ${project.config.pageSize || 50}
    mock_client.request.side_effect = [
        {
            "collection": [
                {"role": "admin", "active": True, "user": {"id": "u_1", "email": "ada@acme.io", "name": "Ada Lovelace"}},
                {"role": "user", "active": False, "user": {"id": "u_2", "email": "grace@acme.io", "name": "Grace Hopper"}},
            ],
            "pagination": {"next_page_token": None},
        },
        {"collection": [{"event_id": "evt_101"}]},
    ]
    ${
      f.usersUsage
        ? `users = retrieve_users(mock_client)
    summary = retrieve_usage_data(mock_client, users=users)
    assert summary["total_provisioned_seats"] == 2
    assert summary["active_seats"] == 1`
        : 'assert mock_client is not None'
    }
`,
  });

  files.push({
    path: '.env.example',
    name: '.env.example',
    folder: 'root',
    language: 'plaintext',
    moduleKey: 'core',
    content: `${envPrefix}_BASE_URL=${baseUrl}\n${envPrefix}_CLIENT_ID=\n${envPrefix}_CLIENT_SECRET=\n${envPrefix}_ACCESS_TOKEN=\n${envPrefix}_API_KEY=\n${envPrefix}_TIMEOUT_SECONDS=15.0\n`,
  });

  files.push({
    path: 'requirements.txt',
    name: 'requirements.txt',
    folder: 'root',
    language: 'plaintext',
    moduleKey: 'core',
    content: 'httpx>=0.28.0\npython-dotenv>=1.0.1\npytest>=8.3.0\n',
  });

  files.push({
    path: 'README.md',
    name: 'README.md',
    folder: 'root',
    language: 'markdown',
    moduleKey: 'core',
    content: `# ${project.name} Python Integration (${ver})\n\n> **Generation Mode:** ${DEMO_LABEL}\n\n- **Base API URL**: \`${baseUrl}\`\n- **Documented Rate Limits**: ${rateLimitDesc} (throttled to ${safeRpm} req/min)\n`,
  });

  return files;
}

function generateTypeScriptFiles(project) {
  const slug = toSlug(project.name);
  const pascal = toPascal(project.name);
  const spec = project.docsSpec || {};
  const baseUrl = spec.baseUrl || `https://api.${slug}.com/v1`;
  const endpoints = spec.endpoints || [];
  const primaryUserEndpoint = endpoints[1]?.path || endpoints[0]?.path || '/users';
  const usageEndpoint = endpoints[2]?.path || '/usage';
  const f = project.config.features;
  const ver = project.codeGeneration?.version || 'v1.0';

  const files = [
    {
      path: 'src/config.ts',
      name: 'config.ts',
      folder: 'src',
      language: 'typescript',
      moduleKey: 'core',
      content: `/**\n * ${project.name} Integration Configuration (${ver})\n * ${DEMO_LABEL}\n */\nexport const defaultConfig = {\n  baseUrl: "${baseUrl}",\n  pageSize: ${project.config.pageSize || 50},\n  maxRetries: ${project.config.maxRetries || 4},\n  timeoutMs: 15000,\n};\n`,
    },
  ];

  if (f.apiClient) {
    files.push({
      path: 'src/client.ts',
      name: 'client.ts',
      folder: 'src',
      language: 'typescript',
      moduleKey: 'apiClient',
      content: `import { defaultConfig } from "./config";\nexport class ${pascal}Client {\n  constructor(public readonly config = defaultConfig) {}\n  async get<T>(path: string): Promise<T> {\n    const res = await fetch(\`\${this.config.baseUrl}\${path}\`, { headers: { Authorization: \`Bearer \${process.env.${slug.toUpperCase()}_ACCESS_TOKEN ?? ""}\` } });\n    return (await res.json()) as T;\n  }\n}\n`,
    });
  }
  if (f.usersUsage) {
    files.push({
      path: 'src/usersUsage.ts',
      name: 'usersUsage.ts',
      folder: 'src',
      language: 'typescript',
      moduleKey: 'usersUsage',
      content: `export async function getUsersAndUsage(client: any) {\n  const users = await client.get("${primaryUserEndpoint}");\n  const usage = await client.get("${usageEndpoint}");\n  return { users, usage };\n}\n`,
    });
  }
  files.push({
    path: '.env.example',
    name: '.env.example',
    folder: 'root',
    language: 'plaintext',
    moduleKey: 'core',
    content: `${slug.toUpperCase()}_ACCESS_TOKEN=\n`,
  });
  files.push({
    path: 'README.md',
    name: 'README.md',
    folder: 'root',
    language: 'markdown',
    moduleKey: 'core',
    content: `# ${project.name} TypeScript Connector (${ver})\n\n> **Generation Mode:** ${DEMO_LABEL}\n`,
  });
  return files;
}

function generateGoFiles(project) {
  const slug = toSlug(project.name);
  const spec = project.docsSpec || {};
  const baseUrl = spec.baseUrl || `https://api.${slug}.com/v1`;
  const ver = project.codeGeneration?.version || 'v1.0';
  return [
    {
      path: 'go.mod',
      name: 'go.mod',
      folder: 'root',
      language: 'go',
      moduleKey: 'core',
      content: `module github.com/integrateai/${slug}-connector\n\ngo 1.22\n`,
    },
    {
      path: 'client.go',
      name: 'client.go',
      folder: 'root',
      language: 'go',
      moduleKey: 'apiClient',
      content: `// ${DEMO_LABEL}\npackage ${slug}\n\nimport (\n\t"net/http"\n\t"time"\n)\n\ntype Client struct {\n\tBaseURL string\n\tHTTP *http.Client\n}\n\nfunc NewClient() *Client {\n\treturn &Client{BaseURL: "${baseUrl}", HTTP: &http.Client{Timeout: 15 * time.Second}}\n}\n`,
    },
    {
      path: '.env.example',
      name: '.env.example',
      folder: 'root',
      language: 'plaintext',
      moduleKey: 'core',
      content: `${slug.toUpperCase()}_ACCESS_TOKEN=\n`,
    },
    {
      path: 'README.md',
      name: 'README.md',
      folder: 'root',
      language: 'markdown',
      moduleKey: 'core',
      content: `# ${project.name} Go Connector (${ver})\n\n> **Generation Mode:** ${DEMO_LABEL}\n`,
    },
  ];
}

export function generateIntegrationFiles(project) {
  if (!project) return [];
  const lang = project.config?.language || 'python';
  if (lang === 'typescript') return generateTypeScriptFiles(project);
  if (lang === 'go') return generateGoFiles(project);
  return generatePythonFiles(project);
}
