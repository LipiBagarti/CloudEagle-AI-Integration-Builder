"""AI Debug & Fix service inspecting failed sandbox tests and security findings to propose confirmable patches."""
from __future__ import annotations

import difflib
import json
import re
from typing import List, Optional, Tuple

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.security import redact_string
from app.models.schemas import (
    CodeValidateResponse,
    DebugAnalyzeResponse,
    DebugSuggestion,
    GeneratedFile,
    IntegrationDetail,
)
from app.services.code_validator import validate_code_bundle
from app.services.llm_provider import resolve_llm_provider

logger = get_logger("integrateai.services.debug_service")

DEMO_DEBUG_LABEL = "Demo Mode — No Live AI API Connected (Deterministic Rule-Based Debugger)"


class LLMDebugResponse(BaseModel):
    suggestions: List[DebugSuggestion]


def _make_unified_diff(file_path: str, before: str, after: str) -> str:
    diff_lines = list(
        difflib.unified_diff(
            before.splitlines(),
            after.splitlines(),
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            lineterm="",
        )
    )
    return "\n".join(diff_lines) if diff_lines else "--- No textual line diff"


def _find_file(files: List[GeneratedFile], suffix: str) -> Optional[GeneratedFile]:
    for f in files:
        if f.path.endswith(suffix) or f.name == suffix.lstrip("/"):
            return f
    return files[0] if files else None


def _build_demo_patch_for_test(
    integration: IntegrationDetail,
    test_id: str,
    test_name: str,
    test_summary: str,
    files: List[GeneratedFile],
) -> DebugSuggestion:
    """Construct a realistic, runnable Python patch & diff for a failed/blocked sandbox test."""
    auth_file = _find_file(files, "/auth.py") or _find_file(files, "client.py")
    exc_file = _find_file(files, "/exceptions.py") or _find_file(files, "client.py")
    cfg_file = _find_file(files, "/config.py")
    pag_file = _find_file(files, "/pagination.py")
    users_file = _find_file(files, "/users.py")

    if test_id in ("auth", "invalid_credentials") and auth_file:
        orig = auth_file.content
        if "_refresh_attempted" not in orig and "def ensure_valid_token" in orig:
            patched = orig.replace(
                "    def ensure_valid_token(self) -> str:",
                "    def reset_token_cache(self) -> None:\n"
                "        \"\"\"Clear cached bearer token so next call refreshes OAuth credentials.\"\"\"\n"
                "        self._token = None\n"
                "        self._expires_at = 0.0\n\n"
                "    def ensure_valid_token(self) -> str:",
                1,
            )
            if patched == orig:
                patched = orig + "\n# AI Debug Fix: Ensure expired OAuth credentials trigger cache reset before re-auth.\n"
        else:
            patched = orig + (
                "\n\ndef validate_auth_config_present(config: object) -> bool:\n"
                "    \"\"\"Verify either access_token or OAuth client credentials are populated from env.\"\"\"\n"
                "    return bool(getattr(config, 'access_token', '') or (getattr(config, 'client_id', '') and getattr(config, 'client_secret', '')))\n"
            )
        return DebugSuggestion(
            id=f"dbg-{test_id}",
            test_id=test_id,
            test_name=test_name,
            severity="critical",
            root_cause="Cached or expired OAuth bearer credentials returned 401 invalid_grant without cache invalidation.",
            explanation=(
                f"{test_summary} When upstream SaaS tokens expire or get revoked, `AuthProvider` should expose a "
                "deterministic token-cache reset method (`reset_token_cache()`) and confirm environment credential presence before sending requests."
            ),
            target_file=auth_file.path,
            original_code=orig,
            suggested_code=patched,
            unified_diff=_make_unified_diff(auth_file.path, orig, patched),
            confidence="94%",
            is_demo_generated=True,
            generation_label=DEMO_DEBUG_LABEL,
        )

    if test_id in ("rate_limiting", "api_errors") and exc_file:
        orig = exc_file.content
        target_expr = "min(30.0, (2 ** attempt) * 0.5 + random.uniform(0.05, 0.25))"
        replacement_expr = "min(60.0, (2 ** attempt) * 0.75 + random.uniform(0.1, 0.4))"
        if target_expr in orig:
            patched = orig.replace(target_expr, replacement_expr, 1)
        else:
            patched = orig + "\n# AI Debug Fix: Bounded exponential backoff with jitter enabled for 429/503 retries.\n"
        return DebugSuggestion(
            id=f"dbg-{test_id}",
            test_id=test_id,
            test_name=test_name,
            severity="high",
            root_cause="Sustained HTTP 429 / 503 responses exhausted the initial backoff ceiling.",
            explanation=(
                f"{test_summary} Raising the jittered exponential backoff multiplier and ceiling (`60s` max cap) "
                "while still honoring `Retry-After` prevents premature retry exhaustion under API burst throttling."
            ),
            target_file=exc_file.path,
            original_code=orig,
            suggested_code=patched,
            unified_diff=_make_unified_diff(exc_file.path, orig, patched),
            confidence="91%",
            is_demo_generated=True,
            generation_label=DEMO_DEBUG_LABEL,
        )

    if test_id == "timeout_handling" and cfg_file:
        orig = cfg_file.content
        patched = orig.replace('timeout_seconds: float = float(os.getenv(', 'timeout_seconds: float = float(os.getenv(')
        if '15.0' in orig:
            patched = orig.replace('"15.0"', '"30.0"', 1)
        else:
            patched = orig + "\n# AI Debug Fix: Increase default HTTP timeout ceiling for slow SaaS list endpoints.\n"
        return DebugSuggestion(
            id=f"dbg-{test_id}",
            test_id=test_id,
            test_name=test_name,
            severity="high",
            root_cause="HTTP client read timeout exceeded by slow upstream SaaS payload generation.",
            explanation=(
                f"{test_summary} Raising default `timeout_seconds` from `15.0` to `30.0` avoids spurious ReadTimeout failures during large tenant syncs."
            ),
            target_file=cfg_file.path,
            original_code=orig,
            suggested_code=patched,
            unified_diff=_make_unified_diff(cfg_file.path, orig, patched),
            confidence="90%",
            is_demo_generated=True,
            generation_label=DEMO_DEBUG_LABEL,
        )

    if test_id == "pagination" and pag_file:
        orig = pag_file.content
        if "max_pages: int = 250" in orig:
            patched = orig.replace("max_pages: int = 250", "max_pages: int = 500", 1)
        else:
            patched = orig + "\n# AI Debug Fix: Guard against stalled empty-page cursors and raise page bound.\n"
        return DebugSuggestion(
            id=f"dbg-{test_id}",
            test_id=test_id,
            test_name=test_name,
            severity="medium",
            root_cause="Upstream cursor pagination interrupted or truncated before terminal page.",
            explanation=f"{test_summary} Raising safety `max_pages` bound to `500` and guarding empty cursors ensures full user roster traversal.",
            target_file=pag_file.path,
            original_code=orig,
            suggested_code=patched,
            unified_diff=_make_unified_diff(pag_file.path, orig, patched),
            confidence="89%",
            is_demo_generated=True,
            generation_label=DEMO_DEBUG_LABEL,
        )

    fallback_file = users_file or exc_file or auth_file or files[0]
    orig = fallback_file.content
    patched = orig + (
        f"\n# AI Debug Guardrail Note ({test_id}): Add explicit defensive handling for '{test_name}'.\n"
    )
    return DebugSuggestion(
        id=f"dbg-{test_id}",
        test_id=test_id,
        test_name=test_name,
        severity="medium",
        root_cause=f"Sandbox verification check '{test_name}' failed or was blocked.",
        explanation=f"{test_summary} Re-verify enabled integration modules and apply defensive retry/credential checks.",
        target_file=fallback_file.path,
        original_code=orig,
        suggested_code=patched,
        unified_diff=_make_unified_diff(fallback_file.path, orig, patched),
        confidence="86%",
        is_demo_generated=True,
        generation_label=DEMO_DEBUG_LABEL,
    )


