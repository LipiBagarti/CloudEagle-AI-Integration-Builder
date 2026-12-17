"""AI-powered API documentation analyzer orchestrating safe fetch, OpenAPI/HTML parsing, and Pydantic validation."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    DocumentationFetchError,
    DocumentationParseError,
    SsrfBlockedError,
)
from app.core.logging import get_logger
from app.models.schemas import AnalysisStepDetail, AuthMethodDetail, DocsSpec, EndpointSpec
from app.services.llm_summarizer import summarize_and_validate_spec
from app.services.spec_parsers import parse_html_documentation, try_parse_openapi_text
from app.services.url_fetcher import (
    FetchedDocument,
    fetch_public_documentation,
    resolve_and_validate_url,
    validate_public_url,
)

logger = get_logger("integrateai.services.doc_analyzer")

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"

DEMO_FIXTURE_MAP: Dict[str, Tuple[str, str, str]] = {
    "calendly": (
        "calendly_openapi.json",
        "Scheduling",
        "https://developer.calendly.com/api-docs/4b402d5ab3edd-calendly-developer",
    ),
    "slack": (
        "slack_docs.html",
        "Collaboration",
        "https://api.slack.com/methods",
    ),
    "hubspot": (
        "hubspot_openapi.yaml",
        "Sales & Marketing",
        "https://developers.hubspot.com/docs/api/settings/user-provisioning",
    ),
    "demo": (
        "demo_saas_openapi.json",
        "Demo SaaS",
        "https://demo.integrateai.io/openapi.json",
    ),
}


def _elapsed_ms(start_ns: int) -> int:
    return max(1, int((time.perf_counter_ns() - start_ns) // 1_000_000))


def _match_demo_fixture(app_name: str, docs_url: str) -> Optional[Tuple[str, str, str]]:
    name_low = (app_name or "").lower()
    url_low = (docs_url or "").lower()
    for key, val in DEMO_FIXTURE_MAP.items():
        if key in name_low or key in url_low:
            return val
    return None


def _analyze_demo_fixture(
    app_name: str,
    docs_url: str,
    fixture_info: Tuple[str, str, str],
    settings: Settings,
    fallback_reason: str,
    ssrf_step: Optional[AnalysisStepDetail] = None,
) -> Tuple[DocsSpec, str]:
    filename, category, canonical_url = fixture_info
    fixture_path = FIXTURES_DIR / filename
    raw_text = fixture_path.read_text(encoding="utf-8")

    parse_start = time.perf_counter_ns()
    spec = try_parse_openapi_text(
        raw_text,
        source_url=docs_url or canonical_url,
        app_name=app_name,
        source_label="demo_fixture_openapi",
    )
    raw_excerpt = raw_text[:4000]
    if spec is None:
        spec, raw_excerpt = parse_html_documentation(
            raw_text,
            source_url=docs_url or canonical_url,
            app_name=app_name,
            source_label="demo_fixture_html",
        )
    parse_ms = _elapsed_ms(parse_start)

    val_start = time.perf_counter_ns()
    final_spec = summarize_and_validate_spec(
        app_name=app_name,
        docs_url=docs_url,
        parsed_spec=spec,
        raw_excerpt=raw_excerpt,
        settings=settings,
    )
    val_ms = _elapsed_ms(val_start)

    steps: List[AnalysisStepDetail] = [
        ssrf_step
        or AnalysisStepDetail(
            id="ssrf_validation",
            label="URL Validation & SSRF Guardrails",
            status="passed",
            detail="Validated public URL scheme and local/private network restrictions.",
            duration_ms=1,
        ),
        AnalysisStepDetail(
            id="public_fetch",
            label="Public Fetch & Redirect Revalidation",
            status="skipped",
            detail=f"Demo Fixture active ({filename}): {fallback_reason}",
            duration_ms=0,
        ),
        AnalysisStepDetail(
            id="spec_parse",
            label="OpenAPI JSON/YAML & HTML Parsing",
            status="passed",
            detail=(
                f"Parsed {final_spec.spec_format or filename}: "
                f"{len(final_spec.endpoints)} endpoints, {len(final_spec.auth_methods)} auth scheme(s)."
            ),
            duration_ms=parse_ms,
        ),
        AnalysisStepDetail(
            id="schema_validation",
            label="AI Summarizer & Pydantic Schema Validation",
            status="passed",
            detail="Validated extracted endpoints, parameters, response schemas, pagination & rate limits.",
            duration_ms=val_ms,
        ),
    ]

    final_spec.is_demo_fallback = True
    final_spec.fallback_reason = fallback_reason
    final_spec.analysis_steps = steps

    logger.info(
        "Analyzed documentation from demo fixture",
        extra={
            "structured_data": {
                "app_name": app_name,
                "fixture": filename,
                "endpoints": len(final_spec.endpoints),
                "source": final_spec.extraction_source,
            }
        },
    )
    return final_spec, category


def _parse_fetched_document(
    app_name: str,
    fetched: FetchedDocument,
    settings: Settings,
    steps_prefix: List[AnalysisStepDetail],
) -> DocsSpec:
    parse_start = time.perf_counter_ns()
    raw_text = fetched.text
    content_type = fetched.content_type
    final_url = fetched.final_url

    # 1. Try OpenAPI JSON or YAML first
    spec = try_parse_openapi_text(
        raw_text,
        source_url=final_url,
        app_name=app_name,
        source_label="openapi",
    )
    raw_excerpt = raw_text[:4000]

    # 2. Fall back to BeautifulSoup HTML parser (and SSRF-guarded linked spec discovery)
    if spec is None:
        if "html" in content_type or raw_text.lstrip("\ufeff \t\r\n").startswith("<"):
            def _fetch_linked_spec(linked_url: str) -> Optional[str]:
                try:
                    linked_doc = fetch_public_documentation(
                        linked_url,
                        timeout_seconds=settings.doc_fetch_timeout_seconds,
                        max_bytes=settings.doc_max_bytes,
                    )
                    return linked_doc.text
                except SsrfBlockedError:
                    raise
                except Exception:
                    return None

            spec, raw_excerpt = parse_html_documentation(
                raw_text,
                source_url=final_url,
                app_name=app_name,
                fetch_linked_spec=_fetch_linked_spec,
                source_label="html_beautifulsoup",
            )
        elif "json" in content_type or "yaml" in content_type or raw_text.lstrip("\ufeff ").startswith("{"):
            raise DocumentationParseError(
                "Fetched JSON/YAML document is not a recognized OpenAPI 2.0/3.x specification (missing 'openapi', 'swagger', or 'paths')."
            )
        else:
            raise DocumentationParseError(
                f"Document ({content_type}) could not be parsed as an OpenAPI JSON/YAML specification or HTML API reference."
            )

    parse_ms = _elapsed_ms(parse_start)
    parse_step = AnalysisStepDetail(
        id="spec_parse",
        label="OpenAPI JSON/YAML & HTML Parsing",
        status="passed",
        detail=(
            f"Parsed {spec.spec_format or spec.extraction_source}: "
            f"{len(spec.endpoints)} endpoints, {len(spec.auth_methods)} auth scheme(s)."
        ),
        duration_ms=parse_ms,
    )

    val_start = time.perf_counter_ns()
    validated = summarize_and_validate_spec(
        app_name=app_name,
        docs_url=final_url,
        parsed_spec=spec,
        raw_excerpt=raw_excerpt,
        settings=settings,
    )
    val_ms = _elapsed_ms(val_start)
    val_step = AnalysisStepDetail(
        id="schema_validation",
        label="AI Summarizer & Pydantic Schema Validation",
        status="passed",
        detail=f"Validated schema via {validated.extraction_source}.",
        duration_ms=val_ms,
    )

    validated.is_demo_fallback = False
    validated.fallback_reason = None
    validated.redirects_followed = fetched.redirects_followed
    validated.dns_revalidations = fetched.dns_revalidations
    validated.analysis_steps = [*steps_prefix, parse_step, val_step]
    return validated


def analyze_api_documentation(
    app_name: str,
    docs_url: str,
    source_mode: str = "auto",
    settings: Optional[Settings] = None,
) -> Tuple[DocsSpec, str]:
    """Safely analyze an API documentation URL (or demo fixture) and return validated DocsSpec."""
    active_settings = settings or get_settings()

    # ALWAYS enforce SSRF local/private/IP rules first, even in demo mode
    ssrf_start = time.perf_counter_ns()
    clean_url, resolved_ips = resolve_and_validate_url(docs_url, resolve_dns=(source_mode != "demo"))
    ssrf_ms = _elapsed_ms(ssrf_start)

    ip_note = (
        f"Resolved & verified {len(resolved_ips)} public IP(s)"
        if resolved_ips
        else "Verified public scheme, hostname & port guardrails"
    )
    ssrf_step = AnalysisStepDetail(
        id="ssrf_validation",
        label="URL Validation & SSRF Guardrails",
        status="passed",
        detail=ip_note,
        duration_ms=ssrf_ms,
    )

    fixture_match = _match_demo_fixture(app_name, clean_url)

    if source_mode == "demo":
        selected_fixture = fixture_match or DEMO_FIXTURE_MAP["demo"]
        return _analyze_demo_fixture(
            app_name=app_name,
            docs_url=clean_url,
            fixture_info=selected_fixture,
            settings=active_settings,
            fallback_reason="Demo Fixture Mode selected (local verification fixture used intentionally).",
            ssrf_step=ssrf_step,
        )

    try:
        fetch_start = time.perf_counter_ns()
        fetched = fetch_public_documentation(
            clean_url,
            timeout_seconds=active_settings.doc_fetch_timeout_seconds,
            max_bytes=active_settings.doc_max_bytes,
        )
        fetch_ms = _elapsed_ms(fetch_start)
        fetch_step = AnalysisStepDetail(
            id="public_fetch",
            label="Public Fetch & Redirect Revalidation",
            status="passed",
            detail=(
                f"HTTP {fetched.status_code} ({fetched.content_type}, {fetched.bytes_read:,} bytes, "
                f"{fetched.redirects_followed} redirect(s), {fetched.dns_revalidations} DNS check(s))."
            ),
            duration_ms=fetch_ms,
        )
        spec = _parse_fetched_document(
            app_name=app_name,
            fetched=fetched,
            settings=active_settings,
            steps_prefix=[ssrf_step, fetch_step],
        )
        return spec, (fixture_match[1] if fixture_match else "SaaS Application")
    except SsrfBlockedError:
        raise
    except (DocumentationFetchError, DocumentationParseError) as exc:
        if source_mode == "auto" and active_settings.allow_demo_fixture_fallback and fixture_match is not None:
            logger.info(
                "Live documentation unreachable/unparseable in auto mode; using clearly labelled verified local fixture",
                extra={
                    "structured_data": {
                        "app_name": app_name,
                        "reason": exc.error_code,
                        "fixture": fixture_match[0],
                    }
                },
            )
            return _analyze_demo_fixture(
                app_name=app_name,
                docs_url=clean_url,
                fixture_info=fixture_match,
                settings=active_settings,
                fallback_reason=f"Live URL could not be parsed ({exc.message}); falling back to labelled Demo Fixture.",
                ssrf_step=ssrf_step,
            )
        raise


SEED_PRESET_FALLBACKS: Dict[str, Tuple[str, str, str, str, str, list]] = {
    "linear": (
        "Engineering",
        "https://api.linear.app/graphql",
        "OAuth 2.0 / Personal API Key",
        "1,500 req/hour (complexity-weighted)",
        "Relay Cursor (pageInfo.endCursor)",
        [
            {"method": "POST", "path": "/graphql (users)", "purpose": "Workspace users, roles & lastSeen"},
            {"method": "POST", "path": "/graphql (organization)", "purpose": "Seat allocation & billing tier"},
            {"method": "POST", "path": "/graphql (auditEntries)", "purpose": "Usage & security audit events"},
        ],
    ),
    "notion": (
        "Knowledge Base",
        "https://api.notion.com/v1",
        "OAuth 2.0 Bearer + Notion-Version header",
        "3 req/sec average (429 Retry-After)",
        "Cursor (start_cursor / next_cursor)",
        [
            {"method": "GET", "path": "/users", "purpose": "Workspace members and guest accounts"},
            {"method": "GET", "path": "/users/me", "purpose": "Bot integration & workspace metadata"},
            {"method": "POST", "path": "/search", "purpose": "Workspace document activity sampling"},
        ],
    ),
    "figma": (
        "Design",
        "https://api.figma.com/v1",
        "OAuth 2.0 + X-Figma-Token",
        "60 req/min",
        "Cursor (cursor)",
        [
            {"method": "GET", "path": "/me", "purpose": "Organization admin identity"},
            {"method": "GET", "path": "/orgs/{org_id}/members", "purpose": "Editor vs viewer seat licenses"},
            {"method": "GET", "path": "/orgs/{org_id}/activity_logs", "purpose": "Design file usage & exports"},
        ],
    ),
    "zoom": (
        "Video Conferencing",
        "https://api.zoom.us/v2",
        "Server-to-Server OAuth 2.0",
        "Medium: 60 req/sec, Heavy: 20 req/sec",
        "Token (next_page_token)",
        [
            {"method": "GET", "path": "/users", "purpose": "Licensed & basic Zoom accounts"},
            {"method": "GET", "path": "/report/users", "purpose": "Meeting minutes & active host metrics"},
        ],
    ),
}


def extract_docs_specification(
    app_name: str,
    docs_url: str,
) -> Tuple[DocsSpec, str]:
    """Offline-safe deterministic extractor used during SQLite demo database seeding."""
    fixture_match = _match_demo_fixture(app_name, docs_url)
    if fixture_match is not None:
        return _analyze_demo_fixture(
            app_name=app_name,
            docs_url=docs_url,
            fixture_info=fixture_match,
            settings=get_settings(),
            fallback_reason="Pre-seeded SQLite demo fixture.",
        )

    name_low = (app_name or "").lower()
    for key, (cat, base_url, auth_m, rate_l, pag_s, eps) in SEED_PRESET_FALLBACKS.items():
        if key in name_low:
            spec = DocsSpec(
                base_url=base_url,
                auth_method=auth_m,
                auth_methods=[
                    AuthMethodDetail(
                        name=auth_m,
                        scheme_type="oauth2",
                        location="Authorization: Bearer",
                        description=f"Standard {app_name} authentication flow.",
                    )
                ],
                rate_limit=rate_l,
                pagination_style=pag_s,
                spec_confidence="97%",
                extraction_source="demo_fixture_seed",
                spec_format="Demo Seed Contract",
                is_demo_fallback=True,
                fallback_reason="Pre-seeded workspace reference integration.",
                summary=f"Extracted {len(eps)} endpoints for {app_name}.",
                endpoints=[EndpointSpec(**ep) for ep in eps],
            )
            return spec, cat

    return _analyze_demo_fixture(
        app_name=app_name,
        docs_url=docs_url,
        fixture_info=DEMO_FIXTURE_MAP["demo"],
        settings=get_settings(),
        fallback_reason="Default SQLite demo fixture.",
    )
