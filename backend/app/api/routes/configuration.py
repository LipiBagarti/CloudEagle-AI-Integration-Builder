"""Integration module and runtime configuration endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_repository
from app.core.config import get_settings
from app.db.repository import IntegrationRepository
from app.models.schemas import IntegrationConfig, IntegrationConfigureRequest, IntegrationDetail
from app.services.code_generator import generate_code_with_validation

router = APIRouter(tags=["Configuration"])


@router.post(
    "/api/integration/configure",
    response_model=IntegrationDetail,
    summary="Configure Integration Modules & Language",
)
def configure_integration(
    payload: IntegrationConfigureRequest,
    request: Request,
    repo: IntegrationRepository = Depends(get_repository),
) -> IntegrationDetail:
    """Saves selected modules, language, AI model, and guardrail limits, then regenerates & validates code files."""
    existing = repo.get_integration(payload.integration_id)
    settings = getattr(request.app.state, "settings", None) or get_settings()

    config = IntegrationConfig(
        language=payload.language,
        ai_model=payload.ai_model,
        max_retries=payload.max_retries,
        page_size=payload.page_size,
        sync_interval=payload.sync_interval,
        features=payload.features,
    )
    files, gen_meta, validation = generate_code_with_validation(
        app_name=existing.name,
        docs_url=existing.docs_url,
        docs_spec=existing.docs_spec,
        config=config,
        version=existing.code_generation.version,
        custom_instruction=existing.code_generation.custom_instruction,
        settings=settings,
    )

    return repo.update_configuration(
        integration_id=payload.integration_id,
        config=config,
        regenerated_files=files,
        invalidate_sandbox=payload.invalidate_sandbox,
        gen_meta=gen_meta,
        validation=validation,
    )
