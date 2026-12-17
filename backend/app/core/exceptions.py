"""Domain exceptions and global FastAPI error handlers."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .logging import get_logger
from .security import redact_mapping, redact_string

logger = get_logger("integrateai.exceptions")


class IntegrateAIError(Exception):
    """Base application error carrying HTTP status code and machine-readable code."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        error_code: str = "INTEGRATEAI_ERROR",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = redact_string(message)
        self.status_code = status_code
        self.error_code = error_code
        self.details = redact_mapping(details) if details else None


class IntegrationNotFoundError(IntegrateAIError):
    def __init__(self, integration_id: str) -> None:
        super().__init__(
            message=f"Integration '{integration_id}' was not found.",
            status_code=404,
            error_code="INTEGRATION_NOT_FOUND",
            details={"integration_id": integration_id},
        )


class ValidationDomainError(IntegrateAIError):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            status_code=422,
            error_code="VALIDATION_ERROR",
            details=details,
        )


class SsrfBlockedError(IntegrateAIError):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            status_code=422,
            error_code="SSRF_BLOCKED",
            details=details,
        )


class DocumentationFetchError(IntegrateAIError):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            status_code=422,
            error_code="DOCUMENTATION_FETCH_ERROR",
            details=details,
        )


class DocumentationParseError(IntegrateAIError):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            status_code=422,
            error_code="DOCUMENTATION_PARSE_ERROR",
            details=details,
        )


class DeploymentBlockedError(IntegrateAIError):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(
            message=message,
            status_code=409,
            error_code="DEPLOYMENT_BLOCKED",
            details=details,
        )


class DatabaseOperationError(IntegrateAIError):
    def __init__(self, message: str = "Database operation failed.") -> None:
        super().__init__(
            message=message,
            status_code=500,
            error_code="DATABASE_ERROR",
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach sanitized JSON error handlers to the FastAPI instance."""

    @app.exception_handler(IntegrateAIError)
    async def handle_domain_error(request: Request, exc: IntegrateAIError) -> JSONResponse:
        logger.warning(
            "Domain exception handled",
            extra={
                "structured_data": {
                    "path": request.url.path,
                    "status_code": exc.status_code,
                    "error_code": exc.error_code,
                    "message": exc.message,
                }
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.error_code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_errors = redact_mapping(exc.errors())
        first_msg = "Invalid request payload."
        if isinstance(safe_errors, list) and safe_errors:
            raw_msg = str(safe_errors[0].get("msg") or "")
            if raw_msg.startswith("Value error, "):
                raw_msg = raw_msg[len("Value error, ") :]
            if raw_msg:
                first_msg = raw_msg
        logger.warning(
            "Request validation failed",
            extra={
                "structured_data": {
                    "path": request.url.path,
                    "error_count": len(safe_errors),
                }
            },
        )
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "REQUEST_VALIDATION_ERROR",
                    "message": first_msg,
                    "details": {"fields": safe_errors},
                }
            },
        )

    @app.exception_handler(HTTPException)
    async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "HTTP_ERROR",
                    "message": redact_string(str(exc.detail)),
                    "details": None,
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled server exception",
            exc_info=exc,
            extra={"structured_data": {"path": request.url.path}},
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected internal error occurred.",
                    "details": None,
                }
            },
        )
