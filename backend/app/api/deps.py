"""FastAPI dependency providers."""
from __future__ import annotations

from fastapi import Request

from app.db.database import SQLiteDatabase
from app.db.repository import IntegrationRepository


def get_database(request: Request) -> SQLiteDatabase:
    return request.app.state.db


def get_repository(request: Request) -> IntegrationRepository:
    return IntegrationRepository(request.app.state.db)
