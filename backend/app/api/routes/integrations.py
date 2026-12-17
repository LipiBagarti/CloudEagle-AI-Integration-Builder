"""Integration listing, detail retrieval, and demo reset endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_database, get_repository
from app.db.database import SQLiteDatabase
from app.db.repository import IntegrationRepository
from app.models.schemas import IntegrationDetail, IntegrationListResponse

router = APIRouter(tags=["Integrations"])


@router.get(
    "/api/integrations",
    response_model=IntegrationListResponse,
    summary="List All Integrations",
)
def list_integrations(repo: IntegrationRepository = Depends(get_repository)) -> IntegrationListResponse:
    """Returns dashboard summary metrics and all persisted integration projects."""
    summary, items = repo.list_integrations()
    return IntegrationListResponse(summary=summary, integrations=items)


@router.get(
    "/api/integrations/{integration_id}",
    response_model=IntegrationDetail,
    summary="Get Integration by ID",
)
def get_integration(
    integration_id: str,
    repo: IntegrationRepository = Depends(get_repository),
) -> IntegrationDetail:
    """Fetch complete integration metadata, code files, sandbox tests, and deployment state."""
    return repo.get_integration(integration_id)


@router.post(
    "/api/integrations/reset",
    response_model=IntegrationListResponse,
    summary="Reset Demo Integrations",
)
def reset_integrations(
    db: SQLiteDatabase = Depends(get_database),
    repo: IntegrationRepository = Depends(get_repository),
) -> IntegrationListResponse:
    """Restores SQLite database to the clean initial demo projects."""
    db.reset_demo_seed()
    summary, items = repo.list_integrations()
    return IntegrationListResponse(summary=summary, integrations=items)
