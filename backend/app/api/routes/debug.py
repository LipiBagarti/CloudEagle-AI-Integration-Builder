"""AI Debug & Fix endpoints explaining failed sandbox tests and applying user-confirmed patches."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_repository
from app.core.config import get_settings
from app.core.exceptions import ValidationDomainError
from app.db.repository import IntegrationRepository
from app.models.schemas import (
    DebugAnalyzeRequest,
    DebugAnalyzeResponse,
    DebugApplyRequest,
    DebugApplyResponse,
)
from app.services.debug_service import (
    analyze_failures_for_debug,
    apply_debug_patch_to_files,
    bump_patch_version,
)

router = APIRouter(tags=["AI Debug & Fix"])


@router.post(
    "/api/debug/analyze",
    response_model=DebugAnalyzeResponse,
    summary="Analyze Failed Sandbox Tests & Security Findings",
)
def analyze_debug_failures(
    payload: DebugAnalyzeRequest,
    request: Request,
    repo: IntegrationRepository = Depends(get_repository),
) -> DebugAnalyzeResponse:
    """Inspects failing/blocked tests and returns root-cause explanations plus suggested code diffs."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    integration = repo.get_integration(payload.integration_id)
    return analyze_failures_for_debug(
        integration=integration,
        test_id=payload.test_id,
        settings=settings,
    )


@router.post(
    "/api/debug/apply",
    response_model=DebugApplyResponse,
    summary="Apply User-Confirmed Fix & Bump Connector Version",
)
def apply_debug_fix(
    payload: DebugApplyRequest,
    repo: IntegrationRepository = Depends(get_repository),
) -> DebugApplyResponse:
    """Applies a suggested code patch after explicit confirmation, bumps version, validates AST, and resets approvals."""
    if not payload.confirmed:
        raise ValidationDomainError(
            "Explicit user confirmation (`confirmed: true`) is required before applying a suggested code fix."
        )

    existing = repo.get_integration(payload.integration_id)
    prev_version = existing.code_generation.version

    try:
        next_files, validation = apply_debug_patch_to_files(
            files=existing.files,
            target_file=payload.target_file,
            patched_code=payload.patched_code,
            language=existing.config.language,
        )
    except ValueError as exc:
        raise ValidationDomainError(str(exc)) from exc

    new_version = bump_patch_version(prev_version)
    note = (
        payload.explanation_summary.strip()
        or f"Applied AI Debug fix ({payload.suggestion_id}) to {payload.target_file} ({prev_version} -> {new_version})"
    )
    updated = repo.save_generated_code(
        integration_id=existing.id,
        version=new_version,
        custom_instruction=existing.code_generation.custom_instruction,
        files=next_files,
        validation=validation,
        source_event="CODE_FIX_APPLIED",
        summary_note=note,
    )
    return DebugApplyResponse(
        integration_id=updated.id,
        previous_version=prev_version,
        new_version=new_version,
        applied_file=payload.target_file,
        validation=validation,
        integration=updated,
    )
