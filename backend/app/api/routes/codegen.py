"""Code generation and static validation endpoints."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_repository
from app.core.config import get_settings
from app.core.exceptions import ValidationDomainError
from app.db.repository import IntegrationRepository
from app.models.schemas import (
    CodeGenerateRequest,
    CodeGenerateResponse,
    CodeValidateRequest,
    CodeValidateResponse,
)
from app.services.code_generator import generate_code_with_validation
from app.services.code_validator import validate_code_bundle

router = APIRouter(tags=["Code Generation"])


def _bump_version(current: str) -> str:
    match = re.match(r"^v(\d+)\.(\d+)$", current or "v1.0")
    if not match:
        return "v1.1"
    return f"v{match.group(1)}.{int(match.group(2)) + 1}"


@router.post(
    "/api/code/generate",
    response_model=CodeGenerateResponse,
    summary="Generate or Regenerate Connector Code",
)
def generate_code(
    payload: CodeGenerateRequest,
    request: Request,
    repo: IntegrationRepository = Depends(get_repository),
) -> CodeGenerateResponse:
    """Synthesizes multi-file integration source code via configurable LLM provider (or clearly labelled deterministic demo) and validates syntax before returning."""
    existing = repo.get_integration(payload.integration_id)
    settings = getattr(request.app.state, "settings", None) or get_settings()

    next_version = (
        _bump_version(existing.code_generation.version)
        if payload.increment_version
        else existing.code_generation.version
    )

    files, gen_meta, validation = generate_code_with_validation(
        app_name=existing.name,
        docs_url=existing.docs_url,
        docs_spec=existing.docs_spec,
        config=existing.config,
        version=next_version,
        custom_instruction=payload.custom_instruction,
        settings=settings,
    )
    updated = repo.save_generated_code(
        integration_id=existing.id,
        version=next_version,
        custom_instruction=payload.custom_instruction,
        files=files,
        gen_meta=gen_meta,
        validation=validation,
    )
    return CodeGenerateResponse(
        integration_id=updated.id,
        version=updated.code_generation.version,
        generated_at=updated.code_generation.generated_at or "",
        language=updated.config.language,
        ai_model=updated.config.ai_model,
        is_demo_generated=gen_meta.is_demo_generated,
        generation_provider=gen_meta.generation_provider,
        generation_label=gen_meta.generation_label,
        validation=validation,
        files=updated.files,
        integration=updated,
    )


@router.post(
    "/api/code/validate",
    response_model=CodeValidateResponse,
    summary="Validate Generated Code Syntax & Security",
)
def validate_code(
    payload: CodeValidateRequest,
    repo: IntegrationRepository = Depends(get_repository),
) -> CodeValidateResponse:
    """Runs AST/delimiter syntax checks and static security guardrails on connector code."""
    files = payload.files
    language = payload.language or "python"

    if files is None:
        if not payload.integration_id:
            raise ValidationDomainError(
                "Provide either integration_id or a files list to validate."
            )
        integration = repo.get_integration(payload.integration_id)
        files = integration.files
        language = integration.config.language

    if not files:
        raise ValidationDomainError("No generated files found to validate.")

    return validate_code_bundle(files=files, language=language)