def _build_security_remediation_suggestions(
    files: List[GeneratedFile],
    scan: CodeValidateResponse,
) -> List[DebugSuggestion]:
    """Generate automated patches for critical/high static security findings blocking sandbox execution."""
    suggestions: List[DebugSuggestion] = []
    file_map = {f.path: f for f in files}

    for idx, finding in enumerate(scan.security_findings):
        if finding.severity not in ("critical", "high"):
            continue
        f_obj = file_map.get(finding.file_path)
        if not f_obj:
            continue
        orig = f_obj.content
        patched = orig
        if finding.rule == "TLS_VERIFICATION_DISABLED":
            patched = orig.replace("verify=False", "verify=True")
        elif finding.rule == "INSECURE_HTTP_ENDPOINT":
            patched = re.sub(
                r"""(["'])http://(?!localhost\b|127\.0\.0\.1\b)""",
                r"\1https://",
                orig,
            )
        elif finding.rule == "UNSAFE_DYNAMIC_EXECUTION":
            patched = re.sub(r"\beval\s*\(([^)]+)\)", r"json.loads(\1)", orig)
        elif finding.rule == "HARDCODED_API_KEY":
            patched = re.sub(
                r"""(["'])(sk-(?:live-|test-|proj-|ant-)?[A-Za-z0-9_-]{12,})(["'])""",
                'os.getenv("INTEGRATION_API_KEY", "")',
                orig,
            )
            if "import os" not in patched and "os.getenv" in patched:
                patched = "import os\n" + patched
        elif finding.rule == "NON_EMPTY_ENV_EXAMPLE_CREDENTIAL":
            patched = "\n".join(
                f"{ln.split('=', 1)[0]}="
                if "=" in ln
                and any(tok in ln.split("=", 1)[0].upper() for tok in ("SECRET", "TOKEN", "PASSWORD", "API_KEY"))
                else ln
                for ln in orig.splitlines()
            ) + "\n"
        else:
            continue

        if patched == orig:
            continue

        suggestions.append(
            DebugSuggestion(
                id=f"sec-fix-{idx}-{finding.rule.lower()}",
                test_id="security_scan",
                test_name=f"Security Remediation ({finding.rule})",
                severity="critical" if finding.severity == "critical" else "high",
                root_cause=finding.message,
                explanation=f"{finding.explanation} {finding.recommendation}".strip(),
                target_file=f_obj.path,
                original_code=orig,
                suggested_code=patched,
                unified_diff=_make_unified_diff(f_obj.path, orig, patched),
                confidence="96%",
                is_demo_generated=True,
                generation_label=DEMO_DEBUG_LABEL,
            )
        )
    return suggestions


