"""Integration runtime monitoring and cross-workspace audit log endpoints."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_repository
from app.db.repository import IntegrationRepository
from app.models.schemas import AuditLogsResponse, MonitoringResponse
from app.services.monitoring_service import build_monitoring_snapshot

router = APIRouter(tags=["Monitoring & Audit"])


@router.get(
    "/api/monitoring",
    response_model=MonitoringResponse,
    summary="Get Integration Runtime Health & Sync Telemetry",
)
def get_monitoring_telemetry(
    repo: IntegrationRepository = Depends(get_repository),
) -> MonitoringResponse:
    """Returns connector health, request counts, rate-limit status, errors, and retry state."""
    _, integrations = repo.list_integrations()
    return build_monitoring_snapshot(integrations)


@router.get(
    "/api/audit-logs",
    response_model=AuditLogsResponse,
    summary="Query Global Workspace Audit Logs",
)
def get_audit_logs(
    integration_id: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    repo: IntegrationRepository = Depends(get_repository),
) -> AuditLogsResponse:
    """Lists chronological documentation, generation, scan, sandbox, debug, and approval events."""
    logs = repo.list_all_audit_logs(
        integration_id=integration_id,
        event_type=event_type,
        limit=limit,
    )
    return AuditLogsResponse(total=len(logs), logs=logs)
