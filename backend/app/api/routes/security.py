"""Static security scanner endpoints checking generated connectors for secrets, unsafe calls, HTTP, dependencies & scopes."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_repository
from app.core.exceptions import ValidationDomainError
from app.db.repository import IntegrationRepository
from app.models.schemas import SecurityScanRequest, SecurityScanResponse
from app.services.code_validator import validate_code_bundle

router = APIRouter(tags=["Security Scanner"])


@router.post(
    "/api/security/scan",
    response_model=SecurityScanResponse,
    summary="Run Security Vulnerability & Secret Scan on Generated Code",
)
def run_security_scan(
    payload: SecurityScanRequest,
    repo: IntegrationRepository = Depends(get_repository),
) -> SecurityScanResponse:
    """Scans generated files across 7 security categories and blocks sandbox execution on critical findings."""
    integration = None
    files = payload.files
    language = payload.language or "python"

    if payload.integration_id:
        integration = repo.get_integration(payload.integration_id)
        if files is None:
            files = integration.files
        language = payload.language or integration.config.language

    if not files:
        raise ValidationDomainError(
            "Provide either an integration_id with generated files or a files list to scan."
        )

    report = validate_code_bundle(files=files, language=language)
    if integration is not None and payload.files is None:
        integration = repo.save_security_scan(integration.id, report)

    return SecurityScanResponse(
        integration_id=integration.id if integration else payload.integration_id,
        report=report,
        integration=integration,
    )
