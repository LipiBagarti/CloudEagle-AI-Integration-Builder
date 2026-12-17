"""Health and non-sensitive configuration endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_database
from app.core.config import get_settings
from app.db.database import SQLiteDatabase

router = APIRouter(tags=["Health"])


@router.get("/api/health", summary="Health & Readiness Probe")
def health_check(
    request: Request,
    db: SQLiteDatabase = Depends(get_database),
) -> dict:
    """Returns API health status, SQLite connectivity, and redacted runtime metadata."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    conn = db.connect()
    try:
        count = conn.execute("SELECT COUNT(*) FROM integrations;").fetchone()[0]
    finally:
        if db.database_path != ":memory:":
            conn.close()

    return {
        "status": "ok",
        "database": "connected",
        "integrations_count": count,
        "runtime": settings.safe_summary(),
    }