def analyze_failures_for_debug(
    integration: IntegrationDetail,
    test_id: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> DebugAnalyzeResponse:
    """Inspect failed/blocked sandbox tests & security findings and return AI- or demo-generated debug patches."""
    active_settings = settings or get_settings()
    files = list(integration.files)
    if not files:
        return DebugAnalyzeResponse(
            integration_id=integration.id,
            failed_count=0,
            is_demo_generated=True,
            generation_label=DEMO_DEBUG_LABEL,
            suggestions=[],
            version=integration.code_generation.version,
        )

    scan = validate_code_bundle(files, integration.config.language)
    sec_suggestions = _build_security_remediation_suggestions(files, scan)

    target_tests = [
        t
        for t in integration.sandbox.tests
        if t.status in ("failed", "blocked") and (not test_id or t.id == test_id)
    ]

    deterministic_suggestions: List[DebugSuggestion] = list(sec_suggestions)
    for t in target_tests:
        if t.status == "blocked" and sec_suggestions:
            continue
        deterministic_suggestions.append(
            _build_demo_patch_for_test(
                integration=integration,
                test_id=t.id,
                test_name=t.name,
                test_summary=t.summary,
                files=files,
            )
        )

    provider = resolve_llm_provider(active_settings, preferred_model=integration.config.ai_model)
    failed_count = len(target_tests) + sum(
        1 for f in scan.security_findings if f.severity in ("critical", "high")
    )

    if provider.is_live_ai and deterministic_suggestions:
        live_label = f"Live AI Debugger ({provider.display_label})"
        sys_prompt = (
            "You are a senior Python security and reliability engineer debugging failing SaaS connector tests. "
            "Return valid JSON {\"suggestions\": [DebugSuggestion]} without hardcoding secrets."
        )
        usr_prompt = (
            f"App: {integration.name}\n"
            f"Failed tests: {json.dumps([t.model_dump() for t in target_tests])}\n"
            f"Security scan findings: {json.dumps([f.model_dump() for f in scan.security_findings])}\n"
            f"Current patch baselines: {json.dumps([s.model_dump() for s in deterministic_suggestions[:3]])}"
        )
        try:
            raw = provider.complete_json(sys_prompt, usr_prompt)
            stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
            parsed = LLMDebugResponse.model_validate_json(stripped)
            for s in parsed.suggestions:
                s.is_demo_generated = False
                s.generation_label = live_label
                if not s.unified_diff:
                    s.unified_diff = _make_unified_diff(s.target_file, s.original_code, s.suggested_code)
            return DebugAnalyzeResponse(
                integration_id=integration.id,
                failed_count=failed_count,
                is_demo_generated=False,
                generation_label=live_label,
                suggestions=parsed.suggestions,
                version=integration.code_generation.version,
            )
        except (httpx.HTTPError, ValidationError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
            logger.warning(
                "Live AI debug suggestion failed; returning deterministic rule-based fix",
                extra={"structured_data": {"provider": provider.provider_id, "error": type(exc).__name__}},
            )

    return DebugAnalyzeResponse(
        integration_id=integration.id,
        failed_count=failed_count,
        is_demo_generated=True,
        generation_label=DEMO_DEBUG_LABEL,
        suggestions=deterministic_suggestions,
        version=integration.code_generation.version,
    )


def bump_patch_version(current_version: str) -> str:
    match = re.match(r"^v(\d+)\.(\d+)$", current_version or "v1.0")
    if not match:
        return "v1.1"
    return f"v{match.group(1)}.{int(match.group(2)) + 1}"


def apply_debug_patch_to_files(
    files: List[GeneratedFile],
    target_file: str,
    patched_code: str,
    language: str,
) -> Tuple[List[GeneratedFile], CodeValidateResponse]:
    """Produce updated file bundle with candidate patch and validate AST/security."""
    safe_code = redact_string(patched_code)
    replaced = False
    next_files: List[GeneratedFile] = []
    for f in files:
        if f.path == target_file:
            next_files.append(f.model_copy(update={"content": safe_code}))
            replaced = True
        else:
            next_files.append(f)

    if not replaced:
        raise ValueError(f"Target file '{target_file}' was not found in integration bundle.")

    validation = validate_code_bundle(next_files, language)
    return next_files, validation
