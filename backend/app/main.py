"""FastAPI application factory, CORS configuration, middleware, and Swagger UI."""
from __future__ import annotations

import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    codegen,
    configuration,
    debug,
    deployment,
    documentation,
    health,
    integrations,
    operations,
    sandbox,
    security,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.db.database import SQLiteDatabase

OPENAPI_TAGS = [
    {"name": "Health", "description": "Service health and non-sensitive runtime status."},
    {"name": "Integrations", "description": "Dashboard summary and integration project records."},
    {"name": "Documentation", "description": "AI SaaS documentation parsing and contract extraction."},
    {"name": "Configuration", "description": "Module checkboxes, runtime language, and rate-limit settings."},
    {"name": "Code Generation", "description": "Multi-language code synthesis and AST/security validation."},
    {"name": "Security Scanner", "description": "7-category static vulnerability scanner and sandbox safety gate."},
    {"name": "Sandbox Testing", "description": "Isolated 9-suite verification runner and fault injection."},
    {"name": "AI Debug & Fix", "description": "Failure diagnosis, diff generation, and confirmable versioned patching."},
    {"name": "Deployment", "description": "Human-in-the-loop approval (Approve/Reject/Changes) and manual deployment gates."},
    {"name": "Monitoring & Audit", "description": "Integration health telemetry and workspace audit logs."},
]


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = custom_settings or get_settings()
    configure_logging(settings.log_level)
    logger = get_logger("integrateai.api")

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend REST API for **IntegrateAI – AI-Powered SaaS Integration Builder**. "
            "Supports API documentation parsing, configurable multi-language connector generation, "
            "AST/security code validation, isolated sandbox verification, and safeguard-gated production deployment."
        ),
        openapi_tags=OPENAPI_TAGS,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.state.settings = settings
    app.state.db = SQLiteDatabase(settings.database_path)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def structured_request_logging(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "HTTP request completed",
            extra={
                "structured_data": {
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                }
            },
        )
        return response

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(integrations.router)
    app.include_router(documentation.router)
    app.include_router(configuration.router)
    app.include_router(codegen.router)
    app.include_router(security.router)
    app.include_router(sandbox.router)
    app.include_router(debug.router)
    app.include_router(deployment.router)
    app.include_router(operations.router)

    return app


app = create_app()
