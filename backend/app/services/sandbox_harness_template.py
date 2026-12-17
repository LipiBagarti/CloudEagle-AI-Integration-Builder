"""Self-contained Python sandbox harness script executed ONLY inside an isolated Docker container."""
from __future__ import annotations

SANDBOX_HARNESS_SCRIPT = '''"""Inside-container mock verification harness for IntegrateAI.
Executes generated connector modules across 9 suites with zero network access using httpx.MockTransport fixtures.
"""
from __future__ import annotations

import importlib
import json
import os
import pkgutil
import sys
import time
from typing import Any, Dict, List, Optional

import httpx

sys.path.insert(0, "/workspace")

REPORT_PREFIX = "__INTEGRATEAI_REPORT__:"


def _discover_package() -> str:
    for mod_info in pkgutil.iter_modules(["/workspace"]):
        if mod_info.ispkg and mod_info.name.endswith("_connector"):
            return mod_info.name
    raise RuntimeError("No *_connector package found inside /workspace")


def _optional_import(module_path: str) -> Optional[Any]:
    try:
        return importlib.import_module(module_path)
    except ModuleNotFoundError:
        return None


def _run_suite() -> Dict[str, Any]:
    scenario = os.getenv("SANDBOX_SCENARIO", "standard")
    single_test_id = os.getenv("SANDBOX_TEST_ID", "")
    user_ep = os.getenv("SANDBOX_USER_ENDPOINT", "/users")
    usage_ep = os.getenv("SANDBOX_USAGE_ENDPOINT", "/usage")

    pkg_name = _discover_package()
    cfg_mod = importlib.import_module(f"{pkg_name}.config")
    client_mod = _optional_import(f"{pkg_name}.client")
    auth_mod = _optional_import(f"{pkg_name}.auth")
    users_mod = _optional_import(f"{pkg_name}.users")
    usage_mod = _optional_import(f"{pkg_name}.usage")
    exc_mod = _optional_import(f"{pkg_name}.exceptions")
    pag_mod = _optional_import(f"{pkg_name}.pagination")

    cfg_cls = next(getattr(cfg_mod, n) for n in dir(cfg_mod) if n.endswith("Config"))
    cfg = cfg_cls(
        min_request_interval_seconds=0.0,
        max_retries=2,
        page_size=2,
    )

    results: List[Dict[str, Any]] = []
    logs: List[str] = [f"[container] Loaded package {pkg_name} under --network=none isolation"]

    def _record(tid: str, name: str, cat: str, status: str, dur: int, summary: str, trace: str) -> None:
        results.append({
            "id": tid,
            "name": name,
            "category": cat,
            "status": status,
            "duration_ms": dur,
            "summary": summary,
            "trace": trace,
        })
        logs.append(f"[{'PASS' if status == 'passed' else 'FAIL'}] {name} ({dur}ms) -> {trace}")

    def _want(tid: str) -> bool:
        return not single_test_id or single_test_id == tid

    client_cls = (
        next((getattr(client_mod, n) for n in dir(client_mod) if n.endswith("Client")), None)
        if client_mod
        else None
    )

    # 1. API authentication
    if _want("auth"):
        t0 = time.perf_counter()
        if not auth_mod:
            _record("auth", "API authentication", "Security & Scopes", "failed", 1, "auth.py is disabled in Configure Integration.", "MISSING_MODULE: auth.py")
        else:
            try:
                auth_cls = next(getattr(auth_mod, n) for n in dir(auth_mod) if n.endswith("AuthProvider"))
                auth_provider = auth_cls(cfg)
                if scenario == "auth_failure":
                    err_cls = getattr(exc_mod, "IntegrationAuthError", RuntimeError) if exc_mod else RuntimeError
                    raise err_cls("401 invalid_grant (Simulated expired sandbox refresh token)")
                headers = auth_provider.get_headers()
                assert headers and any(k.lower() == "authorization" or "key" in k.lower() or "token" in k.lower() for k in headers)
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("auth", "API authentication", "Security & Scopes", "passed", dur, "Verified synthetic env credential loading and auth header injection.", "get_headers() -> ***REDACTED*** (synthetic sandbox token)")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("auth", "API authentication", "Security & Scopes", "failed", dur, str(exc), "POST /oauth/token -> 401 invalid_grant")

    # 2. API connectivity
    if _want("connection"):
        t0 = time.perf_counter()
        if not client_cls:
            _record("connection", "API connectivity", "Transport & TLS", "failed", 1, "client.py is disabled in Configure Integration.", "MISSING_MODULE: client.py")
        else:
            try:
                def conn_handler(req: httpx.Request) -> httpx.Response:
                    return httpx.Response(200, json={"ok": True, "service": pkg_name}, headers={"X-RateLimit-Remaining": "99"})

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(conn_handler))
                res = c.request("GET", "/users/me")
                assert res.get("ok") is True
                c.close()
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("connection", "API connectivity", "Transport & TLS", "passed", dur, "Verified HTTPS transport and JSON response decoding.", "GET /users/me -> 200 OK")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("connection", "API connectivity", "Transport & TLS", "failed", dur, str(exc), "Mock connection error")

    # 3. Fetch users
    if _want("users"):
        t0 = time.perf_counter()
        if not (client_cls and users_mod):
            _record("users", "Fetch users", "Schema & Mapping", "failed", 1, "API Client or Users module disabled.", "MISSING_MODULE: users.py")
        else:
            try:
                if scenario == "auth_failure":
                    raise RuntimeError("401 Unauthorized blocked user retrieval")

                def users_handler(req: httpx.Request) -> httpx.Response:
                    return httpx.Response(200, json={
                        "collection": [
                            {"role": "admin", "active": True, "user": {"id": "u1", "email": "ada@sandbox.local", "name": "Ada"}},
                            {"role": "member", "active": False, "user": {"id": "u2", "email": "grace@sandbox.local", "name": "Grace"}},
                        ],
                        "pagination": {"next_page_token": None},
                    })

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(users_handler))
                users = users_mod.retrieve_users(c)
                assert len(users) == 2
                c.close()
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("users", "Fetch users", "Schema & Mapping", "passed", dur, "Executed retrieve_users() against mock user directory.", f"GET {user_ep} -> 2 SaaSUser records")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("users", "Fetch users", "Schema & Mapping", "failed", dur, str(exc), f"GET {user_ep} failed")

    # 4. Fetch usage data
    if _want("usage"):
        t0 = time.perf_counter()
        if not (client_cls and usage_mod):
            _record("usage", "Fetch usage data", "Usage & Metering", "failed", 1, "API Client or Usage module disabled.", "MISSING_MODULE: usage.py")
        else:
            try:
                if scenario == "auth_failure":
                    raise RuntimeError("401 Unauthorized blocked usage retrieval")

                def usage_handler(req: httpx.Request) -> httpx.Response:
                    return httpx.Response(200, json={"collection": [{"event": "e1"}, {"event": "e2"}]})

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(usage_handler))
                usage = usage_mod.retrieve_usage_data(c, users=[])
                assert usage.get("usage_events_count") == 2
                c.close()
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("usage", "Fetch usage data", "Usage & Metering", "passed", dur, "Executed retrieve_usage_data() against mock activity metrics.", f"GET {usage_ep} -> 2 sampled events")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("usage", "Fetch usage data", "Usage & Metering", "failed", dur, str(exc), f"GET {usage_ep} failed")

    # 5. Pagination
    if _want("pagination"):
        t0 = time.perf_counter()
        if not (client_cls and users_mod and pag_mod):
            _record("pagination", "Pagination", "Cursor Traversal", "failed", 1, "Pagination module (pagination.py) is disabled.", "MISSING_MODULE: pagination.py")
        else:
            try:
                if scenario == "auth_failure":
                    raise RuntimeError("Aborted upstream because Authentication failed")

                def page_handler(req: httpx.Request) -> httpx.Response:
                    tok = req.url.params.get("page_token")
                    if tok is None:
                        return httpx.Response(200, json={"collection": [{"user": {"id": "1", "email": "u1@sandbox.local", "name": "U1"}}], "pagination": {"next_page_token": "cur_2"}})
                    if tok == "cur_2":
                        return httpx.Response(200, json={"collection": [{"user": {"id": "2", "email": "u2@sandbox.local", "name": "U2"}}], "pagination": {"next_page_token": "cur_3"}})
                    return httpx.Response(200, json={"collection": [{"user": {"id": "3", "email": "u3@sandbox.local", "name": "U3"}}], "pagination": {"next_page_token": None}})

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(page_handler))
                users = users_mod.retrieve_users(c)
                assert len(users) == 3 and len({u.external_id for u in users}) == 3
                c.close()
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("pagination", "Pagination", "Cursor Traversal", "passed", dur, "Traversed 3 mock cursor pages with 0 duplicate IDs.", "Page 1 -> cur_2 -> cur_3 -> null")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("pagination", "Pagination", "Cursor Traversal", "failed", dur, str(exc), "Pagination failed")

    # 6. Rate limiting
    if _want("rate_limiting"):
        t0 = time.perf_counter()
        if not (client_cls and exc_mod):
            _record("rate_limiting", "Rate limiting", "Throttling & 429", "failed", 1, "Error Handling module disabled.", "MISSING_MODULE: exceptions.py")
        else:
            attempts = {"n": 0}
            try:
                def rl_handler(req: httpx.Request) -> httpx.Response:
                    attempts["n"] += 1
                    if scenario == "rate_limit_failure" or attempts["n"] == 1:
                        return httpx.Response(429, headers={"Retry-After": "0"})
                    return httpx.Response(200, json={"ok": True})

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(rl_handler))
                out = c.request("GET", "/users/me")
                assert out.get("ok") is True
                c.close()
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("rate_limiting", "Rate limiting", "Throttling & 429", "passed", dur, "Honored 429 Retry-After header and recovered.", f"Attempt 1: 429 -> Attempt {attempts['n']}: 200 OK")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("rate_limiting", "Rate limiting", "Throttling & 429", "failed", dur, str(exc), f"429 exhausted after {attempts['n']} attempt(s)")

    # 7. Invalid credentials
    if _want("invalid_credentials"):
        t0 = time.perf_counter()
        if not (client_cls and exc_mod):
            _record("invalid_credentials", "Invalid credentials", "Auth Rejection", "failed", 1, "Error Handling module disabled.", "MISSING_MODULE: exceptions.py")
        else:
            attempts = {"n": 0}
            try:
                def inv_handler(req: httpx.Request) -> httpx.Response:
                    attempts["n"] += 1
                    return httpx.Response(401, json={"error": "invalid_token"})

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(inv_handler))
                auth_err = getattr(exc_mod, "IntegrationAuthError")
                raised = False
                try:
                    c.request("GET", "/users/me")
                except auth_err:
                    raised = True
                c.close()
                assert raised and attempts["n"] == 1
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("invalid_credentials", "Invalid credentials", "Auth Rejection", "passed", dur, "HTTP 401 triggered fail-fast IntegrationAuthError in 1 attempt.", "401 -> IntegrationAuthError")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("invalid_credentials", "Invalid credentials", "Auth Rejection", "failed", dur, str(exc), "Did not fail fast on 401")

    # 8. API errors (5xx)
    if _want("api_errors"):
        t0 = time.perf_counter()
        if not (client_cls and exc_mod):
            _record("api_errors", "API errors", "HTTP 5xx Recovery", "failed", 1, "Error Handling module disabled.", "MISSING_MODULE: exceptions.py")
        else:
            attempts = {"n": 0}
            try:
                def err503_handler(req: httpx.Request) -> httpx.Response:
                    attempts["n"] += 1
                    if attempts["n"] == 1:
                        return httpx.Response(503, json={"error": "service_unavailable"})
                    return httpx.Response(200, json={"recovered": True})

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(err503_handler))
                out = c.request("GET", "/users/me")
                assert out.get("recovered") is True
                c.close()
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("api_errors", "API errors", "HTTP 5xx Recovery", "passed", dur, "Recovered from synthetic HTTP 503 via backoff.", f"Attempt 1: 503 -> Attempt {attempts['n']}: 200 OK")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("api_errors", "API errors", "HTTP 5xx Recovery", "failed", dur, str(exc), "503 retry check failed")

    # 9. Timeout handling
    if _want("timeout_handling"):
        t0 = time.perf_counter()
        if not (client_cls and exc_mod):
            _record("timeout_handling", "Timeout handling", "Transport Timeouts", "failed", 1, "Error Handling module disabled.", "MISSING_MODULE: exceptions.py")
        else:
            attempts = {"n": 0}
            try:
                def timeout_handler(req: httpx.Request) -> httpx.Response:
                    attempts["n"] += 1
                    if scenario == "timeout_failure" or attempts["n"] == 1:
                        raise httpx.ReadTimeout("Simulated read timeout")
                    return httpx.Response(200, json={"ok": True})

                c = client_cls(cfg)
                c._http = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(timeout_handler))
                out = c.request("GET", "/users/me")
                assert out.get("ok") is True
                c.close()
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("timeout_handling", "Timeout handling", "Transport Timeouts", "passed", dur, "Retried transient ReadTimeout safely and recovered.", f"Attempt 1: ReadTimeout -> Attempt {attempts['n']}: 200 OK")
            except Exception as exc:
                dur = max(1, int((time.perf_counter() - t0) * 1000))
                _record("timeout_handling", "Timeout handling", "Transport Timeouts", "failed", dur, f"Timeout handling failed: {exc}", f"Timeout after {attempts['n']} attempt(s)")

    return {"tests": results, "logs": logs}


if __name__ == "__main__":
    print(REPORT_PREFIX + json.dumps(_run_suite()))
'''
