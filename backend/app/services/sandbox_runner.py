"""Secure sandbox verification orchestrator.

Enforces mandatory pre-execution security scanning and isolated Docker container execution.
Never executes generated code directly inside the FastAPI host process.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from app.core.config import Settings, get_settings
from app.core.security import redact_string
from app.models.schemas import DocsSpec, GeneratedFile, IntegrationConfig, SandboxTestResult
from app.services.code_validator import scan_code_for_sandbox
from app.services.docker_sandbox import run_in_docker_sandbox


@dataclass(frozen=True)
class SandboxRunReport:
    sandbox_available: bool
    sandbox_status: str  # "completed" | "unavailable" | "security_blocked" | "unsupported_runtime" | "timeout" | "execution_error"
    tests: List[SandboxTestResult]
    logs: List[str]
    audit_event: str
    audit_summary: str
    unavailable_reason: Optional[str] = None


def create_pending_tests(app_name: str = "Integration") -> List[SandboxTestResult]:
    """Build the 9-test pending sandbox suite checklist."""
    return [
        SandboxTestResult(
            id="auth",
            name="API authentication",
            category="Security & Scopes",
            status="pending",
            duration_ms=None,
            summary=f"Validates credential handshake, bearer header injection, and least-privilege scopes for {app_name}.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="connection",
            name="API connectivity",
            category="Transport & TLS",
            status="pending",
            duration_ms=None,
            summary="Verifies HTTPS client connectivity, base URL routing, and JSON decoding.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="users",
            name="Fetch users",
            category="Schema & Mapping",
            status="pending",
            duration_ms=None,
            summary="Executes retrieve_users() against mock user directory payloads and validates normalized DTO fields.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="usage",
            name="Fetch usage data",
            category="Usage & Metering",
            status="pending",
            duration_ms=None,
            summary="Executes retrieve_usage_data() against mock activity/seat telemetry payloads.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="pagination",
            name="Pagination",
            category="Cursor Traversal",
            status="pending",
            duration_ms=None,
            summary="Verifies multi-page cursor/offset traversal with record deduplication and clean termination.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="rate_limiting",
            name="Rate limiting",
            category="Throttling & 429",
            status="pending",
            duration_ms=None,
            summary="Injects HTTP 429 responses to verify Retry-After respect and rate-limit interval pacing.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="invalid_credentials",
            name="Invalid credentials",
            category="Auth Rejection",
            status="pending",
            duration_ms=None,
            summary="Verifies HTTP 401 raises non-retryable IntegrationAuthError without credential retry storms.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="api_errors",
            name="API errors",
            category="HTTP 5xx Recovery",
            status="pending",
            duration_ms=None,
            summary="Injects HTTP 503 transient gateway failure and verifies bounded exponential backoff recovery.",
            trace="Not yet executed",
        ),
        SandboxTestResult(
            id="timeout_handling",
            name="Timeout handling",
            category="Transport Timeouts",
            status="pending",
            duration_ms=None,
            summary="Simulates upstream read timeout to confirm retry ceiling and IntegrationTimeoutError/IntegrationError safety.",
            trace="Not yet executed",
        ),
    ]


def create_seeded_demo_tests(
    app_name: str = "Integration",
    scenario: str = "standard",
) -> tuple[List[SandboxTestResult], List[str]]:
    """Static initial demo seed fixtures used only when bootstrapping an empty demo DB."""
    if scenario == "auth_failure":
        tests = [
            SandboxTestResult(
                id="auth",
                name="API authentication",
                category="Security & Scopes",
                status="failed",
                duration_ms=184,
                summary=f"401 Unauthorized: OAuth refresh token revoked or missing users:read scope for {app_name}.",
                trace="POST /oauth/token -> 401 invalid_grant (Token expired)",
            ),
            SandboxTestResult(
                id="connection",
                name="API connectivity",
                category="Transport & TLS",
                status="passed",
                duration_ms=94,
                summary=f"Mock API transport verified for {app_name}.",
                trace="GET /users/me -> 200 OK",
            ),
            SandboxTestResult(
                id="users",
                name="Fetch users",
                category="Schema & Mapping",
                status="failed",
                duration_ms=52,
                summary="Aborted: retrieve_users() failed due to upstream 401 invalid_grant.",
                trace="GET /users -> 401 Unauthorized",
            ),
            SandboxTestResult(
                id="usage",
                name="Fetch usage data",
                category="Usage & Metering",
                status="failed",
                duration_ms=41,
                summary="Aborted: retrieve_usage_data() cannot query usage metrics without valid OAuth token.",
                trace="GET /usage -> 401 Unauthorized",
            ),
            SandboxTestResult(
                id="pagination",
                name="Pagination",
                category="Cursor Traversal",
                status="failed",
                duration_ms=14,
                summary="Aborted because page 1 returned 401 Unauthorized.",
                trace="Cursor traversal aborted at page 1",
            ),
            SandboxTestResult(
                id="rate_limiting",
                name="Rate limiting",
                category="Throttling & 429",
                status="passed",
                duration_ms=112,
                summary="Verified 429 backoff logic path.",
                trace="Attempt 1: 429 (Retry-After: 0) -> Attempt 2: 200 OK",
            ),
            SandboxTestResult(
                id="invalid_credentials",
                name="Invalid credentials",
                category="Auth Rejection",
                status="passed",
                duration_ms=48,
                summary="Confirmed 401 fails fast via IntegrationAuthError.",
                trace="401 -> IntegrationAuthError raised in 1 attempt",
            ),
            SandboxTestResult(
                id="api_errors",
                name="API errors",
                category="HTTP 5xx Recovery",
                status="passed",
                duration_ms=128,
                summary="Injected 503 transient failure and recovered cleanly.",
                trace="Attempt 1: 503 -> Attempt 2: 200 OK",
            ),
            SandboxTestResult(
                id="timeout_handling",
                name="Timeout handling",
                category="Transport Timeouts",
                status="passed",
                duration_ms=89,
                summary="Timeout exception retried up to configured bound without hanging.",
                trace="ReadTimeout attempt 1 -> Attempt 2: 200 OK",
            ),
        ]
        logs = [
            f"[AUDIT] Demo seed snapshot for {app_name}: 5/9 checks passed, 4 failed (401 invalid_grant)."
        ]
        return tests, logs

    tests = [
        SandboxTestResult(
            id="auth",
            name="API authentication",
            category="Security & Scopes",
            status="passed",
            duration_ms=112,
            summary=f"Verified synthetic bearer auth and least-privilege scopes for {app_name}.",
            trace="get_headers() -> Bearer ***REDACTED*** (synthetic token)",
        ),
        SandboxTestResult(
            id="connection",
            name="API connectivity",
            category="Transport & TLS",
            status="passed",
            duration_ms=86,
            summary=f"Verified mock API connection and JSON response decoding for {app_name}.",
            trace="GET /users/me -> 200 OK (X-RateLimit-Remaining: 99)",
        ),
        SandboxTestResult(
            id="users",
            name="Fetch users",
            category="Schema & Mapping",
            status="passed",
            duration_ms=144,
            summary=f"Executed retrieve_users() against mock {app_name} fixtures.",
            trace="GET /users -> 2 normalized SaaSUser records verified",
        ),
        SandboxTestResult(
            id="usage",
            name="Fetch usage data",
            category="Usage & Metering",
            status="passed",
            duration_ms=128,
            summary=f"Executed retrieve_usage_data() against mock {app_name} usage payloads.",
            trace="GET /usage -> 2 provisioned seats, 50.0% active utilization",
        ),
        SandboxTestResult(
            id="pagination",
            name="Pagination",
            category="Cursor Traversal",
            status="passed",
            duration_ms=215,
            summary="Traversed 3 mock cursor pages with 0 duplicate IDs.",
            trace="Page 1 -> cur_2 -> cur_3 -> null (3 unique records)",
        ),
        SandboxTestResult(
            id="rate_limiting",
            name="Rate limiting",
            category="Throttling & 429",
            status="passed",
            duration_ms=192,
            summary="Injected synthetic HTTP 429; honored Retry-After & pacing interval.",
            trace="Attempt 1: 429 (Retry-After: 0) -> Attempt 2: 200 OK",
        ),
        SandboxTestResult(
            id="invalid_credentials",
            name="Invalid credentials",
            category="Auth Rejection",
            status="passed",
            duration_ms=42,
            summary="Confirmed HTTP 401 raises IntegrationAuthError immediately without retry storm.",
            trace="401 Unauthorized -> IntegrationAuthError (1 attempt)",
        ),
        SandboxTestResult(
            id="api_errors",
            name="API errors",
            category="HTTP 5xx Recovery",
            status="passed",
            duration_ms=164,
            summary="Injected HTTP 503 Service Unavailable and recovered on retry.",
            trace="Attempt 1: 503 -> Attempt 2: 200 OK",
        ),
        SandboxTestResult(
            id="timeout_handling",
            name="Timeout handling",
            category="Transport Timeouts",
            status="passed",
            duration_ms=135,
            summary="Simulated upstream ReadTimeout and recovered within configured retry ceiling.",
            trace="Attempt 1: ReadTimeout -> Attempt 2: 200 OK",
        ),
    ]
    logs = [
        f"[AUDIT] Demo seed snapshot for {app_name}: 9/9 checks passed."
    ]
    return tests, logs


def _mark_all_tests(
    status: str,
    summary_msg: str,
    trace_msg: str,
    app_name: str,
) -> List[SandboxTestResult]:
    base = create_pending_tests(app_name)
    return [
        SandboxTestResult(
            id=t.id,
            name=t.name,
            category=t.category,
            status=status,  # type: ignore[arg-type]
            duration_ms=None,
            summary=summary_msg,
            trace=trace_msg,
        )
        for t in base
    ]


def execute_sandbox_suite(
    app_name: str,
    version: str,
    docs_spec: Optional[DocsSpec],
    config: IntegrationConfig,
    files: Optional[List[GeneratedFile]] = None,
    scenario: str = "standard",
    existing_tests: Optional[List[SandboxTestResult]] = None,
    single_test_id: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> SandboxRunReport:
    """Scan generated code, verify Docker availability, and execute 9 tests inside an isolated container."""
    cfg = settings or get_settings()
    bundle = files or []

    # 1. Pre-execution static syntax + security scan (mandatory before touching any container)
    if not bundle:
        msg = "No generated connector files available for sandbox scanning."
        return SandboxRunReport(
            sandbox_available=False,
            sandbox_status="security_blocked",
            tests=_mark_all_tests("blocked", msg, "PRE_SCAN_EMPTY_BUNDLE", app_name),
            logs=[f"[AUDIT] PRE_SCAN_BLOCKED: {msg}"],
            audit_event="SANDBOX_SCAN_BLOCKED",
            audit_summary=msg,
            unavailable_reason=msg,
        )

    scan = scan_code_for_sandbox(bundle, config.language)
    if scan.sandbox_blocked or not scan.valid:
        critical_msgs = [
            f"{f.file_path}: {f.message}"
            for f in scan.security_findings
            if f.severity == "critical"
        ]
        detail = "; ".join(critical_msgs) or scan.summary
        safe_detail = redact_string(detail)
        return SandboxRunReport(
            sandbox_available=True,
            sandbox_status="security_blocked",
            tests=_mark_all_tests(
                "blocked",
                f"Blocked by pre-execution security scan: {safe_detail}",
                "BLOCKED_BY_SECURITY_SCAN",
                app_name,
            ),
            logs=[
                f"[AUDIT] SANDBOX_SCAN_BLOCKED: {safe_detail}",
                "[AUDIT] Container creation aborted — critical security issues detected.",
            ],
            audit_event="SANDBOX_SCAN_BLOCKED",
            audit_summary=safe_detail,
            unavailable_reason=safe_detail,
        )

    if config.language != "python":
        msg = (
            f"Isolated Docker sandbox supports Python connectors; current target language is '{config.language}'. "
            "Switch language to Python in Configure Integration to run container tests."
        )
        return SandboxRunReport(
            sandbox_available=False,
            sandbox_status="unsupported_runtime",
            tests=_mark_all_tests("unavailable", msg, "UNSUPPORTED_SANDBOX_RUNTIME", app_name),
            logs=[f"[AUDIT] SANDBOX_UNSUPPORTED_RUNTIME: {msg}"],
            audit_event="SANDBOX_UNAVAILABLE",
            audit_summary=msg,
            unavailable_reason=msg,
        )

    # 2. Execute strictly inside isolated Docker container (no host execution fallback)
    docker_res = run_in_docker_sandbox(
        files=bundle,
        app_name=app_name,
        docs_spec=docs_spec,
        scenario=scenario,
        single_test_id=single_test_id,
        settings=cfg,
    )

    if docker_res.sandbox_status == "unavailable":
        reason = docker_res.unavailable_reason or "Docker sandbox is unavailable."
        return SandboxRunReport(
            sandbox_available=False,
            sandbox_status="unavailable",
            tests=_mark_all_tests(
                "unavailable",
                f"Sandbox unavailable: {reason}",
                "DOCKER_UNAVAILABLE — Host execution refused",
                app_name,
            ),
            logs=[
                f"[AUDIT] SANDBOX_SCAN_PASSED: {scan.summary}",
                *docker_res.logs,
            ],
            audit_event="SANDBOX_UNAVAILABLE",
            audit_summary=reason,
            unavailable_reason=reason,
        )

    if not docker_res.executed:
        reason = docker_res.unavailable_reason or "Sandbox container execution failed."
        return SandboxRunReport(
            sandbox_available=True,
            sandbox_status=docker_res.sandbox_status,
            tests=_mark_all_tests("failed", reason, f"SANDBOX_{docker_res.sandbox_status.upper()}", app_name),
            logs=[f"[AUDIT] SANDBOX_SCAN_PASSED: {scan.summary}", *docker_res.logs],
            audit_event="SANDBOX_EXECUTION_FAILED",
            audit_summary=reason,
            unavailable_reason=reason,
        )

    # Merge single-test re-runs with existing test rows if requested
    final_tests = docker_res.tests
    if single_test_id and existing_tests:
        by_id = {t.id: t for t in docker_res.tests}
        prev_by_id = {p.id: p for p in existing_tests}
        canonical = create_pending_tests(app_name)
        final_tests = [by_id.get(c.id) or prev_by_id.get(c.id) or c for c in canonical]

    passed_count = sum(1 for t in final_tests if t.status == "passed")
    total_count = len(final_tests)
    audit_logs = [
        f"[AUDIT] SANDBOX_SCAN_PASSED: {scan.summary}",
        f"[AUDIT] ISOLATED_CONTAINER: --network=none --read-only --cpus={cfg.sandbox_cpu_limit} --memory={cfg.sandbox_memory_limit} (0 host mounts)",
        *docker_res.logs,
        f"[AUDIT] RESULT: {passed_count}/{total_count} suites passed inside isolated container.",
    ]

    return SandboxRunReport(
        sandbox_available=True,
        sandbox_status="completed",
        tests=final_tests,
        logs=audit_logs,
        audit_event="SANDBOX_EXECUTION_COMPLETED",
        audit_summary=f"{passed_count}/{total_count} suites passed in isolated container",
    )
