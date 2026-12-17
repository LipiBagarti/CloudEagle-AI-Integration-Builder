"""Documentation analysis endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_repository
from app.core.config import get_settings
from app.db.repository import IntegrationRepository
from app.models.schemas import (
    DocumentationAnalyzeRequest,
    DocumentationAnalyzeResponse,
    IntegrationConfig,
)
from app.services.code_generator import generate_code_with_validation
from app.services.doc_analyzer import analyze_api_documentation

router = APIRouter(tags=["Documentation"])


@router.post(
    "/api/documentation/analyze",
    response_model=DocumentationAnalyzeResponse,
    summary="Analyze SaaS API Documentation",
)
def analyze_documentation(
    payload: DocumentationAnalyzeRequest,
    request: Request,
    repo: IntegrationRepository = Depends(get_repository),
) -> DocumentationAnalyzeResponse:
    """Safely fetches public OpenAPI/HTML documentation, enforces SSRF rules, parses with BeautifulSoup/YAML/JSON, and structures via LLM + Pydantic."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    docs_spec, inferred_category = analyze_api_documentation(
        app_name=payload.app_name,
        docs_url=payload.docs_url,
        source_mode=payload.source_mode,
        settings=settings,
    )
    category = payload.category or inferred_category

    cfg = IntegrationConfig()
    version = "v1.0"
    if payload.integration_id:
        try:
            existing = repo.get_integration(payload.integration_id)
            cfg = existing.config
            version = existing.code_generation.version
        except Exception:
            pass

    initial_files, gen_meta, validation = generate_code_with_validation(
        app_name=payload.app_name,
        docs_url=payload.docs_url,
        docs_spec=docs_spec,
        config=cfg,
        version=version,
        settings=settings,
    )

    integration = repo.upsert_documentation_analysis(
        integration_id=payload.integration_id,
        app_name=payload.app_name,
        docs_url=payload.docs_url,
        category=category,
        docs_spec=docs_spec,
        initial_files=initial_files,
        gen_meta=gen_meta,
        validation=validation,
    )
    return DocumentationAnalyzeResponse(
        analysis_status="completed",
        is_demo_fallback=docs_spec.is_demo_fallback,
        fallback_reason=docs_spec.fallback_reason,
        docs_spec=docs_spec,
        integration=integration,
    )
